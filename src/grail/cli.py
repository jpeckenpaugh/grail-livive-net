from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import db, drift, edges, export, gitio, indexer, report, search, taxonomy, verify
from .arch import cli as arch_cli

DEFAULT_DB = "build/grail.db"
DEFAULT_CACHE = "build/cache"


def _connect(args):
    p = Path(args.db)
    if not p.exists():
        raise SystemExit(f"database not found: {p} (run `grail-xkv8 init` first)")
    return db.connect(p)


def _resolve_repo(conn, value: str | None):
    if value is None:
        return None
    row = conn.execute(
        "SELECT * FROM repo WHERE url = ? OR name = ?", (value, value)
    ).fetchone()
    if not row:
        raise SystemExit(f"unknown repo: {value}")
    return row


def cmd_init(args):
    conn = db.init_db(args.db)
    db.set_meta(conn, "schema_version", "1")
    db.set_meta(conn, "tool_version", db.TOOL_VERSION)
    conn.commit()
    print(f"initialized {args.db}")


def cmd_add(args):
    conn = _connect(args)
    ref = gitio.parse_repo_url(args.url)
    horizon_ts = db.iso_to_epoch(args.horizon)
    db.set_meta(conn, "horizon_ts", str(horizon_ts))
    run_id = db.start_run(conn, horizon_ts)
    try:
        repo_id, n = indexer.ingest(conn, ref, Path(args.cache), horizon_ts, run_id, refresh=args.refresh)
        db.finish_run(conn, run_id)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    print(f"added {ref.url}: {n} commits (repo_id={repo_id})")


def cmd_index(args):
    conn = _connect(args)
    horizon = db.get_meta(conn, "horizon_ts")
    if not horizon:
        raise SystemExit("no horizon set; run `grail-xkv8 add` first")
    horizon_ts = int(horizon)
    resolutions = [db.parse_resolution(r) for r in args.resolution]
    repo = _resolve_repo(conn, args.repo)
    repos = [repo] if repo else conn.execute("SELECT * FROM repo ORDER BY url").fetchall()
    run_id = db.start_run(conn, horizon_ts)
    metric_cache: dict = {}
    try:
        for row in repos:
            ref = gitio.RepoRef(row["host"], row["owner"], row["name"])
            repo_dir = gitio.ensure_clone(ref, Path(args.cache), refresh=args.refresh)
            for res in resolutions:
                bursts, anchors = indexer.index_repo(
                    conn, row, repo_dir, res, horizon_ts, run_id, metric_cache
                )
                print(f"{row['url']} @ {res}s: {bursts} bursts, {anchors} anchors")
        db.finish_run(conn, run_id)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def cmd_state(args):
    conn = _connect(args)
    res = db.parse_resolution(args.resolution)
    at = db.iso_to_epoch(args.as_of)
    repo = _resolve_repo(conn, args.repo)
    sql = (
        "SELECT r.url, a.sha, a.state_ts, a.period_start_ts, a.period_end_ts, a.is_genesis "
        "FROM anchor a JOIN repo r ON r.id = a.repo_id "
        "WHERE a.resolution_s = ? AND ? >= a.period_start_ts AND ? < a.period_end_ts"
    )
    params = [res, at, at]
    if repo:
        sql += " AND r.id = ?"
        params.append(repo["id"])
    sql += " ORDER BY r.url"
    rows = conn.execute(sql, params).fetchall()
    if not rows:
        raise SystemExit("no settled state at that time")
    payload = [
        {
            "repo": r["url"],
            "as_of": db.epoch_to_iso(at),
            "resolution_s": res,
            "sha": r["sha"],
            "state_ts": db.epoch_to_iso(r["state_ts"]),
            "period": [db.epoch_to_iso(r["period_start_ts"]), db.epoch_to_iso(r["period_end_ts"])],
            "genesis": bool(r["is_genesis"]),
        }
        for r in rows
    ]
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        for p in payload:
            print(f"{p['repo']} @ {p['as_of']} -> {p['sha'][:12]} (settled {p['state_ts']})")


def cmd_timeline(args):
    conn = _connect(args)
    res = db.parse_resolution(args.resolution)
    repo = _resolve_repo(conn, args.repo)
    sql = (
        "SELECT r.url, a.sha, a.state_ts, a.period_start_ts, a.period_end_ts, a.is_genesis, "
        "       b.commit_count "
        "FROM anchor a JOIN repo r ON r.id = a.repo_id "
        "LEFT JOIN burst b ON b.id = a.burst_id "
        "WHERE a.resolution_s = ?"
    )
    params = [res]
    if repo:
        sql += " AND r.id = ?"
        params.append(repo["id"])
    sql += " ORDER BY r.url, a.period_start_ts"
    rows = conn.execute(sql, params).fetchall()
    for r in rows:
        mark = "*" if r["is_genesis"] else " "
        print(
            f"{mark} {db.epoch_to_date(r['period_start_ts'])} .. "
            f"{db.epoch_to_date(r['period_end_ts'])}  settled {db.epoch_to_date(r['state_ts'])}  "
            f"{r['sha'][:10]}  commits={r['commit_count']}  {r['url']}"
        )


def cmd_verify(args):
    conn = _connect(args)
    errors = verify.check(conn)
    if errors:
        print(f"FAIL ({len(errors)} error(s))")
        for e in errors:
            print(f"  - {e}")
        raise SystemExit(1)
    print(f"OK  fingerprint={db.logical_hash(conn)}")


def cmd_report(args):
    conn = _connect(args)
    report.write(conn, args.repo, args.out)


def cmd_edges(args):
    conn = _connect(args)
    try:
        resolution = db.parse_resolution(args.resolution)
        counts = edges.build_all(conn, Path(args.cache), resolution)
        spans = edges.counts_by_type(conn, "edge_span")
    finally:
        conn.close()
    total = sum(counts.values())
    detail = ", ".join(f"{name}={count}" for name, count in counts.items())
    span_total = sum(spans.values())
    span_detail = ", ".join(f"{name}={count}" for name, count in spans.items())
    print(f"edges: {total} occurrences ({detail}); {span_total} spans ({span_detail})")


def cmd_export(args):
    conn = _connect(args)
    try:
        manifest = export.export(conn, Path(args.out), args.repo)
    finally:
        conn.close()
    print(
        f"exported {len(manifest['repos'])} repo(s) -> {args.out} "
        f"(export_schema={manifest['export_schema']})"
    )


def cmd_search(args):
    conn = _connect(args)
    try:
        payload = search.write(conn, args.data)
    finally:
        conn.close()
    print(f"search: {len(payload['entries'])} entries -> {Path(args.data) / 'search.json'}")


def _print_coverage(cov: dict) -> None:
    in_use = sum(1 for tag in cov["tags"] if tag["repos"])
    print(
        f"taxonomy: {cov['repos']} repos, {cov['categorized']} categorized, "
        f"{cov['uncategorized']} uncategorized, "
        f"{cov['multi_assignment']} multi-assignment, "
        f"{in_use}/{len(cov['tags'])} tags in use, {cov['tag_spans']} tag spans"
    )
    print("categories:")
    for category in cov["categories"]:
        print(
            f"  {category['slug']:<20} unique={category['unique']:<3} "
            f"primary={category['primary']:<3} secondary={category['secondary']:<3} "
            f"{category['label']}"
        )
    print("tags:")
    for tag in cov["tags"]:
        print(
            f"  {tag['facet']:<10} {tag['slug']:<18} "
            f"repos={tag['repos']:<3} open={tag['open']}"
        )


def cmd_drift(args):
    cohort_file = Path(args.cohort_file)
    if not cohort_file.exists():
        raise SystemExit(f"cohort file not found: {cohort_file}")
    report_obj = drift.build_report(
        cohort_file=cohort_file,
        cache_dir=Path(args.cache),
        db_path=Path(args.db),
        data_dir=Path(args.data),
        horizon=args.horizon,
        no_remote=args.no_remote,
        jobs=args.jobs,
        timeout=30,
    )
    if args.json:
        print(json.dumps(report_obj, indent=2))
    else:
        print(drift.format_text_report(report_obj))
    if not report_obj.get("ok", False):
        raise SystemExit(2)


def cmd_taxonomy(args):
    conn = _connect(args)
    try:
        resolution = db.parse_resolution(args.resolution)
        cov = taxonomy.build_all(conn, Path(args.cache), resolution)
    finally:
        conn.close()
    _print_coverage(cov)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="grail-xkv8",
        description="GRAIL XKV8 builder (build-time excavator/indexer)",
    )
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("init", help="create the SQLite database")
    s.add_argument("--db", default=DEFAULT_DB)
    s.set_defaults(func=cmd_init)

    s = sub.add_parser("add", help="ingest one repository")
    s.add_argument("--db", default=DEFAULT_DB)
    s.add_argument("--url", required=True)
    s.add_argument("--horizon", required=True)
    s.add_argument("--cache", default=DEFAULT_CACHE)
    s.add_argument("--refresh", action="store_true", help="fetch an existing local clone")
    s.set_defaults(func=cmd_add)

    s = sub.add_parser("index", help="sessionize into anchors and compute metrics")
    s.add_argument("--db", default=DEFAULT_DB)
    s.add_argument("--resolution", action="append", default=None,
                   help="e.g. 1d, 48h, 7d; repeatable")
    s.add_argument("--repo", default=None)
    s.add_argument("--cache", default=DEFAULT_CACHE)
    s.add_argument("--refresh", action="store_true", help="fetch existing local clones")
    s.set_defaults(func=cmd_index)

    s = sub.add_parser("state", help="settled state as of a time")
    s.add_argument("--db", default=DEFAULT_DB)
    s.add_argument("--repo", default=None)
    s.add_argument("--as-of", dest="as_of", required=True)
    s.add_argument("--resolution", default="7d")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_state)

    s = sub.add_parser("timeline", help="list anchors")
    s.add_argument("--db", default=DEFAULT_DB)
    s.add_argument("--repo", default=None)
    s.add_argument("--resolution", default="7d")
    s.set_defaults(func=cmd_timeline)

    s = sub.add_parser("verify", help="check invariants")
    s.add_argument("--db", default=DEFAULT_DB)
    s.set_defaults(func=cmd_verify)

    s = sub.add_parser("report", help="render a markdown report")
    s.add_argument("--db", default=DEFAULT_DB)
    s.add_argument("--repo", required=True)
    s.add_argument("--out", required=True)
    s.set_defaults(func=cmd_report)

    s = sub.add_parser("export", help="write canonical JSON for the static client")
    s.add_argument("--db", default=DEFAULT_DB)
    s.add_argument("--out", required=True)
    s.add_argument("--repo", default=None)
    s.set_defaults(func=cmd_export)

    s = sub.add_parser("search", help="write the repository search index")
    s.add_argument("--db", default=DEFAULT_DB)
    s.add_argument("--data", default="web/data")
    s.set_defaults(func=cmd_search)

    s = sub.add_parser("edges", help="rebuild the cross-repo reference graph")
    s.add_argument("--db", default=DEFAULT_DB)
    s.add_argument("--resolution", default="7d")
    s.add_argument("--cache", default=DEFAULT_CACHE)
    s.set_defaults(func=cmd_edges)

    s = sub.add_parser("taxonomy", help="rebuild categories and tag spans")
    s.add_argument("--db", default=DEFAULT_DB)
    s.add_argument("--resolution", default="7d")
    s.add_argument("--cache", default=DEFAULT_CACHE)
    s.set_defaults(func=cmd_taxonomy)

    s = sub.add_parser("drift", help="report scope/source drift against the cohort (dry-run)")
    s.add_argument("--cohort-file", required=True, help="ordered repo-URL file (blank/comment lines ignored)")
    s.add_argument("--cache", default=DEFAULT_CACHE, help="local bare-clone cache directory")
    s.add_argument("--db", default=DEFAULT_DB, help="SQLite DB path (read-only; optional)")
    s.add_argument("--data", default="web/data", help="exported data directory (read-only; optional)")
    s.add_argument("--horizon", default=None, help="optional horizon ISO8601 for temporal drift context")
    s.add_argument("--no-remote", action="store_true", help="skip remote ls-remote checks")
    s.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    s.add_argument("--jobs", type=int, default=1, help="parallel remote checks")
    s.set_defaults(func=cmd_drift)

    arch_cli.add_parser(sub)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "resolution", None) is None:
        args.resolution = ["7d"]
    args.func(args)
    return 0


def main_deprecated(argv: list[str] | None = None) -> int:
    print(
        "grail: deprecated builder command name; use `grail-xkv8` (builder) or `grail-cli` (read-only query client)",
        file=sys.stderr,
    )
    return main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
