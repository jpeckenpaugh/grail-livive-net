"""Deployment, package-manager and database-schema rules."""

from __future__ import annotations

import json
import re
from urllib.parse import urlparse

from ..model import EdgeSpec, Fact, NodeSpec
from .base import line_of, nkey, rule

INVENTORY_EXTS = {
    ".ico", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".pdf", ".webm",
    ".mp4", ".mov", ".mp3", ".woff", ".woff2", ".ttf", ".eot",
}


def _line_for(text: str, needle: str) -> int:
    pos = text.find(needle)
    return line_of(text, pos) if pos >= 0 else 1


def _image_slug(image: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", image.strip().lower()).strip("-")


@rule(id="docker.file", globs=["**/Dockerfile", "**/Containerfile", "**/*.dockerfile"], emits=["deployment", "provider", "base_image", "entrypoint", "exposes"], phase="build", confidence=0.95)
def docker_file(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    out: list[Fact] = []
    out.append(
        Fact(
            line=1,
            node=NodeSpec(
                "deployment",
                "docker-image",
                "Docker image",
                party="first",
                phase="build",
                attributes={"path": path},
            ),
        )
    )
    uses_python_process = False
    for index, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        upper = line.upper()
        if upper.startswith("FROM "):
            image = line.split(None, 1)[1].split()[0]
            slug = _image_slug(image)
            out.append(
                Fact(
                    line=index,
                    node=NodeSpec(
                        "provider",
                        slug,
                        image,
                        party="third",
                        phase="build",
                        attributes={"image": image},
                    ),
                )
            )
            out.append(
                Fact(
                    line=index,
                    phase="build",
                    edge=EdgeSpec(
                        src=nkey("deployment", "docker-image"),
                        type="base_image",
                        dst=nkey("provider", slug),
                        phase="build",
                    ),
                )
            )
        elif upper.startswith("EXPOSE "):
            port = line.split(None, 1)[1].strip()
            out.append(
                Fact(
                    line=index,
                    phase="runtime",
                    node=NodeSpec("runtime", "python-process", "Python process", party="first"),
                )
            )
            out.append(
                Fact(
                    line=index,
                    phase="runtime",
                    edge=EdgeSpec(
                        src=nkey("deployment", "docker-image"),
                        type="exposes",
                        dst=nkey("runtime", "python-process"),
                        phase="runtime",
                        attributes={"port": port},
                    ),
                )
            )
            uses_python_process = True
        elif upper.startswith(("CMD ", "ENTRYPOINT ")):
            if "uvicorn" in line or "backend" in line:
                out.append(
                    Fact(
                        line=index,
                        phase="runtime",
                        node=NodeSpec("runtime", "python-process", "Python process", party="first"),
                    )
                )
                if ctx.has_path("backend/app.py"):
                    out.append(
                        Fact(
                            line=index,
                            phase="runtime",
                            edge=EdgeSpec(
                                src=nkey("deployment", "docker-image"),
                                type="entrypoint",
                                dst=ctx.component("backend/app.py"),
                                phase="runtime",
                                attributes={"command": "uvicorn"},
                            ),
                        )
                    )
                uses_python_process = True
    if uses_python_process:
        out.append(Fact(line=1, phase="runtime", node=NodeSpec("runtime", "python-process", "Python process", party="first")))
    return out


@rule(id="compose.file", globs=["**/docker-compose*.yml", "**/docker-compose*.yaml", "**/compose*.yml", "**/compose*.yaml"], emits=["deployment", "builds", "exposes", "mounts", "store"], phase="runtime", confidence=0.90)
def compose_file(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    out: list[Fact] = []
    out.append(
        Fact(
            line=1,
            node=NodeSpec(
                "deployment",
                "compose",
                "Docker Compose",
                party="first",
                phase="runtime",
                attributes={"path": path},
            ),
        )
    )
    for index, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if line.startswith("build:"):
            out.append(
                Fact(
                    line=index,
                    node=NodeSpec("deployment", "docker-image", "Docker image", party="first", phase="build"),
                )
            )
            out.append(
                Fact(
                    line=index,
                    phase="build",
                    edge=EdgeSpec(
                        src=nkey("deployment", "compose"),
                        type="builds",
                        dst=nkey("deployment", "docker-image"),
                        phase="build",
                    ),
                )
            )
        elif re.match(r"^-?\s*[\"']?\d+:\d+", line):
            port = line.lstrip("- ").strip("\"'")
            out.append(
                Fact(
                    line=index,
                    node=NodeSpec("runtime", "python-process", "Python process", party="first"),
                )
            )
            out.append(
                Fact(
                    line=index,
                    edge=EdgeSpec(
                        src=nkey("deployment", "compose"),
                        type="exposes",
                        dst=nkey("runtime", "python-process"),
                        attributes={"ports": port},
                    ),
                )
            )
        elif re.match(r"^-\s+\./", line):
            mount = line[1:].strip()
            host = mount.split(":", 1)[0]
            if "opencode" in host:
                continue
            if host.startswith("./data"):
                out.append(Fact(line=index, node=NodeSpec("store", "filesystem", "Filesystem", party="first")))
                target = nkey("store", "filesystem")
            else:
                prefix = host.lstrip("./").split("/", 1)[0]
                if not ctx.has_path(f"{prefix}/index.html") and not any(
                    value.startswith(f"{prefix}/") for value in ctx.paths
                ):
                    continue
                target = ctx.component(
                    next((value for value in sorted(ctx.paths) if value.startswith(f"{prefix}/")), f"{prefix}/index.html")
                )
            out.append(
                Fact(
                    line=index,
                    edge=EdgeSpec(
                        src=nkey("deployment", "compose"),
                        type="mounts",
                        dst=target,
                        attributes={"source": host},
                    ),
                )
            )
    return out


@rule(id="gha.workflow", globs=[".github/workflows/*.yml", ".github/workflows/*.yaml"], emits=["deployment", "requires", "deploys", "hosts", "serves"], phase="build", confidence=0.95)
def gha_workflow(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    out: list[Fact] = []
    out.append(
        Fact(
            line=1,
            node=NodeSpec(
                "deployment",
                "github-actions",
                "GitHub Actions",
                party="third",
                phase="build",
                attributes={"workflow": path.rsplit("/", 1)[-1]},
            ),
        )
    )
    pages_seen = False
    for index, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        match = re.match(r"(?:-\s*)?uses:\s*([^\s#]+)", line)
        if match:
            action = match.group(1)
            out.append(
                Fact(
                    line=index,
                    node=NodeSpec(
                        "provider",
                        action,
                        action,
                        party="third",
                        phase="build",
                        attributes={"action": action},
                    ),
                )
            )
            out.append(
                Fact(
                    line=index,
                    phase="build",
                    edge=EdgeSpec(
                        src=nkey("deployment", "github-actions"),
                        type="requires",
                        dst=nkey("provider", action),
                        phase="build",
                    ),
                )
            )
            if any(value in action for value in ("configure-pages", "upload-pages-artifact", "deploy-pages")):
                pages_seen = True
        if re.search(r"\bcp\s+(?:-[A-Za-z]+\s+)?", line) and "_site" in line:
            tokens = re.findall(r"[^\s]+", line)
            sources = [token for token in tokens if token.startswith(("./", "poc-browser/", "frontend/"))]
            for source in sources:
                clean = source.rstrip("/")
                if any(clean.lower().endswith(ext) for ext in INVENTORY_EXTS):
                    continue
                if "/data/" in clean and clean.endswith((".db", ".sqlite")):
                    out.append(Fact(line=1, node=NodeSpec("store", "seed-db", "Seed database", party="first")))
                    out.append(
                        Fact(
                            line=1,
                            edge=EdgeSpec(
                                src=nkey("deployment", "github-pages"),
                                type="serves",
                                dst=nkey("store", "seed-db"),
                            ),
                        )
                    )
                    continue
                component = ctx.component(clean if not clean.endswith("/") else clean + "index.html")
                out.append(
                    Fact(
                        line=1,
                        edge=EdgeSpec(
                            src=nkey("deployment", "github-pages"),
                            type="hosts",
                            dst=component,
                            attributes={"published_path": clean},
                        ),
                    )
                )
    if pages_seen:
        out.append(
            Fact(
                line=1,
                node=NodeSpec(
                    "deployment",
                    "github-pages",
                    "GitHub Pages",
                    party="third",
                    phase="runtime",
                    attributes={"workflow": path.rsplit("/", 1)[-1]},
                ),
            )
        )
        out.append(
            Fact(
                line=1,
                phase="build",
                edge=EdgeSpec(
                    src=nkey("deployment", "github-actions"),
                    type="deploys",
                    dst=nkey("deployment", "github-pages"),
                    phase="build",
                ),
            )
        )
    return out


@rule(id="deploy.cname", globs=["**/CNAME", "CNAME"], emits=["deployment"], phase="runtime", confidence=0.95)
def deploy_cname(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    host = next((line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")), "")
    if not host:
        return []
    return [
        Fact(
            line=1,
            node=NodeSpec(
                "deployment",
                "cname",
                "Custom domain",
                party="first",
                phase="runtime",
                attributes={"host": host},
            ),
        )
    ]


@rule(id="manifest.gitmodules", globs=[".gitmodules", "**/.gitmodules"], emits=["provider"], phase="runtime", confidence=0.90)
def manifest_gitmodules(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    out: list[Fact] = []
    for index, raw in enumerate(text.splitlines(), start=1):
        match = re.match(r"\s*url\s*=\s*(.+)", raw)
        if not match:
            continue
        url = match.group(1).strip()
        try:
            parsed = urlparse(url if "://" in url else "https://" + url.replace(":", "/", 1))
            slug = f"{parsed.hostname or ''}{parsed.path}".strip("/").replace(".git", "")
        except ValueError:
            continue
        if not slug:
            continue
        out.append(
            Fact(
                line=index,
                node=NodeSpec(
                    "provider",
                    slug,
                    slug,
                    party="third",
                    attributes={"url": url, "submodule": True},
                ),
            )
        )
    return out


@rule(id="sql.migration", globs=["**/alembic/versions/*.py"], emits=["table"], phase="runtime", confidence=0.85)
def sql_migration(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    out: list[Fact] = []
    for match in re.finditer(r"""op\.(?:create_table|add_column)\s*\(\s*['"]([^'"]+)['"]""", text):
        table = match.group(1)
        out.append(Fact(line=line_of(text, match.start()), node=NodeSpec("table", table, table, party="first")))
    return out


@rule(id="sql.ddl", globs=["**/*.sql"], emits=["table"], phase="runtime", confidence=0.90)
def sql_ddl(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    out: list[Fact] = []
    for match in re.finditer(r"""CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+["`]?([A-Za-z_][\w]*)""", text, re.I):
        table = match.group(1)
        out.append(Fact(line=line_of(text, match.start()), node=NodeSpec("table", table, table, party="first")))
    return out


@rule(id="seed.manifest", globs=["**/seed.manifest.json", "**/*.seed.json"], emits=["store", "table"], phase="runtime", confidence=0.90)
def seed_manifest(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    try:
        data = json.loads(text)
    except ValueError:
        return []
    tables = data.get("tables")
    if not isinstance(tables, list):
        return []
    out: list[Fact] = []
    attributes = {
        "tables": sorted(str(value) for value in tables),
        "path": path,
    }
    for key in ("seedVersion", "schemaRevision", "bytes", "sha256"):
        if key in data:
            attributes[key] = data[key]
    out.append(Fact(line=1, node=NodeSpec("store", "seed-db", "Seed database", party="first", attributes=attributes)))
    for table in sorted(str(value) for value in tables):
        out.append(Fact(line=1, node=NodeSpec("table", table, table, party="first")))
    return out


@rule(id="vendor.inventory", globs=["**/vendor/**/README.md", "**/vendor/**/LICENSE", "**/vendor/**/LICENSE.md"], emits=["provider"], phase="runtime", confidence=0.80)
def vendor_inventory(ctx, path: str, text: str | None) -> list[Fact]:
    parts = path.split("/")
    if "vendor" not in parts:
        return []
    index = parts.index("vendor")
    if index + 1 >= len(parts):
        return []
    package = parts[index + 1]
    attrs = {"package": package, "vendored": True}
    if text:
        version = re.search(r"\bVersion\s+([0-9][0-9A-Za-z._-]*)", text)
        if version:
            attrs["version"] = version.group(1)
    label = {"bootstrap": "Bootstrap", "bootstrap-icons": "Bootstrap Icons", "sql.js": "sql.js"}.get(package, package)
    return [
        Fact(
            line=1,
            node=NodeSpec("provider", package, label, party="third", phase="runtime", attributes=attrs),
        )
    ]
