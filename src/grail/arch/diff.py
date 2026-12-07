"""Deterministic graph diff between two architecture snapshots."""

from __future__ import annotations

from typing import Any, Iterable

SECTION_FIELDS = ("label", "party", "phase", "status", "confidence")


def _evidence(item: dict[str, Any]) -> list[dict[str, Any]]:
    return sorted(
        item.get("evidence", []),
        key=lambda row: (row.get("path", ""), row.get("line", 0), row.get("rule_id", "")),
    )


def _node_entry(node: dict[str, Any]) -> dict[str, Any]:
    return {
        "key": node["key"],
        "id": node["id"],
        "layer": node["layer"],
        "party": node["party"],
        "phase": node["phase"],
        "label": node["label"],
        "evidence": _evidence(node),
    }


def _edge_entry(edge: dict[str, Any]) -> dict[str, Any]:
    return {
        "key": edge["key"],
        "id": edge["id"],
        "from": edge["from"],
        "to": edge["to"],
        "type": edge["type"],
        "phase": edge["phase"],
        "evidence": _evidence(edge),
    }


def _field_changes(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    changes: dict[str, Any] = {}
    for field in SECTION_FIELDS:
        old = before.get(field)
        new = after.get(field)
        if old != new:
            changes[field] = {"from": old, "to": new}
    old_attrs = before.get("attributes", {})
    new_attrs = after.get("attributes", {})
    attr_changes: dict[str, Any] = {}
    for key in sorted(set(old_attrs) | set(new_attrs)):
        old = old_attrs.get(key)
        new = new_attrs.get(key)
        if old != new:
            attr_changes[key] = {"from": old, "to": new}
    if attr_changes:
        changes["attributes"] = attr_changes
    return changes


def _by_key(items: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {item["key"]: item for item in items}


def graphs(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """Return an ordered, evidence-bearing diff between payloads ``a`` and ``b``."""
    a_nodes = _by_key(a.get("nodes", []))
    b_nodes = _by_key(b.get("nodes", []))
    a_edges = _by_key(a.get("edges", []))
    b_edges = _by_key(b.get("edges", []))

    nodes_added = [_node_entry(b_nodes[key]) for key in sorted(set(b_nodes) - set(a_nodes))]
    nodes_removed = [_node_entry(a_nodes[key]) for key in sorted(set(a_nodes) - set(b_nodes))]
    nodes_changed = []
    for key in sorted(set(a_nodes) & set(b_nodes)):
        changes = _field_changes(a_nodes[key], b_nodes[key])
        if changes:
            nodes_changed.append(
                {
                    "key": key,
                    "id": b_nodes[key]["id"],
                    "changes": changes,
                    "evidence": _evidence(b_nodes[key]),
                }
            )

    edges_added = [_edge_entry(b_edges[key]) for key in sorted(set(b_edges) - set(a_edges))]
    edges_removed = [_edge_entry(a_edges[key]) for key in sorted(set(a_edges) - set(b_edges))]
    edges_changed = []
    for key in sorted(set(a_edges) & set(b_edges)):
        changes = _field_changes(a_edges[key], b_edges[key])
        if changes:
            edges_changed.append(
                {
                    "key": key,
                    "id": b_edges[key]["id"],
                    "from": b_edges[key]["from"],
                    "to": b_edges[key]["to"],
                    "type": b_edges[key]["type"],
                    "changes": changes,
                    "evidence": _evidence(b_edges[key]),
                }
            )

    providers_added = sorted(
        node["key"]
        for node in nodes_added
        if node["key"].startswith("provider/")
    )
    providers_removed = sorted(
        node["key"]
        for node in nodes_removed
        if node["key"].startswith("provider/")
    )

    comparable = (
        a.get("extractor_version") == b.get("extractor_version")
        and a.get("ruleset_hash") == b.get("ruleset_hash")
    )
    return {
        "a": {
            "commit": a.get("commit", {}).get("sha"),
            "graph_sha256": a.get("graph_sha256"),
            "extractor_version": a.get("extractor_version"),
            "ruleset_hash": a.get("ruleset_hash"),
        },
        "b": {
            "commit": b.get("commit", {}).get("sha"),
            "graph_sha256": b.get("graph_sha256"),
            "extractor_version": b.get("extractor_version"),
            "ruleset_hash": b.get("ruleset_hash"),
        },
        "comparable": comparable,
        "nodes_added": nodes_added,
        "nodes_removed": nodes_removed,
        "nodes_changed": nodes_changed,
        "edges_added": edges_added,
        "edges_removed": edges_removed,
        "edges_changed": edges_changed,
        "providers_added": providers_added,
        "providers_removed": providers_removed,
        "counts": {
            "nodes_added": len(nodes_added),
            "nodes_removed": len(nodes_removed),
            "nodes_changed": len(nodes_changed),
            "edges_added": len(edges_added),
            "edges_removed": len(edges_removed),
            "edges_changed": len(edges_changed),
        },
        "structural_change": bool(nodes_added or nodes_removed or edges_added or edges_removed),
    }


def _short(value: str | None) -> str:
    return (value or "")[:7]


def _evidence_text(rows: list[dict[str, Any]], limit: int = 4) -> str:
    if not rows:
        return "—"
    parts = [f"`{row['path']}:{row['line']}`" for row in rows[:limit]]
    if len(rows) > limit:
        parts.append(f"… {len(rows) - limit} more")
    return "<br>".join(parts)


def _changes_text(changes: dict[str, Any]) -> str:
    parts: list[str] = []
    for field in SECTION_FIELDS:
        if field in changes:
            parts.append(
                f"`{field}`: `{changes[field]['from']}` → `{changes[field]['to']}`"
            )
    for key, change in sorted((changes.get("attributes") or {}).items()):
        parts.append(f"`{key}`: `{change['from']}` → `{change['to']}`")
    return "<br>".join(parts) or "—"


def render_markdown(diff: dict[str, Any]) -> str:
    lines: list[str] = []
    a = diff["a"]
    b = diff["b"]
    lines.append(f"# Architecture diff `{_short(a['commit'])}` → `{_short(b['commit'])}`")
    lines.append("")
    lines.append(f"- A: `{a['commit']}` (`{a['graph_sha256']}`)")
    lines.append(f"- B: `{b['commit']}` (`{b['graph_sha256']}`)")
    lines.append(
        f"- Comparable: `{str(diff['comparable']).lower()}` "
        f"(extractor `{b['extractor_version']}`, ruleset `{b['ruleset_hash']}`)"
    )
    counts = diff["counts"]
    lines.append(
        "- Counts: "
        f"+{counts['nodes_added']}/-{counts['nodes_removed']}/~{counts['nodes_changed']} nodes, "
        f"+{counts['edges_added']}/-{counts['edges_removed']}/~{counts['edges_changed']} edges"
    )
    if not diff["structural_change"]:
        lines.append("- Structural change: **none**")
    lines.append("")

    if diff["providers_added"] or diff["providers_removed"]:
        lines.append("## Provider changes")
        lines.append("")
        lines.append("| Added | Removed |")
        lines.append("|---|---|")
        added = "<br>".join(f"`{key}`" for key in diff["providers_added"]) or "—"
        removed = "<br>".join(f"`{key}`" for key in diff["providers_removed"]) or "—"
        lines.append(f"| {added} | {removed} |")
        lines.append("")

    def table(title: str, rows: list[dict[str, Any]], kind: str) -> None:
        lines.append(f"## {title}")
        lines.append("")
        if not rows:
            lines.append("_None._")
            lines.append("")
            return
        lines.append("| Key | Layer | Party | Phase | Evidence |")
        lines.append("|---|---|---|---|---|")
        for row in rows:
            lines.append(
                f"| `{row['key']}` | {row['layer']} | {row['party']} | "
                f"{row['phase']} | {_evidence_text(row['evidence'])} |"
            )
        lines.append("")

    table("Nodes added", diff["nodes_added"], "node")
    table("Nodes removed", diff["nodes_removed"], "node")

    lines.append("## Nodes changed")
    lines.append("")
    if not diff["nodes_changed"]:
        lines.append("_None._")
        lines.append("")
    else:
        lines.append("| Key | Changes | Evidence |")
        lines.append("|---|---|---|")
        for row in diff["nodes_changed"]:
            lines.append(
                f"| `{row['key']}` | {_changes_text(row['changes'])} | "
                f"{_evidence_text(row['evidence'])} |"
            )
        lines.append("")

    lines.append("## Edges added")
    lines.append("")
    if not diff["edges_added"]:
        lines.append("_None._")
        lines.append("")
    else:
        lines.append("| From | Type | To | Evidence |")
        lines.append("|---|---|---|---|")
        for row in diff["edges_added"]:
            lines.append(
                f"| `{row['from']}` | `{row['type']}` | `{row['to']}` | "
                f"{_evidence_text(row['evidence'])} |"
            )
        lines.append("")

    lines.append("## Edges removed")
    lines.append("")
    if not diff["edges_removed"]:
        lines.append("_None._")
        lines.append("")
    else:
        lines.append("| From | Type | To | Evidence |")
        lines.append("|---|---|---|---|")
        for row in diff["edges_removed"]:
            lines.append(
                f"| `{row['from']}` | `{row['type']}` | `{row['to']}` | "
                f"{_evidence_text(row['evidence'])} |"
            )
        lines.append("")

    lines.append("## Edges changed")
    lines.append("")
    if not diff["edges_changed"]:
        lines.append("_None._")
        lines.append("")
    else:
        lines.append("| From | Type | To | Changes | Evidence |")
        lines.append("|---|---|---|---|---|")
        for row in diff["edges_changed"]:
            lines.append(
                f"| `{row['from']}` | `{row['type']}` | `{row['to']}` | "
                f"{_changes_text(row['changes'])} | {_evidence_text(row['evidence'])} |"
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
