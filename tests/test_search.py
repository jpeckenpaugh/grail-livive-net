from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from grail import db, search  # noqa: E402


def _add_repo(conn, owner: str, name: str, created_ts: int = 1) -> int:
    cur = conn.execute(
        "INSERT INTO repo(host, owner, name, url, clone_url, created_ts, first_seen_ts) "
        "VALUES(?, ?, ?, ?, ?, ?, ?)",
        (
            "github.com",
            owner,
            name,
            f"github.com/{owner}/{name}",
            f"https://github.com/{owner}/{name}.git",
            created_ts,
            1,
        ),
    )
    return int(cur.lastrowid)


def _add_commit(conn, repo_id: int, sha: str, ts: int) -> None:
    conn.execute(
        "INSERT INTO commit_event(repo_id, sha, author_ts, committer_ts, message) "
        "VALUES(?, ?, ?, ?, ?)",
        (repo_id, sha, ts, ts, "commit"),
    )


class SearchIndexTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.db_path = self.root / "grail.db"
        self.data = self.root / "data"
        self.conn = db.init_db(self.db_path)
        self.addCleanup(self.conn.close)

        alpha = _add_repo(self.conn, "owner", "alpha")
        zeta = _add_repo(self.conn, "owner", "zeta")
        _add_commit(self.conn, alpha, "a" * 40, 100)
        _add_commit(self.conn, alpha, "b" * 40, 200)
        _add_commit(self.conn, zeta, "c" * 40, 150)

        self.conn.execute(
            "INSERT INTO category(slug, label, description, sort_order) VALUES(?, ?, ?, ?)",
            ("web-apps", "Web Apps", "", 1),
        )
        self.conn.execute(
            "INSERT INTO category(slug, label, description, sort_order) VALUES(?, ?, ?, ?)",
            ("tools", "Tools", "", 2),
        )
        self.conn.execute(
            "INSERT INTO tag(slug, label, facet) VALUES(?, ?, ?)",
            ("browser", "Browser", "runtime"),
        )
        self.conn.execute(
            "INSERT INTO tag(slug, label, facet) VALUES(?, ?, ?)",
            ("wasm", "WASM", "technique"),
        )
        web = self.conn.execute("SELECT id FROM category WHERE slug = 'web-apps'").fetchone()["id"]
        tools = self.conn.execute("SELECT id FROM category WHERE slug = 'tools'").fetchone()["id"]
        browser = self.conn.execute("SELECT id FROM tag WHERE slug = 'browser'").fetchone()["id"]
        wasm = self.conn.execute("SELECT id FROM tag WHERE slug = 'wasm'").fetchone()["id"]
        self.conn.execute(
            "INSERT INTO repo_category(repo_id, category_id, is_primary) VALUES(?, ?, 1)",
            (alpha, web),
        )
        self.conn.execute(
            "INSERT INTO repo_category(repo_id, category_id, is_primary) VALUES(?, ?, 0)",
            (alpha, tools),
        )
        for tag_id in (wasm, browser):
            self.conn.execute(
                "INSERT INTO repo_tag_span(repo_id, tag_id, first_seen_ts, last_seen_ts, "
                "occurrences, is_open, source) VALUES(?, ?, 100, 200, 2, 1, 'rule')",
                (alpha, tag_id),
            )
        self.conn.commit()

    def test_shape_order_and_has_arch(self):
        (self.data / "arch" / "alpha").mkdir(parents=True)
        (self.data / "arch" / "alpha" / "index.json").write_text("{}\n", encoding="utf-8")
        payload = search.write(self.conn, self.data)
        self.assertEqual(payload["schema"], 1)
        self.assertEqual(payload["generated_from"], "manifest+repo files")
        self.assertEqual([entry["slug"] for entry in payload["entries"]], ["alpha", "zeta"])

        alpha, zeta = payload["entries"]
        self.assertEqual(alpha["name"], "alpha")
        self.assertEqual(alpha["url"], "github.com/owner/alpha")
        self.assertEqual(alpha["primary_category"], "web-apps")
        self.assertEqual(alpha["categories"], ["tools", "web-apps"])
        self.assertEqual(alpha["tags"], ["browser", "wasm"])
        self.assertTrue(alpha["has_arch"])
        self.assertEqual(alpha["commits"], 2)
        self.assertEqual(alpha["first"], "1970-01-01T00:01:40Z")
        self.assertEqual(alpha["last"], "1970-01-01T00:03:20Z")

        self.assertFalse(zeta["has_arch"])
        self.assertEqual(zeta["categories"], [])
        self.assertEqual(zeta["primary_category"], "uncategorized")

    def test_write_is_deterministic(self):
        first = search.write(self.conn, self.data)
        raw_first = (self.data / "search.json").read_bytes()
        second = search.write(self.conn, self.data)
        self.assertEqual(first, second)
        self.assertEqual(raw_first, (self.data / "search.json").read_bytes())
        self.assertNotIn(b"generated_at", raw_first)

    def test_manifest_slug_is_preferred(self):
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / "manifest.json").write_text(
            json.dumps(
                {
                    "repos": [
                        {"slug": "zeta-slug", "url": "github.com/owner/zeta"},
                        {"slug": "alpha-slug", "url": "github.com/owner/alpha"},
                    ]
                }
            ),
            encoding="utf-8",
        )
        payload = search.write(self.conn, self.data)
        self.assertEqual(
            [(entry["name"], entry["slug"]) for entry in payload["entries"]],
            [("alpha", "alpha-slug"), ("zeta", "zeta-slug")],
        )


if __name__ == "__main__":
    unittest.main()
