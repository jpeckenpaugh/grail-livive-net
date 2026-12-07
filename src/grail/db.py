from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

TOOL_VERSION = "0.4.0"
SCHEMA_PATH = Path(__file__).resolve().parent.parent.parent / "schema.sql"


def utc_now() -> int:
    return int(time.time())


def iso_to_epoch(value: str) -> int:
    s = value.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def epoch_to_iso(ts: int | None) -> str:
    if ts is None:
        return ""
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def epoch_to_date(ts: int | None) -> str:
    if ts is None:
        return ""
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def parse_resolution(value: str) -> int:
    m = re.fullmatch(r"(\d+)\s*([smhd])", value.strip().lower())
    if not m:
        raise ValueError(f"resolution must look like 30m, 48h, 7d or 1s; got {value!r}")
    n = int(m.group(1))
    unit = m.group(2)
    return n * {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit]


def connect(path: str | Path) -> sqlite3.Connection:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = DELETE")
    return conn


def init_db(path: str | Path) -> sqlite3.Connection:
    conn = connect(path)
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.commit()
    return conn


def get_meta(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def start_run(conn: sqlite3.Connection, horizon_ts: int) -> int:
    cur = conn.execute(
        "INSERT INTO crawl_run(horizon_ts, started_at, tool_version, status) "
        "VALUES(?, ?, ?, 'running')",
        (horizon_ts, utc_now(), TOOL_VERSION),
    )
    return int(cur.lastrowid)


def finish_run(conn: sqlite3.Connection, run_id: int, status: str = "ok") -> None:
    conn.execute(
        "UPDATE crawl_run SET finished_at = ?, status = ? WHERE id = ?",
        (utc_now(), status, run_id),
    )


# ---------------------------------------------------------------------------
# Deterministic fingerprint: natural keys only, no row ids, no wall-clock.
# ---------------------------------------------------------------------------

def logical_hash(conn: sqlite3.Connection) -> str:
    h = hashlib.sha256()

    def feed(label: str, rows) -> None:
        h.update(label.encode("utf-8"))
        h.update(b"\n")
        for row in rows:
            h.update(json.dumps(dict(row), sort_keys=True, separators=(",", ":")).encode("utf-8"))
            h.update(b"\n")

    feed(
        "repo",
        conn.execute(
            "SELECT host, owner, name, url, is_fork, created_ts "
            "FROM repo ORDER BY url"
        ),
    )
    feed(
        "commit",
        conn.execute(
            "SELECT r.url, c.sha, c.author_ts, c.committer_ts, c.parent_count, c.is_merge, "
            "       c.is_bot, c.message, c.additions, c.deletions, c.files_changed, c.tree_sha "
            "FROM commit_event c JOIN repo r ON r.id = c.repo_id "
            "ORDER BY r.url, c.sha"
        ),
    )
    feed(
        "burst",
        conn.execute(
            "SELECT r.url, b.resolution_s, b.started_ts, b.ended_ts, b.commit_count, "
            "       b.additions, b.deletions, b.first_sha, b.last_sha "
            "FROM burst b JOIN repo r ON r.id = b.repo_id "
            "ORDER BY r.url, b.resolution_s, b.started_ts"
        ),
    )
    feed(
        "anchor",
        conn.execute(
            "SELECT r.url, a.resolution_s, a.sha, a.tree_sha, a.state_ts, "
            "       a.period_start_ts, a.period_end_ts, a.is_genesis "
            "FROM anchor a JOIN repo r ON r.id = a.repo_id "
            "ORDER BY r.url, a.resolution_s, a.period_start_ts"
        ),
    )
    feed(
        "metric",
        conn.execute(
            "SELECT r.url, a.resolution_s, a.sha, m.files, m.bytes, m.loc_total, "
            "       m.binary_files, m.vendored_files, m.generated_files, m.dir_depth_max, "
            "       m.largest_file_bytes, m.test_files, m.test_loc, m.docs_bytes, "
            "       m.readme_bytes, m.has_agents_md, m.ci_workflows, m.submodules_own, "
            "       m.submodules_external, m.direct_deps, m.artifact_bytes, m.extra_json "
            "FROM anchor_metric m "
            "JOIN anchor a ON a.id = m.anchor_id JOIN repo r ON r.id = a.repo_id "
            "ORDER BY r.url, a.resolution_s, a.sha"
        ),
    )
    feed(
        "language",
        conn.execute(
            "SELECT r.url, a.resolution_s, a.sha, l.language, l.files, l.loc, l.bytes "
            "FROM anchor_language l "
            "JOIN anchor a ON a.id = l.anchor_id JOIN repo r ON r.id = a.repo_id "
            "ORDER BY r.url, a.resolution_s, a.sha, l.language"
        ),
    )
    return h.hexdigest()
