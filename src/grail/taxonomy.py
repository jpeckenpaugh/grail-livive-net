from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Iterable

from . import db, gitio

ROOT = Path(__file__).resolve().parents[2]
TAXONOMY_PATH = ROOT / "cohorts" / "taxonomy.json"

MAX_BLOB_BYTES = 1_000_000
UNCATEGORIZED = "uncategorized"

# Root manifests whose text is scanned by the tag rules.
ROOT_MANIFESTS = (
    "cargo.toml",
    "pyproject.toml",
    "package.json",
    ".gitmodules",
    "requirements.txt",
)

RUNNABLE_EXTS = {
    ".py", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".rs", ".go",
    ".c", ".h", ".cc", ".cpp", ".hpp", ".java", ".kt", ".swift", ".rb",
    ".php", ".cs", ".sh", ".lua", ".gd", ".zig", ".wasm", ".wat", ".vue",
    ".svelte",
}

TAXONOMY_SCHEMA = """
CREATE TABLE IF NOT EXISTS category (
  id          INTEGER PRIMARY KEY,
  slug        TEXT NOT NULL UNIQUE,
  label       TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  sort_order  INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_category_order ON category(sort_order, slug);

CREATE TABLE IF NOT EXISTS tag (
  id    INTEGER PRIMARY KEY,
  slug  TEXT NOT NULL UNIQUE,
  label TEXT NOT NULL,
  facet TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tag_facet ON tag(facet, slug);

CREATE TABLE IF NOT EXISTS repo_category (
  repo_id     INTEGER NOT NULL REFERENCES repo(id) ON DELETE CASCADE,
  category_id INTEGER NOT NULL REFERENCES category(id) ON DELETE CASCADE,
  is_primary  INTEGER NOT NULL DEFAULT 0,
  source      TEXT NOT NULL DEFAULT 'manual',
  confidence  REAL NOT NULL DEFAULT 1.0,
  PRIMARY KEY (repo_id, category_id)
);
CREATE INDEX IF NOT EXISTS idx_repo_category_category
  ON repo_category(category_id, is_primary);
CREATE INDEX IF NOT EXISTS idx_repo_category_primary
  ON repo_category(is_primary, repo_id);

CREATE TABLE IF NOT EXISTS repo_tag_span (
  id            INTEGER PRIMARY KEY,
  repo_id       INTEGER NOT NULL REFERENCES repo(id) ON DELETE CASCADE,
  tag_id        INTEGER NOT NULL REFERENCES tag(id) ON DELETE CASCADE,
  first_seen_ts INTEGER NOT NULL,
  last_seen_ts  INTEGER NOT NULL,
  occurrences   INTEGER NOT NULL,
  is_open       INTEGER NOT NULL DEFAULT 0,
  source        TEXT NOT NULL DEFAULT 'rule',
  confidence    REAL NOT NULL DEFAULT 1.0,
  UNIQUE (repo_id, tag_id)
);
CREATE INDEX IF NOT EXISTS idx_repo_tag_span_tag
  ON repo_tag_span(tag_id, is_open);
CREATE INDEX IF NOT EXISTS idx_repo_tag_span_active
  ON repo_tag_span(first_seen_ts, last_seen_ts);
"""

# Source text patterns used by ``git grep``. These cover the rules that are
# explicitly allowed to read source in docs/TAXONOMY.md.
_DETERMINISTIC_GREP = (
    r"\b(deterministic|seeded|lockstep|reproducible|byte-for-byte)\b|same seed"
)
_NO_STD_GREP = r"no_std"


# ---------------------------------------------------------------------------
# Generic text/path helpers
# ---------------------------------------------------------------------------


def _ext(path: str) -> str:
    base = path.rsplit("/", 1)[-1]
    if "." not in base:
        return ""
    return "." + base.rsplit(".", 1)[-1].lower()


def _base(path: str) -> str:
    return path.rsplit("/", 1)[-1].lower()


def _is_root(path: str) -> bool:
    return "/" not in path


def _has_word(text: str, word: str) -> bool:
    return re.search(
        rf"(?<![A-Za-z0-9_]){re.escape(word)}(?![A-Za-z0-9_])",
        text,
        re.IGNORECASE,
    ) is not None


def _has_any_word(text: str, words: Iterable[str]) -> bool:
    return any(_has_word(text, word) for word in words)


def _has_phrase(text: str, phrase: str) -> bool:
    escaped = r"\s+".join(re.escape(part) for part in phrase.split())
    return re.search(
        rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])",
        text,
        re.IGNORECASE,
    ) is not None


def _has_any_phrase(text: str, phrases: Iterable[str]) -> bool:
    return any(_has_phrase(text, phrase) for phrase in phrases)


# ---------------------------------------------------------------------------
# Taxonomy definitions
# ---------------------------------------------------------------------------


def load_taxonomy(path: str | Path | None = None) -> dict:
    """Load the machine-readable taxonomy (categories, tags, assignments)."""
    source = Path(path) if path is not None else TAXONOMY_PATH
    data = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data.get("categories"), list) or not isinstance(data.get("tags"), list):
        raise ValueError(f"{source}: taxonomy needs categories and tags lists")
    return data


def _table_exists(conn, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone()
    return row is not None


def ensure_schema(conn) -> None:
    """Create taxonomy tables/indexes if needed. Safe to call repeatedly."""
    conn.executescript(TAXONOMY_SCHEMA)
    # Forward-compatible column migration for databases created by earlier
    # v0.2.0 snapshots.
    migrations = {
        "category": {
            "description": "TEXT NOT NULL DEFAULT ''",
            "sort_order": "INTEGER NOT NULL DEFAULT 0",
        },
        "tag": {"facet": "TEXT NOT NULL DEFAULT 'technique'"},
        "repo_category": {
            "source": "TEXT NOT NULL DEFAULT 'manual'",
            "confidence": "REAL NOT NULL DEFAULT 1.0",
        },
        "repo_tag_span": {
            "occurrences": "INTEGER NOT NULL DEFAULT 0",
            "is_open": "INTEGER NOT NULL DEFAULT 0",
            "source": "TEXT NOT NULL DEFAULT 'rule'",
            "confidence": "REAL NOT NULL DEFAULT 1.0",
        },
    }
    for table, columns in migrations.items():
        if not _table_exists(conn, table):
            continue
        present = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        for column, ddl in columns.items():
            if column not in present:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def sync_definitions(conn, data: dict) -> None:
    """Upsert category/tag definitions from ``cohorts/taxonomy.json``."""
    for category in data.get("categories", []):
        conn.execute(
            "INSERT INTO category(slug, label, description, sort_order) "
            "VALUES(?, ?, ?, ?) "
            "ON CONFLICT(slug) DO UPDATE SET label = excluded.label, "
            "  description = excluded.description, sort_order = excluded.sort_order",
            (
                str(category["slug"]),
                str(category["label"]),
                str(category.get("description") or ""),
                int(category.get("order") or 0),
            ),
        )
    for tag in data.get("tags", []):
        conn.execute(
            "INSERT INTO tag(slug, label, facet) VALUES(?, ?, ?) "
            "ON CONFLICT(slug) DO UPDATE SET label = excluded.label, "
            "  facet = excluded.facet",
            (str(tag["slug"]), str(tag["label"]), str(tag["facet"])),
        )


# ---------------------------------------------------------------------------
# Tag rules
# ---------------------------------------------------------------------------


def evaluate_tags(
    entries: Iterable[dict],
    readme_text: str = "",
    manifests: dict[str, str] | None = None,
    source_text: str = "",
) -> set[str]:
    """Apply the deterministic tag rules to a snapshot.

    ``entries`` are ``gitio.tree_entries``-shaped dicts (only ``path`` is
    required). ``manifests`` is keyed by lower-case basename. ``source_text`` is
    the result of a source scan for rules that may read source and is expected
    to contain the matched words (for example ``no_std``).
    """
    paths = [str(entry["path"]).lower() for entry in entries]
    bases = {_base(path) for path in paths}
    exts = {_ext(path) for path in paths}
    roots = {path for path in paths if _is_root(path)}

    manifest_texts = {
        str(name).lower(): str(text)
        for name, text in (manifests or {}).items()
    }
    manifest_text = "\n".join(manifest_texts.values()).lower()
    readme = (readme_text or "").lower()
    source = (source_text or "").lower()
    text = "\n".join((readme, manifest_text))
    readme_source = "\n".join((readme, source))

    tags: set[str] = set()

    has_markdown = ".md" in exts
    has_runnable_source = bool(exts & RUNNABLE_EXTS)
    has_root_index = "index.html" in roots
    cargo = manifest_texts.get("cargo.toml", "").lower()
    pyproject = manifest_texts.get("pyproject.toml", "").lower()
    package_json = manifest_texts.get("package.json", "").lower()

    # --- artifacts -------------------------------------------------------
    if (
        _has_any_word(readme, ("essay", "article", "notes", "publication"))
        or (has_markdown and not has_runnable_source)
    ):
        tags.add("article")

    if ".csv" in exts or ".tsv" in exts or _has_any_word(text, ("dataset", "corpus")):
        tags.add("dataset")

    if (
        has_root_index
        or any(path.startswith("demos/") or "/demos/" in path for path in paths)
        or _has_any_phrase(readme, ("live demo", "play now"))
    ):
        tags.add("demo")

    if (
        "lib.rs" in bases
        or "[lib]" in cargo
        or "[build-system]" in pyproject
        or _has_any_word(readme, ("library", "toolkit"))
    ):
        tags.add("library")

    if (
        bool(exts & {".onnx", ".pt", ".pth", ".safetensors"})
        or _has_any_phrase(text, ("trained model", "neural network"))
        or _has_any_word(text, ("weights", "checkpoint", "llm", "transformer"))
    ):
        tags.add("model")

    cli_entry = (
        "[project.scripts]" in pyproject
        or '"bin"' in package_json
        or "[[bin]]" in cargo
        or any(path.startswith("bin/") for path in paths)
    )
    if (
        _has_any_word(readme, ("toolkit", "cli", "utility"))
        or _has_phrase(readme, "developer tool")
        or cli_entry
    ):
        tags.add("tool")

    # --- platforms -------------------------------------------------------
    if has_root_index or ".html" in exts:
        tags.add("browser")

    if (
        _has_any_word(readme, ("cli", "command-line", "terminal"))
        or cli_entry
    ):
        tags.add("cli")

    if (
        _has_word(readme, "edge")
        or _has_any_phrase(readme, ("local-first", "offline-capable"))
    ):
        tags.add("edge")

    server_deps = re.search(
        r"\b(fastapi|uvicorn|flask|express|fastify)\b", text
    )
    if server_deps or _has_any_phrase(
        readme,
        ("backend service", "rest api", "json api", "server-side"),
    ):
        tags.add("server")

    # --- techniques ------------------------------------------------------
    if _has_word(readme, "asl") or _has_phrase(readme, "sign language"):
        tags.add("asl")

    if (
        _has_phrase(readme, "computer vision")
        or _has_any_word(readme, ("ocr", "mnist"))
        or _has_any_phrase(
            readme,
            (
                "pose estimation",
                "image classification",
                "object detection",
            ),
        )
    ):
        tags.add("computer-vision")

    if re.search(
        r"\b(deterministic|seeded|lockstep|reproducible|byte-for-byte)\b|same seed",
        readme_source,
        re.IGNORECASE,
    ):
        tags.add("deterministic")

    if (
        ".gd" in exts
        or ".tscn" in exts
        or any(_base(path) == "project.godot" for path in paths)
    ):
        tags.add("godot")

    if exts & {".js", ".mjs", ".cjs", ".jsx"}:
        tags.add("javascript")

    if _has_word(text, "mcp") or _has_phrase(text, "model context protocol"):
        tags.add("mcp")

    if "no_std" in readme_source:
        tags.add("no_std")

    if ".onnx" in exts or "onnx" in text:
        tags.add("onnx")

    if _has_any_word(readme, ("pyodide", "pygbag")):
        tags.add("pyodide")

    if (
        ".py" in exts
        or "requirements.txt" in bases
        or "pyproject.toml" in bases
    ):
        tags.add("python")

    if _has_word(readme, "rag") or _has_any_phrase(
        readme, ("retrieval-augmented", "retrieval augmented")
    ):
        tags.add("rag")

    if (
        _has_phrase(readme, "reinforcement learning")
        or _has_any_word(
            readme,
            ("rl", "policy", "gymnasium", "stable-baselines"),
        )
    ):
        tags.add("rl")

    if "cargo.toml" in bases or ".rs" in exts:
        tags.add("rust")

    if (
        exts & {".db", ".sqlite"}
        or _has_any_word(text, ("sqlite", "sql.js", "better-sqlite3"))
    ):
        tags.add("sqlite")

    if (
        _has_any_phrase(readme, ("no build", "zero-build", "dependency-free"))
        or _has_word(readme, "static")
        or (has_root_index and "package.json" not in roots)
    ):
        tags.add("static")

    if (
        _has_word(readme, "tts")
        or _has_any_phrase(
            readme,
            ("text-to-speech", "voice cloning", "speech synthesis"),
        )
        or _has_any_word(readme, ("kokoro", "chatterbox"))
    ):
        tags.add("tts")

    if exts & {".ts", ".tsx"} or "tsconfig.json" in bases:
        tags.add("typescript")

    if (
        exts & {".wasm", ".wat"}
        or _has_any_word(text, ("webassembly", "wasm"))
    ):
        tags.add("wasm")

    if _has_word(text, "webgpu"):
        tags.add("webgpu")

    if _has_word(text, "webllm"):
        tags.add("webllm")

    return tags


def _blob_text(repo_dir: Path, entry: dict) -> str | None:
    if int(entry.get("size") or 0) > MAX_BLOB_BYTES:
        return None
    try:
        data = gitio.blob(repo_dir, entry["blob_sha"])
    except Exception:
        return None
    if b"\x00" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace")


def _read_root_readme(repo_dir: Path, entries: list[dict]) -> str:
    for entry in entries:
        path = entry["path"]
        if _is_root(path) and _base(path).startswith("readme"):
            return _blob_text(repo_dir, entry) or ""
    return ""


def _read_root_manifests(repo_dir: Path, entries: list[dict]) -> dict[str, str]:
    manifests: dict[str, str] = {}
    for entry in entries:
        path = entry["path"]
        if not _is_root(path):
            continue
        basename = _base(path)
        if basename not in ROOT_MANIFESTS:
            continue
        text = _blob_text(repo_dir, entry)
        if text is not None:
            manifests[basename] = text
    return manifests


def _tree_grep(repo_dir: Path, sha: str, pattern: str, pathspec: str | None = None) -> bool:
    cmd = [
        "git", "-C", str(repo_dir), "grep", "-I", "-i", "-l", "-E",
        "-e", pattern, sha,
    ]
    if pathspec is not None:
        cmd += ["--", pathspec]
    result = subprocess.run(cmd, capture_output=True, text=True)
    return result.returncode == 0


def derive_tags(repo_dir: Path, sha: str) -> set[str]:
    """Read the tree/README/manifests at ``sha`` and return matched tag slugs."""
    entries = gitio.tree_entries(repo_dir, sha)
    readme = _read_root_readme(repo_dir, entries)
    manifests = _read_root_manifests(repo_dir, entries)

    source_bits: list[str] = []
    if _tree_grep(repo_dir, sha, _DETERMINISTIC_GREP):
        source_bits.append("deterministic")
    if _tree_grep(repo_dir, sha, _NO_STD_GREP, "*.rs"):
        source_bits.append("no_std")

    return evaluate_tags(entries, readme, manifests, " ".join(source_bits))


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------


def _assign_categories(conn, repo_id: int, spec: dict, category_ids: dict[str, int]) -> None:
    primary = str(spec.get("primary") or "")
    if primary and primary != UNCATEGORIZED and primary in category_ids:
        conn.execute(
            "INSERT INTO repo_category(repo_id, category_id, is_primary, source, confidence) "
            "VALUES(?, ?, 1, 'manual', 1.0) "
            "ON CONFLICT(repo_id, category_id) DO UPDATE SET is_primary = 1",
            (repo_id, category_ids[primary]),
        )
    for secondary in spec.get("secondary") or []:
        secondary = str(secondary)
        if secondary == primary or secondary == UNCATEGORIZED:
            continue
        if secondary not in category_ids:
            continue
        conn.execute(
            "INSERT INTO repo_category(repo_id, category_id, is_primary, source, confidence) "
            "VALUES(?, ?, 0, 'manual', 1.0) "
            "ON CONFLICT(repo_id, category_id) DO UPDATE SET is_primary = 0",
            (repo_id, category_ids[secondary]),
        )


def build_all(conn, cache_dir, resolution_s: int = 604800) -> dict:
    """Rebuild category assignments and tag spans for the whole catalog."""
    ensure_schema(conn)
    data = load_taxonomy()
    cache_dir = Path(cache_dir)

    try:
        sync_definitions(conn, data)
        conn.execute("DELETE FROM repo_category")
        conn.execute("DELETE FROM repo_tag_span")

        category_ids = {
            str(row["slug"]): int(row["id"])
            for row in conn.execute("SELECT id, slug FROM category")
        }
        tag_ids = {
            str(row["slug"]): int(row["id"])
            for row in conn.execute("SELECT id, slug FROM tag")
        }

        repos = conn.execute("SELECT * FROM repo ORDER BY url").fetchall()
        assignments = data.get("repo_categories") or {}
        for repo in repos:
            spec = assignments.get(str(repo["name"]))
            if spec:
                _assign_categories(conn, int(repo["id"]), spec, category_ids)

        for repo in repos:
            repo_id = int(repo["id"])
            anchors = conn.execute(
                "SELECT * FROM anchor WHERE repo_id = ? AND resolution_s = ? "
                "ORDER BY state_ts ASC, id ASC",
                (repo_id, resolution_s),
            ).fetchall()
            if not anchors:
                continue

            ref = gitio.RepoRef(repo["host"], repo["owner"], repo["name"])
            repo_dir = gitio.ensure_clone(ref, cache_dir)

            observations: dict[int, list[tuple[int, int]]] = {}
            for anchor in anchors:
                for slug in derive_tags(repo_dir, anchor["sha"]):
                    tag_id = tag_ids.get(slug)
                    if tag_id is None:
                        continue
                    observations.setdefault(tag_id, []).append(
                        (int(anchor["state_ts"]), int(anchor["id"]))
                    )

            latest_id = int(anchors[-1]["id"])
            for tag_id, seen in sorted(observations.items()):
                seen.sort(key=lambda item: (item[0], item[1]))
                first_ts = seen[0][0]
                last_ts, last_id = seen[-1]
                conn.execute(
                    "INSERT INTO repo_tag_span(repo_id, tag_id, first_seen_ts, "
                    "       last_seen_ts, occurrences, is_open, source, confidence) "
                    "VALUES(?, ?, ?, ?, ?, ?, 'rule', 1.0) "
                    "ON CONFLICT(repo_id, tag_id) DO UPDATE SET "
                    "  first_seen_ts = excluded.first_seen_ts, "
                    "  last_seen_ts = excluded.last_seen_ts, "
                    "  occurrences = excluded.occurrences, "
                    "  is_open = excluded.is_open",
                    (
                        repo_id,
                        tag_id,
                        first_ts,
                        last_ts,
                        len(seen),
                        1 if last_id == latest_id else 0,
                    ),
                )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return coverage(conn)


# ---------------------------------------------------------------------------
# Coverage and export helpers
# ---------------------------------------------------------------------------


def _int(value) -> int:
    return int(value) if value is not None else 0


def coverage(conn) -> dict:
    """Report category/tag coverage for the current catalog."""
    ensure_schema(conn)
    total_repos = _int(conn.execute("SELECT COUNT(*) FROM repo").fetchone()[0])
    categorized = _int(
        conn.execute("SELECT COUNT(DISTINCT repo_id) FROM repo_category").fetchone()[0]
    )
    multi = _int(
        conn.execute(
            "SELECT COUNT(*) FROM ("
            "  SELECT repo_id FROM repo_category GROUP BY repo_id HAVING COUNT(*) > 1"
            ")"
        ).fetchone()[0]
    )

    categories = []
    for row in conn.execute(
        "SELECT c.slug, c.label, c.sort_order, "
        "       COUNT(rc.repo_id) AS assignments, "
        "       COUNT(DISTINCT rc.repo_id) AS unique_repos, "
        "       SUM(CASE WHEN rc.is_primary = 1 THEN 1 ELSE 0 END) AS primary_count, "
        "       SUM(CASE WHEN rc.is_primary = 0 THEN 1 ELSE 0 END) AS secondary_count "
        "FROM category c LEFT JOIN repo_category rc ON rc.category_id = c.id "
        "GROUP BY c.id ORDER BY c.sort_order, c.slug"
    ):
        categories.append(
            {
                "slug": str(row["slug"]),
                "label": str(row["label"]),
                "order": int(row["sort_order"]),
                "unique": _int(row["unique_repos"]),
                "assignments": _int(row["assignments"]),
                "primary": _int(row["primary_count"]),
                "secondary": _int(row["secondary_count"]),
            }
        )

    tags = []
    for row in conn.execute(
        "SELECT t.slug, t.label, t.facet, COUNT(s.repo_id) AS repos, "
        "       SUM(CASE WHEN s.is_open = 1 THEN 1 ELSE 0 END) AS open "
        "FROM tag t LEFT JOIN repo_tag_span s ON s.tag_id = t.id "
        "GROUP BY t.id ORDER BY t.facet, t.slug"
    ):
        tags.append(
            {
                "slug": str(row["slug"]),
                "label": str(row["label"]),
                "facet": str(row["facet"]),
                "repos": _int(row["repos"]),
                "open": _int(row["open"]),
            }
        )

    return {
        "repos": total_repos,
        "categorized": categorized,
        "uncategorized": total_repos - categorized,
        "multi_assignment": multi,
        "categories": categories,
        "tags": tags,
        "tag_spans": sum(tag["repos"] for tag in tags),
    }


def _taxonomy_tables(conn) -> bool:
    return _table_exists(conn, "category") and _table_exists(conn, "tag")


def repo_categories(conn, repo_id: int) -> list[dict]:
    """Export-v4 categories for one repo: primary first, then label."""
    if not _taxonomy_tables(conn):
        return []
    rows = conn.execute(
        "SELECT c.slug, c.label, rc.is_primary "
        "FROM repo_category rc JOIN category c ON c.id = rc.category_id "
        "WHERE rc.repo_id = ? "
        "ORDER BY rc.is_primary DESC, c.label ASC, c.slug ASC",
        (repo_id,),
    ).fetchall()
    return [
        {
            "slug": str(row["slug"]),
            "label": str(row["label"]),
            "primary": bool(row["is_primary"]),
        }
        for row in rows
    ]


def repo_tags(conn, repo_id: int) -> list[dict]:
    """Export-v4 tag spans for one repo: facet, then label."""
    if not _taxonomy_tables(conn) or not _table_exists(conn, "repo_tag_span"):
        return []
    rows = conn.execute(
        "SELECT t.slug, t.label, t.facet, s.first_seen_ts, s.last_seen_ts, "
        "       s.occurrences, s.is_open "
        "FROM repo_tag_span s JOIN tag t ON t.id = s.tag_id "
        "WHERE s.repo_id = ? ORDER BY t.facet ASC, t.label ASC, t.slug ASC",
        (repo_id,),
    ).fetchall()
    return [
        {
            "slug": str(row["slug"]),
            "label": str(row["label"]),
            "facet": str(row["facet"]),
            "first_seen_ts": int(row["first_seen_ts"]),
            "first_seen": db.epoch_to_iso(int(row["first_seen_ts"])),
            "last_seen_ts": int(row["last_seen_ts"]),
            "last_seen": db.epoch_to_iso(int(row["last_seen_ts"])),
            "occurrences": int(row["occurrences"]),
            "open": bool(row["is_open"]),
        }
        for row in rows
    ]


def manifest_taxonomy(conn) -> dict:
    """Export-v4 manifest taxonomy block."""
    if not _taxonomy_tables(conn):
        return {"categories": [], "tags": []}
    categories = [
        {
            "slug": str(row["slug"]),
            "label": str(row["label"]),
            "description": str(row["description"]),
            "order": int(row["sort_order"]),
        }
        for row in conn.execute(
            "SELECT slug, label, description, sort_order FROM category "
            "ORDER BY sort_order ASC, slug ASC"
        )
    ]
    tags = [
        {
            "slug": str(row["slug"]),
            "label": str(row["label"]),
            "facet": str(row["facet"]),
        }
        for row in conn.execute(
            "SELECT slug, label, facet FROM tag ORDER BY facet ASC, slug ASC"
        )
    ]
    return {"categories": categories, "tags": tags}


def all_repo_facets(conn) -> dict[int, dict[str, list[str]]]:
    """Slug arrays for graph nodes, keyed by repo id.

    Categories are current/editorial, primary first. Tags are the ones open at
    the repo's latest anchor (``is_open``), sorted by slug.
    """
    facets: dict[int, dict[str, list[str]]] = {}
    if not _taxonomy_tables(conn):
        return facets

    for row in conn.execute(
        "SELECT rc.repo_id, c.slug, c.label "
        "FROM repo_category rc JOIN category c ON c.id = rc.category_id "
        "ORDER BY rc.repo_id, rc.is_primary DESC, c.label ASC, c.slug ASC"
    ):
        facets.setdefault(int(row["repo_id"]), {"categories": [], "tags": []})[
            "categories"
        ].append(str(row["slug"]))

    if _table_exists(conn, "repo_tag_span"):
        for row in conn.execute(
            "SELECT s.repo_id, t.slug FROM repo_tag_span s "
            "JOIN tag t ON t.id = s.tag_id WHERE s.is_open = 1 "
            "ORDER BY s.repo_id, t.slug ASC"
        ):
            facets.setdefault(int(row["repo_id"]), {"categories": [], "tags": []})[
                "tags"
            ].append(str(row["slug"]))
    return facets
