from __future__ import annotations

import sqlite3
from pathlib import Path

from grail import db, gitio, indexer

HORIZON = "2026-11-06T23:59:59Z"
REPO = "github.com/jpeckenpaugh/nexttext"


def build_nexttext_db(tmp: Path, resolutions: list[str]) -> sqlite3.Connection:
    """Build a freshly indexed nexttext DB under ``tmp`` and return the connection."""
    tmp = Path(tmp)
    tmp.mkdir(parents=True, exist_ok=True)
    conn = db.init_db(tmp / "grail.db")
    ref = gitio.parse_repo_url(REPO)
    horizon_ts = db.iso_to_epoch(HORIZON)
    db.set_meta(conn, "horizon_ts", str(horizon_ts))
    run_id = db.start_run(conn, horizon_ts)
    indexer.ingest(conn, ref, tmp / "cache", horizon_ts, run_id)
    repo_dir = gitio.ensure_clone(ref, tmp / "cache")
    # ingest stamps first_seen with wall-clock time; pin it so exported golden
    # bytes are reproducible across test runs.
    conn.execute(
        "UPDATE repo SET first_seen_ts = ? WHERE url = ?", (horizon_ts, REPO)
    )
    metric_cache: dict = {}
    for r in resolutions:
        row = conn.execute("SELECT * FROM repo WHERE url = ?", (REPO,)).fetchone()
        indexer.index_repo(conn, row, repo_dir, db.parse_resolution(r), horizon_ts, run_id, metric_cache)
    db.finish_run(conn, run_id)
    conn.commit()
    return conn
