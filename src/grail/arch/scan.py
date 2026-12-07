"""Build a deterministic architecture graph at one explicit commit."""

from __future__ import annotations

import posixpath
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import model, providers, repo
from .rules import RULES, RULESET_HASH, matching_rules, rule_fn
from .rules.python import STDLIB
from .rules.js_utils import resolve_relative

_UNRESOLVED_REASON = "dynamic or unresolved reference"


@dataclass
class ScanContext:
    repo_dir: Path
    sha: str
    entries_by_path: dict[str, dict]
    declared_packages: set[str] = field(default_factory=set)

    @property
    def paths(self) -> set[str]:
        return set(self.entries_by_path)

    def has_path(self, path: str) -> bool:
        value = path.lstrip("./")
        return value in self.entries_by_path or any(
            candidate.startswith(value.rstrip("/") + "/") for candidate in self.entries_by_path
        )

    def component(self, path: str) -> str:
        return component_for_path(path)

    def component_phase(self, path: str) -> str:
        return component_phase(path)


def component_for_path(path: str) -> str:
    value = path.lstrip("./")
    parts = value.split("/")
    top = parts[0]
    base = parts[-1].lower()

    if top == "backend":
        if "auth" in parts:
            return model.node_key("component", "backend/auth")
        if base.startswith("seed") or "db/seed" in value:
            return model.node_key("component", "backend/seed-generator")
        return model.node_key("component", "backend")

    if top == "frontend":
        return model.node_key("component", "frontend")

    if top == "poc-browser":
        if len(parts) == 1:
            return model.node_key("component", "poc-browser")
        if "scripts" in parts and "seed" in base:
            return model.node_key("component", "poc-browser/seed-generator")
        if "news-ranking" in parts:
            return model.node_key("component", "poc-browser/news-ranking")
        if "company-info" in parts:
            return model.node_key("component", "poc-browser/company-info")
        if "db" in parts:
            if base in {"worker.js", "persistence.js", "seed.js", "schema.js"}:
                return model.node_key("component", "poc-browser/db-worker")
            if "repo" in parts:
                return model.node_key("component", "poc-browser/data-layer")
            if base == "client.js":
                return model.node_key("component", "poc-browser/db")
            return model.node_key("component", "poc-browser/db-worker")
        if base == "workspace.js" or "settings.js" in base:
            return model.node_key("component", "poc-browser/workspace")
        return model.node_key("component", "poc-browser")

    if top in {"tests", "test", "test-runner"}:
        return model.node_key("component", "tests")

    if len(parts) == 1:
        stem = base.rsplit(".", 1)[0] or base
        return model.node_key("component", stem)

    return model.node_key("component", top)


def component_phase(path: str) -> str:
    base = path.rsplit("/", 1)[-1].lower()
    if ("seed" in base or "make_seed" in base) and ("scripts/" in path or "/db/" in path):
        return "build"
    return "runtime"


# ---------------------------------------------------------------------------
# Manifest inventory used only to annotate import providers
# ---------------------------------------------------------------------------


def _declared_packages(repo_dir: Path, entries_by_path: dict[str, dict]) -> set[str]:
    declared: set[str] = set()
    for path, entry in sorted(entries_by_path.items()):
        base = path.rsplit("/", 1)[-1].lower()
        if not (base.startswith("requirements") and base.endswith(".txt")) and base not in {"pyproject.toml", "package.json"}:
            continue
        text = repo.blob_text(repo_dir, entry)
        if not text:
            continue
        if base == "package.json":
            try:
                import json

                data = json.loads(text)
            except ValueError:
                continue
            for section in ("dependencies", "devDependencies", "peerDependencies"):
                declared.update(str(name).lower() for name in (data.get(section) or {}))
        elif base == "pyproject.toml":
            try:
                import tomllib

                data = tomllib.loads(text)
            except Exception:
                continue
            project = data.get("project") or {}
            values = list(project.get("dependencies") or [])
            for extra in (project.get("optional-dependencies") or {}).values():
                values.extend(extra or [])
            values.extend((data.get("build-system") or {}).get("requires") or [])
            for value in values:
                name = re.split(r"[=<>!~\s\[]", str(value), maxsplit=1)[0]
                declared.add(name.lower().replace("_", "-"))
        else:
            for raw in text.splitlines():
                name = re.match(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)", raw.split("#", 1)[0].strip())
                if name:
                    declared.add(name.group(1).lower().replace("_", "-"))
    return declared


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------


def _find_js_target(ctx: ScanContext, importer: str, spec: str) -> str | None:
    target = resolve_relative(importer, spec)
    if target is None:
        return None
    candidates = [target]
    if not posixpath.splitext(target)[1]:
        candidates.extend(target + ext for ext in (".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx"))
        candidates.extend(posixpath.join(target, "index" + ext) for ext in (".js", ".mjs", ".ts"))
    return next((candidate for candidate in candidates if ctx.has_path(candidate)), None)


def _resolve_js(ctx: ScanContext, importer: str, spec: str) -> tuple[str | None, str, float, dict, model.NodeSpec | None]:
    if spec.startswith(("http://", "https://")):
        refs = providers.url_providers(spec)
        if not refs:
            return None, "unresolved", 0.3, {}, None
        ref = refs[0]
        node = model.NodeSpec("provider", ref.slug, ref.label, party="third", attributes=dict(ref.attributes))
        return model.node_key("provider", ref.slug), "observed", 0.9, dict(ref.attributes), node

    if spec.startswith((".", "/")):
        target = _find_js_target(ctx, importer, spec)
        if target is None:
            slug = f"unresolved:{importer}:{spec}"
            node = model.NodeSpec(
                "component",
                slug,
                spec,
                party="first",
                status="unresolved",
                confidence=0.3,
                attributes={"unresolved_reason": "local import target not found", "expression": spec},
            )
            return model.node_key("component", slug), "unresolved", 0.3, {"unresolved_reason": "local import target not found"}, node
        return ctx.component(target), "observed", 0.95, {}, None

    ref = providers.provider_for_package(spec)
    node = model.NodeSpec("provider", ref.slug, ref.label, party="third", attributes=dict(ref.attributes))
    return model.node_key("provider", ref.slug), "observed", 0.95, dict(ref.attributes), node


def _resolve_python(
    ctx: ScanContext,
    importer: str,
    spec: str,
    attributes: dict[str, Any],
) -> tuple[str | None, str, float, dict, model.NodeSpec | None]:
    level = int(attributes.get("level") or 0)
    module = spec
    candidates: list[str] = []
    if level:
        base = posixpath.dirname(importer)
        for _ in range(max(0, level - 1)):
            base = posixpath.dirname(base)
        parts = [part for part in module.split(".") if part] if module else []
        target = posixpath.join(base, *parts) if parts else base
        candidates.extend([target + ".py", posixpath.join(target, "__init__.py")])
    elif module:
        target = module.replace(".", "/")
        candidates.extend([target + ".py", posixpath.join(target, "__init__.py")])

    for candidate in candidates:
        normalized = posixpath.normpath(candidate).lstrip("/")
        if normalized.startswith("../"):
            continue
        if ctx.has_path(normalized):
            return ctx.component(normalized), "observed", 0.9, {}, None

    top = (module.split(".", 1)[0] if module else "").strip()
    if not top:
        slug = f"unresolved:{importer}:{module}"
        node = model.NodeSpec(
            "component",
            slug,
            "relative import",
            party="first",
            status="unresolved",
            confidence=0.3,
            attributes={"unresolved_reason": "relative import target not found", "expression": module},
        )
        return model.node_key("component", slug), "unresolved", 0.3, {}, node
    if top in STDLIB:
        return None, "observed", 0.95, {}, None

    ref = providers.provider_for_package(top)
    attrs = dict(ref.attributes)
    if module and module != top:
        attrs["module"] = module
    node = model.NodeSpec("provider", ref.slug, ref.label, party="third", attributes=attrs)
    return model.node_key("provider", ref.slug), "observed", 0.9, attrs, node


# ---------------------------------------------------------------------------
# Builder
# ---------------------------------------------------------------------------


def _merge_node(nodes: dict[str, model.Node], spec: model.NodeSpec, fact: model.Fact, meta, evidence: model.Evidence) -> None:
    key = model.node_key(spec.kind, spec.slug)
    phase = fact.phase or spec.phase
    status = fact.status or spec.status
    confidence = fact.confidence if fact.confidence is not None else (spec.confidence if spec.confidence is not None else meta.confidence)
    node = nodes.get(key)
    if node is None:
        node = model.Node(
            kind=spec.kind,
            slug=spec.slug,
            label=spec.label or spec.slug,
            party=spec.party,
            phase=phase,
            status=status,
            confidence=confidence,
            attributes=dict(spec.attributes),
        )
        nodes[key] = node
    else:
        node.party = "first" if "first" in {node.party, spec.party} else spec.party
        if model.PHASE_ORDER.get(phase, 0) > model.PHASE_ORDER.get(node.phase, 0):
            node.phase = phase
        if model.STATUS_ORDER.get(status, 0) > model.STATUS_ORDER.get(node.status, 0):
            node.status = status
        node.confidence = max(node.confidence, confidence)
        node.attributes.update(spec.attributes)
        if spec.label:
            node.label = spec.label
    node.evidence.append(evidence)


def _merge_edge(edges: dict[str, model.Edge], spec: model.EdgeSpec, fact: model.Fact, meta, evidence: model.Evidence, nodes: dict[str, model.Node]) -> None:
    key = model.edge_key(spec.src, spec.type, spec.dst)
    phase = fact.phase or spec.phase
    status = fact.status or spec.status
    confidence = fact.confidence if fact.confidence is not None else (spec.confidence if spec.confidence is not None else meta.confidence)
    target_kind = spec.dst.split("/", 1)[0]
    try:
        layer = model.layer_for_kind(target_kind)
    except ValueError:
        layer = "code"
    edge = edges.get(key)
    if edge is None:
        edge = model.Edge(
            from_key=spec.src,
            type=spec.type,
            to_key=spec.dst,
            layer=layer,
            phase=phase,
            status=status,
            confidence=confidence,
            attributes=dict(spec.attributes),
        )
        edges[key] = edge
    else:
        if model.PHASE_ORDER.get(phase, 0) > model.PHASE_ORDER.get(edge.phase, 0):
            edge.phase = phase
        if model.STATUS_ORDER.get(status, 0) > model.STATUS_ORDER.get(edge.status, 0):
            edge.status = status
        edge.confidence = max(edge.confidence, confidence)
        edge.attributes.update(spec.attributes)
    edge.evidence.append(evidence)


def build_graph(
    repo_dir: str | Path,
    rev: str,
    *,
    include_dev: bool = False,
    include_docs: bool = False,
) -> dict[str, Any]:
    repo_dir = Path(repo_dir)
    sha = repo.resolve_sha(repo_dir, rev)
    commit = repo.commit_meta(repo_dir, sha)
    entries = repo.tree_entries(repo_dir, sha)
    entries_by_path = {entry["path"]: entry for entry in entries}
    ctx = ScanContext(
        repo_dir=repo_dir,
        sha=sha,
        entries_by_path=entries_by_path,
        declared_packages=_declared_packages(repo_dir, entries_by_path),
    )

    excluded: Counter[str] = Counter()
    fingerprint_entries: list[dict] = []

    nodes: dict[str, model.Node] = {}
    edges: dict[str, model.Edge] = {}
    records: list[tuple[model.Fact, Any, model.Evidence, str]] = []

    for entry in entries:
        path = entry["path"]
        path_class = repo.classify_path(path)
        if repo.is_excluded(path_class, include_dev=include_dev, include_docs=include_docs):
            excluded[path_class] += 1
            continue
        fingerprint_entries.append(entry)
        rule_ids = matching_rules(path, vendor_only=path_class == "vendor")
        if not rule_ids:
            continue
        text = repo.blob_text(repo_dir, entry)
        for rule_id in rule_ids:
            meta = RULES[rule_id]
            try:
                facts = rule_fn(rule_id)(ctx, path, text)
            except Exception:
                continue
            for fact in facts:
                confidence = fact.confidence if fact.confidence is not None else meta.confidence
                evidence = model.Evidence(
                    path=path,
                    line=max(1, int(fact.line or 1)),
                    blob_sha=entry["blob_sha"],
                    commit=sha,
                    rule_id=rule_id,
                    confidence=confidence,
                )
                records.append((fact, meta, evidence, path))

    # Nodes first so a workflow parsed before the source tree can still point
    # at a component discovered later in path order.
    for fact, meta, evidence, _path in records:
        if fact.node is not None:
            _merge_node(nodes, fact.node, fact, meta, evidence)

    for fact, meta, evidence, path in records:
        if fact.edge is None:
            continue
        spec = fact.edge
        dst = spec.dst
        status = fact.status or spec.status
        attrs = dict(spec.attributes)
        if spec.dst_mode == "js_import":
            resolved, resolved_status, resolved_confidence, resolved_attrs, node_spec = _resolve_js(ctx, path, dst)
            if resolved is None:
                continue
            dst = resolved
            status = resolved_status
            attrs.update(resolved_attrs)
            if node_spec is not None:
                _merge_node(nodes, node_spec, fact, meta, evidence)
            if resolved_confidence is not None:
                spec = model.EdgeSpec(
                    src=spec.src,
                    type=spec.type,
                    dst=dst,
                    dst_mode="key",
                    phase=spec.phase,
                    status=resolved_status,
                    confidence=resolved_confidence,
                    attributes=attrs,
                )
        elif spec.dst_mode == "python_import":
            resolved, resolved_status, resolved_confidence, resolved_attrs, node_spec = _resolve_python(ctx, path, dst, attrs)
            if resolved is None:
                continue
            dst = resolved
            status = resolved_status
            attrs.update(resolved_attrs)
            if node_spec is not None:
                _merge_node(nodes, node_spec, fact, meta, evidence)
            if resolved_confidence is not None:
                spec = model.EdgeSpec(
                    src=spec.src,
                    type=spec.type,
                    dst=dst,
                    dst_mode="key",
                    phase=spec.phase,
                    status=resolved_status,
                    confidence=resolved_confidence,
                    attributes=attrs,
                )
        # Concrete edges must not dangle.
        if spec.src not in nodes:
            continue
        if dst not in nodes:
            continue
        spec.dst = dst
        spec.status = status
        spec.attributes = attrs
        _merge_edge(edges, spec, fact, meta, evidence, nodes)

    node_dicts = [nodes[key].to_dict() for key in sorted(nodes)]
    edge_dicts = []
    for key in sorted(edges):
        edge = edges[key]
        if edge.from_key not in nodes or edge.to_key not in nodes:
            continue
        edge_dicts.append(edge.to_dict())

    payload = model.build_payload(
        repo=repo.repo_key(repo_dir),
        commit=commit,
        nodes=node_dicts,
        edges=edge_dicts,
        ruleset_hash=RULESET_HASH,
        content_fingerprint=model.fingerprint(model.EXTRACTOR_VERSION, RULESET_HASH, fingerprint_entries),
        excluded=dict(excluded),
    )
    return payload


# The proposal sketches this entry point as ``build``.
build = build_graph
