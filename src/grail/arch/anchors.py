"""Architecture-shift detection, snapshot reuse and the temporal index.

The detector is deliberately explainable: every hard trigger returns a trigger
id plus repository-relative evidence paths, and the soft score is a transparent
weighted sum.  It reads only tree metadata and blob text already cached by
``repo``/``gitio``; it never checks out a worktree and never executes code.
"""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable
from urllib.parse import urlparse

from . import model, providers, repo, scan
from .rules import RULESET_HASH
from .rules.js_utils import model_ids, resolve_asset, resolve_relative, urls

SOFT_THRESHOLD = 0.35
SOFT_WEIGHTS = {
    "dependency_delta": 0.30,
    "import_distance": 0.25,
    "tree_churn": 0.15,
    "external_surface": 0.15,
    "entrypoint_change": 0.10,
    "config_churn": 0.05,
}

RUNTIME_ROOT_LEXICON = {
    "app",
    "api",
    "backend",
    "browser",
    "cli",
    "frontend",
    "server",
    "service",
    "site",
    "ui",
    "web",
    "worker",
}

MANIFEST_NAMES = {
    "package.json",
    "pyproject.toml",
    "cargo.toml",
    "package-lock.json",
    "poetry.lock",
    "uv.lock",
    "pipfile",
    "pipfile.lock",
}

DEPLOY_NAMES = {
    "cname",
    "netlify.toml",
    "vercel.json",
    "procfile",
    "fly.toml",
    "app.yaml",
}

LOCAL_HOSTS = {
    "localhost",
    "127.0.0.1",
    "0.0.0.0",
    "::1",
    "example.com",
    "www.example.com",
}

SOURCE_SUFFIXES = (".py", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".html", ".htm")
URL_HOST_RE = re.compile(r"https?://[^\s\"'`<>)\\]")
MODEL_RE = re.compile(
    r"(?<![\w./-])([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:-ONNX|-onnx|\.onnx|\.gguf))(?![\w./-])"
)
JS_IMPORT_RE = re.compile(
    r"""(?:^|[;\n])\s*import\s+(?:[^'";]*?\s+from\s+)?['"]([^'"]+)['"]""",
    re.M,
)
HTML_MODULE_RE = re.compile(
    r"""<script[^>]*type\s*=\s*['"]module['"][^>]*src\s*=\s*['"]([^'"]+)['"]""",
    re.I,
)
DOCKER_ENTRY_RE = re.compile(r"^\s*(CMD|ENTRYPOINT)\s+(.+?)\s*$", re.M)

PRIMITIVE_PATTERNS: dict[str, tuple[str, ...]] = {
    "webgpu": ("navigator.gpu", 'device: "webgpu"', "device: 'webgpu'"),
    "wasm": ("WebAssembly", "initSqlJs", "new SQL.Database", ".wasm"),
    "shared-array-buffer": ("SharedArrayBuffer",),
    "event-source": ("new EventSource", "EventSource("),
    "jsonp": ("createElement(\"script\")", "createElement('script')", "requestGdeltJsonp"),
    "service-worker": ("serviceWorker",),
}

BOUNDARY_PATTERNS: dict[str, tuple[str, ...]] = {
    "new Worker": (r"\bnew\s+Worker\s*\(",),
    "OPFS": ("navigator.storage.getDirectory", "createWritable", "OPFS"),
    "IndexedDB": ("indexedDB.", "indexedDB.open"),
    "sql.js database": ("new SQL.Database", "initSqlJs"),
    "subprocess": ("subprocess.", "os.system"),
}

SCHEMA_PATH_RE = re.compile(r"(^|/)(alembic/versions/|migrations/|schema\.sql$|.*\.sql$)")
MIGRATION_NAME_RE = re.compile(r"(^|/)alembic/versions/")

CACHE_SCHEMA = 1


# ---------------------------------------------------------------------------
# Tree snapshots
# ---------------------------------------------------------------------------


def _blob_fingerprint(path: str, text: str | None) -> str:
    raw = b"\0binary\0" if text is None else text.encode("utf-8", errors="replace")
    return hashlib.sha256(path.encode("utf-8") + b"\0" + raw).hexdigest()


@dataclass
class TreeSnapshot:
    """A commit tree plus the text of architecture-relevant files.

    ``entries`` is the full ``ls-tree`` view (binary files included for path
    evidence).  ``texts`` intentionally omits vendor/generated blobs: the
    trigger detector must never parse a minified bundle.
    """

    entries: dict[str, dict[str, Any]]
    texts: dict[str, str] = field(default_factory=dict)

    @classmethod
    def build(cls, repo_dir: str | Path, sha: str) -> "TreeSnapshot":
        entries = {entry["path"]: entry for entry in repo.tree_entries(Path(repo_dir), sha)}
        texts: dict[str, str] = {}
        for path, entry in sorted(entries.items()):
            path_class = repo.classify_path(path)
            if path_class not in {"arch", "source"}:
                continue
            text = repo.blob_text(Path(repo_dir), entry)
            if text is not None:
                texts[path] = text
        return cls(entries=entries, texts=texts)

    @classmethod
    def synthetic(cls, files: dict[str, str | None]) -> "TreeSnapshot":
        """Build a snapshot from ``path -> text`` (``None`` for binary)."""
        entries: dict[str, dict[str, Any]] = {}
        texts: dict[str, str] = {}
        for path, text in files.items():
            entries[path] = {
                "path": path,
                "blob_sha": _blob_fingerprint(path, text),
                "size": 0 if text is None else len(text.encode("utf-8")),
            }
            if text is not None:
                texts[path] = text
        return cls(entries=entries, texts=texts)

    @property
    def paths(self) -> set[str]:
        return set(self.entries)

    def changed(self, other: "TreeSnapshot") -> list["PathChange"]:
        return diff_trees(self.entries, other.entries)


@dataclass(frozen=True)
class PathChange:
    status: str  # "A", "M" or "D"
    path: str
    old_blob: str | None = None
    new_blob: str | None = None


def diff_trees(
    previous: dict[str, dict[str, Any]], candidate: dict[str, dict[str, Any]]
) -> list[PathChange]:
    changes: list[PathChange] = []
    for path in sorted(set(previous) | set(candidate)):
        old = previous.get(path)
        new = candidate.get(path)
        if old is None:
            changes.append(PathChange("A", path, None, new["blob_sha"]))
        elif new is None:
            changes.append(PathChange("D", path, old["blob_sha"], None))
        elif old.get("blob_sha") != new.get("blob_sha"):
            changes.append(PathChange("M", path, old["blob_sha"], new["blob_sha"]))
    return changes


def _basename(path: str) -> str:
    return path.rsplit("/", 1)[-1].lower()


def _ext(path: str) -> str:
    base = _basename(path)
    return "." + base.rsplit(".", 1)[-1] if "." in base else ""


def _is_manifest(path: str) -> bool:
    base = _basename(path)
    return (
        base in MANIFEST_NAMES
        or (base.startswith("requirements") and base.endswith(".txt"))
        or base in {"package-lock.json", "yarn.lock", "pnpm-lock.yaml"}
    )


def _is_compose(path: str) -> bool:
    base = _basename(path)
    return (base.startswith("compose") or base.startswith("docker-compose")) and base.endswith(
        (".yml", ".yaml")
    )


def _is_docker(path: str) -> bool:
    return _basename(path) in {"dockerfile", "containerfile"} or path.endswith(".dockerfile")


def _is_deploy(path: str) -> bool:
    base = _basename(path)
    return (
        path.startswith(".github/workflows/")
        or base in DEPLOY_NAMES
        or path.startswith(".github/actions/")
    )


def _is_schema(path: str) -> bool:
    return bool(SCHEMA_PATH_RE.search(path)) or _basename(path) == "schema.sql"


def _top_level(path: str) -> str | None:
    parts = path.split("/")
    return parts[0] if len(parts) > 1 and parts[0] else None


def _top_dirs(entries: dict[str, dict[str, Any]]) -> set[str]:
    return {top for path in entries if (top := _top_level(path)) is not None}


def _repo_relative_url_target(importer: str, spec: str) -> str | None:
    return resolve_relative(importer, spec)


# ---------------------------------------------------------------------------
# Manifest parsing
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Dependency:
    name: str
    version: str | None
    phase: str
    path: str


def _parse_requirements(path: str, text: str) -> dict[str, Dependency]:
    phase = "dev" if re.search(r"(dev|test)", _basename(path)) else "runtime"
    out: dict[str, Dependency] = {}
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        match = re.match(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)\s*(?:\[[^\]]*\])?\s*(.*)$", line)
        if not match:
            continue
        name = match.group(1).lower().replace("_", "-")
        rest = match.group(2).strip()
        version = None
        pinned = re.search(r"==\s*([^\s,;]+)", rest)
        if pinned:
            version = pinned.group(1)
        out[name] = Dependency(name, version, phase, path)
    return out


def _parse_package_json(path: str, text: str) -> dict[str, Dependency]:
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    out: dict[str, Dependency] = {}
    for section, phase in (
        ("dependencies", "runtime"),
        ("peerDependencies", "runtime"),
        ("optionalDependencies", "runtime"),
        ("devDependencies", "dev"),
    ):
        for name, version in sorted((data.get(section) or {}).items()):
            key = str(name).lower()
            out[key] = Dependency(key, str(version), phase, path)
    return out


def _parse_pyproject(path: str, text: str) -> dict[str, Dependency]:
    try:
        import tomllib

        data = tomllib.loads(text)
    except Exception:
        return {}
    out: dict[str, Dependency] = {}
    project = data.get("project") or {}
    groups = [("runtime", project.get("dependencies") or [])]
    for extra in (project.get("optional-dependencies") or {}).values():
        groups.append(("runtime", extra or []))
    groups.append(("dev", (data.get("dependency-groups") or {}).get("dev") or []))
    groups.append(("build", (data.get("build-system") or {}).get("requires") or []))
    for phase, values in groups:
        for value in values:
            name = re.split(r"[=<>!~\s\[]", str(value), maxsplit=1)[0].lower().replace("_", "-")
            if not name:
                continue
            pinned = re.search(r"==\s*([^\s,;]+)", str(value))
            out[name] = Dependency(name, pinned.group(1) if pinned else None, phase, path)
    return out


def dependencies(snapshot: TreeSnapshot) -> dict[str, Dependency]:
    out: dict[str, Dependency] = {}
    for path, text in sorted(snapshot.texts.items()):
        base = _basename(path)
        if base.startswith("requirements") and base.endswith(".txt"):
            out.update(_parse_requirements(path, text))
        elif base == "package.json":
            out.update(_parse_package_json(path, text))
        elif base == "pyproject.toml":
            out.update(_parse_pyproject(path, text))
    return out


def _url_versions(snapshot: TreeSnapshot) -> dict[str, tuple[str, str]]:
    """Return ``provider slug -> (version, evidence path)`` from literal URLs."""
    out: dict[str, tuple[str, str]] = {}
    for path, text in sorted(snapshot.texts.items()):
        for url, _line in urls(text):
            refs = providers.url_providers(url)
            if not refs:
                continue
            ref = refs[0]
            version = ref.attributes.get("version")
            if version:
                out[ref.slug] = (str(version), path)
    return out


# ---------------------------------------------------------------------------
# Feature extraction used by hard triggers and the soft score
# ---------------------------------------------------------------------------


ACCESS_MARKERS = (
    "fetch(",
    "fetchImpl(",
    "EventSource(",
    "importScripts(",
    "script.src",
    "XMLHttpRequest",
    "import(",
)


def _external_access_hosts(snapshot: TreeSnapshot) -> dict[str, list[str]]:
    """Hosts used by runtime access calls, not hosts merely present as data.

    A file only contributes when it contains a runtime access marker.  This is
    intentionally conservative: seed data and documentation may contain URLs
    that are not API calls, and treating them as providers would create phantom
    external dependencies.
    """
    out: dict[str, list[str]] = {}
    for path, text in sorted(snapshot.texts.items()):
        if not _ext(path) in SOURCE_SUFFIXES:
            continue
        if not any(marker in text for marker in ACCESS_MARKERS):
            continue
        for url, _line in urls(text):
            try:
                host = (urlparse(url).hostname or "").lower()
            except ValueError:
                continue
            if not host or host in LOCAL_HOSTS:
                continue
            out.setdefault(host, []).append(path)
    return out


def _model_identifiers(snapshot: TreeSnapshot) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for path, text in sorted(snapshot.texts.items()):
        for model_id, _line in model_ids(text):
            out.setdefault(model_id, []).append(path)
    return out


def _primitive_locations(snapshot: TreeSnapshot) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for label, needles in PRIMITIVE_PATTERNS.items():
        for path, text in sorted(snapshot.texts.items()):
            if any(needle in text for needle in needles):
                found.setdefault(label, []).append(path)
        # A ``.wasm`` blob is itself evidence for the WASM primitive.
        if label == "wasm":
            for path in sorted(snapshot.entries):
                if path.endswith(".wasm"):
                    found.setdefault(label, []).append(path)
    return {key: sorted(set(value)) for key, value in sorted(found.items())}


def _boundary_locations(snapshot: TreeSnapshot) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for label, patterns in BOUNDARY_PATTERNS.items():
        for path, text in sorted(snapshot.texts.items()):
            if any(re.search(pattern, text) for pattern in patterns):
                found.setdefault(label, []).append(path)
    for path in sorted(snapshot.entries):
        if _ext(path) in {".db", ".sqlite", ".sqlite3"}:
            found.setdefault("persistent store artifact", []).append(path)
    return {key: sorted(set(value)) for key, value in sorted(found.items())}


def _entrypoint_signature(snapshot: TreeSnapshot) -> dict[str, list[str]]:
    """Entrypoints and the direct imports of HTML module entrypoints.

    The import list is included because the module entrypoint's *startup
    surface* is what matters; a changed import in ``app.js`` changes what the
    page starts, even when the ``<script src>`` path is unchanged.
    """
    out: dict[str, list[str]] = {}
    for path, text in sorted(snapshot.texts.items()):
        base = _basename(path)
        if base in {"dockerfile", "containerfile"}:
            for match in DOCKER_ENTRY_RE.finditer(text):
                out.setdefault(path, []).append(f"{match.group(1).upper()} {match.group(2).strip()}")
        elif base == "pyproject.toml":
            try:
                import tomllib

                data = tomllib.loads(text)
            except Exception:
                data = {}
            for name, value in sorted(((data.get("project") or {}).get("scripts") or {}).items()):
                out.setdefault(path, []).append(f"script {name}={value}")
        elif base == "package.json":
            try:
                data = json.loads(text)
            except ValueError:
                data = {}
            for name, value in sorted((data.get("bin") or {}).items()):
                out.setdefault(path, []).append(f"bin {name}={value}")
        elif base == "index.html":
            for match in HTML_MODULE_RE.finditer(text):
                out.setdefault(path, []).append(f"module {match.group(1)}")
                target = resolve_asset(path, match.group(1))
                if target and target in snapshot.texts:
                    for spec in JS_IMPORT_RE.findall(snapshot.texts[target]):
                        out.setdefault(path, []).append(f"module-import {target} {spec}")
    return {path: sorted(set(values)) for path, values in sorted(out.items())}


def _config_path(path: str) -> bool:
    base = _basename(path)
    return (
        base in {".env", ".env.example"}
        or base.startswith("config.")
        or "/config/" in path
    ) and not _is_deploy(path) and not _is_docker(path)


# ---------------------------------------------------------------------------
# Hard triggers
# ---------------------------------------------------------------------------


def _reason(path: str, detail: str) -> str:
    return f"{path}: {detail}"


def detect_hard(previous: TreeSnapshot, candidate: TreeSnapshot) -> dict[str, Any]:
    """Return hard triggers with evidence for a (previous, candidate) pair."""
    detail: dict[str, list[str]] = {}
    hard: list[str] = []
    attribute_changes: list[dict[str, Any]] = []

    def record(trigger: str, items: Iterable[str]) -> None:
        values = sorted(set(items))
        if values:
            if trigger not in hard:
                hard.append(trigger)
            detail.setdefault(trigger, []).extend(values)
            detail[trigger] = sorted(set(detail[trigger]))

    changes = diff_trees(previous.entries, candidate.entries)
    changed_paths = {change.path for change in changes}

    # H1 manifest add/remove and dependency-set add/remove.
    manifest_changes = [change for change in changes if _is_manifest(change.path)]
    prev_deps = dependencies(previous)
    cand_deps = dependencies(candidate)
    dep_added = sorted(set(cand_deps) - set(prev_deps))
    dep_removed = sorted(set(prev_deps) - set(cand_deps))
    if any(change.status in {"A", "D"} for change in manifest_changes) or dep_added or dep_removed:
        evidence: list[str] = []
        for change in manifest_changes:
            evidence.append(_reason(change.path, f"manifest {change.status}"))
        for name in dep_added:
            evidence.append(_reason(cand_deps[name].path, f"dependency added {name}"))
        for name in dep_removed:
            evidence.append(_reason(prev_deps[name].path, f"dependency removed {name}"))
        record("H1", evidence)

    # H2 new/removed top-level runtime root.
    prev_tops = _top_dirs(previous.entries)
    cand_tops = _top_dirs(candidate.entries)
    root_evidence: list[str] = []
    for top in sorted(prev_tops ^ cand_tops):
        lowered = top.lower()
        is_runtime = lowered in RUNTIME_ROOT_LEXICON or lowered.startswith("poc-")
        if not is_runtime:
            files = [path for path in candidate.paths | previous.paths if _top_level(path) == top]
            is_runtime = any(
                _basename(path) in {"index.html", "main.py", "app.py", "__main__.py", "worker.js"}
                or _is_manifest(path)
                for path in files
            )
        if is_runtime:
            status = "new" if top in cand_tops else "removed"
            root_evidence.append(_reason(f"{top}/", f"{status} top-level runtime root"))
    record("H2", root_evidence)

    # H3 Docker / compose.
    record(
        "H3",
        [
            _reason(change.path, f"docker/compose {change.status}")
            for change in changes
            if _is_docker(change.path) or _is_compose(change.path)
        ],
    )

    # H4 CI / deployment surface.
    record(
        "H4",
        [
            _reason(change.path, f"deploy config {change.status}")
            for change in changes
            if _is_deploy(change.path)
        ],
    )

    # H5 new external host / API.
    prev_hosts = _external_access_hosts(previous)
    cand_hosts = _external_access_hosts(candidate)
    record(
        "H5",
        [
            _reason(path, f"new external host {host}")
            for host in sorted(set(cand_hosts) - set(prev_hosts))
            for path in cand_hosts[host]
        ],
    )

    # H6 new model / API identifier.
    prev_models = _model_identifiers(previous)
    cand_models = _model_identifiers(candidate)
    record(
        "H6",
        [
            _reason(path, f"new model identifier {model_key}")
            for model_key in sorted(set(cand_models) - set(prev_models))
            for path in cand_models[model_key]
        ],
    )

    # H7 new data store or process boundary.
    prev_boundaries = _boundary_locations(previous)
    cand_boundaries = _boundary_locations(candidate)
    boundary_evidence: list[str] = []
    for label in sorted(set(cand_boundaries) - set(prev_boundaries)):
        for path in cand_boundaries[label]:
            boundary_evidence.append(_reason(path, f"new {label}"))
    record("H7", boundary_evidence)

    # H8 schema migration.
    record(
        "H8",
        [
            _reason(change.path, f"schema/migration {change.status}")
            for change in changes
            if _is_schema(change.path)
        ],
    )

    # H9 entrypoint change.
    prev_entry = _entrypoint_signature(previous)
    cand_entry = _entrypoint_signature(candidate)
    entry_evidence: list[str] = []
    for path in sorted(set(prev_entry) | set(cand_entry)):
        before = set(prev_entry.get(path, []))
        after = set(cand_entry.get(path, []))
        if before != after:
            for value in sorted(after - before):
                entry_evidence.append(_reason(path, f"entrypoint added {value}"))
            for value in sorted(before - after):
                entry_evidence.append(_reason(path, f"entrypoint removed {value}"))
    record("H9", entry_evidence)

    # H10 new runtime primitive.
    prev_primitives = _primitive_locations(previous)
    cand_primitives = _primitive_locations(candidate)
    primitive_evidence: list[str] = []
    for label in sorted(set(cand_primitives) - set(prev_primitives)):
        for path in cand_primitives[label]:
            primitive_evidence.append(_reason(path, f"new runtime primitive {label}"))
    record("H10", primitive_evidence)

    # H11 dependency crosses runtime/dev.
    prev_runtime = {name for name, dep in prev_deps.items() if dep.phase == "runtime"}
    prev_dev = {name for name, dep in prev_deps.items() if dep.phase == "dev"}
    cand_runtime = {name for name, dep in cand_deps.items() if dep.phase == "runtime"}
    cand_dev = {name for name, dep in cand_deps.items() if dep.phase == "dev"}
    crossings = sorted(
        (prev_dev - prev_runtime) & cand_runtime
        | (prev_runtime - prev_dev) & cand_dev
    )
    record(
        "H11",
        [
            _reason(cand_deps.get(name, prev_deps[name]).path, f"dependency crosses runtime/dev {name}")
            for name in crossings
        ],
    )

    # H12 provider version change (manifest pins and literal CDN/package URLs).
    prev_versions: dict[str, tuple[str, str]] = {
        name: (dep.version, dep.path)
        for name, dep in prev_deps.items()
        if dep.version
    }
    cand_versions: dict[str, tuple[str, str]] = {
        name: (dep.version, dep.path)
        for name, dep in cand_deps.items()
        if dep.version
    }
    prev_versions.update(_url_versions(previous))
    cand_versions.update(_url_versions(candidate))
    version_evidence: list[str] = []
    for name in sorted(set(prev_versions) & set(cand_versions)):
        old, old_path = prev_versions[name]
        new, new_path = cand_versions[name]
        if old != new:
            version_evidence.append(
                _reason(new_path, f"provider version changed {name} {old} -> {new}")
            )
            attribute_changes.append(
                {
                    "key": f"provider/{name}",
                    "attribute": "version",
                    "from": old,
                    "to": new,
                    "evidence": [new_path],
                }
            )
    record("H12", version_evidence)

    version_only = bool(hard) and set(hard) == {"H12"}
    return {
        "hard": sorted(hard),
        "detail": {key: sorted(set(values)) for key, values in sorted(detail.items())},
        "attribute_changes": sorted(
            attribute_changes, key=lambda item: (item["key"], item["from"], item["to"])
        ),
        "version_only": version_only,
    }


# ---------------------------------------------------------------------------
# Soft score
# ---------------------------------------------------------------------------


def _arch_relevant_entries(snapshot: TreeSnapshot, *, include_dev: bool, include_docs: bool) -> list[dict[str, Any]]:
    out = []
    for path in sorted(snapshot.entries):
        path_class = repo.classify_path(path)
        if repo.is_excluded(path_class, include_dev=include_dev, include_docs=include_docs):
            continue
        out.append(snapshot.entries[path])
    return out


def content_fingerprint(
    snapshot: TreeSnapshot, *, include_dev: bool = False, include_docs: bool = False
) -> str:
    return model.fingerprint(
        model.EXTRACTOR_VERSION,
        RULESET_HASH,
        _arch_relevant_entries(snapshot, include_dev=include_dev, include_docs=include_docs),
    )


def _import_graph(snapshot: TreeSnapshot) -> dict[str, set[str]]:
    graph: dict[str, set[str]] = {path: set() for path in snapshot.texts}
    for path, text in sorted(snapshot.texts.items()):
        suffix = _ext(path)
        if suffix in {".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"}:
            for spec in JS_IMPORT_RE.findall(text):
                target = _repo_relative_url_target(path, spec)
                if target and target in snapshot.entries:
                    graph[path].add(target)
        elif suffix == ".py":
            for match in re.finditer(r"^\s*from\s+([\w.]+)\s+import\b|^\s*import\s+([\w.]+)", text, re.M):
                module = (match.group(1) or match.group(2) or "").replace(".", "/")
                for candidate in (module + ".py", module + "/__init__.py"):
                    if candidate in snapshot.entries:
                        graph[path].add(candidate)
                        break
    return graph


def _entrypoint_files(snapshot: TreeSnapshot) -> set[str]:
    entry: set[str] = set()
    for path, text in sorted(snapshot.texts.items()):
        base = _basename(path)
        if base in {"app.py", "main.py", "__main__.py", "worker.js"}:
            entry.add(path)
        elif base == "index.html":
            for match in HTML_MODULE_RE.finditer(text):
                target = resolve_asset(path, match.group(1))
                if target and target in snapshot.entries:
                    entry.add(target)
    return entry


def _import_distance_fraction(previous: TreeSnapshot, candidate: TreeSnapshot) -> float:
    changed_source = [
        path
        for path in sorted(candidate.texts)
        if (
            path not in previous.entries
            or previous.entries[path].get("blob_sha") != candidate.entries[path].get("blob_sha")
        )
        and _ext(path) in SOURCE_SUFFIXES
    ]
    if not changed_source:
        return 0.0
    graph = _import_graph(candidate)
    adjacency: dict[str, set[str]] = {path: set() for path in graph}
    for src, targets in graph.items():
        for dst in targets:
            adjacency.setdefault(dst, set()).add(src)
            adjacency.setdefault(src, set()).add(dst)
    entry = _entrypoint_files(candidate)
    distances: dict[str, int] = {path: 0 for path in entry}
    frontier = set(entry)
    for depth in range(1, 3):
        next_frontier: set[str] = set()
        for node in frontier:
            for neighbor in adjacency.get(node, ()):
                if neighbor not in distances:
                    distances[neighbor] = depth
                    next_frontier.add(neighbor)
        frontier = next_frontier
    near = sum(1 for path in changed_source if distances.get(path, 99) <= 2)
    return near / len(changed_source)


def soft_score(previous: TreeSnapshot, candidate: TreeSnapshot) -> dict[str, Any]:
    prev_deps = dependencies(previous)
    cand_deps = dependencies(candidate)
    dep_delta = (
        len(set(cand_deps) ^ set(prev_deps))
        + sum(
            1
            for name in set(cand_deps) & set(prev_deps)
            if prev_deps[name].version != cand_deps[name].version
        )
    ) / max(1, len(prev_deps))

    prev_relevant = _arch_relevant_entries(previous, include_dev=False, include_docs=False)
    cand_relevant = _arch_relevant_entries(candidate, include_dev=False, include_docs=False)
    prev_paths = {entry["path"] for entry in prev_relevant}
    cand_paths = {entry["path"] for entry in cand_relevant}
    prev_blobs = {entry["path"]: entry["blob_sha"] for entry in prev_relevant}
    cand_blobs = {entry["path"]: entry["blob_sha"] for entry in cand_relevant}
    changed_relevant = {
        path
        for path in prev_paths | cand_paths
        if prev_blobs.get(path) != cand_blobs.get(path)
    }
    tree_churn = len(changed_relevant) / max(1, len(prev_relevant))

    import_distance = _import_distance_fraction(previous, candidate)

    prev_hosts = set(_external_access_hosts(previous))
    cand_hosts = set(_external_access_hosts(candidate))
    prev_models = set(_model_identifiers(previous))
    cand_models = set(_model_identifiers(candidate))
    external = min(1.0, (len(prev_hosts ^ cand_hosts) + len(prev_models ^ cand_models)) / 3.0)

    entrypoint_change = 1.0 if _entrypoint_signature(previous) != _entrypoint_signature(candidate) else 0.0
    config_change = 1.0 if any(_config_path(change.path) for change in diff_trees(previous.entries, candidate.entries)) else 0.0

    components = {
        "dependency_delta": round(min(1.0, dep_delta), 6),
        "import_distance": round(min(1.0, import_distance), 6),
        "tree_churn": round(min(1.0, tree_churn), 6),
        "external_surface": round(external, 6),
        "entrypoint_change": round(entrypoint_change, 6),
        "config_churn": round(config_change, 6),
    }
    score = sum(SOFT_WEIGHTS[key] * components[key] for key in SOFT_WEIGHTS)
    return {
        "score": round(score, 6),
        "threshold": SOFT_THRESHOLD,
        "components": components,
        "weights": dict(SOFT_WEIGHTS),
    }


# ---------------------------------------------------------------------------
# Decision
# ---------------------------------------------------------------------------


@dataclass
class Decision:
    action: str  # root | extract | adopt | attribute_change | skip
    kind: str
    reasons: dict[str, Any]
    soft: dict[str, Any] | None
    fingerprint: str
    reused_from: str | None = None
    note: str = ""


def decide(
    previous: TreeSnapshot | None,
    candidate: TreeSnapshot,
    *,
    previous_fingerprint: str | None = None,
    include_dev: bool = False,
    include_docs: bool = False,
    threshold: float = SOFT_THRESHOLD,
) -> Decision:
    """Pure trigger/reuse decision for one commit transition."""
    fingerprint = content_fingerprint(candidate, include_dev=include_dev, include_docs=include_docs)
    if previous is None:
        return Decision(
            action="root",
            kind="root",
            reasons={"hard": [], "detail": {"root": ["initial commit evaluated as root"]}, "attribute_changes": [], "version_only": False},
            soft=None,
            fingerprint=fingerprint,
        )

    triggers = detect_hard(previous, candidate)
    soft = None
    if triggers["version_only"]:
        return Decision(
            action="attribute_change",
            kind="attribute_change",
            reasons=triggers,
            soft=None,
            fingerprint=fingerprint,
            note="provider version-only change recorded without recompiling the graph",
        )

    if triggers["hard"]:
        if fingerprint == previous_fingerprint:
            return Decision(
                action="adopt",
                kind="reused",
                reasons=triggers,
                soft=None,
                fingerprint=fingerprint,
                note="hard trigger but architecture-content fingerprint unchanged",
            )
        return Decision(action="extract", kind="hard", reasons=triggers, soft=None, fingerprint=fingerprint)

    if fingerprint == previous_fingerprint:
        return Decision(
            action="skip",
            kind="no_op",
            reasons=triggers,
            soft=None,
            fingerprint=fingerprint,
            note="no architecture-relevant file changed",
        )

    soft = soft_score(previous, candidate)
    if soft["score"] >= threshold:
        return Decision(action="extract", kind="soft", reasons=triggers, soft=soft, fingerprint=fingerprint)
    return Decision(
        action="skip",
        kind="deferred",
        reasons=triggers,
        soft=soft,
        fingerprint=fingerprint,
        note="soft score below threshold; cumulative diff rechecked on the next commit",
    )


# ---------------------------------------------------------------------------
# Snapshot cache
# ---------------------------------------------------------------------------


def structural_sha256(payload: dict[str, Any]) -> str:
    """Hash nodes/edges without evidence so commit re-attribution is invisible."""
    value = {
        "nodes": [
            {key: item for key, item in node.items() if key != "evidence"}
            for node in payload.get("nodes", [])
        ],
        "edges": [
            {key: item for key, item in edge.items() if key != "evidence"}
            for edge in payload.get("edges", [])
        ],
    }
    return "sha256:" + hashlib.sha256(model.canonical_json(value).encode("utf-8")).hexdigest()


def _safe(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", value).strip("-")


class SnapshotCache:
    """On-disk cache keyed by ``(commit, extractor_version, ruleset_hash)``."""

    def __init__(self, root: str | Path | None):
        self.root = Path(root) if root is not None else None

    def _path(self, repo_key: str, sha: str) -> Path | None:
        if self.root is None:
            return None
        version = _safe(model.EXTRACTOR_VERSION)
        ruleset = _safe(RULESET_HASH.replace("sha256:", ""))[:16]
        return self.root / _safe(repo_key.replace("/", "__")) / f"{sha}--{version}--{ruleset}.json"

    def load(self, repo_key: str, sha: str) -> tuple[dict[str, Any], str | None] | None:
        path = self._path(repo_key, sha)
        if path is None or not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if (
            data.get("cache_schema") != CACHE_SCHEMA
            or data.get("commit") != sha
            or data.get("extractor_version") != model.EXTRACTOR_VERSION
            or data.get("ruleset_hash") != RULESET_HASH
        ):
            return None
        return data["payload"], data.get("reused_from")

    def store(self, repo_key: str, sha: str, payload: dict[str, Any], reused_from: str | None) -> None:
        path = self._path(repo_key, sha)
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "cache_schema": CACHE_SCHEMA,
            "repo": repo_key,
            "commit": sha,
            "extractor_version": model.EXTRACTOR_VERSION,
            "ruleset_hash": RULESET_HASH,
            "reused_from": reused_from,
            "payload": payload,
        }
        path.write_text(model.dumps(data), encoding="utf-8")


# ---------------------------------------------------------------------------
# Anchor index
# ---------------------------------------------------------------------------


def commits_between(repo_dir: str | Path, first: str, last: str) -> list[str]:
    """Return commits from ``first`` to ``last`` inclusive, oldest first."""
    from .. import gitio

    first_sha = repo.resolve_sha(Path(repo_dir), first)
    last_sha = repo.resolve_sha(Path(repo_dir), last)
    out = gitio._git(Path(repo_dir), "rev-list", "--reverse", last_sha).stdout.splitlines()
    shas = [line.strip() for line in out if line.strip()]
    if first_sha not in shas:
        raise ValueError(f"{first_sha[:12]} is not an ancestor of {last_sha[:12]}")
    return shas[shas.index(first_sha) :]


def _anchor_entry(
    *,
    index: int | None,
    commit: dict[str, Any],
    kind: str,
    reasons: dict[str, Any],
    soft: dict[str, Any] | None,
    payload: dict[str, Any],
    fingerprint: str,
    reused_from: str | None,
    recompiled: bool,
    note: str = "",
) -> dict[str, Any]:
    stats = payload.get("stats", {})
    return {
        "index": f"A{index}" if index is not None else None,
        "commit": commit["sha"],
        "short": commit["sha"][:7],
        "ts": commit["ts"],
        "time": commit["time"],
        "subject": commit["subject"],
        "kind": kind,
        "hard": reasons.get("hard", []),
        "reasons": [
            {"trigger": trigger, "evidence": reasons.get("detail", {}).get(trigger, [])}
            for trigger in reasons.get("hard", [])
        ],
        "attribute_changes": reasons.get("attribute_changes", []),
        "soft": soft,
        "soft_score": soft["score"] if soft else None,
        "graph_sha256": payload.get("graph_sha256"),
        "structural_sha256": structural_sha256(payload),
        "content_fingerprint": fingerprint,
        "reused_from": reused_from,
        "recompiled": recompiled,
        "node_count": stats.get("node_count", 0),
        "edge_count": stats.get("edge_count", 0),
        "note": note,
    }


def detect_anchors(
    repo_dir: str | Path,
    first: str,
    last: str,
    *,
    cache_dir: str | Path | None = "build/arch-cache",
    include_dev: bool = False,
    include_docs: bool = False,
    threshold: float = SOFT_THRESHOLD,
    extract: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Evaluate every commit in ``[first, last]`` and build the anchor index."""
    repo_dir = Path(repo_dir)
    repo_info = repo.repo_key(repo_dir)
    cache = SnapshotCache(cache_dir)
    extract_fn = extract or scan.build_graph

    shas = commits_between(repo_dir, first, last)
    anchors: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    attribute_changes: list[dict[str, Any]] = []

    previous_view: TreeSnapshot | None = None
    previous_fingerprint: str | None = None
    previous_payload: dict[str, Any] | None = None
    previous_commit_sha: str | None = None

    for position, sha in enumerate(shas):
        commit = repo.commit_meta(repo_dir, sha)
        view = TreeSnapshot.build(repo_dir, sha)

        if position == 0:
            cached = cache.load(repo_info["key"], sha)
            if cached is not None:
                payload = cached[0]
            else:
                payload = extract_fn(repo_dir, sha, include_dev=include_dev, include_docs=include_docs)
                cache.store(repo_info["key"], sha, payload, None)
            decision = decide(
                None,
                view,
                previous_fingerprint=None,
                include_dev=include_dev,
                include_docs=include_docs,
                threshold=threshold,
            )
            anchors.append(
                _anchor_entry(
                    index=len(anchors),
                    commit=commit,
                    kind="root",
                    reasons=decision.reasons,
                    soft=None,
                    payload=payload,
                    fingerprint=decision.fingerprint,
                    reused_from=None,
                    recompiled=True,
                )
            )
            previous_view = view
            previous_fingerprint = decision.fingerprint
            previous_payload = payload
            previous_commit_sha = sha
            continue

        decision = decide(
            previous_view,
            view,
            previous_fingerprint=previous_fingerprint,
            include_dev=include_dev,
            include_docs=include_docs,
            threshold=threshold,
        )

        if decision.action == "attribute_change":
            for change in decision.reasons.get("attribute_changes", []):
                attribute_changes.append(
                    {
                        "commit": commit["sha"],
                        "short": commit["sha"][:7],
                        "ts": commit["ts"],
                        "time": commit["time"],
                        "subject": commit["subject"],
                        "reasons": [
                            {"trigger": trigger, "evidence": evidence}
                            for trigger, evidence in sorted(decision.reasons.get("detail", {}).items())
                        ],
                        "reused_from": previous_commit_sha,
                        "content_fingerprint": decision.fingerprint,
                        "graph_sha256": previous_payload.get("graph_sha256") if previous_payload else None,
                        **change,
                    }
                )
            previous_view = view
            previous_fingerprint = decision.fingerprint
            continue

        if decision.action == "skip":
            entry = {
                "commit": commit["sha"],
                "short": commit["sha"][:7],
                "ts": commit["ts"],
                "time": commit["time"],
                "subject": commit["subject"],
                "kind": decision.kind,
                "reasons": [
                    {"trigger": trigger, "evidence": evidence}
                    for trigger, evidence in sorted(decision.reasons.get("detail", {}).items())
                ],
                "soft": decision.soft,
                "content_fingerprint": decision.fingerprint,
                "reused_from": previous_commit_sha,
                "note": decision.note,
            }
            skipped.append(entry)
            if decision.kind == "no_op":
                previous_view = view
                previous_fingerprint = decision.fingerprint
            continue

        # action is extract or adopt.
        reused_from: str | None = None
        recompiled = decision.action == "extract"
        payload: dict[str, Any]
        if decision.action == "adopt":
            payload = previous_payload  # type: ignore[assignment]
            reused_from = previous_commit_sha
        else:
            cached = cache.load(repo_info["key"], sha)
            if cached is not None:
                payload = cached[0]
                reused_from = cached[1]
            else:
                payload = extract_fn(repo_dir, sha, include_dev=include_dev, include_docs=include_docs)
            if previous_payload is not None and structural_sha256(payload) == structural_sha256(previous_payload):
                payload = previous_payload
                reused_from = previous_commit_sha
                recompiled = False
        cache.store(repo_info["key"], sha, payload, reused_from)

        anchors.append(
            _anchor_entry(
                index=len(anchors),
                commit=commit,
                kind="reused" if reused_from else decision.kind,
                reasons=decision.reasons,
                soft=decision.soft,
                payload=payload,
                fingerprint=decision.fingerprint,
                reused_from=reused_from,
                recompiled=recompiled,
                note=decision.note,
            )
        )
        previous_view = view
        previous_fingerprint = decision.fingerprint
        previous_payload = payload
        previous_commit_sha = sha

    result = {
        "arch_schema": model.ARCH_SCHEMA,
        "extractor_version": model.EXTRACTOR_VERSION,
        "ruleset_hash": RULESET_HASH,
        "repo": repo_info,
        "range": {
            "first_commit": shas[0],
            "last_commit": shas[-1],
            "commits_evaluated": len(shas),
        },
        "soft_threshold": threshold,
        "anchors": anchors,
        "attribute_changes": attribute_changes,
        "skipped": skipped,
    }
    return result


# ---------------------------------------------------------------------------
# Timeline rendering
# ---------------------------------------------------------------------------


def render_timeline(index: dict[str, Any]) -> str:
    lines: list[str] = []
    repo = index["repo"]
    rng = index["range"]
    lines.append(f"# {repo['key']} architecture timeline")
    lines.append("")
    lines.append(
        f"Range `{rng['first_commit'][:7]}` → `{rng['last_commit'][:7]}`, "
        f"{rng['commits_evaluated']} commits evaluated, "
        f"{len(index['anchors'])} anchor snapshots, "
        f"{len(index['attribute_changes'])} attribute-only change(s), "
        f"{len(index['skipped'])} skipped commit(s)."
    )
    lines.append("")
    lines.append(f"Soft threshold: `{index['soft_threshold']}`. Extractor: `{index['extractor_version']}`.")
    lines.append("")
    lines.append("## Anchors")
    lines.append("")
    lines.append("| # | Commit | Date | Kind | Hard | Soft | Nodes | Edges | Reused from | Subject |")
    lines.append("|---|---|---|---|---|---:|---:|---:|---|---|")
    for anchor in index["anchors"]:
        hard = ", ".join(anchor["hard"]) or "—"
        soft = f"{anchor['soft_score']:.3f}" if anchor["soft_score"] is not None else "—"
        reused = anchor["reused_from"][:7] if anchor["reused_from"] else "—"
        lines.append(
            f"| {anchor['index']} | `{anchor['short']}` | {anchor['time'][:10]} | "
            f"{anchor['kind']} | {hard} | {soft} | {anchor['node_count']} | "
            f"{anchor['edge_count']} | {reused} | {anchor['subject']} |"
        )
    lines.append("")

    lines.append("## Reasons")
    lines.append("")
    for anchor in index["anchors"]:
        lines.append(f"### {anchor['index']} `{anchor['short']}` — {anchor['subject']}")
        lines.append("")
        if anchor["kind"] == "root":
            lines.append("- `root`: initial commit evaluated as the baseline.")
        for reason in anchor["reasons"]:
            evidence = reason["evidence"]
            lines.append(f"- `{reason['trigger']}` ({len(evidence)} evidence row(s))")
            for item in evidence[:8]:
                lines.append(f"  - `{item}`")
            if len(evidence) > 8:
                lines.append(f"  - … {len(evidence) - 8} more")
        if anchor["soft"] is not None:
            components = ", ".join(
                f"{key}={value:.3f}" for key, value in anchor["soft"]["components"].items()
            )
            lines.append(
                f"- soft score `{anchor['soft']['score']:.3f}` "
                f"(threshold {anchor['soft']['threshold']}): {components}"
            )
        if anchor["reused_from"]:
            lines.append(
                f"- reused `{anchor['reused_from'][:7]}`; graph `{anchor['graph_sha256']}`"
            )
        if anchor["note"]:
            lines.append(f"- note: {anchor['note']}")
        lines.append("")

    if index["attribute_changes"]:
        lines.append("## Attribute-only changes (not anchors)")
        lines.append("")
        lines.append("| Commit | Date | Change | From | To | Reused graph | Subject |")
        lines.append("|---|---|---|---|---|---|---|")
        for change in index["attribute_changes"]:
            lines.append(
                f"| `{change['short']}` | {change['time'][:10]} | `{change['key']}` | "
                f"`{change['from']}` | `{change['to']}` | "
                f"`{(change['reused_from'] or '')[:7]}` | {change['subject']} |"
            )
        lines.append("")

    if index["skipped"]:
        lines.append("## Skipped commits")
        lines.append("")
        lines.append("| Commit | Date | Kind | Soft | Reused from | Subject |")
        lines.append("|---|---|---|---:|---|---|")
        for item in index["skipped"]:
            soft = f"{item['soft']['score']:.3f}" if item.get("soft") else "—"
            lines.append(
                f"| `{item['short']}` | {item['time'][:10]} | {item['kind']} | {soft} | "
                f"`{(item['reused_from'] or '')[:7]}` | {item['subject']} |"
            )
        lines.append("")

    lines.append("## Notes")
    lines.append("")
    lines.append(
        "- Anchor numbers are sequential detector output, not fixed labels from "
        "any prose case study. Use the commit column, not `A<n>`, to cross-reference."
    )
    lines.append(
        "- A hard trigger always records a snapshot. If the architecture-content "
        "fingerprint or structural graph is unchanged, the payload is adopted and "
        "`reused_from` names the earlier anchor."
    )
    lines.append(
        "- Provider version-only changes are recorded in the attribute table above "
        "and never create a new anchor."
    )
    lines.append(
        "- A snapshot beyond a minimal provider/runtime set is still a legitimate "
        "hard-trigger anchor (`H3`/`H4`/`H7`/`H9`/`H10`); suppressing it would make "
        "the deployment, store, or primitive change unrecorded."
    )
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def index_json(index: dict[str, Any]) -> str:
    return model.dumps(index)
