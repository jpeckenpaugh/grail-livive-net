from __future__ import annotations

import re
from pathlib import Path

from . import db, gitio
from .metrics import BINARY_EXT

EDGE_TYPES = ("submodule", "catalog", "link", "mention", "external")
CONFIDENCE = {
    "submodule": 1.0,
    "catalog": 0.9,
    "link": 0.7,
    "mention": 0.4,
    "external": 0.5,
}

TEXT_EXTS = {".md", ".txt", ".html", ".yml", ".yaml", ".toml", ".json", ".py"}
MAX_TEXT_BYTES = 1_000_000

EDGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS edge (
  id            INTEGER PRIMARY KEY,
  src_repo_id   INTEGER NOT NULL REFERENCES repo(id) ON DELETE CASCADE,
  src_anchor_id INTEGER NOT NULL REFERENCES anchor(id) ON DELETE CASCADE,
  src_sha       TEXT    NOT NULL,
  dst_repo_id   INTEGER REFERENCES repo(id) ON DELETE SET NULL,
  dst_url       TEXT    NOT NULL,
  edge_type     TEXT    NOT NULL,
  evidence_path TEXT    NOT NULL,
  confidence    REAL    NOT NULL,
  observed_at   INTEGER NOT NULL,
  UNIQUE (src_repo_id, src_anchor_id, dst_url, edge_type, evidence_path)
);
CREATE INDEX IF NOT EXISTS idx_edge_src ON edge(src_repo_id, edge_type);
CREATE INDEX IF NOT EXISTS idx_edge_dst ON edge(dst_repo_id, edge_type);
"""

# https://github.com/jpeckenpaugh/name, https://github.com/jpeckenpaugh/name.git
_GITHUB_REF_RE = re.compile(
    r"github\.com[:/]jpeckenpaugh/([A-Za-z0-9._-]+)", re.IGNORECASE
)
# git@github.com:jpeckenpaugh/name and jpeckenpaugh/name.git
_SHORT_REF_RE = re.compile(
    r"(?<![\w.-])jpeckenpaugh/([A-Za-z0-9._-]+)\.git(?![\w-]|\.\w)", re.IGNORECASE
)

# Markdown/HTML contexts immediately before the `github.com` in a URL.
_URL_PREFIX_RE = re.compile(
    r"(?:"
    r"\]\(\s*<?\s*(?:https?://)?"
    r"|(?:href|src)\s*=\s*[\"']?\s*(?:https?://)?"
    r"|<(?:https?://)?"
    r"|\]\s*:\s*(?:https?://)?"
    r")$",
    re.IGNORECASE,
)


def ensure_schema(conn) -> None:
    """Create the edge table/indexes if needed. Safe to call repeatedly."""
    conn.executescript(EDGE_SCHEMA)


def _ext(path: str) -> str:
    name = path.rsplit("/", 1)[-1]
    if "." not in name:
        return ""
    return "." + name.rsplit(".", 1)[-1].lower()


def _clean_name(raw: str) -> str:
    name = raw.strip()
    name = re.sub(r"\.git$", "", name, flags=re.IGNORECASE)
    return name.strip(".,;:")


def _ref_matches(text: str) -> list[tuple[int, str]]:
    matches: list[tuple[int, str]] = []
    for regex in (_GITHUB_REF_RE, _SHORT_REF_RE):
        for m in regex.finditer(text):
            name = _clean_name(m.group(1))
            if name:
                matches.append((m.start(), name))
    matches.sort(key=lambda item: item[0])
    return matches


def parse_gitmodules(text: str) -> list[tuple[str, str]]:
    """Return ``(url, path)`` pairs from a .gitmodules document, in file order."""
    result: list[tuple[str, str]] = []
    url: str | None = None
    path: str | None = None
    in_section = False

    def flush() -> None:
        nonlocal url, path
        if url and path:
            result.append((url.strip().strip("\"'"), path.strip().strip("\"'")))
        url = None
        path = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and line.endswith("]"):
            flush()
            in_section = line.lower().startswith("[submodule")
            continue
        if not in_section or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().lower()
        if key == "url":
            url = value.strip()
        elif key == "path":
            path = value.strip()
    flush()
    return result


def extract_refs(text: str) -> list[str]:
    """Extract own-repo names, deduped in first-seen order."""
    names: list[str] = []
    seen: set[str] = set()
    for _, name in _ref_matches(text):
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        names.append(name)
    return names


def text_candidate(path: str) -> bool:
    """True when the path is a text file type we scan for references."""
    return _ext(path) in TEXT_EXTS


def normalize_external_url(raw: str) -> str:
    """Normalize an external submodule URL to a stable host/owner/name form."""
    value = raw.strip().strip("\"'")
    try:
        return gitio.parse_repo_url(value).url
    except ValueError:
        value = re.sub(r"^git@([^:]+):", r"\1/", value)
        value = re.sub(r"^(?:ssh://|https?://)", "", value)
        value = re.sub(r"\.git$", "", value, flags=re.IGNORECASE)
        return value.strip("/")


def _has_url_form(text: str, name: str) -> bool:
    key = name.lower()
    for start, matched in _ref_matches(text):
        if matched.lower() != key:
            continue
        prefix = text[max(0, start - 96):start]
        if _URL_PREFIX_RE.search(prefix):
            return True
    return False


def classify_text_refs(path: str, text: str) -> list[tuple[str, str, float]]:
    """Classify own-repo references in a text file as link (0.7) or mention (0.4)."""
    result: list[tuple[str, str, float]] = []
    for name in extract_refs(text):
        if _has_url_form(text, name):
            result.append((name, "link", CONFIDENCE["link"]))
        else:
            result.append((name, "mention", CONFIDENCE["mention"]))
    return result


def latest_anchor(conn, repo_id: int, resolution_s: int):
    """Return the newest anchor row for a repo/resolution, or None."""
    return conn.execute(
        "SELECT * FROM anchor WHERE repo_id = ? AND resolution_s = ? "
        "ORDER BY state_ts DESC, period_start_ts DESC, sha DESC LIMIT 1",
        (repo_id, resolution_s),
    ).fetchone()


def _targets(conn) -> dict[str, object]:
    rows = conn.execute("SELECT * FROM repo").fetchall()
    return {str(row["name"]).lower(): row for row in rows}


def _canonical_own_url(name: str) -> str:
    return f"github.com/jpeckenpaugh/{name}"


def _relative_own_name(url: str) -> str | None:
    value = url.strip().strip("\"'")
    if not (value.startswith("./") or value.startswith("../")):
        return None
    if "://" in value or value.startswith("git@"):
        return None
    name = value.rstrip("/").rsplit("/", 1)[-1]
    name = _clean_name(name)
    return name or None


def _read_entry(repo_dir: Path, entry: dict) -> str | None:
    try:
        data = gitio.blob(repo_dir, entry["blob_sha"])
    except Exception:
        return None
    if b"\x00" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace")


def build_repo(conn, repo_row, repo_dir: Path, resolution_s: int) -> int:
    """Extract edges for one repo at its latest anchor. Returns rows inserted."""
    anchor = latest_anchor(conn, int(repo_row["id"]), resolution_s)
    if anchor is None:
        return 0

    src_id = int(repo_row["id"])
    src_name = str(repo_row["name"])
    entries = gitio.tree_entries(repo_dir, anchor["sha"])
    targets = _targets(conn)
    observed_at = db.utc_now()
    inserted = 0

    def add(
        dst_repo_id: int | None,
        dst_url: str,
        edge_type: str,
        evidence_path: str,
        confidence: float,
    ) -> None:
        nonlocal inserted
        if dst_repo_id == src_id:
            return
        if dst_repo_id is None and edge_type != "external":
            # An own-repo URL outside the catalog is still a self-reference.
            if dst_url.rsplit("/", 1)[-1].lower() == src_name.lower():
                return
        before = conn.total_changes
        conn.execute(
            "INSERT INTO edge(src_repo_id, src_anchor_id, src_sha, dst_repo_id, dst_url, "
            "                 edge_type, evidence_path, confidence, observed_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT DO NOTHING",
            (
                src_id,
                int(anchor["id"]),
                anchor["sha"],
                dst_repo_id,
                dst_url,
                edge_type,
                evidence_path,
                float(confidence),
                observed_at,
            ),
        )
        inserted += conn.total_changes - before

    def add_own(name: str, edge_type: str, evidence_path: str, confidence: float) -> None:
        target = targets.get(name.lower())
        dst_id = int(target["id"]) if target is not None else None
        dst_url = _canonical_own_url(str(target["name"]) if target is not None else name)
        add(dst_id, dst_url, edge_type, evidence_path, confidence)

    for entry in entries:
        path = entry["path"]
        if entry["size"] > MAX_TEXT_BYTES:
            continue

        base = path.rsplit("/", 1)[-1].lower()
        if base == ".gitmodules":
            text = _read_entry(repo_dir, entry)
            if text is None:
                continue
            for url, _sub_path in parse_gitmodules(text):
                names = extract_refs(url)
                if names:
                    for name in names:
                        add_own(name, "submodule", path, CONFIDENCE["submodule"])
                    continue
                rel_name = _relative_own_name(url)
                if rel_name is not None:
                    add_own(rel_name, "submodule", path, CONFIDENCE["submodule"])
                    continue
                add(
                    None,
                    normalize_external_url(url),
                    "external",
                    path,
                    CONFIDENCE["external"],
                )
            continue

        if not text_candidate(path):
            continue

        text = _read_entry(repo_dir, entry)
        if text is None:
            continue

        if base == "projects.json":
            for name in extract_refs(text):
                add_own(name, "catalog", path, CONFIDENCE["catalog"])
            continue

        for name, edge_type, confidence in classify_text_refs(path, text):
            add_own(name, edge_type, path, confidence)

    return inserted


def build_all(conn, cache_dir, resolution_s: int = 604800) -> dict[str, int]:
    """Rebuild the whole edge table. Cached clones mean no network in the common case."""
    ensure_schema(conn)
    cache_dir = Path(cache_dir)
    conn.execute("DELETE FROM edge")
    try:
        repos = conn.execute("SELECT * FROM repo ORDER BY url").fetchall()
        for row in repos:
            ref = gitio.RepoRef(row["host"], row["owner"], row["name"])
            repo_dir = gitio.ensure_clone(ref, cache_dir)
            build_repo(conn, row, repo_dir, resolution_s)
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    counts = {edge_type: 0 for edge_type in EDGE_TYPES}
    for row in conn.execute(
        "SELECT edge_type, COUNT(*) AS n FROM edge GROUP BY edge_type"
    ):
        counts[str(row["edge_type"])] = int(row["n"])
    return counts


def _int(value) -> int:
    return int(value) if value is not None else 0


def _slug_map(repos) -> dict[str, str]:
    counts: dict[str, int] = {}
    for repo in repos:
        counts[repo["name"]] = counts.get(repo["name"], 0) + 1
    return {
        repo["url"]: (
            f"{repo['name']}-{repo['owner']}" if counts[repo["name"]] > 1 else repo["name"]
        )
        for repo in repos
    }


def _edge_rows(conn) -> list:
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'edge'"
    ).fetchone()
    if not exists:
        return []
    return conn.execute(
        "SELECT e.*, "
        "       sr.url AS src_url, "
        "       dr.name AS dst_name, dr.url AS dst_repo_url "
        "FROM edge e "
        "JOIN repo sr ON sr.id = e.src_repo_id "
        "LEFT JOIN repo dr ON dr.id = e.dst_repo_id"
    ).fetchall()


def graph_payload(conn, horizon_ts: int, resolution_s: int = 604800) -> dict:
    """Build the deterministic graph.json payload described by export contract v2."""
    repos = conn.execute(
        "SELECT * FROM repo ORDER BY COALESCE(created_ts, 0), name, url"
    ).fetchall()
    slugs = _slug_map(repos)
    catalog_ids = {int(repo["id"]) for repo in repos}

    latest: dict[int, object] = {}
    for repo in repos:
        anchor = conn.execute(
            "SELECT * FROM anchor WHERE repo_id = ? AND resolution_s = ? "
            "ORDER BY state_ts DESC, sha DESC LIMIT 1",
            (repo["id"], resolution_s),
        ).fetchone()
        if anchor is None:
            anchor = conn.execute(
                "SELECT * FROM anchor WHERE repo_id = ? "
                "ORDER BY state_ts DESC, resolution_s ASC, sha DESC LIMIT 1",
                (repo["id"],),
            ).fetchone()
        latest[int(repo["id"])] = anchor

    degrees = {repo_id: {"out": 0, "in": 0} for repo_id in catalog_ids}
    edges: list[dict] = []
    for row in _edge_rows(conn):
        src_id = int(row["src_repo_id"])
        dst_id = int(row["dst_repo_id"]) if row["dst_repo_id"] is not None else None
        to_in_catalog = dst_id is not None and dst_id in catalog_ids
        if to_in_catalog:
            degrees[src_id]["out"] += 1
            degrees[dst_id]["in"] += 1
        edges.append(
            {
                "from_slug": slugs[row["src_url"]],
                "from_url": row["src_url"],
                "to_slug": slugs.get(str(row["dst_repo_url"])) if to_in_catalog else None,
                "to_url": row["dst_url"],
                "to_in_catalog": to_in_catalog,
                "type": row["edge_type"],
                "path": row["evidence_path"],
                "confidence": float(row["confidence"]),
                "_src_id": src_id,
                "_dst_id": dst_id if to_in_catalog else None,
            }
        )
    edges.sort(
        key=lambda e: (
            e["from_slug"],
            e["to_slug"] or "",
            e["type"],
            e["path"],
            e["to_url"] or "",
        )
    )

    parent = {repo_id: repo_id for repo_id in catalog_ids}

    def find(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for edge in edges:
        if edge["_dst_id"] is not None:
            union(edge["_src_id"], edge["_dst_id"])

    nodes: list[dict] = []
    component_by_root: dict[int, int] = {}
    for repo in repos:
        repo_id = int(repo["id"])
        anchor = latest[repo_id]
        root = find(repo_id)
        if root not in component_by_root:
            component_by_root[root] = len(component_by_root)
        out_degree = degrees[repo_id]["out"]
        in_degree = degrees[repo_id]["in"]
        nodes.append(
            {
                "slug": slugs[repo["url"]],
                "url": repo["url"],
                "name": repo["name"],
                "owner": repo["owner"],
                "created_ts": _int(repo["created_ts"]),
                "created": db.epoch_to_iso(repo["created_ts"]),
                "anchor_sha": anchor["sha"] if anchor is not None else "",
                "anchor_state_ts": _int(anchor["state_ts"]) if anchor is not None else 0,
                "anchor_state": (
                    db.epoch_to_iso(anchor["state_ts"]) if anchor is not None else ""
                ),
                "out_degree": out_degree,
                "in_degree": in_degree,
                "component": component_by_root[root],
                "orphan": out_degree == 0 and in_degree == 0,
            }
        )

    for edge in edges:
        edge.pop("_src_id")
        edge.pop("_dst_id")

    return {
        "export_schema": 2,
        "tool_version": db.TOOL_VERSION,
        "horizon_ts": int(horizon_ts),
        "horizon": db.epoch_to_iso(horizon_ts),
        "nodes": nodes,
        "edges": edges,
    }
