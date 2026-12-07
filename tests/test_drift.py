from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from grail import db, drift, gitio


def _git(*args: str, cwd: Path | None = None) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd else None,
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()


def _make_bare_repo_with_commit(root: Path, name: str) -> tuple[Path, str]:
    """Create a bare repo with one commit and return (bare_path, head_sha)."""
    work = root / f"work-{name}"
    bare = root / f"{name}.git"
    work.mkdir(parents=True)
    _git("init", "-b", "main", str(work))
    _git("-C", str(work), "config", "user.email", "t@example.com")
    _git("-C", str(work), "config", "user.name", "Test")
    (work / "README.md").write_text("hello\n", encoding="utf-8")
    _git("-C", str(work), "add", "README.md")
    _git("-C", str(work), "commit", "-m", "init")
    sha = _git("-C", str(work), "rev-parse", "HEAD")
    _git("clone", "--bare", str(work), str(bare))
    return bare, sha


def _write_cohort(path: Path, urls: list[str]) -> None:
    lines = ["# comment", ""]
    for u in urls:
        lines.append(u)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_manifest(path: Path, urls: list[str], horizon: str = "2026-12-07T23:59:59Z") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest = {
        "export_schema": 4,
        "horizon": horizon,
        "horizon_ts": db.iso_to_epoch(horizon),
        "tool_version": db.TOOL_VERSION,
        "repos": [
            {
                "url": u,
                "slug": u.rsplit("/", 1)[-1],
                "owner": u.split("/")[1],
                "name": u.rsplit("/", 1)[-1],
                "host": u.split("/")[0],
                "path": f"repos/{u.rsplit('/', 1)[-1]}.json",
            }
            for u in urls
        ],
    }
    path.write_text(json.dumps(manifest), encoding="utf-8")


def _make_db(path: Path, urls: list[str], horizon: str = "2026-12-07T23:59:59Z") -> None:
    conn = db.init_db(path)
    try:
        hts = db.iso_to_epoch(horizon)
        db.set_meta(conn, "horizon_ts", str(hts))
        db.set_meta(conn, "tool_version", db.TOOL_VERSION)
        db.set_meta(conn, "schema_version", "1")
        run_id = db.start_run(conn, hts)
        for u in urls:
            ref = gitio.parse_repo_url(u)
            conn.execute(
                "INSERT INTO repo(host, owner, name, url, clone_url, is_fork, created_ts, first_seen_ts) "
                "VALUES(?, ?, ?, ?, ?, 0, NULL, ?)",
                (ref.host, ref.owner, ref.name, ref.url, ref.clone_url, hts),
            )
        db.finish_run(conn, run_id, "ok")
        conn.commit()
    finally:
        conn.close()


class DriftTests(unittest.TestCase):
    def test_read_cohort_file_ignores_blanks_comments_dupes(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "cohort.txt"
            p.write_text(
                "\n# comment\nhttps://github.com/o/a.git\n\ngithub.com/o/a\nhttps://github.com/o/b\n",
                encoding="utf-8",
            )
            refs = drift.read_cohort_file(p)
            self.assertEqual([r.url for r in refs], ["github.com/o/a", "github.com/o/b"])

    def test_scope_drift_classification(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cohort = root / "cohort.txt"
            data = root / "data"
            cache = root / "cache"
            db_path = root / "grail.db"
            _write_cohort(cohort, ["github.com/o/a", "github.com/o/b"])
            _write_manifest(data / "manifest.json", ["github.com/o/b", "github.com/o/c"])
            _make_db(db_path, ["github.com/o/a", "github.com/o/d"])

            report = drift.build_report(
                cohort_file=cohort,
                cache_dir=cache,
                db_path=db_path,
                data_dir=data,
                no_remote=True,
                jobs=1,
            )

            scope = report["scope_drift"]
            self.assertEqual(scope["in_cohort_not_in_manifest"], ["github.com/o/a"])
            self.assertEqual(scope["in_manifest_not_in_cohort"], ["github.com/o/c"])
            self.assertFalse(scope["manifest_matches_cohort"])
            self.assertEqual(scope["in_cohort_not_in_db"], ["github.com/o/b"])
            self.assertEqual(scope["in_db_not_in_cohort"], ["github.com/o/d"])
            self.assertFalse(scope["db_matches_cohort"])
            self.assertTrue(report["summary"]["has_scope_drift"])

    def test_local_cache_head_and_no_remote_status(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cache = root / "cache"
            cache.mkdir()
            # create a real bare repo at the expected cache path
            bare_src, sha = _make_bare_repo_with_commit(root / "src", "repo")
            expected = cache / "o__repo.git"
            # copy the bare repo into cache location
            subprocess.run(["cp", "-R", str(bare_src), str(expected)], check=True)

            cohort = root / "cohort.txt"
            _write_cohort(cohort, ["github.com/o/repo"])
            report = drift.build_report(
                cohort_file=cohort,
                cache_dir=cache,
                db_path=root / "missing.db",
                data_dir=root / "nodata",
                no_remote=True,
                jobs=1,
            )
            self.assertEqual(report["summary"]["cohort_repos"], 1)
            r = report["repos"][0]
            self.assertEqual(r["url"], "github.com/o/repo")
            self.assertTrue(r["cache_exists"])
            self.assertEqual(r["local_head"], sha)
            self.assertFalse(r["remote_checked"])
            self.assertEqual(r["status"], "local_only")
            self.assertIsNone(r["changed_since_cache"])
            self.assertFalse(r["needs_rebuild_evaluation"])

    def test_remote_changed_and_unchanged_with_mock(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cache = root / "cache"
            cache.mkdir()
            bare_src, local_sha = _make_bare_repo_with_commit(root / "src", "repo")
            expected = cache / "o__repo.git"
            subprocess.run(["cp", "-R", str(bare_src), str(expected)], check=True)
            cohort = root / "cohort.txt"
            _write_cohort(cohort, ["github.com/o/repo"])
            data = root / "data"
            _write_manifest(data / "manifest.json", ["github.com/o/repo"])
            _make_db(root / "grail.db", ["github.com/o/repo"])

            def fake_remote(url: str, timeout: int = 30) -> str:
                self.assertEqual(url, "https://github.com/o/repo.git")
                return "deadbeef" * 5

            with mock.patch.object(drift, "remote_head", side_effect=fake_remote):
                report = drift.build_report(
                    cohort_file=cohort,
                    cache_dir=cache,
                    db_path=root / "grail.db",
                    data_dir=data,
                    no_remote=False,
                    jobs=1,
                )
            r = report["repos"][0]
            self.assertEqual(r["status"], "changed_since_cache")
            self.assertTrue(r["changed_since_cache"])
            self.assertTrue(r["needs_rebuild_evaluation"])
            self.assertEqual(r["remote_head"], "deadbeef" * 5)
            self.assertEqual(r["local_head"], local_sha)
            self.assertTrue(report["summary"]["has_source_drift"])
            self.assertEqual(report["summary"]["recommendation"], "refresh_fetch_full_rebuild")

            # unchanged case
            def fake_same(url: str, timeout: int = 30) -> str:
                return local_sha

            with mock.patch.object(drift, "remote_head", side_effect=fake_same):
                report2 = drift.build_report(
                    cohort_file=cohort,
                    cache_dir=cache,
                    db_path=root / "grail.db",
                    data_dir=data,
                    no_remote=False,
                    jobs=1,
                )
            r2 = report2["repos"][0]
            self.assertEqual(r2["status"], "unchanged")
            self.assertFalse(r2["changed_since_cache"])
            self.assertFalse(r2["needs_rebuild_evaluation"])
            self.assertFalse(report2["summary"]["has_source_drift"])

    def test_missing_cache_reports_needs_rebuild_evaluation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cohort = root / "cohort.txt"
            _write_cohort(cohort, ["github.com/o/missing"])
            with mock.patch.object(drift, "remote_head", return_value="a" * 40):
                report = drift.build_report(
                    cohort_file=cohort,
                    cache_dir=root / "cache",
                    db_path=root / "grail.db",
                    data_dir=root / "data",
                    no_remote=False,
                    jobs=1,
                )
            r = report["repos"][0]
            self.assertEqual(r["status"], "missing_cache")
            self.assertIsNone(r["changed_since_cache"])
            self.assertTrue(r["needs_rebuild_evaluation"])
            self.assertFalse(r["cache_exists"])

    def test_remote_error_is_reported_not_fatal(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cohort = root / "cohort.txt"
            _write_cohort(cohort, ["github.com/o/repo"])

            def boom(url: str, timeout: int = 30) -> str:
                raise RuntimeError("network down")

            with mock.patch.object(drift, "remote_head", side_effect=boom):
                report = drift.build_report(
                    cohort_file=cohort,
                    cache_dir=root / "cache",
                    db_path=root / "grail.db",
                    data_dir=root / "data",
                    no_remote=False,
                    jobs=1,
                )
            self.assertTrue(report["ok"])
            r = report["repos"][0]
            self.assertEqual(r["status"], "error")
            self.assertIn("network down", r["remote_error"] or "")
            self.assertTrue(r["needs_rebuild_evaluation"])
            self.assertEqual(report["summary"]["errors"], 1)
            self.assertEqual(report["summary"]["recommendation"], "refresh_fetch_full_rebuild")

    def test_report_shape_and_json_serializable(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cohort = root / "cohort.txt"
            _write_cohort(cohort, ["github.com/o/a"])
            report = drift.build_report(
                cohort_file=cohort,
                cache_dir=root / "cache",
                db_path=root / "grail.db",
                data_dir=root / "data",
                no_remote=True,
                jobs=1,
            )
            # JSON serializable
            encoded = json.dumps(report)
            decoded = json.loads(encoded)
            self.assertEqual(decoded["command"], "grail drift")
            self.assertIn("summary", decoded)
            self.assertIn("scope_drift", decoded)
            self.assertIn("source_drift", decoded)
            self.assertIn("temporal_drift", decoded)
            self.assertIn("repos", decoded)
            self.assertIn("last_update", decoded)
            self.assertEqual(decoded["summary"]["cohort_repos"], 1)
            # deterministic key fields present per repo
            repo = decoded["repos"][0]
            for key in [
                "url", "local_head", "remote_head", "status",
                "changed_since_cache", "needs_rebuild_evaluation", "notes",
            ]:
                self.assertIn(key, repo)

    def test_horizon_arg_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cohort = root / "cohort.txt"
            _write_cohort(cohort, [])
            report = drift.build_report(
                cohort_file=cohort,
                cache_dir=root / "cache",
                db_path=root / "grail.db",
                data_dir=root / "data",
                horizon="2026-12-07T23:59:59Z",
                no_remote=True,
            )
            self.assertEqual(report["temporal_drift"]["horizon_arg"], "2026-12-07T23:59:59Z")
            self.assertEqual(report["temporal_drift"]["horizon_arg_ts"], db.iso_to_epoch("2026-12-07T23:59:59Z"))
            self.assertTrue(report["ok"])


if __name__ == "__main__":
    unittest.main()
