"""JavaScript / TypeScript rules.

All rules are static: literals are read, expressions are not evaluated.  A
dynamic reference that cannot be resolved becomes an ``unresolved`` node with a
reason rather than a guessed provider.
"""

from __future__ import annotations

import json
import re

from ..model import EdgeSpec, Fact, NodeSpec
from ..providers import provider_for_model, provider_for_package, url_providers
from .base import line_of, nkey, rule
from .js_utils import component_for_asset, literal_strings, model_ids, resolve_asset, urls

JS_GLOBS = ["**/*.js", "**/*.mjs", "**/*.cjs", "**/*.jsx", "**/*.ts", "**/*.tsx"]

_IMPORT_RE = re.compile(
    r"""(?:^|[;\n])\s*import\s+(?:[^'";]*?\s+from\s+)?['"]([^'"]+)['"]""",
    re.M,
)
_EXPORT_FROM_RE = re.compile(
    r"""\bexport\s+(?:\*|\{[^}]*\})\s+from\s+['"]([^'"]+)['"]""",
    re.M,
)
_DYNAMIC_IMPORT_LITERAL_RE = re.compile(r"""\bimport\s*\(\s*(['"])([^'"]+)\1\s*\)""")
_DYNAMIC_IMPORT_RE = re.compile(r"\bimport\s*\(")


def _provider_node(ref, *, phase: str, status: str = "observed", extra: dict | None = None, confidence: float | None = None) -> NodeSpec:
    attrs = dict(ref.attributes)
    if extra:
        attrs.update(extra)
    return NodeSpec(
        kind="provider",
        slug=ref.slug,
        label=ref.label,
        party="third",
        phase=phase,
        status=status,
        confidence=confidence,
        attributes=attrs,
    )


@rule(id="js.import", globs=JS_GLOBS, emits=["imports"], phase="runtime", confidence=0.95)
def js_import(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    out: list[Fact] = []
    src = ctx.component(path)
    for regex in (_IMPORT_RE, _EXPORT_FROM_RE):
        for match in regex.finditer(text):
            spec = match.group(1)
            if spec.startswith(("http://", "https://")):
                continue
            out.append(
                Fact(
                    line=line_of(text, match.start()),
                    edge=EdgeSpec(src=src, type="imports", dst=spec, dst_mode="js_import"),
                )
            )
    return out


@rule(id="js.dynamic_import", globs=JS_GLOBS, emits=["imports"], phase="runtime", confidence=0.90)
def js_dynamic_import(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    out: list[Fact] = []
    src = ctx.component(path)
    for match in _DYNAMIC_IMPORT_LITERAL_RE.finditer(text):
        spec = match.group(2)
        if spec.startswith(("http://", "https://")):
            continue
        out.append(
            Fact(
                line=line_of(text, match.start()),
                edge=EdgeSpec(src=src, type="imports", dst=spec, dst_mode="js_import"),
            )
        )
    return out


@rule(id="js.dynamic_import_url", globs=JS_GLOBS, emits=["imports", "fetches", "provider"], phase="runtime", confidence=0.95)
def js_dynamic_import_url(ctx, path: str, text: str | None) -> list[Fact]:
    if not text or not _DYNAMIC_IMPORT_RE.search(text):
        return []
    out: list[Fact] = []
    src = ctx.component(path)
    for url, line in urls(text):
        refs = url_providers(url)
        for index, ref in enumerate(refs):
            out.append(Fact(line=line, node=_provider_node(ref, phase="runtime")))
            edge_type = "imports" if index == 0 else "fetches"
            out.append(
                Fact(
                    line=line,
                    edge=EdgeSpec(
                        src=src,
                        type=edge_type,
                        dst=nkey("provider", ref.slug),
                        attributes=dict(ref.attributes),
                    ),
                )
            )
    return out


@rule(id="js.worker_spawn", globs=JS_GLOBS, emits=["spawns_worker", "runtime"], phase="runtime", confidence=0.90)
def js_worker_spawn(ctx, path: str, text: str | None) -> list[Fact]:
    if not text or not re.search(r"\bnew\s+Worker\s*\(", text):
        return []
    line = line_of(text, text.index("new"))
    src = ctx.component(path)
    return [
        Fact(
            line=line,
            node=NodeSpec("runtime", "web-worker", "Web Worker", party="first", phase="runtime"),
        ),
        Fact(
            line=line,
            edge=EdgeSpec(src=src, type="spawns_worker", dst=nkey("runtime", "web-worker")),
        ),
    ]


@rule(id="js.worker_rpc", globs=JS_GLOBS, emits=["worker_rpc"], phase="runtime", confidence=0.85)
def js_worker_rpc(ctx, path: str, text: str | None) -> list[Fact]:
    if not text or "postMessage" not in text:
        return []
    target: str | None = None
    match = re.search(r"""new\s+URL\s*\(\s*['"]([^'"]*worker[^'"]*)['"]\s*,\s*import\.meta\.url\s*\)""", text)
    if match:
        target = component_for_asset(ctx, path, match.group(1))
    if target is None:
        match = re.search(r"""new\s+Worker\s*\(\s*['"]([^'"]+)['"]""", text)
        if match:
            target = component_for_asset(ctx, path, match.group(1))
    if target is None:
        return []
    line = line_of(text, text.index("postMessage"))
    return [
        Fact(
            line=line,
            edge=EdgeSpec(src=ctx.component(path), type="worker_rpc", dst=target),
        )
    ]


@rule(id="js.worker_scope", globs=JS_GLOBS, emits=["uses_runtime", "runtime"], phase="runtime", confidence=0.85)
def js_worker_scope(ctx, path: str, text: str | None) -> list[Fact]:
    if not text or "self.onmessage" not in text:
        return []
    line = line_of(text, text.index("self.onmessage"))
    return [
        Fact(line=line, node=NodeSpec("runtime", "web-worker", "Web Worker", party="first")),
        Fact(
            line=line,
            edge=EdgeSpec(src=ctx.component(path), type="uses_runtime", dst=nkey("runtime", "web-worker")),
        ),
    ]


@rule(id="js.import_scripts", globs=JS_GLOBS, emits=["imports", "uses_runtime"], phase="runtime", confidence=0.90)
def js_import_scripts(ctx, path: str, text: str | None) -> list[Fact]:
    if not text or "importScripts" not in text:
        return []
    out: list[Fact] = []
    src = ctx.component(path)
    for value, line in literal_strings(text):
        if not value.endswith((".js", ".wasm")):
            continue
        if "sql.js" in value or "sql-wasm" in value:
            ref = provider_for_package("sql.js")
            out.append(
                Fact(
                    line=line,
                    node=NodeSpec(
                        "provider",
                        ref.slug,
                        ref.label,
                        party="third",
                        phase="runtime",
                        attributes={**ref.attributes, "vendored": True},
                    ),
                )
            )
            out.append(Fact(line=line, edge=EdgeSpec(src=src, type="imports", dst=nkey("provider", ref.slug))))
        if value.endswith(".wasm"):
            out.append(Fact(line=line, node=NodeSpec("runtime", "wasm", "WebAssembly", party="third")))
            out.append(Fact(line=line, edge=EdgeSpec(src=src, type="uses_runtime", dst=nkey("runtime", "wasm"))))
    return out


@rule(id="js.fetch", globs=JS_GLOBS, emits=["fetches", "provider", "reads_file"], phase="runtime", confidence=0.90)
def js_fetch(ctx, path: str, text: str | None) -> list[Fact]:
    if not text or not re.search(r"\b(?:fetch|fetchImpl)\s*\(", text):
        return []
    out: list[Fact] = []
    src = ctx.component(path)
    for url, line in urls(text):
        refs = url_providers(url)
        if not refs:
            continue
        ref = refs[0]
        out.append(Fact(line=line, node=_provider_node(ref, phase="runtime")))
        out.append(
            Fact(
                line=line,
                edge=EdgeSpec(
                    src=src,
                    type="fetches",
                    dst=nkey("provider", ref.slug),
                    attributes=dict(ref.attributes),
                ),
            )
        )
    # Local seed/data fetch: fetch(new URL('../../data/seed.db', ...))
    for match in re.finditer(
        r"""(?:fetch|fetchImpl|new\s+URL)\s*\(\s*(?:new\s+URL\s*\(\s*)?['"]([^'"]+\.(?:db|sqlite|json))['"]""",
        text,
    ):
        target = resolve_asset(path, match.group(1))
        if target is None or not ctx.has_path(target):
            continue
        line = line_of(text, match.start())
        if target.endswith((".db", ".sqlite")):
            out.append(Fact(line=line, node=NodeSpec("store", "seed-db", "Seed database", party="first")))
            out.append(
                Fact(line=line, edge=EdgeSpec(src=src, type="reads_file", dst=nkey("store", "seed-db")))
            )
    return out


@rule(id="js.event_source", globs=JS_GLOBS, emits=["fetches", "provider"], phase="runtime", confidence=0.90)
def js_event_source(ctx, path: str, text: str | None) -> list[Fact]:
    if not text or "EventSource" not in text:
        return []
    out: list[Fact] = []
    src = ctx.component(path)
    for url, line in urls(text):
        refs = url_providers(url)
        if not refs:
            continue
        ref = refs[0]
        attrs = dict(ref.attributes)
        attrs["transport"] = "sse"
        out.append(Fact(line=line, node=_provider_node(ref, phase="runtime")))
        out.append(
            Fact(
                line=line,
                edge=EdgeSpec(src=src, type="fetches", dst=nkey("provider", ref.slug), attributes=attrs),
            )
        )
    return out


@rule(id="js.jsonp_script", globs=JS_GLOBS, emits=["jsonp", "uses_runtime", "provider"], phase="runtime", confidence=0.80)
def js_jsonp_script(ctx, path: str, text: str | None) -> list[Fact]:
    if not text or 'createElement("script")' not in text and "createElement('script')" not in text:
        return []
    if ".src" not in text:
        return []
    out: list[Fact] = []
    src = ctx.component(path)
    line = line_of(text, text.index("createElement"))
    out.append(Fact(line=line, node=NodeSpec("runtime", "jsonp", "JSONP script transport", party="third")))
    out.append(Fact(line=line, edge=EdgeSpec(src=src, type="uses_runtime", dst=nkey("runtime", "jsonp"))))
    for url, url_line in urls(text):
        refs = url_providers(url)
        if not refs:
            continue
        ref = refs[0]
        out.append(Fact(line=url_line, node=_provider_node(ref, phase="runtime")))
        out.append(
            Fact(
                line=url_line,
                edge=EdgeSpec(
                    src=src,
                    type="jsonp",
                    dst=nkey("provider", ref.slug),
                    attributes={"transport": "jsonp", **dict(ref.attributes)},
                ),
            )
        )
    return out


@rule(id="js.script_tag_dynamic", globs=JS_GLOBS, emits=["script_src"], phase="runtime", confidence=0.75)
def js_script_tag_dynamic(ctx, path: str, text: str | None) -> list[Fact]:
    if not text or ".src" not in text:
        return []
    if 'createElement("script")' in text or "createElement('script')" in text:
        return []
    out: list[Fact] = []
    src = ctx.component(path)
    for match in re.finditer(r"\.src\s*=\s*([^;\n]+)", text):
        for url, line in urls(match.group(0)):
            refs = url_providers(url)
            if not refs:
                continue
            ref = refs[0]
            out.append(Fact(line=line, node=_provider_node(ref, phase="runtime")))
            out.append(Fact(line=line, edge=EdgeSpec(src=src, type="script_src", dst=nkey("provider", ref.slug))))
    return out


@rule(id="js.package_json", globs=["**/package.json"], emits=["provider", "requires"], phase="runtime", confidence=0.95)
def js_package_json(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    try:
        data = json.loads(text)
    except ValueError:
        return []
    out: list[Fact] = []
    for section, phase in (("dependencies", "runtime"), ("devDependencies", "dev"), ("peerDependencies", "runtime")):
        deps = data.get(section) or {}
        if not isinstance(deps, dict):
            continue
        for package, version in sorted(deps.items()):
            line = next((i + 1 for i, value in enumerate(text.splitlines()) if package in value), 1)
            ref = provider_for_package(package)
            attrs = {**ref.attributes, "version": str(version), "section": section}
            out.append(
                Fact(
                    line=line,
                    node=NodeSpec("provider", ref.slug, ref.label, party="third", phase=phase, attributes=attrs),
                )
            )
    return out


@rule(id="js.model_id", globs=JS_GLOBS, emits=["provider"], phase="runtime", confidence=0.80)
def js_model_id(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    out: list[Fact] = []
    for model_id, line in model_ids(text):
        ref = provider_for_model(model_id)
        if ref is not None:
            out.append(Fact(line=line, node=_provider_node(ref, phase="runtime", confidence=0.80)))
    return out


@rule(id="js.pipeline_model", globs=JS_GLOBS, emits=["downloads_model", "provider"], phase="runtime", confidence=0.90)
def js_pipeline_model(ctx, path: str, text: str | None) -> list[Fact]:
    if not text or not re.search(r"\bpipeline\s*\(", text):
        return []
    out: list[Fact] = []
    src = ctx.component(path)
    for model_id, line in model_ids(text):
        ref = provider_for_model(model_id)
        if ref is None:
            continue
        attrs = dict(ref.attributes)
        device = re.search(r"""device\s*:\s*['"]([^'"]+)['"]""", text)
        dtype = re.search(r"""dtype\s*:\s*['"]([^'"]+)['"]""", text)
        if device:
            attrs["device"] = device.group(1)
        if dtype:
            attrs["dtype"] = dtype.group(1)
        out.append(Fact(line=line, node=_provider_node(ref, phase="runtime")))
        out.append(
            Fact(
                line=line,
                edge=EdgeSpec(
                    src=src,
                    type="downloads_model",
                    dst=nkey("provider", ref.slug),
                    attributes=attrs,
                ),
            )
        )
    return out


@rule(id="js.webgpu", globs=JS_GLOBS, emits=["uses_runtime", "runtime"], phase="runtime", confidence=0.95)
def js_webgpu(ctx, path: str, text: str | None) -> list[Fact]:
    if not text or ("navigator.gpu" not in text and 'device: "webgpu"' not in text and "device: 'webgpu'" not in text):
        return []
    pos = text.find("navigator.gpu")
    if pos < 0:
        pos = text.find("webgpu")
    line = line_of(text, max(pos, 0))
    return [
        Fact(line=line, node=NodeSpec("runtime", "webgpu", "WebGPU", party="third")),
        Fact(
            line=line,
            edge=EdgeSpec(src=ctx.component(path), type="uses_runtime", dst=nkey("runtime", "webgpu")),
        ),
    ]


@rule(id="js.wasm_init", globs=JS_GLOBS, emits=["uses_runtime", "runtime"], phase="runtime", confidence=0.90)
def js_wasm_init(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    match = re.search(r"\b(initSqlJs|WebAssembly\.(?:instantiate|compile|validate))|['\"][^'\"]+\.wasm['\"]", text)
    if not match:
        return []
    line = line_of(text, match.start())
    return [
        Fact(line=line, node=NodeSpec("runtime", "wasm", "WebAssembly", party="third")),
        Fact(
            line=line,
            edge=EdgeSpec(src=ctx.component(path), type="uses_runtime", dst=nkey("runtime", "wasm")),
        ),
    ]


@rule(id="js.opfs", globs=JS_GLOBS, emits=["store", "reads_file", "writes_file"], phase="runtime", confidence=0.95)
def js_opfs(ctx, path: str, text: str | None) -> list[Fact]:
    if not text or "navigator.storage.getDirectory" not in text:
        return []
    src = ctx.component(path)
    line = line_of(text, text.index("navigator.storage.getDirectory"))
    out: list[Fact] = [Fact(line=line, node=NodeSpec("store", "opfs", "Origin Private File System", party="first"))]
    out.append(Fact(line=line, edge=EdgeSpec(src=src, type="reads_file", dst=nkey("store", "opfs"))))
    if "createWritable" in text:
        write_line = line_of(text, text.index("createWritable"))
        out.append(Fact(line=write_line, edge=EdgeSpec(src=src, type="writes_file", dst=nkey("store", "opfs"))))
    return out


@rule(id="js.indexeddb", globs=JS_GLOBS, emits=["store"], phase="runtime", confidence=0.95)
def js_indexeddb(ctx, path: str, text: str | None) -> list[Fact]:
    if not text or "indexedDB.open" not in text:
        return []
    line = line_of(text, text.index("indexedDB.open"))
    return [Fact(line=line, node=NodeSpec("store", "indexeddb", "IndexedDB", party="first"))]


_SQL_WRITE_RE = re.compile(r"^\s*(INSERT|UPDATE|DELETE|CREATE|ALTER|DROP|REPLACE)\b", re.I)
_SQL_READ_RE = re.compile(r"^\s*(SELECT|PRAGMA|EXPLAIN|WITH)\b", re.I)


def _sql_tables(statement: str) -> list[str]:
    tables: list[str] = []
    patterns = (
        r"\bFROM\s+[\"`]?([A-Za-z_][\w]*)",
        r"\bJOIN\s+[\"`]?([A-Za-z_][\w]*)",
        r"\bINTO\s+[\"`]?([A-Za-z_][\w]*)",
        r"\bUPDATE\s+[\"`]?([A-Za-z_][\w]*)",
        r"\bTABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+[\"`]?([A-Za-z_][\w]*)",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, statement, re.I):
            name = match.group(1)
            if name.lower() not in {"select", "where", "set", "values"} and name not in tables:
                tables.append(name)
    return tables


@rule(id="js.sql_prepare", globs=JS_GLOBS, emits=["sql_read", "sql_write", "store", "table"], phase="runtime", confidence=0.85)
def js_sql_prepare(ctx, path: str, text: str | None) -> list[Fact]:
    if not text or not re.search(r"(\.prepare\s*\(|\.run\s*\(|new\s+SQL\.Database\b|\.exec\s*\()", text):
        return []
    src = ctx.component(path)
    out: list[Fact] = []
    match = re.search(r"(\.prepare\s*\(|new\s+SQL\.Database\b|\.exec\s*\(|\.run\s*\()", text)
    assert match is not None
    line = line_of(text, match.start())
    out.append(Fact(line=line, node=NodeSpec("store", "sqlite", "SQLite", party="first")))
    for value, str_line in literal_strings(text):
        if not _SQL_READ_RE.match(value) and not _SQL_WRITE_RE.match(value):
            continue
        is_write = bool(_SQL_WRITE_RE.match(value))
        edge_type = "sql_write" if is_write else "sql_read"
        out.append(Fact(line=str_line, edge=EdgeSpec(src=src, type=edge_type, dst=nkey("store", "sqlite"))))
        for table in _sql_tables(value):
            out.append(Fact(line=str_line, node=NodeSpec("table", table, table, party="first")))
            table_edge = "writes_table" if is_write else "reads_table"
            out.append(Fact(line=str_line, edge=EdgeSpec(src=src, type=table_edge, dst=nkey("table", table))))
    return out
