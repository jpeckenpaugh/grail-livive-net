from __future__ import annotations

from pathlib import Path

from . import gitio, metrics, sessionize
from .db import utc_now


def _repo_row(conn, ref: gitio.RepoRef):
    return conn.execute("SELECT * FROM repo WHERE url = ?", (ref.url,)).fetchone()


def ingest(conn, ref: gitio.RepoRef, cache_dir: Path, horizon_ts: int, run_id: int,
           refresh: bool = False) -> tuple[int, int]:
    repo_dir = gitio.ensure_clone(ref, cache_dir, refresh=refresh)
    commits = gitio.list_commits(repo_dir, horizon_ts)
    if not commits:
        raise RuntimeError(f"{ref.url}: no commits at or before the horizon")

    row = _repo_row(conn, ref)
    now = utc_now()
    if row is None:
        cur = conn.execute(
            "INSERT INTO repo(host, owner, name, url, clone_url, is_fork, created_ts, first_seen_ts) "
            "VALUES(?, ?, ?, ?, ?, 0, ?, ?)",
            (ref.host, ref.owner, ref.name, ref.url, ref.clone_url, commits[0]["committer_ts"], now),
        )
        repo_id = int(cur.lastrowid)
    else:
        repo_id = int(row["id"])
        conn.execute(
            "UPDATE repo SET clone_url = ?, first_seen_ts = ? WHERE id = ?",
            (ref.clone_url, now, repo_id),
        )

    conn.execute("DELETE FROM commit_event WHERE repo_id = ?", (repo_id,))
    for c in commits:
        additions, deletions, files_changed = gitio.commit_stats(repo_dir, c["sha"], c["is_merge"])
        conn.execute(
            "INSERT INTO commit_event(repo_id, sha, author_ts, committer_ts, parent_count, is_merge, "
            "                   is_bot, message, additions, deletions, files_changed, tree_sha) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                repo_id, c["sha"], c["author_ts"], c["committer_ts"], c["parent_count"],
                c["is_merge"], c["is_bot"], c["message"], additions, deletions, files_changed,
                c["tree_sha"],
            ),
        )

    conn.execute(
        "INSERT INTO crawl_item(run_id, repo_id, stage, status, started_at, finished_at) "
        "VALUES(?, ?, 'ingest', 'ok', ?, ?) "
        "ON CONFLICT(run_id, repo_id, stage) DO UPDATE SET status='ok', finished_at=excluded.finished_at",
        (run_id, repo_id, now, utc_now()),
    )
    return repo_id, len(commits)


def _commit_dicts(conn, repo_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT sha, author_ts, committer_ts, parent_count, is_merge, is_bot, message, "
        "       additions, deletions, files_changed, tree_sha "
        "FROM commit_event WHERE repo_id = ? ORDER BY committer_ts, sha",
        (repo_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def index_repo(
    conn,
    repo_row,
    repo_dir: Path,
    resolution_s: int,
    horizon_ts: int,
    run_id: int,
    metric_cache: dict | None = None,
) -> tuple[int, int]:
    repo_id = int(repo_row["id"])
    commits = _commit_dicts(conn, repo_id)
    if not commits:
        raise RuntimeError(f"{repo_row['url']}: ingest first (no commits stored)")

    conn.execute("DELETE FROM anchor WHERE repo_id = ? AND resolution_s = ?", (repo_id, resolution_s))
    conn.execute("DELETE FROM burst WHERE repo_id = ? AND resolution_s = ?", (repo_id, resolution_s))

    bursts = sessionize.build_bursts(commits, resolution_s)
    anchors = sessionize.build_anchors(bursts, commits, horizon_ts)
    observed_at = utc_now()

    for burst, anchor in zip(bursts, anchors):
        cur = conn.execute(
            "INSERT INTO burst(repo_id, resolution_s, started_ts, ended_ts, commit_count, "
            "                   additions, deletions, first_sha, last_sha) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                repo_id, resolution_s, burst.started_ts, burst.ended_ts, burst.commit_count,
                burst.additions, burst.deletions, burst.first_sha, burst.last_sha,
            ),
        )
        burst_id = int(cur.lastrowid)
        cur = conn.execute(
            "INSERT INTO anchor(repo_id, resolution_s, burst_id, sha, tree_sha, state_ts, "
            "                    period_start_ts, period_end_ts, observed_at, is_genesis) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                repo_id, resolution_s, burst_id, anchor.sha, anchor.tree_sha, anchor.state_ts,
                anchor.period_start_ts, anchor.period_end_ts, observed_at, anchor.is_genesis,
            ),
        )
        anchor_id = int(cur.lastrowid)

        cache_key = (repo_id, anchor.sha)
        if metric_cache is not None and cache_key in metric_cache:
            metric, languages = metric_cache[cache_key]
        else:
            entries = gitio.tree_entries(repo_dir, anchor.sha)
            metric, languages = metrics.compute(repo_dir, anchor.sha, entries)
            if metric_cache is not None:
                metric_cache[cache_key] = (metric, languages)
        conn.execute(
            "INSERT INTO anchor_metric(anchor_id, files, bytes, loc_total, binary_files, "
            "       vendored_files, generated_files, dir_depth_max, largest_file_bytes, "
            "       test_files, test_loc, docs_bytes, readme_bytes, has_agents_md, "
            "       ci_workflows, submodules_own, submodules_external, direct_deps, "
            "       artifact_bytes, extra_json) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                anchor_id, metric["files"], metric["bytes"], metric["loc_total"],
                metric["binary_files"], metric["vendored_files"], metric["generated_files"],
                metric["dir_depth_max"], metric["largest_file_bytes"], metric["test_files"],
                metric["test_loc"], metric["docs_bytes"], metric["readme_bytes"],
                metric["has_agents_md"], metric["ci_workflows"], metric["submodules_own"],
                metric["submodules_external"], metric["direct_deps"], metric["artifact_bytes"],
                metric["extra_json"],
            ),
        )
        for lang in languages:
            conn.execute(
                "INSERT INTO anchor_language(anchor_id, language, files, loc, bytes) "
                "VALUES(?, ?, ?, ?, ?)",
                (anchor_id, lang["language"], lang["files"], lang["loc"], lang["bytes"]),
            )

    conn.execute(
        "INSERT INTO crawl_item(run_id, repo_id, stage, status, started_at, finished_at) "
        "VALUES(?, ?, 'index', 'ok', ?, ?) "
        "ON CONFLICT(run_id, repo_id, stage) DO UPDATE SET status='ok', finished_at=excluded.finished_at",
        (run_id, repo_id, observed_at, utc_now()),
    )
    return len(bursts), len(anchors)
