from __future__ import annotations

import sqlite3
from pathlib import Path

from . import db

REPO_COLS = (
    "host", "owner", "name", "url", "clone_url", "is_fork", "fork_parent_url",
    "created_ts", "first_seen_ts", "archived", "deleted",
)


def shard_repo(shard_path: Path):
    conn = db.connect(shard_path)
    try:
        return conn.execute("SELECT * FROM repo").fetchone()
    finally:
        conn.close()


def merge_shard(target: sqlite3.Connection, shard_path: Path) -> str:
    """Copy one repo shard into the target DB with fresh local ids."""
    src = db.connect(shard_path)
    try:
        repo = src.execute("SELECT * FROM repo").fetchone()
        if repo is None:
            raise RuntimeError(f"shard has no repo: {shard_path}")
        old_repo_id = int(repo["id"])

        cur = target.execute(
            f"INSERT INTO repo({', '.join(REPO_COLS)}) VALUES({', '.join('?' for _ in REPO_COLS)})",
            tuple(repo[c] for c in REPO_COLS),
        )
        new_repo_id = int(cur.lastrowid)

        for c in src.execute(
            "SELECT sha, author_ts, committer_ts, parent_count, is_merge, is_bot, message, "
            "       additions, deletions, files_changed, tree_sha "
            "FROM commit_event WHERE repo_id = ? ORDER BY committer_ts, sha",
            (old_repo_id,),
        ):
            target.execute(
                "INSERT INTO commit_event(repo_id, sha, author_ts, committer_ts, parent_count, "
                "       is_merge, is_bot, message, additions, deletions, files_changed, tree_sha) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    new_repo_id, c["sha"], c["author_ts"], c["committer_ts"], c["parent_count"],
                    c["is_merge"], c["is_bot"], c["message"], c["additions"], c["deletions"],
                    c["files_changed"], c["tree_sha"],
                ),
            )

        burst_map: dict[int, int] = {}
        for b in src.execute(
            "SELECT * FROM burst WHERE repo_id = ? ORDER BY started_ts, resolution_s",
            (old_repo_id,),
        ):
            cur = target.execute(
                "INSERT INTO burst(repo_id, resolution_s, started_ts, ended_ts, commit_count, "
                "       additions, deletions, first_sha, last_sha) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    new_repo_id, b["resolution_s"], b["started_ts"], b["ended_ts"],
                    b["commit_count"], b["additions"], b["deletions"], b["first_sha"], b["last_sha"],
                ),
            )
            burst_map[int(b["id"])] = int(cur.lastrowid)

        anchor_map: dict[int, int] = {}
        for a in src.execute(
            "SELECT * FROM anchor WHERE repo_id = ? ORDER BY resolution_s, period_start_ts",
            (old_repo_id,),
        ):
            cur = target.execute(
                "INSERT INTO anchor(repo_id, resolution_s, burst_id, sha, tree_sha, state_ts, "
                "       period_start_ts, period_end_ts, observed_at, is_genesis) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    new_repo_id, a["resolution_s"], burst_map.get(int(a["burst_id"])),
                    a["sha"], a["tree_sha"], a["state_ts"], a["period_start_ts"],
                    a["period_end_ts"], a["observed_at"], a["is_genesis"],
                ),
            )
            anchor_map[int(a["id"])] = int(cur.lastrowid)

        for m in src.execute(
            "SELECT * FROM anchor_metric"
        ):
            if int(m["anchor_id"]) not in anchor_map:
                continue
            target.execute(
                "INSERT INTO anchor_metric(anchor_id, files, bytes, loc_total, binary_files, "
                "       vendored_files, generated_files, dir_depth_max, largest_file_bytes, "
                "       test_files, test_loc, docs_bytes, readme_bytes, has_agents_md, "
                "       ci_workflows, submodules_own, submodules_external, direct_deps, "
                "       artifact_bytes, extra_json) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    anchor_map[int(m["anchor_id"])], m["files"], m["bytes"], m["loc_total"],
                    m["binary_files"], m["vendored_files"], m["generated_files"],
                    m["dir_depth_max"], m["largest_file_bytes"], m["test_files"], m["test_loc"],
                    m["docs_bytes"], m["readme_bytes"], m["has_agents_md"], m["ci_workflows"],
                    m["submodules_own"], m["submodules_external"], m["direct_deps"],
                    m["artifact_bytes"], m["extra_json"],
                ),
            )

        for lang in src.execute("SELECT * FROM anchor_language"):
            if int(lang["anchor_id"]) not in anchor_map:
                continue
            target.execute(
                "INSERT INTO anchor_language(anchor_id, language, files, loc, bytes) "
                "VALUES(?, ?, ?, ?, ?)",
                (
                    anchor_map[int(lang["anchor_id"])], lang["language"], lang["files"],
                    lang["loc"], lang["bytes"],
                ),
            )
        return repo["url"]
    finally:
        src.close()
