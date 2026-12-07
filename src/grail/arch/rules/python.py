"""Python import and backend-framework rules (AST only, never executed)."""

from __future__ import annotations

import ast
import re

from ..model import EdgeSpec, Fact, NodeSpec
from ..providers import provider_for_package
from .base import line_of, nkey, rule

PY_GLOBS = ["**/*.py"]

STDLIB = frozenset(
    """
    __future__ abc argparse ast asyncio base64 bisect builtins calendar cmath
    codecs collections collections.abc concurrent configparser contextlib copy
    csv ctypes dataclasses datetime decimal difflib dis email enum filecmp
    fileinput fnmatch fractions functools gc getpass glob gzip hashlib heapq hmac
    html http importlib inspect io ipaddress itertools json logging lzma math
    mimetypes multiprocessing operator os pathlib pickle pkgutil platform pprint
    queue random re secrets select shlex shutil signal site socket sqlite3 ssl
    stat statistics string struct subprocess sys tarfile tempfile textwrap
    threading time timeit token tokenize traceback types typing unicodedata
    unittest urllib uuid venv warnings weakref xml zipfile zlib
    """.split()
)


def _versioned_requirement(line: str) -> tuple[str, str | None] | None:
    value = line.split("#", 1)[0].strip()
    if not value or value.startswith(("-", "git+", "http://", "https://")):
        return None
    match = re.match(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)(?:\[[^\]]+\])?\s*(?:==\s*([^\s;]+))?", value)
    if not match:
        return None
    return match.group(1), match.group(2)


@rule(id="py.import", globs=PY_GLOBS, emits=["imports"], phase="runtime", confidence=0.95)
def py_import(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    out: list[Fact] = []
    src = ctx.component(path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                out.append(
                    Fact(
                        line=node.lineno,
                        edge=EdgeSpec(
                            src=src,
                            type="imports",
                            dst=alias.name,
                            dst_mode="python_import",
                            attributes={"import": "absolute"},
                        ),
                    )
                )
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                out.append(
                    Fact(
                        line=node.lineno,
                        edge=EdgeSpec(
                            src=src,
                            type="imports",
                            dst=module,
                            dst_mode="python_import",
                            attributes={"level": node.level, "import": "relative"},
                        ),
                    )
                )
            elif module:
                out.append(
                    Fact(
                        line=node.lineno,
                        edge=EdgeSpec(
                            src=src,
                            type="imports",
                            dst=module,
                            dst_mode="python_import",
                            attributes={"import": "absolute"},
                        ),
                    )
                )
    return out


@rule(
    id="py.requirements",
    globs=["**/requirements*.txt"],
    emits=["provider", "requires"],
    phase="runtime",
    confidence=0.95,
)
def py_requirements(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    base = path.rsplit("/", 1)[-1].lower()
    phase = "dev" if "-dev" in base or base.startswith("requirements-test") else "runtime"
    out: list[Fact] = []
    for index, raw in enumerate(text.splitlines(), start=1):
        parsed = _versioned_requirement(raw)
        if parsed is None:
            continue
        package, version = parsed
        ref = provider_for_package(package)
        attrs = dict(ref.attributes)
        if version:
            attrs["version"] = version
        out.append(
            Fact(
                line=index,
                node=NodeSpec("provider", ref.slug, ref.label, party="third", phase=phase, attributes=attrs),
                phase=phase,
            )
        )
        if phase == "runtime" and ctx.has_path("Dockerfile"):
            out.append(
                Fact(
                    line=index,
                    phase="build",
                    edge=EdgeSpec(
                        src=nkey("deployment", "docker-image"),
                        type="requires",
                        dst=nkey("provider", ref.slug),
                        phase="build",
                    ),
                )
            )
    return out


@rule(id="py.pyproject", globs=["**/pyproject.toml"], emits=["provider", "requires"], phase="runtime", confidence=0.95)
def py_pyproject(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    try:
        import tomllib

        data = tomllib.loads(text)
    except Exception:
        return []
    project = data.get("project") or {}
    dependencies: list[str] = list(project.get("dependencies") or [])
    for extra in (project.get("optional-dependencies") or {}).values():
        dependencies.extend(extra or [])
    build = (data.get("build-system") or {}).get("requires") or []
    out: list[Fact] = []
    lines = text.splitlines()
    for phase, values in (("runtime", dependencies), ("build", build)):
        for value in values:
            parsed = _versioned_requirement(str(value))
            if parsed is None:
                continue
            package, version = parsed
            line = next((i + 1 for i, raw in enumerate(lines) if package in raw), 1)
            ref = provider_for_package(package)
            attrs = dict(ref.attributes)
            if version:
                attrs["version"] = version
            out.append(
                Fact(
                    line=line,
                    phase=phase,
                    node=NodeSpec("provider", ref.slug, ref.label, party="third", phase=phase, attributes=attrs),
                )
            )
    return out


@rule(id="py.fastapi", globs=PY_GLOBS, emits=["component", "serves"], phase="runtime", confidence=0.90)
def py_fastapi(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    out: list[Fact] = []
    src = ctx.component(path)
    app_match = re.search(r"\bFastAPI\s*\(", text)
    router_match = re.search(r"\bAPIRouter\s*\(", text)
    if app_match or router_match:
        match = app_match or router_match
        assert match is not None
        role = "app" if app_match else "router"
        out.append(
            Fact(
                line=line_of(text, match.start()),
                node=NodeSpec(
                    "component",
                    src.split("/", 1)[1],
                    src.split("/", 1)[1],
                    party="first",
                    attributes={"framework": "fastapi", "role": role},
                ),
            )
        )
    if "StaticFiles" in text and ctx.has_path("frontend/index.html"):
        line = line_of(text, text.index("StaticFiles"))
        out.append(
            Fact(
                line=line,
                edge=EdgeSpec(
                    src=src,
                    type="serves",
                    dst=ctx.component("frontend/index.html"),
                    attributes={"mount": "/"},
                ),
            )
        )
    return out


@rule(id="py.sqlalchemy_engine", globs=PY_GLOBS, emits=["store", "uses_runtime"], phase="runtime", confidence=0.90)
def py_sqlalchemy_engine(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    match = re.search(r"(create_async_engine|create_engine|sqlite\+aiosqlite|sqlite:///)", text)
    if not match:
        return []
    src = ctx.component(path)
    line = line_of(text, match.start())
    store_slug = "postgres" if "postgres" in text else "sqlite"
    label = "PostgreSQL" if store_slug == "postgres" else "SQLite"
    return [
        Fact(line=line, node=NodeSpec("store", store_slug, label, party="first")),
        Fact(line=line, edge=EdgeSpec(src=src, type="uses_runtime", dst=nkey("store", store_slug))),
    ]


@rule(id="py.sqlalchemy_model", globs=PY_GLOBS, emits=["table"], phase="runtime", confidence=0.85)
def py_sqlalchemy_model(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    out: list[Fact] = []
    for match in re.finditer(r"""__tablename__\s*=\s*['"]([^'"]+)['"]""", text):
        table = match.group(1)
        out.append(
            Fact(
                line=line_of(text, match.start()),
                node=NodeSpec("table", table, table, party="first"),
            )
        )
    return out


@rule(id="py.seed_script", globs=PY_GLOBS, emits=["component", "seeds", "writes_table"], phase="build", confidence=0.85)
def py_seed_script(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    base = path.rsplit("/", 1)[-1].lower()
    is_seed = base.startswith("seed") or "make_seed" in base
    if not is_seed:
        return []
    out: list[Fact] = []
    src = ctx.component(path)
    line = next((i + 1 for i, raw in enumerate(text.splitlines()) if "def seed" in raw or "make_seed" in raw), 1)
    out.append(
        Fact(
            line=line,
            phase="build",
            node=NodeSpec(
                "component",
                src.split("/", 1)[1],
                src.split("/", 1)[1],
                party="first",
                phase="build",
                attributes={"role": "seed-generator"},
            ),
        )
    )
    if "make_seed" in base and ctx.has_path("poc-browser/data/seed.db"):
        out.append(Fact(line=line, phase="build", node=NodeSpec("store", "seed-db", "Seed database", party="first")))
        out.append(
            Fact(
                line=line,
                phase="build",
                edge=EdgeSpec(src=src, type="seeds", dst=nkey("store", "seed-db"), phase="build"),
            )
        )
    else:
        out.append(Fact(line=line, node=NodeSpec("store", "sqlite", "SQLite", party="first")))
        out.append(
            Fact(
                line=line,
                phase="build",
                edge=EdgeSpec(src=src, type="writes_table", dst=nkey("store", "sqlite"), phase="build"),
            )
        )
    return out


@rule(id="py.subprocess", globs=PY_GLOBS, emits=["uses_runtime", "runtime"], phase="runtime", confidence=0.60)
def py_subprocess(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    match = re.search(r"\b(subprocess\.(?:run|Popen|call|check_output)|os\.system)\s*\(", text)
    if not match:
        return []
    line = line_of(text, match.start())
    return [
        Fact(line=line, node=NodeSpec("runtime", "subprocess", "Subprocess", party="first")),
        Fact(
            line=line,
            edge=EdgeSpec(src=ctx.component(path), type="uses_runtime", dst=nkey("runtime", "subprocess")),
        ),
    ]


@rule(id="py.static_server", globs=PY_GLOBS, emits=["serves", "runtime"], phase="runtime", confidence=0.85)
def py_static_server(ctx, path: str, text: str | None) -> list[Fact]:
    if not text or "SimpleHTTPRequestHandler" not in text:
        return []
    line = line_of(text, text.index("SimpleHTTPRequestHandler"))
    src = ctx.component(path)
    return [
        Fact(line=line, node=NodeSpec("runtime", "static-server", "Static HTTP server", party="first")),
        Fact(line=line, edge=EdgeSpec(src=src, type="serves", dst=nkey("runtime", "static-server"))),
    ]
