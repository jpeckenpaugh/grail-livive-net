#!/usr/bin/env python3
"""Crawl the first N public, non-fork repositories for an account.

Network policy:
  * one GitHub API request cohort (public repo list, no auth needed);
  * one full local bare clone per repo, cached under --cache;
  * zero re-fetches across resolutions.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from grail import db, export, gitio, indexer, report, verify  # noqa: E402

API = "https://api.github.com"
DEFAULT_RESOLUTIONS = "3600s,86400s,172800s,604800s,2592000s,7776000s"


def fetch_public_repos(account: str) -> list[dict]:
    repos: list[dict] = []
    page = 1
    while True:
        url = (
            f"{API}/users/{account}/repos"
            f"?per_page=100&sort=created&direction=asc&page={page}"
        )
        req = urllib.request.Request(
            url,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": "grail-crawler/0.0.3",
            },
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            batch = json.load(resp)
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return repos


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--account", default="jpeckenpaugh")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--horizon", default="2026-11-06T23:59:59Z")
    ap.add_argument("--db", default="build/grail.db")
    ap.add_argument("--cache", default="build/cache")
    ap.add_argument("--resolutions", default=DEFAULT_RESOLUTIONS)
    ap.add_argument("--export", default="web/data")
    ap.add_argument("--reports-dir", default="docs/repos")
    ap.add_argument("--max-size-kb", type=int, default=100_000,
                    help="skip repos larger than this (KB) for the first cohort")
    ap.add_argument("--fresh", action="store_true", help="delete an existing DB first")
    ap.add_argument("--refresh", action="store_true", help="fetch existing clones")
    args = ap.parse_args()

    db_path = Path(args.db)
    if args.fresh and db_path.exists():
        db_path.unlink()

    raw = fetch_public_repos(args.account)
    public = [r for r in raw if not r["private"] and not r["fork"]]
    public.sort(key=lambda r: (r["created_at"], r["name"]))
    in_size = [r for r in public if int(r.get("size") or 0) <= args.max_size_kb]
    skipped = [r for r in public if int(r.get("size") or 0) > args.max_size_kb]
    cohort = in_size[: args.limit]

    if len(cohort) < args.limit:
        print(f"warning: only {len(cohort)} repos under the size cap", file=sys.stderr)

    print(f"account: {args.account}")
    print(f"public non-forks: {len(public)}  under {args.max_size_kb} KB: {len(in_size)}")
    if skipped:
        print("skipped by size: " + ", ".join(f"{r['name']} ({r['size']} KB)" for r in skipped[:5]))
    print("cohort (oldest first):")
    for i, r in enumerate(cohort, 1):
        print(f"  {i:2d}. {r['created_at'][:10]}  {r['name']:<28} {r['size']:>7} KB")

    conn = db.init_db(db_path)
    horizon_ts = db.iso_to_epoch(args.horizon)
    db.set_meta(conn, "horizon_ts", str(horizon_ts))
    db.set_meta(conn, "schema_version", "1")
    db.set_meta(conn, "tool_version", db.TOOL_VERSION)
    run_id = db.start_run(conn, horizon_ts)
    resolutions = [db.parse_resolution(x) for x in args.resolutions.split(",") if x]
    cache = Path(args.cache)
    metric_cache: dict = {}
    failures: list[tuple[str, str]] = []
    ok: list[tuple[str, int, int]] = []

    for r in cohort:
        ref = gitio.RepoRef("github.com", r["owner"]["login"], r["name"])
        try:
            repo_id, n_commits = indexer.ingest(
                conn, ref, cache, horizon_ts, run_id, refresh=args.refresh
            )
            row = conn.execute("SELECT * FROM repo WHERE id = ?", (repo_id,)).fetchone()
            repo_dir = gitio.ensure_clone(ref, cache, refresh=args.refresh)
            n_anchors = 0
            for res in resolutions:
                _, anchors = indexer.index_repo(
                    conn, row, repo_dir, res, horizon_ts, run_id, metric_cache
                )
                n_anchors += anchors
            conn.commit()
            ok.append((ref.url, n_commits, n_anchors))
            print(f"  ok  {ref.url:<45} {n_commits:>5} commits  {n_anchors:>3} anchor rows")
        except Exception as exc:  # noqa: BLE001 - one bad repo must not sink the cohort
            conn.rollback()
            failures.append((ref.url, str(exc)))
            print(f"  ERR {ref.url:<45} {exc}")

    db.finish_run(conn, run_id, "partial" if failures else "ok")
    conn.commit()

    errors = verify.check(conn)
    if errors:
        print(f"\nverify FAILED ({len(errors)})")
        for e in errors:
            print("  -", e)
    else:
        print("\nverify OK")

    reports_dir = Path(args.reports_dir)
    for url, _, _ in ok:
        slug = url.rsplit("/", 1)[-1]
        report.write(conn, url, str(reports_dir / f"{slug}.md"))

    if args.export:
        manifest = export.export(conn, Path(args.export))
        print(f"exported {len(manifest['repos'])} repo(s) -> {args.export}")

    print(f"\nfingerprint: {db.logical_hash(conn)}")
    print(f"ingested: {len(ok)}  failed: {len(failures)}")
    for url, msg in failures:
        print(f"  - {url}: {msg}")
    conn.close()
    return 1 if (errors or failures) else 0


if __name__ == "__main__":
    raise SystemExit(main())
