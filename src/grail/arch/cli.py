"""``grail arch`` command group."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import anchors, diff, export, model, render, repo, scan


def _repo_dir(raw: str) -> Path:
    repo_dir = Path(raw)
    if not repo_dir.exists():
        raise SystemExit(f"repository not found: {repo_dir}")
    return repo_dir


def _cache_payload(
    repo_dir: Path,
    sha: str,
    cache_dir: str | None,
    *,
    include_dev: bool = False,
    include_docs: bool = False,
) -> dict:
    repo_key = repo.repo_key(repo_dir)["key"]
    cache = anchors.SnapshotCache(cache_dir or None)
    cached = cache.load(repo_key, sha)
    if cached is not None:
        return cached[0]
    payload = scan.build_graph(repo_dir, sha, include_dev=include_dev, include_docs=include_docs)
    cache.store(repo_key, sha, payload, None)
    return payload


def cmd_scan(args) -> None:
    repo_dir = _repo_dir(args.repo)
    graph = scan.build_graph(
        repo_dir,
        args.at,
        include_dev=args.include_dev,
        include_docs=args.include_docs,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(model.dumps(graph), encoding="utf-8")

    if args.mermaid:
        mmd = Path(args.mermaid)
        mmd.parent.mkdir(parents=True, exist_ok=True)
        mmd.write_text(render.render_mermaid(graph, layer=args.layer), encoding="utf-8")

    stats = graph["stats"]
    print(
        f"{graph['repo']['key']}@{graph['commit']['sha'][:12]} "
        f"nodes={stats['node_count']} edges={stats['edge_count']} "
        f"evidence={stats['evidence_coverage']:.3f} -> {out}"
    )


def cmd_anchors(args) -> None:
    repo_dir = _repo_dir(args.repo)
    out = Path(args.out)
    index = anchors.detect_anchors(
        repo_dir,
        args.from_rev,
        args.to_rev,
        cache_dir=args.cache_dir,
        include_dev=args.include_dev,
        include_docs=args.include_docs,
        threshold=args.soft_threshold,
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(anchors.index_json(index), encoding="utf-8")

    timeline_path = Path(args.timeline) if args.timeline else out.parent / "timeline.md"
    timeline_path.parent.mkdir(parents=True, exist_ok=True)
    timeline_path.write_text(anchors.render_timeline(index), encoding="utf-8")

    diffs_dir = Path(args.diffs_dir) if args.diffs_dir else out.parent / "diffs"
    generated: list[str] = []
    if not args.no_diffs:
        diffs_dir.mkdir(parents=True, exist_ok=True)
        cache = anchors.SnapshotCache(args.cache_dir or None)
        repo_key = index["repo"]["key"]
        previous_payload: dict | None = None
        previous_short: str | None = None
        for anchor in index["anchors"]:
            cached = cache.load(repo_key, anchor["commit"])
            payload = cached[0] if cached else previous_payload
            if payload is None:
                continue
            if previous_payload is not None and previous_short is not None:
                result = diff.graphs(previous_payload, payload)
                name = f"{previous_short}-{anchor['short']}.md"
                target = diffs_dir / name
                target.write_text(diff.render_markdown(result), encoding="utf-8")
                generated.append(name)
            previous_payload = payload
            previous_short = anchor["short"]

    print(
        f"{index['repo']['key']}: {index['range']['commits_evaluated']} commits, "
        f"{len(index['anchors'])} anchors, "
        f"{len(index['attribute_changes'])} attribute-only, "
        f"{len(index['skipped'])} skipped -> {out}"
    )
    for anchor in index["anchors"]:
        hard = ",".join(anchor["hard"]) or anchor["kind"]
        reused = f" reused={anchor['reused_from'][:7]}" if anchor["reused_from"] else ""
        print(
            f"  {anchor['index']:<4} {anchor['short']} {hard:<12} "
            f"nodes={anchor['node_count']:<3} edges={anchor['edge_count']:<3}{reused} "
            f"{anchor['subject']}"
        )
    for change in index["attribute_changes"]:
        print(
            f"  attr {change['short']} {change['key']} "
            f"{change['from']}->{change['to']} (reused from {change['reused_from'][:7]})"
        )
    if generated:
        print(f"  diffs: {len(generated)} file(s) -> {diffs_dir}")


def cmd_diff(args) -> None:
    repo_dir = _repo_dir(args.repo)
    a = _cache_payload(repo_dir, repo.resolve_sha(repo_dir, args.a), args.cache_dir)
    b = _cache_payload(repo_dir, repo.resolve_sha(repo_dir, args.b), args.cache_dir)
    result = diff.graphs(a, b)

    if args.markdown:
        path = Path(args.markdown)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(diff.render_markdown(result), encoding="utf-8")
    if args.json:
        path = Path(args.json)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(model.dumps(result), encoding="utf-8")
    if not args.markdown and not args.json:
        print(model.dumps(result), end="")

    counts = result["counts"]
    print(
        f"{result['a']['commit'][:7]} -> {result['b']['commit'][:7]} "
        f"nodes +{counts['nodes_added']}/-{counts['nodes_removed']}/~{counts['nodes_changed']} "
        f"edges +{counts['edges_added']}/-{counts['edges_removed']}/~{counts['edges_changed']} "
        f"providers +{len(result['providers_added'])}/-{len(result['providers_removed'])}"
    )


def cmd_export(args) -> None:
    repo_dir = _repo_dir(args.repo)
    index = export.export_arch(
        repo_dir,
        args.out,
        args.from_rev,
        args.to_rev,
        cache_dir=args.cache_dir,
        include_dev=args.include_dev,
        include_docs=args.include_docs,
    )
    print(
        f"{index['repo']['slug']}: {len(index['anchors'])} anchors, "
        f"{len(index['diffs'])} diffs -> {args.out}"
    )


def add_parser(sub) -> argparse.ArgumentParser:
    p = sub.add_parser("arch", help="deterministic architecture graph")
    arch_sub = p.add_subparsers(dest="arch_command", required=True)

    s = arch_sub.add_parser("scan", help="extract the architecture graph at a commit")
    s.add_argument("--repo", required=True, help="path to a local bare clone")
    s.add_argument("--at", required=True, help="commit SHA or revision")
    s.add_argument("--out", required=True, help="canonical JSON output path")
    s.add_argument("--mermaid", default=None, help="optional Mermaid output path")
    s.add_argument("--layer", default=None, help="optional Mermaid layer filter")
    s.add_argument("--include-dev", action="store_true", help="include tests/dev tooling")
    s.add_argument("--include-docs", action="store_true", help="include documentation paths")
    s.set_defaults(func=cmd_scan)

    a = arch_sub.add_parser("anchors", help="detect architecture-shift anchors across history")
    a.add_argument("--repo", required=True, help="path to a local bare clone")
    a.add_argument("--from", dest="from_rev", required=True, help="first commit in the range")
    a.add_argument("--to", dest="to_rev", required=True, help="last commit in the range")
    a.add_argument("--out", required=True, help="anchor index JSON output path")
    a.add_argument("--timeline", default=None, help="timeline Markdown path (default: alongside --out)")
    a.add_argument("--diffs-dir", default=None, help="per-step diff directory (default: alongside --out)")
    a.add_argument("--cache-dir", default="build/arch-cache", help="snapshot cache directory")
    a.add_argument("--soft-threshold", type=float, default=anchors.SOFT_THRESHOLD)
    a.add_argument("--no-diffs", action="store_true", help="skip per-step Markdown diffs")
    a.add_argument("--include-dev", action="store_true", help="include tests/dev tooling")
    a.add_argument("--include-docs", action="store_true", help="include documentation paths")
    a.set_defaults(func=cmd_anchors)

    d = arch_sub.add_parser("diff", help="diff two architecture snapshots")
    d.add_argument("--repo", required=True, help="path to a local bare clone")
    d.add_argument("--a", required=True, help="first commit SHA or revision")
    d.add_argument("--b", required=True, help="second commit SHA or revision")
    d.add_argument("--markdown", default=None, help="write a Markdown diff")
    d.add_argument("--json", default=None, help="write a JSON diff")
    d.add_argument("--cache-dir", default="build/arch-cache", help="snapshot cache directory")
    d.set_defaults(func=cmd_diff)

    e = arch_sub.add_parser("export", help="export anchor snapshots and diffs for the web client")
    e.add_argument("--repo", required=True, help="path to a local bare clone")
    e.add_argument("--out", required=True, help="output directory (e.g. web/data/arch/ch)")
    e.add_argument("--from", dest="from_rev", required=True, help="first commit in the range")
    e.add_argument("--to", dest="to_rev", required=True, help="last commit in the range")
    e.add_argument("--cache-dir", default="build/arch-cache", help="snapshot cache directory")
    e.add_argument("--include-dev", action="store_true", help="include tests/dev tooling")
    e.add_argument("--include-docs", action="store_true", help="include documentation paths")
    e.set_defaults(func=cmd_export)
    return p
