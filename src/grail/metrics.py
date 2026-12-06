from __future__ import annotations

import json
import re
import tomllib

from . import gitio

LANGUAGES = {
    ".py": "Python",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".jsx": "JavaScript",
    ".rs": "Rust",
    ".go": "Go",
    ".c": "C",
    ".h": "C",
    ".cc": "C++",
    ".cpp": "C++",
    ".hpp": "C++",
    ".java": "Java",
    ".rb": "Ruby",
    ".php": "PHP",
    ".lua": "Lua",
    ".sh": "Shell",
    ".bash": "Shell",
    ".zsh": "Shell",
    ".html": "HTML",
    ".htm": "HTML",
    ".css": "CSS",
    ".scss": "CSS",
    ".md": "Markdown",
    ".rst": "reStructuredText",
    ".txt": "Text",
    ".json": "JSON",
    ".yml": "YAML",
    ".yaml": "YAML",
    ".toml": "TOML",
    ".xml": "XML",
    ".svg": "SVG",
    ".sql": "SQL",
}

BINARY_EXT = {
    "png", "jpg", "jpeg", "gif", "webp", "ico", "bmp", "tif", "tiff",
    "webm", "mp4", "mov", "mp3", "wav", "ogg", "flac",
    "pdf", "zip", "gz", "tar", "7z", "woff", "woff2", "ttf", "otf", "eot",
    "wasm", "onnx", "weba", "bin", "exe", "dll", "so", "dylib",
    "npy", "npz", "pt", "pth", "safetensors", "pkl", "joblib",
}

ARTIFACT_EXT = {"wasm", "onnx", "weba", "bin"}

VENDOR_PREFIXES = (
    "vendor/", "node_modules/", "third_party/", "third-party/",
    "site-packages/", ".venv/", "venv/", "external/",
)
GENERATED_PREFIXES = ("dist/", "build/", "target/", "out/")

TEST_RE = re.compile(
    r"(^|/)(tests?|__tests__)/"
    r"|(^|/)test_[^/]+\.py$"
    r"|_test\.(py|go|rs)$"
    r"|\.(test|spec)\.(js|ts|tsx|jsx)$"
)

DOC_EXTS = {".md", ".rst", ".txt", ".adoc"}


def _ext(path: str) -> str:
    name = path.rsplit("/", 1)[-1]
    if "." not in name:
        return ""
    return "." + name.rsplit(".", 1)[-1].lower()


def _is_vendored(path: str) -> bool:
    return path.startswith(VENDOR_PREFIXES)


def _is_generated(path: str) -> bool:
    name = path.rsplit("/", 1)[-1].lower()
    return path.startswith(GENERATED_PREFIXES) or ".min." in name or name.endswith(".map")


def _looks_binary(path: str, data: bytes) -> bool:
    ext = _ext(path).lstrip(".")
    if ext in BINARY_EXT:
        return True
    return b"\x00" in data[:8192]


def _count_lines(data: bytes) -> int:
    text = data.decode("utf-8", errors="replace")
    return len(text.splitlines())


def _read_path(repo_dir, commit: str, path: str) -> bytes | None:
    return gitio.show_file(repo_dir, commit, path)


def _declared_deps(repo_dir, commit: str, paths: set[str]) -> int:
    total = 0
    if "pyproject.toml" in paths:
        raw = _read_path(repo_dir, commit, "pyproject.toml")
        if raw:
            try:
                doc = tomllib.loads(raw.decode("utf-8", errors="replace"))
                project = doc.get("project", {})
                total += len(project.get("dependencies", []) or [])
                total += sum(len(v) for v in (project.get("optional-dependencies", {}) or {}).values())
            except tomllib.TOMLDecodeError:
                pass
    for p in sorted(paths):
        if p.startswith("requirements") and p.endswith(".txt"):
            raw = _read_path(repo_dir, commit, p)
            if not raw:
                continue
            for line in raw.decode("utf-8", errors="replace").splitlines():
                s = line.strip()
                if s and not s.startswith(("#", "-", "git+", "http")):
                    total += 1
    if "package.json" in paths:
        raw = _read_path(repo_dir, commit, "package.json")
        if raw:
            try:
                doc = json.loads(raw.decode("utf-8", errors="replace"))
                total += len(doc.get("dependencies", {}) or {})
                total += len(doc.get("devDependencies", {}) or {})
            except json.JSONDecodeError:
                pass
    if "Cargo.toml" in paths:
        raw = _read_path(repo_dir, commit, "Cargo.toml")
        if raw:
            try:
                doc = tomllib.loads(raw.decode("utf-8", errors="replace"))
                total += len(doc.get("dependencies", {}) or {})
                total += len(doc.get("dev-dependencies", {}) or {})
            except tomllib.TOMLDecodeError:
                pass
    return total


def _submodules(repo_dir, commit: str, paths: set[str]) -> tuple[int, int]:
    if ".gitmodules" not in paths:
        return 0, 0
    raw = _read_path(repo_dir, commit, ".gitmodules")
    if not raw:
        return 0, 0
    own = external = 0
    for line in raw.decode("utf-8", errors="replace").splitlines():
        if line.strip().lower().startswith("url"):
            url = line.split("=", 1)[1].strip().lower()
            if "/jpeckenpaugh/" in url:
                own += 1
            else:
                external += 1
    return own, external


def compute(repo_dir, commit: str, entries: list[dict]) -> tuple[dict, list[dict]]:
    files = len(entries)
    total_bytes = sum(e["size"] for e in entries)
    binary_files = 0
    vendored_files = 0
    generated_files = 0
    dir_depth_max = 0
    largest = 0
    test_files = 0
    test_loc = 0
    docs_bytes = 0
    readme_bytes = 0
    has_agents = 0
    ci_workflows = 0
    artifact_bytes = 0
    loc_total = 0
    lang: dict[str, dict] = {}

    paths = {e["path"] for e in entries}

    for e in entries:
        path = e["path"]
        size = e["size"]
        ext = _ext(path)
        depth = path.count("/")
        dir_depth_max = max(dir_depth_max, depth)
        largest = max(largest, size)

        if ext.lstrip(".") in ARTIFACT_EXT:
            artifact_bytes += size

        if path == "AGENTS.md" or path.endswith("/AGENTS.md"):
            has_agents = 1
        if path.startswith(".github/workflows/") and ext in {".yml", ".yaml"}:
            ci_workflows += 1
        if "/" not in path and path.lower().startswith("readme"):
            readme_bytes = size
        if ext in DOC_EXTS or path.startswith("docs/"):
            docs_bytes += size

        ext_name = ext.lstrip(".")
        if ext_name in BINARY_EXT or size > 4_000_000:
            binary_files += 1
            continue
        data = gitio.blob(repo_dir, e["blob_sha"])
        if b"\x00" in data[:8192]:
            binary_files += 1
            continue

        vendored = _is_vendored(path)
        generated = _is_generated(path)
        if vendored:
            vendored_files += 1
        if generated:
            generated_files += 1

        lines = _count_lines(data)
        if vendored or generated:
            continue

        loc_total += lines
        language = LANGUAGES.get(ext, "Other")
        bucket = lang.setdefault(language, {"files": 0, "loc": 0, "bytes": 0})
        bucket["files"] += 1
        bucket["loc"] += lines
        bucket["bytes"] += size

        if TEST_RE.search(path):
            test_files += 1
            test_loc += lines

    own_sub, ext_sub = _submodules(repo_dir, commit, paths)
    deps = _declared_deps(repo_dir, commit, paths)

    metric = {
        "files": files,
        "bytes": total_bytes,
        "loc_total": loc_total,
        "binary_files": binary_files,
        "vendored_files": vendored_files,
        "generated_files": generated_files,
        "dir_depth_max": dir_depth_max,
        "largest_file_bytes": largest,
        "test_files": test_files,
        "test_loc": test_loc,
        "docs_bytes": docs_bytes,
        "readme_bytes": readme_bytes,
        "has_agents_md": has_agents,
        "ci_workflows": ci_workflows,
        "submodules_own": own_sub,
        "submodules_external": ext_sub,
        "direct_deps": deps,
        "artifact_bytes": artifact_bytes,
        "extra_json": "{}",
    }
    languages = [
        {"language": name, **vals}
        for name, vals in sorted(lang.items(), key=lambda kv: (-kv[1]["loc"], kv[0]))
    ]
    return metric, languages
