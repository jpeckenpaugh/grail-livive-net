from __future__ import annotations

from pathlib import Path

from . import db, sessionize


def _fmt_ts(ts: int | None) -> str:
    return db.epoch_to_iso(ts).replace("T", " ").replace("Z", " UTC")


def _commits(conn, repo_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT sha, committer_ts, additions, deletions, tree_sha "
        "FROM commit_event WHERE repo_id = ? ORDER BY committer_ts, sha",
        (repo_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def render(conn, repo_url: str) -> str:
    repo = conn.execute("SELECT * FROM repo WHERE url = ?", (repo_url,)).fetchone()
    if not repo:
        raise SystemExit(f"unknown repo: {repo_url}")

    horizon_ts = int(db.get_meta(conn, "horizon_ts"))
    commits = _commits(conn, repo["id"])
    gaps = [
        (b["committer_ts"] - a["committer_ts"])
        for a, b in zip(commits, commits[1:])
    ]
    largest_gap = max(gaps) if gaps else 0

    lines = [
        f"# GRAIL report — {repo['name']}",
        "",
        f"- **Repo:** `{repo['url']}`",
        f"- **Horizon:** {_fmt_ts(horizon_ts)}",
        f"- **Tool:** GRAIL {db.TOOL_VERSION}",
        f"- **Fingerprint:** `{db.logical_hash(conn)}`",
        "",
        "## Summary",
        "",
        f"- Commits: **{len(commits)}**",
        f"- First commit: {_fmt_ts(commits[0]['committer_ts'])}",
        f"- Last commit: {_fmt_ts(commits[-1]['committer_ts'])}",
        f"- Span: **{(commits[-1]['committer_ts'] - commits[0]['committer_ts']) / 86400:.1f} days**",
        f"- Largest quiet gap: **{largest_gap / 86400:.1f} days**",
        "",
        "## Resolution curve",
        "",
        "| Resolution | Anchors |",
        "|---|---:|",
    ]
    for res in (3600, 86400, 2 * 86400, 7 * 86400, 30 * 86400, 90 * 86400):
        n = len(sessionize.build_bursts(commits, res))
        label = {3600: "1h", 86400: "1d", 172800: "2d", 604800: "7d",
                 2592000: "30d", 7776000: "90d"}[res]
        lines.append(f"| {label} | {n} |")

    pairs = conn.execute(
        "SELECT DISTINCT resolution_s FROM anchor WHERE repo_id = ? ORDER BY resolution_s",
        (repo["id"],),
    ).fetchall()
    for pair in pairs:
        res = pair["resolution_s"]
        anchors = conn.execute(
            "SELECT a.*, m.files, m.bytes, m.loc_total, m.test_files, m.test_loc, "
            "       m.docs_bytes, m.ci_workflows, m.direct_deps, m.artifact_bytes "
            "FROM anchor a JOIN anchor_metric m ON m.anchor_id = a.id "
            "WHERE a.repo_id = ? AND a.resolution_s = ? ORDER BY a.period_start_ts",
            (repo["id"], res),
        ).fetchall()
        lines += [
            "",
            f"## Anchors @ {res}s",
            "",
            "| # | Settled | SHA | Commits | Period | Files | Bytes | LOC | Tests | Docs B | CI | Deps | Artifacts B |",
            "|---:|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for i, a in enumerate(anchors, 1):
            burst = conn.execute(
                "SELECT commit_count FROM burst WHERE id = ?", (a["burst_id"],)
            ).fetchone()
            n = burst["commit_count"] if burst else 0
            lines.append(
                f"| {i} | {db.epoch_to_date(a['state_ts'])} | `{a['sha'][:8]}` | {n} | "
                f"{db.epoch_to_date(a['period_start_ts'])} → {db.epoch_to_date(a['period_end_ts'])} | "
                f"{a['files']} | {a['bytes']:,} | {a['loc_total']:,} | {a['test_files']} | "
                f"{a['docs_bytes']:,} | {a['ci_workflows']} | {a['direct_deps']} | "
                f"{a['artifact_bytes']:,} |"
            )

        langs = conn.execute(
            "SELECT l.language, l.files, l.loc, l.bytes FROM anchor_language l "
            "JOIN anchor a ON a.id = l.anchor_id "
            "WHERE a.repo_id = ? AND a.resolution_s = ? "
            "ORDER BY a.period_start_ts, l.loc DESC",
            (repo["id"], res),
        ).fetchall()
        if langs:
            lines += ["", "### Languages at latest anchor", "", "| Language | Files | LOC | Bytes |", "|---|---:|---:|---:|"]
            latest = anchors[-1]
            for row in conn.execute(
                "SELECT language, files, loc, bytes FROM anchor_language "
                "WHERE anchor_id = ? ORDER BY loc DESC", (latest["id"],)
            ):
                lines.append(f"| {row['language']} | {row['files']} | {row['loc']:,} | {row['bytes']:,} |")

    lines += [
        "",
        "## Notes",
        "",
        "- A burst settles when the quiet gap reaches the resolution threshold.",
        "- The anchor state is the last commit of the burst; periods tile from the first public commit to the horizon.",
        "- LOC excludes vendored and generated paths; bytes and file counts include them.",
        "- The fingerprint covers natural keys only (no row ids, timestamps, or run metadata).",
        "",
    ]
    return "\n".join(lines)


def write(conn, repo_url: str, out_path: str) -> None:
    text = render(conn, repo_url)
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    print(f"wrote {p}")
