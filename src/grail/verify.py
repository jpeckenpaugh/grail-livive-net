from __future__ import annotations

import sqlite3


def check(conn: sqlite3.Connection) -> list[str]:
    errors: list[str] = []

    horizon = conn.execute("SELECT value FROM meta WHERE key='horizon_ts'").fetchone()
    if not horizon:
        return ["meta.horizon_ts is missing"]
    horizon_ts = int(horizon["value"])

    repos = conn.execute("SELECT * FROM repo ORDER BY url").fetchall()
    if not repos:
        return ["no repositories ingested"]

    for repo in repos:
        url = repo["url"]
        first = conn.execute(
            "SELECT MIN(committer_ts) AS ts, COUNT(*) AS n FROM commit_event WHERE repo_id = ?",
            (repo["id"],),
        ).fetchone()
        if not first["n"]:
            errors.append(f"{url}: no commits")
            continue

        late = conn.execute(
            "SELECT sha FROM commit_event WHERE repo_id = ? AND committer_ts > ?",
            (repo["id"], horizon_ts),
        ).fetchone()
        if late:
            errors.append(f"{url}: commit {late['sha']} sits after the horizon")

        pairs = conn.execute(
            "SELECT DISTINCT resolution_s FROM anchor WHERE repo_id = ? ORDER BY resolution_s",
            (repo["id"],),
        ).fetchall()
        if not pairs:
            errors.append(f"{url}: no anchors for any resolution")
            continue

        for pair in pairs:
            res = pair["resolution_s"]
            label = f"{url} @ {res}s"
            anchors = conn.execute(
                "SELECT * FROM anchor WHERE repo_id = ? AND resolution_s = ? "
                "ORDER BY period_start_ts",
                (repo["id"], res),
            ).fetchall()
            if not anchors:
                errors.append(f"{label}: no anchors")
                continue

            prev = None
            for i, a in enumerate(anchors):
                if a["period_end_ts"] is None:
                    errors.append(f"{label}: anchor {a['sha'][:8]} has no period_end")
                    continue
                if a["period_start_ts"] > a["state_ts"]:
                    errors.append(f"{label}: anchor {a['sha'][:8]} starts after it settles")
                if a["state_ts"] >= a["period_end_ts"]:
                    errors.append(f"{label}: anchor {a['sha'][:8]} has an empty period")
                if i == 0:
                    if a["is_genesis"] != 1:
                        errors.append(f"{label}: first anchor is not genesis")
                    if a["period_start_ts"] != first["ts"]:
                        errors.append(f"{label}: first period does not start at the first commit")
                elif a["is_genesis"] == 1:
                    errors.append(f"{label}: extra genesis anchor {a['sha'][:8]}")
                if prev is not None and a["period_start_ts"] != prev["period_end_ts"]:
                    kind = "gap" if a["period_start_ts"] > prev["period_end_ts"] else "overlap"
                    errors.append(f"{label}: {kind} before anchor {a['sha'][:8]}")
                prev = a

                commit = conn.execute(
                    "SELECT 1 FROM commit_event WHERE repo_id = ? AND sha = ?",
                    (repo["id"], a["sha"]),
                ).fetchone()
                if not commit:
                    errors.append(f"{label}: anchor {a['sha'][:8]} is not a stored commit")
                metric = conn.execute(
                    "SELECT 1 FROM anchor_metric WHERE anchor_id = ?", (a["id"],)
                ).fetchone()
                if not metric:
                    errors.append(f"{label}: anchor {a['sha'][:8]} has no metrics")
                burst = conn.execute(
                    "SELECT * FROM burst WHERE id = ?", (a["burst_id"],)
                ).fetchone()
                if not burst:
                    errors.append(f"{label}: anchor {a['sha'][:8]} has no burst")
                else:
                    if burst["last_sha"] != a["sha"]:
                        errors.append(f"{label}: burst last_sha does not match anchor")
                    if burst["ended_ts"] != a["state_ts"]:
                        errors.append(f"{label}: burst end does not match anchor state_ts")
                    if burst["commit_count"] <= 0:
                        errors.append(f"{label}: burst has no commits")

            if anchors[-1]["period_end_ts"] != horizon_ts:
                errors.append(f"{label}: final period does not end at the horizon")

    return errors
