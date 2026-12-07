"""Canonical schema for the deterministic architecture graph.

The snapshot is deliberately small and boring: plain dictionaries are the wire
format, dataclasses are the construction format.  Every identifier is derived
from a natural key so that input order and wall-clock time cannot influence the
serialized graph.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Iterable

ARCH_SCHEMA = 1
EXTRACTOR_VERSION = "arch-0.1.0"

LAYER_ORDER = ("code", "runtime", "data", "provider", "deployment")
LAYERS = frozenset(LAYER_ORDER)

NODE_KIND_LAYER = {
    "component": "code",
    "runtime": "runtime",
    "store": "data",
    "table": "data",
    "provider": "provider",
    "deployment": "deployment",
}

STATUS_ORDER = {"unresolved": 0, "declared": 1, "inferred": 2, "observed": 3}
PHASE_ORDER = {"dev": 0, "build": 1, "runtime": 2}

RUNTIME_ROLES = ("server", "static", "worker", "build", "dev", "data", "provider")


# ---------------------------------------------------------------------------
# Natural keys and identifiers
# ---------------------------------------------------------------------------


def node_key(kind: str, slug: str) -> str:
    return f"{kind}/{slug}"


def node_id(key: str) -> str:
    kind, _, slug = key.partition("/")
    return f"{kind}:{slug}"


def edge_key(from_key: str, edge_type: str, to_key: str) -> str:
    return f"{from_key}--{edge_type}--{to_key}"


def edge_id(from_key: str, edge_type: str, to_key: str) -> str:
    raw = f"{node_id(from_key)}\0{node_id(to_key)}\0{edge_type}".encode("utf-8")
    return "edge:" + hashlib.sha256(raw).hexdigest()[:16]


def layer_for_kind(kind: str) -> str:
    try:
        return NODE_KIND_LAYER[kind]
    except KeyError as exc:  # pragma: no cover - programming error
        raise ValueError(f"unknown node kind: {kind!r}") from exc


def slugify(value: str) -> str:
    """Stable, readable slug; never used as a hash input by itself."""
    value = value.strip().lower()
    value = value.replace("\\", "/")
    out: list[str] = []
    for ch in value:
        if ch.isalnum() or ch in "./@_-":
            out.append(ch)
        else:
            out.append("-")
    return "".join(out).strip("-")


# ---------------------------------------------------------------------------
# Construction dataclasses
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Evidence:
    path: str
    line: int
    blob_sha: str
    commit: str
    rule_id: str
    confidence: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "line": int(self.line),
            "blob_sha": self.blob_sha,
            "commit": self.commit,
            "rule_id": self.rule_id,
            "confidence": round(float(self.confidence), 6),
        }


@dataclass
class Node:
    kind: str
    slug: str
    label: str
    party: str = "first"
    phase: str = "runtime"
    status: str = "observed"
    confidence: float = 0.9
    attributes: dict[str, Any] = field(default_factory=dict)
    evidence: list[Evidence] = field(default_factory=list)

    @property
    def key(self) -> str:
        return node_key(self.kind, self.slug)

    @property
    def id(self) -> str:
        return node_id(self.key)

    @property
    def layer(self) -> str:
        return layer_for_kind(self.kind)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "key": self.key,
            "kind": self.kind,
            "layer": self.layer,
            "party": self.party,
            "phase": self.phase,
            "label": self.label,
            "status": self.status,
            "confidence": round(float(self.confidence), 6),
            "attributes": dict(sorted(self.attributes.items())),
            "evidence": sorted_evidence(self.evidence),
        }


@dataclass
class Edge:
    from_key: str
    type: str
    to_key: str
    layer: str = "code"
    phase: str = "runtime"
    status: str = "observed"
    confidence: float = 0.9
    attributes: dict[str, Any] = field(default_factory=dict)
    evidence: list[Evidence] = field(default_factory=list)

    @property
    def key(self) -> str:
        return edge_key(self.from_key, self.type, self.to_key)

    @property
    def id(self) -> str:
        return edge_id(self.from_key, self.type, self.to_key)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "key": self.key,
            "from": node_id(self.from_key),
            "to": node_id(self.to_key),
            "type": self.type,
            "layer": self.layer,
            "phase": self.phase,
            "status": self.status,
            "confidence": round(float(self.confidence), 6),
            "attributes": dict(sorted(self.attributes.items())),
            "evidence": sorted_evidence(self.evidence),
        }


# ---------------------------------------------------------------------------
# Rule output (the lightweight IR rules speak)
# ---------------------------------------------------------------------------


@dataclass
class NodeSpec:
    kind: str
    slug: str
    label: str | None = None
    party: str = "third"
    phase: str = "runtime"
    status: str = "observed"
    confidence: float | None = None
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass
class EdgeSpec:
    src: str
    type: str
    dst: str
    dst_mode: str = "key"  # key | js_import | python_import
    phase: str = "runtime"
    status: str = "observed"
    confidence: float | None = None
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass
class Fact:
    line: int
    node: NodeSpec | None = None
    edge: EdgeSpec | None = None
    confidence: float | None = None
    phase: str | None = None
    status: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Serialization and hashes
# ---------------------------------------------------------------------------


def sorted_evidence(evidence: Iterable[Evidence]) -> list[dict[str, Any]]:
    deduped: dict[tuple, Evidence] = {}
    for item in evidence:
        deduped[(item.path, item.line, item.rule_id, item.commit)] = item
    return [
        deduped[k].to_dict()
        for k in sorted(deduped, key=lambda k: (k[0], k[1], k[2], k[3]))
    ]


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def dumps(value: Any) -> str:
    return canonical_json(value) + "\n"


def _snapshot_graph(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "arch_schema": payload["arch_schema"],
        "extractor_version": payload["extractor_version"],
        "ruleset_hash": payload["ruleset_hash"],
        "repo": payload["repo"]["key"],
        "commit": payload["commit"]["sha"],
        "nodes": [{k: v for k, v in node.items() if k != "span"} for node in payload["nodes"]],
        "edges": [{k: v for k, v in edge.items() if k != "span"} for edge in payload["edges"]],
    }


def graph_sha256(payload: dict[str, Any]) -> str:
    digest = hashlib.sha256(canonical_json(_snapshot_graph(payload)).encode("utf-8"))
    return "sha256:" + digest.hexdigest()


def fingerprint(extractor_version: str, ruleset_hash: str, entries: Iterable[dict[str, Any]]) -> str:
    h = hashlib.sha256()
    h.update(f"{extractor_version}\n{ruleset_hash}\n".encode("utf-8"))
    for entry in sorted(entries, key=lambda e: e["path"]):
        h.update(
            f"{entry['path']}\0{entry['blob_sha']}\0{int(entry['size'])}\n".encode("utf-8")
        )
    return "sha256:" + h.hexdigest()


def stats(nodes: list[dict[str, Any]], edges: list[dict[str, Any]], excluded: dict[str, int]) -> dict[str, Any]:
    by_layer = {layer: 0 for layer in LAYER_ORDER}
    by_party = {"first": 0, "third": 0}
    by_phase = {"runtime": 0, "build": 0, "dev": 0}
    by_runtime_role: dict[str, int] = {}
    for node in nodes:
        by_layer[node["layer"]] = by_layer.get(node["layer"], 0) + 1
        by_party[node["party"]] = by_party.get(node["party"], 0) + 1
        by_phase[node["phase"]] = by_phase.get(node["phase"], 0) + 1
        role = node.get("runtime_role")
        if role:
            by_runtime_role[role] = by_runtime_role.get(role, 0) + 1

    edges_with_evidence = sum(1 for edge in edges if edge["evidence"])
    nodes_with_evidence = sum(1 for node in nodes if node["evidence"])
    node_count = len(nodes)
    edge_count = len(edges)
    return {
        "node_count": node_count,
        "edge_count": edge_count,
        "reachable_nodes": sum(1 for node in nodes if node.get("reachable")),
        "deployed_nodes": sum(1 for node in nodes if node.get("deployed")),
        "by_layer": {k: by_layer[k] for k in LAYER_ORDER},
        "by_party": by_party,
        "by_phase": by_phase,
        "by_runtime_role": {
            role: count for role, count in sorted(by_runtime_role.items()) if count
        },
        "evidence_coverage": round(edges_with_evidence / edge_count, 6) if edge_count else 0.0,
        "node_evidence_coverage": round(nodes_with_evidence / node_count, 6) if node_count else 0.0,
        "excluded_by_class": dict(sorted(excluded.items())),
    }


def build_payload(
    *,
    repo: dict[str, Any],
    commit: dict[str, Any],
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    ruleset_hash: str,
    content_fingerprint: str,
    excluded: dict[str, int],
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "arch_schema": ARCH_SCHEMA,
        "extractor_version": EXTRACTOR_VERSION,
        "ruleset_hash": ruleset_hash,
        "snapshot_id": f"{repo['name']}@{commit['sha'][:12]}/{EXTRACTOR_VERSION}",
        "repo": repo,
        "commit": commit,
        "content_fingerprint": content_fingerprint,
        "graph_sha256": "",
        "reused_from": None,
        "window": {"first_commit": commit["sha"], "last_commit": commit["sha"]},
        "stats": stats(nodes, edges, excluded),
        "nodes": nodes,
        "edges": edges,
    }
    payload["graph_sha256"] = graph_sha256(payload)
    return payload
