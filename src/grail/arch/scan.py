"""Build a deterministic architecture graph at one explicit commit."""

from __future__ import annotations

import posixpath
import re
from collections import Counter, defaultdict, deque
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


# ---------------------------------------------------------------------------
# Entrypoints, reachability and deployment status
# ---------------------------------------------------------------------------

# Edges that propagate runtime presence from an entrypoint.  Deployment-only
# edges (`requires` on a Docker image, `base_image`, `builds`) are deliberately
# excluded here and handled by promoting the deployment that starts a reachable
# component.
REACHABLE_EDGE_TYPES = frozenset(
    {
        "imports",
        "serves",
        "spawns_worker",
        "worker_rpc",
        "script_src",
        "stylesheet",
        "uses_runtime",
        "fetches",
        "downloads_model",
        "jsonp",
        "reads_file",
        "writes_file",
        "reads_table",
        "writes_table",
        "sql_read",
        "sql_write",
        "seeds",
        "hosts",
        "requires",
        "base_image",
    }
)
DEPLOYED_EDGE_TYPES = REACHABLE_EDGE_TYPES | {"mounts"}

_FASTAPI_RE = re.compile(r"\bFastAPI\s*\(")
_STATIC_SERVER_RE = re.compile(r"http\.server|HTTPServer|BaseHTTPRequestHandler")
_MODULE_SCRIPT_RE = re.compile(r"<script[^>]*type\s*=\s*['\"]module['\"]", re.I)
_DOCKER_ENTRY_RE = re.compile(r"^\s*(?:CMD|ENTRYPOINT)\s+(.+?)\s*$", re.M)


def _key_from_id(value: str) -> str:
    kind, _, slug = value.partition(":")
    return f"{kind}/{slug}"


def _control_plane_script(path: str) -> bool:
    base = path.rsplit("/", 1)[-1].lower()
    return base.endswith(".py") and ("/scripts/" in f"/{path}" or path.startswith("scripts/"))


def _detect_entrypoints(ctx: ScanContext, *, include_dev: bool, include_docs: bool) -> list[dict[str, Any]]:
    """Find declared runtime starts in the commit tree, deterministically."""
    found: dict[str, dict[str, Any]] = {}

    def add(path: str, component: str, role: str) -> None:
        key = f"entrypoint:{path}"
        found[key] = {"key": key, "component": component, "runtime_role": role, "path": path}

    for path, entry in sorted(ctx.entries_by_path.items()):
        path_class = repo.classify_path(path)
        if repo.is_excluded(path_class, include_dev=include_dev, include_docs=include_docs):
            continue
        base = path.rsplit("/", 1)[-1].lower()
        text: str | None = None

        if base in {"dockerfile", "containerfile"} or base.endswith(".dockerfile"):
            text = repo.blob_text(ctx.repo_dir, entry)
            if not text:
                continue
            for match in _DOCKER_ENTRY_RE.finditer(text):
                command = match.group(1)
                target: str | None = None
                for token in re.findall(r"[\w./-]+\.py", command):
                    clean = token.lstrip("./")
                    if ctx.has_path(clean):
                        target = ctx.component(clean)
                        break
                if target is None and ("uvicorn" in command or "backend" in command):
                    if ctx.has_path("backend/app.py"):
                        target = ctx.component("backend/app.py")
                    elif ctx.has_path("backend"):
                        target = model.node_key("component", "backend")
                if target is not None:
                    add(path, target, "server")
            continue

        if base == "package.json":
            text = repo.blob_text(ctx.repo_dir, entry)
            if not text:
                continue
            try:
                import json

                package = json.loads(text)
            except ValueError:
                continue
            binaries = package.get("bin") or {}
            if isinstance(binaries, str):
                binaries = {package.get("name") or "bin": binaries}
            for value in (binaries.values() if isinstance(binaries, dict) else ()):
                clean = str(value).lstrip("./")
                if ctx.has_path(clean):
                    add(path, ctx.component(clean), "server")
            continue

        if base.endswith(".py"):
            text = repo.blob_text(ctx.repo_dir, entry)
            if not text:
                continue
            if _FASTAPI_RE.search(text):
                add(path, ctx.component(path), "server")
            elif base == "serve.py" and _STATIC_SERVER_RE.search(text):
                add(path, ctx.component(path), "static")
            elif _control_plane_script(path) and "__main__" in text:
                role = "build" if ctx.component_phase(path) == "build" else "server"
                add(path, ctx.component(path), role)
            continue

        if base == "index.html":
            text = repo.blob_text(ctx.repo_dir, entry)
            if text and _MODULE_SCRIPT_RE.search(text):
                add(path, ctx.component(path), "static")

    return [found[key] for key in sorted(found)]


def _adjacency(edges: list[dict[str, Any]], allowed: frozenset[str]) -> dict[str, list[tuple[str, str]]]:
    adjacency: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for edge in edges:
        if edge["type"] not in allowed:
            continue
        adjacency[_key_from_id(edge["from"])].append((_key_from_id(edge["to"]), edge["type"]))
    return adjacency


def _runtime_role(node: dict[str, Any]) -> str:
    kind = node["kind"]
    slug = node["key"].split("/", 1)[1]
    if kind == "provider":
        return "provider"
    if kind in {"store", "table"}:
        return "data"
    if kind == "deployment":
        return "static" if slug in {"github-pages", "cname"} else "build"
    if kind == "runtime":
        return {
            "python-process": "server",
            "static-server": "static",
            "web-worker": "worker",
        }.get(slug, "static")
    if kind == "component":
        if node["phase"] == "dev" or slug == "tests":
            return "dev"
        if node["phase"] == "build" or slug.endswith("seed-generator"):
            return "build"
        if "worker" in slug:
            return "worker"
        if slug == "backend" or slug.startswith(("backend/", "api", "server")):
            return "server"
        if slug.startswith(("poc-browser", "frontend", "web", "site", "ui")):
            return "static"
        evidence_paths = [row.get("path", "") for row in node.get("evidence", [])]
        if any(path.endswith((".html", ".htm", ".js", ".mjs", ".css")) for path in evidence_paths):
            return "static"
        if any(path.endswith(".py") for path in evidence_paths):
            return "server"
        return "static"
    return "static"


def _apply_status(
    node_dicts: list[dict[str, Any]],
    edge_dicts: list[dict[str, Any]],
    entrypoints: list[dict[str, Any]],
) -> None:
    """Attach ``reachable``/``deployed``/``runtime_role``/``reachable_from``."""
    adjacency = _adjacency(edge_dicts, REACHABLE_EDGE_TYPES)
    nodes_by_key = {node["key"]: node for node in node_dicts}

    # Entrypoint roots.  A deployment that starts a reachable component becomes
    # reachable too, so its build-time requirements (e.g. aiosqlite in a Docker
    # image) are attributed to the same server entrypoint.
    sources: dict[str, set[str]] = defaultdict(set)
    queue: deque[str] = deque()
    for entrypoint in entrypoints:
        component = entrypoint["component"]
        if component not in nodes_by_key:
            continue
        source = entrypoint["key"]
        if source not in sources[component]:
            sources[component].add(source)
            queue.append(component)

    entrypoint_edges = [
        (_key_from_id(edge["from"]), _key_from_id(edge["to"]))
        for edge in edge_dicts
        if edge["type"] == "entrypoint"
    ]

    def propagate(roots: dict[str, set[str]]) -> dict[str, set[str]]:
        local = {key: set(value) for key, value in roots.items()}
        pending: deque[str] = deque(key for key in local)
        while pending:
            current = pending.popleft()
            for target, _edge_type in adjacency.get(current, []):
                before = len(local.get(target, ()))
                local.setdefault(target, set()).update(local[current])
                if len(local[target]) != before:
                    pending.append(target)
        return local

    sources = propagate(sources)

    # Promote Docker-style deployment surfaces whose entrypoint starts a
    # reachable component, then propagate their requirement edges.
    promoted: dict[str, set[str]] = {}
    changed = True
    while changed:
        changed = False
        for deployment, component in entrypoint_edges:
            if component not in sources:
                continue
            before = len(sources.get(deployment, ()))
            sources.setdefault(deployment, set()).update(sources[component])
            if len(sources[deployment]) != before:
                changed = True
        merged = propagate(sources)
        if merged != sources:
            sources = merged
            changed = True

    # Deployment surface: the Pages workflow publishes concrete paths into
    # ``_site``.  Only the copied destinations and their runtime closure are
    # live; Docker/Compose are build/deployable surfaces, not deployed nodes.
    deployed_sources: set[str] = set()
    pages_key = model.node_key("deployment", "github-pages")
    if pages_key in nodes_by_key:
        deployed_sources.add(pages_key)
        deployed_sources.update(
            _key_from_id(edge["to"])
            for edge in edge_dicts
            if edge["type"] in {"hosts", "serves"} and edge["from"] == "deployment:github-pages"
        )
    cname_key = model.node_key("deployment", "cname")
    if cname_key in nodes_by_key:
        deployed_sources.add(cname_key)
    deployed = set(deployed_sources)
    pending = deque(sorted(deployed_sources))
    deployed_adjacency = _adjacency(edge_dicts, DEPLOYED_EDGE_TYPES)
    while pending:
        current = pending.popleft()
        for target, _edge_type in deployed_adjacency.get(current, []):
            if target not in deployed:
                deployed.add(target)
                pending.append(target)

    for node in node_dicts:
        key = node["key"]
        node["runtime_role"] = _runtime_role(node)
        node["reachable"] = key in sources
        node["reachable_from"] = sorted(sources.get(key, ()))
        node["deployed"] = key in deployed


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

    entrypoints = _detect_entrypoints(
        ctx, include_dev=include_dev, include_docs=include_docs
    )
    _apply_status(node_dicts, edge_dicts, entrypoints)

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
