from __future__ import annotations

import json
import sqlite3
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import db, gitio


@dataclass(frozen=True)
class RepoDrift:
    url: str
    owner: str
    name: str
    clone_url: str
    cache_path: str
    cache_exists: bool
    local_head: str | None
    remote_head: str | None
    remote_checked: bool
    remote_error: str | None
    status: str
    changed_since_cache: bool | None
    needs_rebuild_evaluation: bool
    notes: list[str]


def read_cohort_file(path: str | Path) -> list[gitio.RepoRef]:
    """Read an ordered repo-URL list, dropping blank/comment lines and duplicates."""
    refs: list[gitio.RepoRef] = []
    seen: set[str] = set()
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        ref = gitio.parse_repo_url(entry)
        if ref.url in seen:
            continue
        seen.add(ref.url)
        refs.append(ref)
    return refs


def cache_path_for(cache_dir: Path, ref: gitio.RepoRef) -> Path:
    return cache_dir / f"{ref.owner}__{ref.name}.git"


def _run_git(args: list[str], timeout: int = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        check=True,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def local_head(cache_path: Path) -> str | None:
    if not cache_path.exists():
        return None
    try:
        proc = _run_git(["--git-dir", str(cache_path), "rev-parse", "HEAD"], timeout=30)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError):
        return None
    sha = proc.stdout.strip()
    return sha or None


def remote_head(clone_url: str, timeout: int = 30) -> str:
    proc = _run_git(["ls-remote", clone_url, "HEAD"], timeout=timeout)
    # Expected format: "<sha>\tHEAD" (or empty for empty repo).
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if parts:
            sha = parts[0]
            # ls-remote can return refs; prefer HEAD line when present.
            if len(parts) == 1 or parts[1] == "HEAD":
                return sha
    # Fallback: first token if any
    for line in proc.stdout.splitlines():
        parts = line.strip().split()
        if parts:
            return parts[0]
    raise ValueError(f"no HEAD ref returned by ls-remote for {clone_url}")


def _classify(repo: gitio.RepoRef, cache: Path, *, no_remote: bool, timeout: int = 30) -> RepoDrift:
    cpath = cache_path_for(cache, repo)
    exists = cpath.exists()
    lhead = local_head(cpath) if exists else None
    notes: list[str] = []
    rhead: str | None = None
    rerr: str | None = None
    checked = False

    if not exists:
        notes.append("local cache clone is missing")
    elif lhead is None:
        notes.append("local cache exists but HEAD could not be resolved")

    if no_remote:
        status = "local_only"
        changed: bool | None = None
        needs = not exists or lhead is None
        if needs:
            status = "missing_cache"
        return RepoDrift(
            url=repo.url,
            owner=repo.owner,
            name=repo.name,
            clone_url=repo.clone_url,
            cache_path=str(cpath),
            cache_exists=exists,
            local_head=lhead,
            remote_head=None,
            remote_checked=False,
            remote_error=None,
            status=status,
            changed_since_cache=changed,
            needs_rebuild_evaluation=needs,
            notes=notes,
        )

    checked = True
    try:
        rhead = remote_head(repo.clone_url, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - reported per repo
        rerr = str(exc)
        notes.append("remote HEAD check failed; cannot determine source drift")
        return RepoDrift(
            url=repo.url,
            owner=repo.owner,
            name=repo.name,
            clone_url=repo.clone_url,
            cache_path=str(cpath),
            cache_exists=exists,
            local_head=lhead,
            remote_head=None,
            remote_checked=True,
            remote_error=rerr,
            status="error",
            changed_since_cache=None,
            needs_rebuild_evaluation=True,
            notes=notes,
        )

    if not exists or lhead is None:
        status = "missing_cache"
        changed = None
        needs = True
        notes.append("remote HEAD is known but local cache/head is missing")
    elif lhead == rhead:
        status = "unchanged"
        changed = False
        needs = False
    else:
        status = "changed_since_cache"
        changed = True
        needs = True
        notes.append("remote HEAD differs from cached HEAD; fetch/rebuild evaluation required")
    return RepoDrift(
        url=repo.url,
        owner=repo.owner,
        name=repo.name,
        clone_url=repo.clone_url,
        cache_path=str(cpath),
        cache_exists=exists,
        local_head=lhead,
        remote_head=rhead,
        remote_checked=checked,
        remote_error=rerr,
        status=status,
        changed_since_cache=changed,
        needs_rebuild_evaluation=needs,
        notes=notes,
    )


def _load_manifest(data_dir: Path) -> dict[str, Any] | None:
    path = data_dir / "manifest.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"_error": f"failed to parse {path}"}


def _manifest_repos(manifest: dict[str, Any] | None) -> list[str] | None:
    if not manifest or "_error" in manifest:
        return None
    repos = manifest.get("repos")
    if not isinstance(repos, list):
        return None
    urls: list[str] = []
    for r in repos:
        if isinstance(r, dict) and isinstance(r.get("url"), str):
            urls.append(r["url"])
    return urls


def _load_db_state(db_path: Path) -> dict[str, Any] | None:
    if not db_path.exists():
        return None
    # Read-only: drift must not write DB.
    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        state: dict[str, Any] = {"path": str(db_path), "exists": True}
        if "meta" in tables:
            meta = {
                row["key"]: row["value"]
                for row in conn.execute("SELECT key, value FROM meta ORDER BY key").fetchall()
            }
            state["meta"] = meta
            state["horizon"] = meta.get("horizon_ts")
            if state["horizon"] is not None:
                try:
                    state["horizon_iso"] = db.epoch_to_iso(int(state["horizon"]))
                except Exception:
                    state["horizon_iso"] = None
            state["tool_version"] = meta.get("tool_version")
            state["schema_version"] = meta.get("schema_version")
        else:
            state["meta"] = {}
        if "crawl_run" in tables:
            row = conn.execute(
                "SELECT id, horizon_ts, started_at, finished_at, tool_version, status "
                "FROM crawl_run ORDER BY id DESC LIMIT 1"
            ).fetchone()
            state["latest_crawl_run"] = dict(row) if row else None
        else:
            state["latest_crawl_run"] = None
        if "repo" in tables:
            rows = conn.execute("SELECT url FROM repo ORDER BY url").fetchall()
            state["repos"] = [row["url"] for row in rows]
        else:
            state["repos"] = []
        return state
    finally:
        conn.close()


def _scope_drift(cohort_urls: list[str], manifest_urls: list[str] | None, db_urls: list[str] | None) -> dict[str, Any]:
    cohort_set = set(cohort_urls)
    scope: dict[str, Any] = {
        "cohort_count": len(cohort_urls),
    }
    if manifest_urls is not None:
        manifest_set = set(manifest_urls)
        scope["manifest_count"] = len(manifest_urls)
        scope["in_cohort_not_in_manifest"] = sorted(cohort_set - manifest_set)
        scope["in_manifest_not_in_cohort"] = sorted(manifest_set - cohort_set)
        scope["manifest_matches_cohort"] = cohort_set == manifest_set
    else:
        scope["manifest_count"] = None
        scope["in_cohort_not_in_manifest"] = None
        scope["in_manifest_not_in_cohort"] = None
        scope["manifest_matches_cohort"] = None
    if db_urls is not None:
        db_set = set(db_urls)
        scope["db_count"] = len(db_urls)
        scope["in_cohort_not_in_db"] = sorted(cohort_set - db_set)
        scope["in_db_not_in_cohort"] = sorted(db_set - cohort_set)
        scope["db_matches_cohort"] = cohort_set == db_set
    else:
        scope["db_count"] = None
        scope["in_cohort_not_in_db"] = None
        scope["in_db_not_in_cohort"] = None
        scope["db_matches_cohort"] = None
    return scope


def build_report(
    *,
    cohort_file: Path,
    cache_dir: Path,
    db_path: Path,
    data_dir: Path,
    horizon: str | None = None,
    no_remote: bool = False,
    jobs: int = 1,
    timeout: int = 30,
) -> dict[str, Any]:
    refs = read_cohort_file(cohort_file)
    cohort_urls = [r.url for r in refs]

    manifest = _load_manifest(data_dir)
    manifest_urls = _manifest_repos(manifest)
    db_state = _load_db_state(db_path)
    db_urls = db_state["repos"] if db_state else None

    horizon_ts: int | None = None
    horizon_error: str | None = None
    if horizon:
        try:
            horizon_ts = db.iso_to_epoch(horizon)
        except Exception as exc:  # noqa: BLE001
            horizon_error = str(exc)

    max_workers = max(1, int(jobs))
    results: list[RepoDrift | None] = [None] * len(refs)
    if max_workers == 1:
        for i, ref in enumerate(refs):
            results[i] = _classify(ref, cache_dir, no_remote=no_remote, timeout=timeout)
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {
                pool.submit(_classify, ref, cache_dir, no_remote=no_remote, timeout=timeout): i
                for i, ref in enumerate(refs)
            }
            for fut, i in futures.items():
                results[i] = fut.result()
    repos = [asdict(r) for r in results if r is not None]

    status_counts: dict[str, int] = {}
    for r in repos:
        status_counts[r["status"]] = status_counts.get(r["status"], 0) + 1

    changed = [r["url"] for r in repos if r["changed_since_cache"] is True]
    unknown = [r["url"] for r in repos if r["status"] == "error"]
    missing_cache = [r["url"] for r in repos if r["status"] in {"missing_cache", "needs_cache"}]
    needs_eval = [r["url"] for r in repos if r["needs_rebuild_evaluation"]]

    scope = _scope_drift(cohort_urls, manifest_urls, db_urls)

    manifest_info: dict[str, Any] | None = None
    if manifest is None:
        manifest_info = None
    elif "_error" in manifest:
        manifest_info = {"path": str(data_dir / "manifest.json"), "error": manifest["_error"]}
    else:
        manifest_info = {
            "path": str(data_dir / "manifest.json"),
            "export_schema": manifest.get("export_schema"),
            "horizon": manifest.get("horizon"),
            "horizon_ts": manifest.get("horizon_ts"),
            "tool_version": manifest.get("tool_version"),
            "repo_count": len(manifest.get("repos", [])) if isinstance(manifest.get("repos"), list) else None,
        }

    temporal: dict[str, Any] = {
        "horizon_arg": horizon,
        "horizon_arg_ts": horizon_ts,
        "horizon_arg_error": horizon_error,
        "manifest_horizon": manifest.get("horizon") if isinstance(manifest, dict) and "_error" not in manifest else None,
        "manifest_horizon_ts": manifest.get("horizon_ts") if isinstance(manifest, dict) and "_error" not in manifest else None,
        "db_horizon_ts": (int(db_state["horizon"]) if db_state and db_state.get("horizon") is not None else None),
        "db_horizon": db_state.get("horizon_iso") if db_state else None,
        "commits_after_horizon": "unknown",
        "notes": [
            "Commit timestamps after horizon cannot be determined without fetching/cloning commit history; "
            "remote-vs-cache HEAD drift is reported as needs_rebuild_evaluation."
        ],
    }

    # Horizon consistency notes.
    known_horizons: dict[str, int] = {}
    if isinstance(temporal["manifest_horizon_ts"], int):
        known_horizons["manifest"] = temporal["manifest_horizon_ts"]
    if isinstance(temporal["db_horizon_ts"], int):
        known_horizons["db"] = temporal["db_horizon_ts"]
    if isinstance(horizon_ts, int):
        known_horizons["arg"] = horizon_ts
    if len(set(known_horizons.values())) > 1:
        temporal["horizon_consistent"] = False
        temporal["notes"].append(f"horizon mismatch detected: {known_horizons}")
    else:
        temporal["horizon_consistent"] = True if known_horizons else None

    has_scope_drift = any(
        scope.get(k)
        for k in ("in_cohort_not_in_manifest", "in_manifest_not_in_cohort", "in_cohort_not_in_db", "in_db_not_in_cohort")
        if isinstance(scope.get(k), list)
    )
    has_source_drift = bool(changed or missing_cache or unknown)

    recommendation = "no_action"
    if horizon_error:
        recommendation = "error"
    elif has_scope_drift or has_source_drift:
        recommendation = "refresh_fetch_full_rebuild"
    elif no_remote:
        recommendation = "remote_check_recommended"

    report = {
        "ok": horizon_error is None,
        "command": "grail drift",
        "inputs": {
            "cohort_file": str(cohort_file),
            "cache_dir": str(cache_dir),
            "db_path": str(db_path),
            "data_dir": str(data_dir),
            "horizon": horizon,
            "no_remote": no_remote,
            "jobs": max_workers,
            "timeout_s": timeout,
        },
        "cohort": {
            "count": len(cohort_urls),
            "repos": cohort_urls,
        },
        "last_update": {
            "manifest": manifest_info,
            "db": db_state,
        },
        "temporal_drift": temporal,
        "scope_drift": scope,
        "source_drift": {
            "checked_remote": not no_remote,
            "changed_since_cache": changed,
            "missing_cache": missing_cache,
            "errors": unknown,
            "needs_rebuild_evaluation": needs_eval,
            "status_counts": dict(sorted(status_counts.items())),
        },
        "summary": {
            "cohort_repos": len(cohort_urls),
            "changed_since_cache": len(changed),
            "unchanged": status_counts.get("unchanged", 0),
            "errors": len(unknown),
            "missing_cache": len(missing_cache),
            "needs_rebuild_evaluation": len(needs_eval),
            "has_scope_drift": has_scope_drift,
            "has_source_drift": has_source_drift,
            "recommendation": recommendation,
        },
        "repos": repos,
    }
    return report


def format_text_report(report: dict[str, Any]) -> str:
    lines: list[str] = []
    s = report["summary"]
    lines.append("grail drift")
    lines.append(
        f"cohort={s['cohort_repos']} changed={s['changed_since_cache']} "
        f"unchanged={s['unchanged']} missing_cache={s['missing_cache']} "
        f"errors={s['errors']} rebuild_eval={s['needs_rebuild_evaluation']}"
    )
    lines.append(
        f"scope_drift={s['has_scope_drift']} source_drift={s['has_source_drift']} "
        f"recommendation={s['recommendation']}"
    )
    for r in report["repos"]:
        head = r["local_head"][:12] if r.get("local_head") else "-"
        remote = r["remote_head"][:12] if r.get("remote_head") else "-"
        lines.append(f"- {r['status']:<20} {r['url']} local={head} remote={remote}")
        if r.get("remote_error"):
            lines.append(f"  error: {r['remote_error']}")
    return "\n".join(lines)
