"""Export anchor snapshots and diffs for the static web client.

The exporter is a pure projection of ``arch anchors``: it runs the same
deterministic detector, reuses its snapshot cache, and writes only repository
data.  No wall-clock value enters the output.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from . import anchors, model


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(model.dumps(value), encoding="utf-8")


def _anchor_kind(anchor: dict[str, Any]) -> str:
    if anchor.get("kind") == "root":
        return "root"
    if anchor.get("reused_from"):
        return "reused"
    return "hard"


def _reasons(anchor: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    reasons = [
        {"trigger": item.get("trigger"), "evidence": list(item.get("evidence") or [])}
        for item in anchor.get("reasons", [])
    ]
    if not reasons and kind == "root":
        return [{"trigger": "root", "evidence": []}]
    return reasons


def _node_entry(node: dict[str, Any]) -> dict[str, Any]:
    return {
        "key": node["key"],
        "label": node.get("label", node["key"]),
        "layer": node.get("layer", ""),
        "party": node.get("party", ""),
        "phase": node.get("phase", ""),
        "reachable": bool(node.get("reachable")),
        "deployed": bool(node.get("deployed")),
    }


def _format(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, str):
        return value
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _node_changes(before: dict[str, Any], after: dict[str, Any]) -> dict[str, str]:
    changes: dict[str, str] = {}
    for field in ("label", "party", "phase", "status", "confidence", "reachable", "deployed", "runtime_role"):
        old = before.get(field)
        new = after.get(field)
        if old != new:
            changes[field] = f"{_format(old)} → {_format(new)}"
    old_attrs = before.get("attributes", {})
    new_attrs = after.get("attributes", {})
    for key in sorted(set(old_attrs) | set(new_attrs)):
        old = old_attrs.get(key)
        new = new_attrs.get(key)
        if old != new:
            changes[key] = f"{_format(old)} → {_format(new)}"
    return changes


def _diff_payload(a: dict[str, Any], b: dict[str, Any], a_short: str, b_short: str) -> dict[str, Any]:
    a_nodes = {node["key"]: node for node in a.get("nodes", [])}
    b_nodes = {node["key"]: node for node in b.get("nodes", [])}
    a_edges = {edge["key"]: edge for edge in a.get("edges", [])}
    b_edges = {edge["key"]: edge for edge in b.get("edges", [])}

    nodes_added = [_node_entry(b_nodes[key]) for key in sorted(set(b_nodes) - set(a_nodes))]
    nodes_removed = [_node_entry(a_nodes[key]) for key in sorted(set(a_nodes) - set(b_nodes))]
    nodes_changed = []
    for key in sorted(set(a_nodes) & set(b_nodes)):
        changes = _node_changes(a_nodes[key], b_nodes[key])
        if changes:
            nodes_changed.append({"key": key, "changes": changes})

    def edge_entry(edge: dict[str, Any]) -> dict[str, Any]:
        return {"from": edge["from"], "type": edge["type"], "to": edge["to"]}

    edges_added = [edge_entry(b_edges[key]) for key in sorted(set(b_edges) - set(a_edges))]
    edges_removed = [edge_entry(a_edges[key]) for key in sorted(set(a_edges) - set(b_edges))]

    return {
        "a": a_short,
        "b": b_short,
        "nodes_added": nodes_added,
        "nodes_removed": nodes_removed,
        "nodes_changed": nodes_changed,
        "edges_added": edges_added,
        "edges_removed": edges_removed,
        "providers_added": sorted(
            node["key"] for node in nodes_added if node["key"].startswith("provider/")
        ),
        "providers_removed": sorted(
            node["key"] for node in nodes_removed if node["key"].startswith("provider/")
        ),
    }


def export_arch(
    repo_dir: str | Path,
    out_dir: str | Path,
    first: str,
    last: str,
    *,
    cache_dir: str | Path | None = "build/arch-cache",
    include_dev: bool = False,
    include_docs: bool = False,
) -> dict[str, Any]:
    """Write ``index.json``, snapshots and anchor-pair diffs for one repo."""
    repo_dir = Path(repo_dir)
    out_dir = Path(out_dir)
    anchor_index = anchors.detect_anchors(
        repo_dir,
        first,
        last,
        cache_dir=cache_dir,
        include_dev=include_dev,
        include_docs=include_docs,
    )
    cache = anchors.SnapshotCache(cache_dir)
    repo_info = anchor_index["repo"]
    repo_key = repo_info["key"]

    payloads: dict[str, dict[str, Any]] = {}
    for anchor in anchor_index["anchors"]:
        cached = cache.load(repo_key, anchor["commit"])
        if cached is None:
            raise SystemExit(f"missing cached snapshot for {anchor['commit']}")
        payloads[anchor["commit"]] = cached[0]

    by_commit = {anchor["commit"]: anchor for anchor in anchor_index["anchors"]}
    short_by_commit = {anchor["commit"]: anchor["short"] for anchor in anchor_index["anchors"]}

    snapshots_dir = out_dir / "snapshots"
    diffs_dir = out_dir / "diffs"
    shutil.rmtree(snapshots_dir, ignore_errors=True)
    shutil.rmtree(diffs_dir, ignore_errors=True)
    snapshots_dir.mkdir(parents=True, exist_ok=True)
    diffs_dir.mkdir(parents=True, exist_ok=True)

    exported: list[dict[str, Any]] = []
    diffs: list[str] = []
    previous_non_reused: tuple[str, str] | None = None

    for anchor in anchor_index["anchors"]:
        commit = anchor["commit"]
        short = anchor["short"]
        kind = _anchor_kind(anchor)

        graph_short = short
        if kind == "reused" and anchor.get("reused_from") in short_by_commit:
            graph_short = short_by_commit[anchor["reused_from"]]
        graph_rel = f"snapshots/{graph_short}.json"
        if graph_short == short or not (snapshots_dir / f"{graph_short}.json").exists():
            _write_json(out_dir / graph_rel, payloads[commit])

        diff_rel: str | None = None
        if previous_non_reused is not None:
            prev_commit, prev_short = previous_non_reused
            diff_rel = f"diffs/{prev_short}-{short}.json"
            _write_json(
                out_dir / diff_rel,
                _diff_payload(payloads[prev_commit], payloads[commit], prev_short, short),
            )
            if diff_rel not in diffs:
                diffs.append(diff_rel)

        stats = payloads[commit].get("stats", {})
        exported.append(
            {
                "commit": commit,
                "short": short,
                "ts": anchor["ts"],
                "time": anchor["time"],
                "subject": anchor["subject"],
                "kind": kind,
                "reasons": _reasons(anchor, kind),
                "node_count": stats.get("node_count", anchor.get("node_count", 0)),
                "edge_count": stats.get("edge_count", anchor.get("edge_count", 0)),
                "graph": graph_rel,
                "diff": diff_rel,
            }
        )
        if kind != "reused":
            previous_non_reused = (commit, short)

    index = {
        "arch_schema": model.ARCH_SCHEMA,
        "extractor_version": model.EXTRACTOR_VERSION,
        "repo": {
            "slug": repo_info["name"],
            "url": repo_info["url"],
            "name": repo_info["name"],
        },
        "latest": exported[-1]["short"] if exported else None,
        "anchors": exported,
        "diffs": diffs,
    }
    _write_json(out_dir / "index.json", index)
    return index


__all__ = ["export_arch"]
