#!/usr/bin/env python3
"""Crawl a cohort of public repositories into the GRAIL index.

Cohort selection:
  * ``--cohort-file`` reads an explicit, ordered list of repo URLs (comments and
    blank lines allowed) and is the v0.0.4 ecosystem path;
  * otherwise the legacy account cohort is selected from the GitHub API
    (oldest public non-fork repos first), which remains the fallback.

Network policy:
  * at most one GitHub API listing (for cohort size metadata), no auth needed;
  * one full local bare clone per repo, cached under --cache;
  * zero re-fetches across resolutions.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import urllib.request
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from grail import db, export, gitio, indexer, merge, report, verify  # noqa: E402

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
                "User-Agent": "grail-crawler/0.0.4",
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
            print(f"warning: duplicate cohort entry ignored: {ref.url}", file=sys.stderr)
            continue
        seen.add(ref.url)
        refs.append(ref)
    return refs


def fetch_size_map(account: str) -> dict[str, int]:
    """Best-effort repo size (KB) keyed by url, used only for the cohort size cap."""
    try:
        raw = fetch_public_repos(account)
    except Exception as exc:  # noqa: BLE001 - size metadata is optional
        print(f"warning: could not fetch size metadata ({exc}); cap not applied",
              file=sys.stderr)
        return {}
    return {
        gitio.RepoRef("github.com", r["owner"]["login"], r["name"]).url: int(r.get("size") or 0)
        for r in raw
        if not r["private"] and not r["fork"]
    }


def _print_taxonomy_coverage(cov: dict) -> None:
    in_use = sum(1 for tag in cov["tags"] if tag["repos"])
    print(
        f"taxonomy: {cov['repos']} repos, {cov['categorized']} categorized, "
        f"{cov['uncategorized']} uncategorized, "
        f"{cov['multi_assignment']} multi-assignment, "
        f"{in_use}/{len(cov['tags'])} tags, {cov['tag_spans']} spans"
    )


def _print_edge_counts(conn, counts: dict[str, int] | None = None) -> None:
    if counts is not None:
        total = sum(counts.values())
        detail = ", ".join(f"{k}={v}" for k, v in sorted(counts.items()) if v)
        print(f"edges: {total}" + (f" ({detail})" if detail else ""))
    tables = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name IN ('edge', 'edges')"
        )
    }
    table = "edge" if "edge" in tables else ("edges" if "edges" in tables else None)
    if table is None:
        print("edges: table absent (nothing to count)")
        return
    cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    if "dst_repo_id" in cols:
        external = conn.execute(
            f"SELECT COUNT(*) FROM {table} WHERE dst_repo_id IS NULL"
        ).fetchone()[0]
        if external:
            print(f"edges: {external} external own-repo target(s) outside the catalog")




def build_shard(ref: gitio.RepoRef, shard_path: Path, cache: Path,
                horizon_ts: int, resolutions: list[int], refresh: bool = False) -> dict:
    """Build one repo into a standalone SQLite shard. Safe to run in a worker."""
    conn = None
    try:
        conn = db.init_db(shard_path)
        db.set_meta(conn, "horizon_ts", str(horizon_ts))
        db.set_meta(conn, "schema_version", "1")
        db.set_meta(conn, "tool_version", db.TOOL_VERSION)
        run_id = db.start_run(conn, horizon_ts)
        repo_id, n_commits = indexer.ingest(conn, ref, cache, horizon_ts, run_id, refresh=refresh)
        row = conn.execute("SELECT * FROM repo WHERE id = ?", (repo_id,)).fetchone()
        repo_dir = gitio.ensure_clone(ref, cache)
        metric_cache: dict = {}
        n_anchors = 0
        for res in resolutions:
            _, anchors = indexer.index_repo(
                conn, row, repo_dir, res, horizon_ts, run_id, metric_cache
            )
            n_anchors += anchors
        db.finish_run(conn, run_id)
        conn.commit()
        return {"url": ref.url, "commits": n_commits, "anchors": n_anchors,
                "shard": str(shard_path), "error": None, "skipped": False}
    except gitio.EmptyRepoError as exc:
        if conn is not None:
            conn.rollback()
        return {"url": ref.url, "commits": 0, "anchors": 0,
                "shard": str(shard_path), "error": None, "skipped": True,
                "reason": str(exc)}
    except Exception as exc:  # noqa: BLE001 - reported by the parent process
        if conn is not None:
            conn.rollback()
        return {"url": ref.url, "commits": 0, "anchors": 0,
                "shard": str(shard_path), "error": str(exc), "skipped": False}
    finally:
        if conn is not None:
            conn.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--account", default="jpeckenpaugh")
    ap.add_argument("--cohort-file", default=None,
                    help="ordered repo-URL file; overrides API cohort selection")
    ap.add_argument("--limit", type=int, default=10,
                    help="API cohort only; ignored when --cohort-file is given")
    ap.add_argument("--horizon", default="2026-12-06T23:59:59Z")
    ap.add_argument("--db", default="build/grail.db")
    ap.add_argument("--cache", default="build/cache")
    ap.add_argument("--resolutions", default=DEFAULT_RESOLUTIONS)
    ap.add_argument("--export", default="web/data")
    ap.add_argument("--reports-dir", default="docs/repos")
    ap.add_argument("--max-size-kb", type=int, default=100_000,
                    help="skip repos larger than this (KB); 0 disables the cap")
    ap.add_argument("--fresh", action="store_true", help="delete an existing DB first")
    ap.add_argument("--refresh", action="store_true", help="fetch existing clones")
    ap.add_argument("--jobs", type=int, default=1, help="parallel repo workers (shard + merge)")
    ap.add_argument("--shards-dir", default="build/shards")
    args = ap.parse_args()

    db_path = Path(args.db)
    if args.fresh and db_path.exists():
        db_path.unlink()

    # entries are (ref, api_size_kb_or_None); the cap is applied per entry.
    entries: list[tuple[gitio.RepoRef, int | None]] = []
    skipped: list[tuple[str, int]] = []

    if args.cohort_file:
        refs = read_cohort_file(args.cohort_file)
        sizes = fetch_size_map(args.account) if args.max_size_kb > 0 else {}
        for ref in refs:
            size = sizes.get(ref.url)
            if args.max_size_kb > 0 and size is not None and size > args.max_size_kb:
                skipped.append((ref.url, size))
                continue
            entries.append((ref, size))
        print(f"cohort file: {args.cohort_file}")
        cap = "no cap" if args.max_size_kb <= 0 else f"under {args.max_size_kb} KB"
        print(f"repo URLs: {len(refs)}  {cap}: {len(entries)}")
    else:
        raw = fetch_public_repos(args.account)
        public = [r for r in raw if not r["private"] and not r["fork"]]
        public.sort(key=lambda r: (r["created_at"], r["name"]))
        if args.max_size_kb > 0:
            in_size = [r for r in public if int(r.get("size") or 0) <= args.max_size_kb]
        else:
            in_size = list(public)
        skipped = [
            (r["name"], int(r.get("size") or 0))
            for r in public
            if args.max_size_kb > 0 and int(r.get("size") or 0) > args.max_size_kb
        ]
        cohort = in_size[: args.limit]
        if len(cohort) < args.limit:
            print(f"warning: only {len(cohort)} repos under the size cap", file=sys.stderr)
        entries = [
            (gitio.RepoRef("github.com", r["owner"]["login"], r["name"]), int(r.get("size") or 0))
            for r in cohort
        ]
        print(f"account: {args.account}")
        cap = "no cap" if args.max_size_kb <= 0 else f"under {args.max_size_kb} KB"
        print(f"public non-forks: {len(public)}  {cap}: {len(in_size)}")

    if skipped:
        shown = ", ".join(f"{url} ({size} KB)" for url, size in skipped[:10])
        more = "" if len(skipped) <= 10 else f", ... (+{len(skipped) - 10} more)"
        print("skipped by size: " + shown + more)
    cohort_label = "cohort-file order" if args.cohort_file else "oldest first"
    print(f"cohort ({cohort_label}):")
    for i, (ref, size) in enumerate(entries, 1):
        size_label = f"{size:>7} KB" if size is not None else "    unknown"
        print(f"  {i:2d}. {ref.url:<45} {size_label}")

    shard_dir = Path(args.shards_dir)
    if args.fresh and shard_dir.exists():
        shutil.rmtree(shard_dir)
    shard_dir.mkdir(parents=True, exist_ok=True)

    horizon_ts = db.iso_to_epoch(args.horizon)
    resolutions = [db.parse_resolution(x) for x in args.resolutions.split(",") if x]
    cache = Path(args.cache)
    jobs = max(1, args.jobs)
    tasks = [
        (ref, shard_dir / f"{ref.owner}__{ref.name}.db")
        for ref, _size in entries
    ]

    results: list[dict] = []
    if jobs == 1:
        for ref, shard_path in tasks:
            results.append(build_shard(ref, shard_path, cache, horizon_ts, resolutions, args.refresh))
            r = results[-1]
            if r.get("skipped"):
                print(f"  skip {r['url']:<44} empty repository")
            elif r["error"]:
                print(f"  ERR {r['url']:<45} {r['error']}")
            else:
                print(f"  ok  {r['url']:<45} {r['commits']:>5} commits  {r['anchors']:>3} anchor rows")
    else:
        print(f"running {len(tasks)} repos across {jobs} workers")
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            future_map = {
                pool.submit(build_shard, ref, shard_path, cache, horizon_ts, resolutions, args.refresh): ref
                for ref, shard_path in tasks
            }
            for future in as_completed(future_map):
                ref = future_map[future]
                try:
                    r = future.result()
                except Exception as exc:  # noqa: BLE001
                    r = {"url": ref.url, "commits": 0, "anchors": 0, "shard": "", "error": str(exc)}
                results.append(r)
                if r.get("skipped"):
                    print(f"  skip {r['url']:<44} empty repository")
                elif r["error"]:
                    print(f"  ERR {r['url']:<45} {r['error']}")
                else:
                    print(f"  ok  {r['url']:<45} {r['commits']:>5} commits  {r['anchors']:>3} anchor rows")

    failures: list[tuple[str, str]] = [(r["url"], r["error"]) for r in results if r["error"]]
    skipped = [r for r in results if r.get("skipped")]
    ok_rows = [r for r in results if not r["error"] and not r.get("skipped")]

    # Deterministic merge order, independent of worker completion order.
    def shard_key(r: dict):
        repo = merge.shard_repo(Path(r["shard"]))
        return (int(repo["created_ts"] or 0), repo["url"])
    ok_rows.sort(key=shard_key)

    conn = db.init_db(db_path)
    db.set_meta(conn, "horizon_ts", str(horizon_ts))
    db.set_meta(conn, "schema_version", "1")
    db.set_meta(conn, "tool_version", db.TOOL_VERSION)
    run_id = db.start_run(conn, horizon_ts)
    ok: list[tuple[str, int, int]] = []
    for r in ok_rows:
        try:
            merge.merge_shard(conn, Path(r["shard"]))
            conn.commit()
            ok.append((r["url"], r["commits"], r["anchors"]))
        except Exception as exc:  # noqa: BLE001
            conn.rollback()
            failures.append((r["url"], f"merge: {exc}"))
            print(f"  ERR merge {r['url']:<38} {exc}")

    db.finish_run(conn, run_id, "partial" if failures else "ok")
    conn.commit()

    # Cross-repo edges are extracted at the latest 7d anchor (the horizon state).
    try:
        from grail import edges
    except ImportError as exc:  # another track supplies grail.edges
        print(f"warning: edge extraction unavailable ({exc})", file=sys.stderr)
    else:
        counts = edges.build_all(conn, cache, 604800)
        conn.commit()
        _print_edge_counts(conn, counts)

    # Categories and tag spans are derived after edges, before verify/export.
    try:
        from grail import taxonomy
    except ImportError as exc:  # another track supplies grail.taxonomy
        print(f"warning: taxonomy unavailable ({exc})", file=sys.stderr)
    else:
        cov = taxonomy.build_all(conn, cache, 604800)
        conn.commit()
        _print_taxonomy_coverage(cov)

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
        slugs = {r["slug"] for r in manifest["repos"]}
        for path in reports_dir.glob("*.md"):
            if path.stem != "README" and path.stem not in slugs:
                path.unlink()

    print(f"\nfingerprint: {db.logical_hash(conn)}")
    print(f"ingested: {len(ok)}  skipped: {len(skipped)}  failed: {len(failures)}")
    for url, msg in failures:
        print(f"  - {url}: {msg}")
    conn.close()
    return 1 if (errors or failures) else 0


if __name__ == "__main__":
    raise SystemExit(main())
