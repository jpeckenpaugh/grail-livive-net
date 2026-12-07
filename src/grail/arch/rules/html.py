"""HTML entrypoint rules (script, stylesheet, inline module)."""

from __future__ import annotations

import re
from html.parser import HTMLParser

from ..model import EdgeSpec, Fact, NodeSpec
from ..providers import provider_for_host, url_providers
from .base import line_of, nkey, rule
from .js_utils import resolve_asset

HTML_GLOBS = ["**/*.html", "**/*.htm"]


class _TagParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict[str, str | None], int]] = []

    def handle_starttag(self, tag, attrs):
        line, _col = self.getpos()
        self.tags.append((tag, dict(attrs), line))

    handle_startendtag = handle_starttag


def _tags(text: str) -> list[tuple[str, dict[str, str | None], int]]:
    parser = _TagParser()
    try:
        parser.feed(text)
    except Exception:
        return parser.tags
    return parser.tags


def _remote_or_local(ctx, path: str, src: str) -> tuple[list[NodeSpec], str | None, str]:
    """Return provider node specs, first-party component key, and mode."""
    if src.startswith(("http://", "https://")):
        refs = url_providers(src)
        if refs:
            ref = refs[0]
            return (
                [
                    NodeSpec(
                        "provider",
                        ref.slug,
                        ref.label,
                        party="third",
                        phase="runtime",
                        attributes=dict(ref.attributes),
                    )
                ],
                None,
                "remote",
            )
        host = provider_for_host(src.split("/", 3)[2].split(":", 1)[0])
        return (
            [NodeSpec("provider", host.slug, host.label, party="third", attributes=dict(host.attributes))],
            None,
            "remote",
        )
    target = resolve_asset(path, src)
    if target is None:
        return [], None, "unresolved"
    if not ctx.has_path(target):
        return [], None, "unresolved"
    if "/vendor/" in target or target.startswith("vendor/"):
        # Local vendored asset: inventory provider from the vendor package name.
        parts = target.split("/")
        try:
            index = parts.index("vendor")
            package = parts[index + 1]
        except (ValueError, IndexError):
            package = target.rsplit("/", 1)[-1]
        slug = {"bootstrap": "bootstrap", "bootstrap-icons": "bootstrap-icons", "sql.js": "sql.js"}.get(
            package, package
        )
        label = {"bootstrap": "Bootstrap", "bootstrap-icons": "Bootstrap Icons", "sql.js": "sql.js"}.get(
            package, package
        )
        return (
            [
                NodeSpec(
                    "provider",
                    slug,
                    label,
                    party="third",
                    attributes={"package": package, "vendored": True},
                )
            ],
            None,
            "vendor",
        )
    return [], ctx.component(target), "local"


@rule(id="html.script_src", globs=HTML_GLOBS, emits=["script_src", "provider"], phase="runtime", confidence=0.95)
def html_script_src(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    out: list[Fact] = []
    src_component = ctx.component(path)
    for tag, attrs, line in _tags(text):
        if tag.lower() != "script" or not attrs.get("src"):
            continue
        src = str(attrs["src"])
        nodes, component, mode = _remote_or_local(ctx, path, src)
        for node in nodes:
            out.append(Fact(line=line, node=node))
        if mode in {"local", "unresolved"}:
            target = component if component is not None else nkey("component", f"unresolved:{src}")
            if component is None:
                out.append(
                    Fact(
                        line=line,
                        node=NodeSpec(
                            "component",
                            f"unresolved:{src}",
                            src,
                            party="first",
                            status="unresolved",
                            confidence=0.3,
                            attributes={"unresolved_reason": "script target not found", "src": src},
                        ),
                    )
                )
            out.append(Fact(line=line, edge=EdgeSpec(src=src_component, type="script_src", dst=target)))
        else:
            target = nkey("provider", nodes[0].slug)
            out.append(Fact(line=line, edge=EdgeSpec(src=src_component, type="script_src", dst=target)))
    return out


@rule(id="html.module_script", globs=HTML_GLOBS, emits=["script_src"], phase="runtime", confidence=0.95)
def html_module_script(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    out: list[Fact] = []
    src_component = ctx.component(path)
    for tag, attrs, line in _tags(text):
        if tag.lower() != "script" or not attrs.get("src"):
            continue
        if str(attrs.get("type") or "").lower() != "module":
            continue
        src = str(attrs["src"])
        nodes, component, mode = _remote_or_local(ctx, path, src)
        for node in nodes:
            out.append(Fact(line=line, node=node))
        target = nkey("provider", nodes[0].slug) if nodes else (component or src_component)
        out.append(
            Fact(
                line=line,
                edge=EdgeSpec(
                    src=src_component,
                    type="script_src",
                    dst=target,
                    attributes={"module": True},
                ),
            )
        )
    return out


@rule(id="html.link_stylesheet", globs=HTML_GLOBS, emits=["stylesheet", "provider"], phase="runtime", confidence=0.95)
def html_link_stylesheet(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    out: list[Fact] = []
    src_component = ctx.component(path)
    for tag, attrs, line in _tags(text):
        if tag.lower() != "link":
            continue
        if "stylesheet" not in str(attrs.get("rel") or "").lower():
            continue
        href = attrs.get("href")
        if not href:
            continue
        src = str(href)
        nodes, component, mode = _remote_or_local(ctx, path, src)
        for node in nodes:
            out.append(Fact(line=line, node=node))
        if mode == "local":
            if component == src_component:
                continue
            target = component
        elif mode == "vendor" or mode == "remote":
            target = nkey("provider", nodes[0].slug)
        else:
            continue
        out.append(Fact(line=line, edge=EdgeSpec(src=src_component, type="stylesheet", dst=target or src_component)))
    return out


_INLINE_MODULE_RE = re.compile(
    r"<script\b[^>]*\btype\s*=\s*['\"]module['\"][^>]*>(.*?)</script\s*>",
    re.I | re.S,
)
_INLINE_IMPORT_RE = re.compile(
    r"""(?:^|[;\n])\s*import\s+(?:[^'";]*?\s+from\s+)?['"]([^'"]+)['"]""",
    re.M,
)


@rule(id="html.inline_module", globs=HTML_GLOBS, emits=["imports"], phase="runtime", confidence=0.80)
def html_inline_module(ctx, path: str, text: str | None) -> list[Fact]:
    if not text:
        return []
    out: list[Fact] = []
    src_component = ctx.component(path)
    for match in _INLINE_MODULE_RE.finditer(text):
        body = match.group(1)
        for import_match in _INLINE_IMPORT_RE.finditer(body):
            spec = import_match.group(1)
            if spec.startswith(("http://", "https://")):
                continue
            line = line_of(text, match.start(1) + import_match.start())
            out.append(
                Fact(
                    line=line,
                    edge=EdgeSpec(src=src_component, type="imports", dst=spec, dst_mode="js_import"),
                )
            )
    return out


@rule(id="html.favicon", globs=HTML_GLOBS, emits=["inventory"], phase="runtime", confidence=0.95)
def html_favicon(ctx, path: str, text: str | None) -> list[Fact]:
    # Deliberately inventory-only: a favicon is not an architecture component.
    return []
