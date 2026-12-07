"""Read-only view of a repository at one commit.

Only git plumbing commands are used (``ls-tree``, ``cat-file``, ``show -s`` and
``rev-parse``).  The working tree is never consulted and no command mutates the
repository.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from .. import gitio

MAX_TEXT_BYTES = 1_000_000

ARCH_BASENAMES = {
    "dockerfile",
    "containerfile",
    "cname",
    ".gitmodules",
    "pyproject.toml",
    "package.json",
    ".dockerignore",
    ".gitignore",
}
ARCH_EXTS = {".sql", ".toml", ".yml", ".yaml", ".ini"}
ARCH_PREFIXES = (".github/workflows/",)

SOURCE_EXTS = {".py", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".html", ".htm"}
STYLE_EXTS = {".css"}
BINARY_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz",
    ".tar", ".bz2", ".7z", ".woff", ".woff2", ".ttf", ".otf", ".eot", ".mp3",
    ".mp4", ".webm", ".mov", ".wav", ".ogg", ".onnx", ".gguf", ".wasm",
    ".db", ".sqlite", ".sqlite3", ".so", ".dylib", ".dll", ".exe",
}
DOC_NAMES = {
    "readme", "readme.md", "readme.rst", "license", "license.md", "copying",
    "changelog", "changelog.md", "contributing", "contributing.md",
    "concept.md", "comparison.md", "poc-browser-only.md",
}
TEST_SEGMENTS = {"test", "tests", "__tests__", "test-runner", "bench", "benches", "benchmarks"}
DOC_SEGMENTS = {"docs", "doc", "archive", "instructions", "manual"}
FIXTURE_SEGMENTS = {"fixture", "fixtures", "__fixtures__"}
VENDOR_SEGMENTS = {"vendor", "vendors", "node_modules", "third_party", "third-party", "deps"}
GENERATED_SEGMENTS = {"dist", "build", "_site", "site-build", "generated", ".cache"}
DEV_SEGMENTS = {"opencode", ".opencode"}


def _segments(path: str) -> tuple[str, ...]:
    return tuple(part for part in path.split("/") if part)


def _ext(path: str) -> str:
    base = path.rsplit("/", 1)[-1]
    if "." not in base:
        return ""
    return "." + base.rsplit(".", 1)[-1].lower()


def _base(path: str) -> str:
    return path.rsplit("/", 1)[-1].lower()


def classify_path(path: str) -> str:
    """Classify a repository-relative path.

    One of ``arch``, ``source``, ``test``, ``docs``, ``fixture``, ``vendor``,
    ``generated``, ``dev`` or ``binary``.  Order matters: documentation and
    fixtures are excluded before a tempting filename extension is considered.
    """
    segments = _segments(path)
    base = _base(path)
    directories = {segment.lower() for segment in segments[:-1]}

    if directories & DOC_SEGMENTS or base in DOC_NAMES or base.endswith((".md", ".rst", ".txt")) and base.startswith(("readme", "notes")):
        return "docs"
    if directories & TEST_SEGMENTS or re.search(r"\.(test|spec)\.[^.]+$", base) or base.startswith("test_"):
        return "test"
    if directories & FIXTURE_SEGMENTS:
        return "fixture"
    if directories & VENDOR_SEGMENTS:
        return "vendor"
    if directories & GENERATED_SEGMENTS:
        return "generated"
    if directories & DEV_SEGMENTS:
        return "dev"

    if base in ARCH_BASENAMES:
        return "arch"
    if path.startswith(ARCH_PREFIXES):
        return "arch"
    if base.startswith("requirements") and base.endswith(".txt"):
        return "arch"
    if "/alembic/" in path or path.startswith("alembic/"):
        return "arch"
    if _ext(path) in ARCH_EXTS:
        return "arch"
    if _ext(path) in BINARY_EXTS:
        return "binary"
    if _ext(path) in SOURCE_EXTS or _ext(path) in STYLE_EXTS:
        return "source"
    return "arch"


def is_excluded(path_class: str, *, include_dev: bool = False, include_docs: bool = False) -> bool:
    if path_class == "test":
        return not include_dev
    if path_class == "dev":
        return not include_dev
    if path_class == "docs":
        return not include_docs
    if path_class in {"fixture", "generated", "binary"}:
        return True
    return False


def resolve_sha(repo_dir: Path, rev: str) -> str:
    out = gitio._git(Path(repo_dir), "rev-parse", f"{rev}^{{commit}}").stdout.strip()
    if not out:
        raise ValueError(f"cannot resolve commit: {rev!r}")
    return out


def commit_meta(repo_dir: Path, sha: str) -> dict:
    fmt = "%H%x1f%ct%x1f%aI%x1f%P%x1f%s"
    out = gitio._git(Path(repo_dir), "show", "-s", f"--format={fmt}", sha).stdout.strip()
    full_sha, ts, _author_iso, parents, subject = out.split("\x1f", 4)
    timestamp = int(ts)
    return {
        "sha": full_sha,
        "ts": timestamp,
        "time": datetime.fromtimestamp(timestamp, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "subject": subject,
        "parents": parents.split() if parents else [],
    }


def tree_entries(repo_dir: Path, sha: str) -> list[dict]:
    return gitio.tree_entries(Path(repo_dir), sha)


def blob_bytes(repo_dir: Path, entry: dict) -> bytes:
    return gitio.blob(Path(repo_dir), entry["blob_sha"])


def blob_text(repo_dir: Path, entry: dict) -> str | None:
    if int(entry.get("size") or 0) > MAX_TEXT_BYTES:
        return None
    try:
        data = blob_bytes(repo_dir, entry)
    except Exception:
        return None
    if b"\x00" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace")


def repo_key(repo_dir: Path) -> dict:
    """Derive ``host/owner/name`` from the cached bare clone path."""
    path = Path(repo_dir)
    stem = path.name[:-4] if path.name.endswith(".git") else path.name
    if "__" in stem:
        owner, name = stem.split("__", 1)
    elif "/" in stem:
        owner, name = stem.rsplit("/", 1)
    else:
        owner, name = "", stem
    host = "github.com"
    return {
        "host": host,
        "owner": owner,
        "name": name,
        "url": f"{host}/{owner}/{name}" if owner else f"{host}/{name}",
        "key": f"{owner}/{name}" if owner else name,
    }


def display_path(path: str) -> str:
    return str(PurePosixPath(path))
