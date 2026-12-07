"""Deterministic Mermaid projection of an architecture graph."""

from __future__ import annotations

import re
from typing import Any

from .model import LAYER_ORDER

_LAYER_CLASS = {
    "code": "code",
    "runtime": "runtime",
    "data": "data",
    "provider": "provider",
    "deployment": "deployment",
}


def mermaid_id(key: str) -> str:
    return "n_" + re.sub(r"[^A-Za-z0-9_]", "_", key)


def _escape(label: str) -> str:
    return label.replace('"', "'").replace("\n", " ").replace("|", "/")


def render_mermaid(graph: dict[str, Any], *, layer: str | None = None) -> str:
    nodes = sorted(graph.get("nodes", []), key=lambda node: (LAYER_ORDER.index(node["layer"]) if node["layer"] in LAYER_ORDER else 99, node["key"]))
    if layer:
        nodes = [node for node in nodes if node["layer"] == layer]
    included = {node["id"] for node in nodes}
    edges = [
        edge
        for edge in sorted(graph.get("edges", []), key=lambda edge: (edge["from"], edge["type"], edge["to"]))
        if edge["from"] in included and edge["to"] in included
    ]

    lines = ["flowchart LR"]
    lines.append("  classDef code fill:#eef4ff,stroke:#315a9c,color:#12233f;")
    lines.append("  classDef runtime fill:#eaf8ee,stroke:#2f7d45,color:#12351f;")
    lines.append("  classDef data fill:#fff6df,stroke:#9a6a12,color:#3d2a06;")
    lines.append("  classDef provider fill:#f3eefc,stroke:#6b45a5,color:#27163f;")
    lines.append("  classDef deployment fill:#fdeef0,stroke:#a33b4a,color:#42151b;")
    lines.append("  classDef first stroke-width:2px;")
    lines.append("  classDef third stroke-dasharray:2 2;")

    by_id = {node["id"]: node for node in nodes}
    for node in nodes:
        nid = mermaid_id(node["key"])
        lines.append(f'  {nid}["{_escape(node["label"])}"]')
    for node in nodes:
        nid = mermaid_id(node["key"])
        classes = [_LAYER_CLASS.get(node["layer"], "code"), node["party"]]
        lines.append(f"  class {nid} {','.join(classes)};")

    for edge in edges:
        src = mermaid_id(by_id[edge["from"]]["key"])
        dst = mermaid_id(by_id[edge["to"]]["key"])
        label = edge["type"] + ("?" if edge["status"] == "unresolved" else "")
        if edge["status"] == "unresolved":
            lines.append(f"  {src} -.->|{_escape(label)}| {dst}")
        else:
            lines.append(f"  {src} -->|{_escape(label)}| {dst}")
    return "\n".join(lines) + "\n"
