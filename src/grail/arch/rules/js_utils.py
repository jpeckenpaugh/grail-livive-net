"""Small static-analysis helpers shared by JavaScript rules."""

from __future__ import annotations

import posixpath
import re
from urllib.parse import urlparse

URL_RE = re.compile(r"https?://[^\s\"'`<>)\\]+")
MODEL_RE = re.compile(
    r"(?<![\w./-])([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:-ONNX|-onnx|\.onnx|\.gguf))(?![\w./-])"
)


def line_of(text: str, position: int) -> int:
    return text.count("\n", 0, position) + 1


def urls(text: str) -> list[tuple[str, int]]:
    result: list[tuple[str, int]] = []
    for match in URL_RE.finditer(text):
        value = match.group(0).rstrip(".,;:)]}")
        result.append((value, line_of(text, match.start())))
    return result


def host_of(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


def model_ids(text: str) -> list[tuple[str, int]]:
    result: list[tuple[str, int]] = []
    for match in MODEL_RE.finditer(text):
        result.append((match.group(1), line_of(text, match.start())))
    return result


def resolve_relative(importer: str, spec: str) -> str | None:
    """Resolve a ``./``/``../`` import against a repository-relative path."""
    if not (spec.startswith("./") or spec.startswith("../") or spec.startswith("/")):
        return None
    base = "/" if spec.startswith("/") else posixpath.dirname(importer)
    joined = posixpath.normpath(posixpath.join(base, spec.lstrip("/")))
    joined = joined.lstrip("/")
    if joined.startswith("../") or joined == "..":
        return None
    return joined


def resolve_asset(importer: str, spec: str) -> str | None:
    """Resolve a literal asset target (HTML src/href or ``new URL``)."""
    value = spec.strip().strip("\"'`")
    if "://" in value or value.startswith("data:"):
        return None
    value = value.split("?", 1)[0].split("#", 1)[0]
    if value.startswith("/"):
        return value.lstrip("/")
    if value.startswith(("./", "../")):
        return resolve_relative(importer, value)
    return resolve_relative(importer, "./" + value)


def component_for_asset(ctx, importer: str, spec: str) -> str | None:
    target = resolve_asset(importer, spec)
    if target is not None and ctx.has_path(target):
        return ctx.component(target)
    return None


def literal_strings(text: str) -> list[tuple[str, int]]:
    return [
        (match.group(2), line_of(text, match.start()))
        for match in re.finditer(r"""(['"])(.*?)\1""", text, re.S)
    ]
