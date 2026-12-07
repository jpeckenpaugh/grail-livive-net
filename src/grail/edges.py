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

ALIASES_PATH = Path(__file__).resolve().parents[2] / "cohorts" / "aliases.txt"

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

CREATE TABLE IF NOT EXISTS edge_span (
  id             INTEGER PRIMARY KEY,
  src_repo_id    INTEGER NOT NULL REFERENCES repo(id) ON DELETE CASCADE,
  dst_repo_id    INTEGER REFERENCES repo(id) ON DELETE SET NULL,
  dst_url        TEXT    NOT NULL,
  edge_type      TEXT    NOT NULL,
  evidence_path  TEXT    NOT NULL,
  first_anchor_id INTEGER NOT NULL REFERENCES anchor(id) ON DELETE CASCADE,
  last_anchor_id  INTEGER NOT NULL REFERENCES anchor(id) ON DELETE CASCADE,
  first_seen_ts  INTEGER NOT NULL,
  last_seen_ts   INTEGER NOT NULL,
  occurrences    INTEGER NOT NULL,
  is_open        INTEGER NOT NULL DEFAULT 0,
  UNIQUE (src_repo_id, dst_url, edge_type, evidence_path)
);
CREATE INDEX IF NOT EXISTS idx_edge_span_src ON edge_span(src_repo_id, edge_type);
CREATE INDEX IF NOT EXISTS idx_edge_span_dst ON edge_span(dst_repo_id, edge_type);
CREATE INDEX IF NOT EXISTS idx_edge_span_active ON edge_span(first_seen_ts, last_seen_ts);
"""


def load_aliases(path: str | Path | None = None) -> dict[str, str]:
    """Read ``alias target`` lines (``#`` comments and blanks ignored)."""
    source = Path(path) if path is not None else ALIASES_PATH
    try:
        text = source.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    aliases: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) != 2:
            continue
        alias, target = parts
        aliases[alias.lower()] = target
    return aliases


def _target_name(target: str) -> str:
    value = target.strip().strip("\"'")
    if "/" in value:
        value = value.rstrip("/").rsplit("/", 1)[-1]
    return _clean_name(value)


def resolve_name(name: str, targets: dict[str, object], aliases: dict[str, str]):
    """Resolve an own-repo reference to a catalog repo row, or ``None``.

    Order: exact (case-insensitive) name, explicit alias, then a unique
    ``<name>-livive-net`` match. Aliases only resolve references; they never
    create edges on their own.
    """
    key = name.strip().lower()
    if not key:
        return None
    row = targets.get(key)
    if row is not None:
        return row

    target = aliases.get(key)
    if target is not None:
        row = targets.get(_target_name(target).lower())
        if row is not None:
            return row

    return targets.get(f"{key}-livive-net")


def edge_confidence(edge_type: str) -> float:
    return CONFIDENCE.get(edge_type, 0.5)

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
    """Create the edge tables/indexes if needed. Safe to call repeatedly."""
    conn.executescript(EDGE_SCHEMA)
    if _table_exists(conn, "edge_span"):
        cols = {row[1] for row in conn.execute("PRAGMA table_info(edge_span)")}
        if "is_open" not in cols:
            conn.execute("ALTER TABLE edge_span ADD COLUMN is_open INTEGER NOT NULL DEFAULT 0")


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


def build_repo(
    conn,
    repo_row,
    repo_dir: Path,
    resolution_s: int,
    aliases: dict[str, str] | None = None,
) -> int:
    """Extract edge occurrences at every anchor for one repo.

    Returns the number of new occurrence rows. Each occurrence is later grouped
    into a presence span by :func:`build_spans`.
    """
    anchors = conn.execute(
        "SELECT * FROM anchor WHERE repo_id = ? AND resolution_s = ? "
        "ORDER BY state_ts ASC, id ASC",
        (int(repo_row["id"]), resolution_s),
    ).fetchall()
    if not anchors:
        return 0

    src_id = int(repo_row["id"])
    src_name = str(repo_row["name"])
    targets = _targets(conn)
    if aliases is None:
        aliases = load_aliases()
    inserted = 0

    def add(
        anchor,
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
                int(anchor["state_ts"]),
            ),
        )
        inserted += conn.total_changes - before

    def add_own(
        anchor, name: str, edge_type: str, evidence_path: str, confidence: float
    ) -> None:
        target = resolve_name(name, targets, aliases)
        if target is not None:
            dst_id = int(target["id"])
            dst_url = _canonical_own_url(str(target["name"]))
        else:
            dst_id = None
            # Keep the alias target (when one exists) in the URL so unresolved
            # short forms still point at the intended own-repo name.
            target_name = aliases.get(name.lower())
            dst_url = _canonical_own_url(
                _target_name(target_name) if target_name is not None else name
            )
        add(anchor, dst_id, dst_url, edge_type, evidence_path, confidence)

    for anchor in anchors:
        entries = gitio.tree_entries(repo_dir, anchor["sha"])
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
                            add_own(
                                anchor, name, "submodule", path, CONFIDENCE["submodule"]
                            )
                        continue
                    rel_name = _relative_own_name(url)
                    if rel_name is not None:
                        add_own(
                            anchor, rel_name, "submodule", path, CONFIDENCE["submodule"]
                        )
                        continue
                    add(
                        anchor,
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
                    add_own(anchor, name, "catalog", path, CONFIDENCE["catalog"])
                continue

            for name, edge_type, confidence in classify_text_refs(path, text):
                add_own(anchor, name, edge_type, path, confidence)

    return inserted


def build_spans(conn, resolution_s: int = 604800) -> int:
    """Group ``edge`` occurrences into ``edge_span`` presence intervals.

    The span covers min..max ``anchor.state_ts`` for a given
    ``(src_repo_id, dst_url, edge_type, evidence_path)``. ``occurrences`` is the
    number of anchors where it was seen; the interval does not imply contiguity.
    """
    rows = conn.execute(
        "SELECT e.src_repo_id, e.dst_repo_id, e.dst_url, e.edge_type, e.evidence_path, "
        "       e.src_anchor_id, a.state_ts "
        "FROM edge e JOIN anchor a ON a.id = e.src_anchor_id "
        "ORDER BY e.src_repo_id, e.dst_url, e.edge_type, e.evidence_path, "
        "         a.state_ts, e.src_anchor_id"
    ).fetchall()

    groups: dict[tuple, list] = {}
    for row in rows:
        key = (
            int(row["src_repo_id"]),
            str(row["dst_url"]),
            str(row["edge_type"]),
            str(row["evidence_path"]),
        )
        groups.setdefault(key, []).append(row)

    latest_anchor: dict[int, int] = {}
    for row in conn.execute(
        "SELECT repo_id, id FROM anchor WHERE resolution_s = ? "
        "ORDER BY repo_id, state_ts ASC, sha ASC",
        (resolution_s,),
    ):
        latest_anchor[int(row["repo_id"])] = int(row["id"])

    conn.execute("DELETE FROM edge_span")
    inserted = 0
    for (src_id, dst_url, edge_type, evidence_path), occurrences in groups.items():
        occurrences.sort(key=lambda r: (int(r["state_ts"]), int(r["src_anchor_id"])))
        first = occurrences[0]
        last = occurrences[-1]
        dst_id = next(
            (
                int(row["dst_repo_id"])
                for row in occurrences
                if row["dst_repo_id"] is not None
            ),
            None,
        )
        conn.execute(
            "INSERT INTO edge_span(src_repo_id, dst_repo_id, dst_url, edge_type, "
            "                     evidence_path, first_anchor_id, last_anchor_id, "
            "                     first_seen_ts, last_seen_ts, occurrences, is_open) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT DO NOTHING",
            (
                src_id,
                dst_id,
                dst_url,
                edge_type,
                evidence_path,
                int(first["src_anchor_id"]),
                int(last["src_anchor_id"]),
                int(first["state_ts"]),
                int(last["state_ts"]),
                len(occurrences),
                1 if latest_anchor.get(src_id) == int(last["src_anchor_id"]) else 0,
            ),
        )
        inserted += 1
    return inserted


def counts_by_type(conn, table: str) -> dict[str, int]:
    counts = {edge_type: 0 for edge_type in EDGE_TYPES}
    rows = conn.execute(
        f"SELECT edge_type, COUNT(*) AS n FROM {table} GROUP BY edge_type"
    )
    for row in rows:
        counts[str(row["edge_type"])] = int(row["n"])
    return counts


def build_all(conn, cache_dir, resolution_s: int = 604800) -> dict[str, int]:
    """Rebuild ``edge`` and ``edge_span``. Cached clones mean no network normally."""
    ensure_schema(conn)
    cache_dir = Path(cache_dir)
    aliases = load_aliases()
    try:
        conn.execute("DELETE FROM edge")
        conn.execute("DELETE FROM edge_span")
        repos = conn.execute("SELECT * FROM repo ORDER BY url").fetchall()
        for row in repos:
            ref = gitio.RepoRef(row["host"], row["owner"], row["name"])
            repo_dir = gitio.ensure_clone(ref, cache_dir)
            build_repo(conn, row, repo_dir, resolution_s, aliases)
        build_spans(conn, resolution_s)
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return counts_by_type(conn, "edge")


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


def _table_exists(conn, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone()
    return row is not None


def span_fields(row) -> dict:
    """Contract-v3 span fields shared by graph edges and per-repo references."""
    first_ts = int(row["first_seen_ts"])
    last_ts = int(row["last_seen_ts"])
    return {
        "first_seen_ts": first_ts,
        "first_seen": db.epoch_to_iso(first_ts),
        "last_seen_ts": last_ts,
        "last_seen": db.epoch_to_iso(last_ts),
        "occurrences": int(row["occurrences"]),
        "open": bool(row["is_open"]),
    }


def _span_rows(conn, as_of_ts: int | None = None, include_all: bool = False) -> list:
    if not _table_exists(conn, "edge_span"):
        return []
    sql = (
        "SELECT s.*, "
        "       sr.url AS src_url, "
        "       dr.name AS dst_name, dr.url AS dst_repo_url "
        "FROM edge_span s "
        "JOIN repo sr ON sr.id = s.src_repo_id "
        "LEFT JOIN repo dr ON dr.id = s.dst_repo_id"
    )
    params: list[int] = []
    if not include_all and as_of_ts is not None:
        sql += " WHERE s.first_seen_ts <= ? AND (s.is_open = 1 OR s.last_seen_ts >= ?)"
        params.extend((int(as_of_ts), int(as_of_ts)))
    return conn.execute(sql, params).fetchall()


def _window(conn) -> dict:
    if not _table_exists(conn, "edge_span"):
        first_ts = last_ts = None
    else:
        row = conn.execute(
            "SELECT MIN(first_seen_ts) AS first_ts, MAX(last_seen_ts) AS last_ts "
            "FROM edge_span"
        ).fetchone()
        first_ts = row["first_ts"]
        last_ts = row["last_ts"]
    return {
        "first_ts": _int(first_ts),
        "first": db.epoch_to_iso(first_ts) if first_ts is not None else "",
        "last_ts": _int(last_ts),
        "last": db.epoch_to_iso(last_ts) if last_ts is not None else "",
    }


def graph_payload(
    conn,
    horizon_ts: int,
    resolution_s: int = 604800,
    as_of_ts: int | None = None,
    include_all: bool = False,
) -> dict:
    """Build the deterministic graph.json payload described by export contract v3.

    Edges are spans active at ``as_of_ts`` (default: the horizon). Node degrees,
    components, and orphan flags are computed from those active spans. With
    ``include_all`` (used by the export), every span is emitted so the client can
    filter and compare any date. The top-level ``window`` always covers every
    span in the database.
    """
    at = int(horizon_ts if as_of_ts is None else as_of_ts)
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
    for row in _span_rows(conn, at, include_all=include_all):
        src_id = int(row["src_repo_id"])
        dst_id = int(row["dst_repo_id"]) if row["dst_repo_id"] is not None else None
        to_in_catalog = dst_id is not None and dst_id in catalog_ids
        if to_in_catalog:
            degrees[src_id]["out"] += 1
            degrees[dst_id]["in"] += 1
        edge_type = str(row["edge_type"])
        edges.append(
            {
                "from_slug": slugs[row["src_url"]],
                "from_url": row["src_url"],
                "to_slug": slugs.get(str(row["dst_repo_url"])) if to_in_catalog else None,
                "to_url": row["dst_url"],
                "to_in_catalog": to_in_catalog,
                "type": edge_type,
                "path": row["evidence_path"],
                "confidence": float(edge_confidence(edge_type)),
                **span_fields(row),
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
        "export_schema": 3,
        "tool_version": db.TOOL_VERSION,
        "horizon_ts": int(horizon_ts),
        "horizon": db.epoch_to_iso(horizon_ts),
        "window": _window(conn),
        "nodes": nodes,
        "edges": edges,
    }
