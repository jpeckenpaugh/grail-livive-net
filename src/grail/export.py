from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from . import atlas, db, edges, taxonomy

EXPORT_SCHEMA = 4


def canonical_bytes(obj) -> bytes:
    """Canonical JSON bytes: sorted keys, 2-space indent, UTF-8, one trailing newline."""
    text = json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False)
    return (text + "\n").encode("utf-8")


def _resolution_label(seconds: int) -> str:
    if seconds % 86400 == 0:
        return f"{seconds // 86400}d"
    if seconds % 3600 == 0:
        return f"{seconds // 3600}h"
    if seconds % 60 == 0:
        return f"{seconds // 60}m"
    return f"{seconds}s"


def _int(value) -> int:
    return int(value) if value is not None else 0


def _repo_obj(repo, slug: str) -> dict:
    return {
        "slug": slug,
        "url": repo["url"],
        "host": repo["host"],
        "owner": repo["owner"],
        "name": repo["name"],
        "is_fork": bool(repo["is_fork"]),
        "created_ts": _int(repo["created_ts"]),
        "created": db.epoch_to_iso(repo["created_ts"]),
    }


def _anchor_obj(conn, anchor, horizon_ts: int) -> dict:
    end_ts = anchor["period_end_ts"] if anchor["period_end_ts"] is not None else horizon_ts
    m = anchor  # metric columns are selected alongside anchor columns
    return {
        "sha": anchor["sha"],
        "short": anchor["sha"][:8],
        "tree_sha": anchor["tree_sha"] or "",
        "state_ts": int(anchor["state_ts"]),
        "state": db.epoch_to_iso(anchor["state_ts"]),
        "period_start_ts": int(anchor["period_start_ts"]),
        "period_start": db.epoch_to_iso(anchor["period_start_ts"]),
        "period_end_ts": int(end_ts),
        "period_end": db.epoch_to_iso(end_ts),
        "is_genesis": bool(anchor["is_genesis"]),
        "commits": _int(anchor["commit_count"]),
        "metrics": {
            "files": _int(m["files"]),
            "bytes": _int(m["bytes"]),
            "loc": _int(m["loc_total"]),
            "binary_files": _int(m["binary_files"]),
            "vendored_files": _int(m["vendored_files"]),
            "generated_files": _int(m["generated_files"]),
            "dir_depth_max": _int(m["dir_depth_max"]),
            "largest_file_bytes": _int(m["largest_file_bytes"]),
            "tests": {
                "files": _int(m["test_files"]),
                "loc": _int(m["test_loc"]),
            },
            "docs_bytes": _int(m["docs_bytes"]),
            "readme_bytes": _int(m["readme_bytes"]),
            "has_agents_md": bool(m["has_agents_md"]),
            "ci_workflows": _int(m["ci_workflows"]),
            "submodules": {
                "own": _int(m["submodules_own"]),
                "external": _int(m["submodules_external"]),
            },
            "direct_deps": _int(m["direct_deps"]),
            "artifacts_bytes": _int(m["artifact_bytes"]),
        },
        "languages": _languages(conn, anchor["id"]),
    }


def _languages(conn, anchor_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT language, files, loc, bytes FROM anchor_language WHERE anchor_id = ?",
        (anchor_id,),
    ).fetchall()
    rows = sorted(rows, key=lambda r: (-_int(r["loc"]), r["language"]))
    return [
        {
            "name": r["language"],
            "files": _int(r["files"]),
            "loc": _int(r["loc"]),
            "bytes": _int(r["bytes"]),
        }
        for r in rows
    ]


def _commits(conn, repo_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT sha, committer_ts, message, additions, deletions, files_changed, "
        "       is_merge, is_bot "
        "FROM commit_event WHERE repo_id = ? ORDER BY committer_ts, sha",
        (repo_id,),
    ).fetchall()
    return [
        {
            "sha": r["sha"],
            "short": r["sha"][:8],
            "ts": int(r["committer_ts"]),
            "iso": db.epoch_to_iso(r["committer_ts"]),
            "message": r["message"] or "",
            "additions": _int(r["additions"]),
            "deletions": _int(r["deletions"]),
            "files_changed": _int(r["files_changed"]),
            "is_merge": bool(r["is_merge"]),
            "is_bot": bool(r["is_bot"]),
        }
        for r in rows
    ]


def _resolutions(conn, repo_id: int, horizon_ts: int) -> list[dict]:
    resolution_rows = conn.execute(
        "SELECT DISTINCT resolution_s FROM anchor WHERE repo_id = ? ORDER BY resolution_s",
        (repo_id,),
    ).fetchall()
    result = []
    for rr in resolution_rows:
        seconds = int(rr["resolution_s"])
        anchor_rows = conn.execute(
            "SELECT a.*, b.commit_count, "
            "       m.files, m.bytes, m.loc_total, m.binary_files, m.vendored_files, "
            "       m.generated_files, m.dir_depth_max, m.largest_file_bytes, "
            "       m.test_files, m.test_loc, m.docs_bytes, m.readme_bytes, m.has_agents_md, "
            "       m.ci_workflows, m.submodules_own, m.submodules_external, m.direct_deps, "
            "       m.artifact_bytes "
            "FROM anchor a "
            "LEFT JOIN burst b ON b.id = a.burst_id "
            "LEFT JOIN anchor_metric m ON m.anchor_id = a.id "
            "WHERE a.repo_id = ? AND a.resolution_s = ? "
            "ORDER BY a.period_start_ts, a.sha",
            (repo_id, seconds),
        ).fetchall()
        result.append(
            {
                "seconds": seconds,
                "label": _resolution_label(seconds),
                "anchors": [_anchor_obj(conn, a, horizon_ts) for a in anchor_rows],
            }
        )
    return result


def _has_span_table(conn) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'edge_span'"
    ).fetchone()
    return row is not None


def _references(conn, repo_id: int, slugs: dict[str, str]) -> list[dict]:
    if not _has_span_table(conn):
        return []
    rows = conn.execute(
        "SELECT s.dst_repo_id, s.dst_url, s.edge_type, s.evidence_path, "
        "       s.first_seen_ts, s.last_seen_ts, s.occurrences, s.is_open, "
        "       dr.url AS dst_repo_url "
        "FROM edge_span s LEFT JOIN repo dr ON dr.id = s.dst_repo_id "
        "WHERE s.src_repo_id = ?",
        (repo_id,),
    ).fetchall()
    result = [
        {
            "to_slug": (
                slugs.get(str(r["dst_repo_url"])) if r["dst_repo_id"] is not None else None
            ),
            "to_url": r["dst_url"],
            "to_in_catalog": r["dst_repo_id"] is not None,
            "type": r["edge_type"],
            "path": r["evidence_path"],
            "confidence": float(edges.edge_confidence(str(r["edge_type"]))),
            **edges.span_fields(r),
        }
        for r in rows
    ]
    result.sort(
        key=lambda r: (
            r["to_slug"] or "",
            r["to_url"] or "",
            r["type"],
            r["path"],
        )
    )
    return result


def _referenced_by(conn, repo_id: int, slugs: dict[str, str]) -> list[dict]:
    if not _has_span_table(conn):
        return []
    rows = conn.execute(
        "SELECT s.edge_type, s.evidence_path, "
        "       s.first_seen_ts, s.last_seen_ts, s.occurrences, s.is_open, sr.url AS src_url "
        "FROM edge_span s JOIN repo sr ON sr.id = s.src_repo_id "
        "WHERE s.dst_repo_id = ?",
        (repo_id,),
    ).fetchall()
    result = [
        {
            "from_slug": slugs.get(str(r["src_url"])),
            "from_url": r["src_url"],
            "type": r["edge_type"],
            "path": r["evidence_path"],
            "confidence": float(edges.edge_confidence(str(r["edge_type"]))),
            **edges.span_fields(r),
        }
        for r in rows
    ]
    result.sort(key=lambda r: (r["from_slug"] or "", r["type"], r["path"]))
    return result


def render_repo(conn, repo_url: str, slug: str | None = None) -> dict:
    repo = conn.execute("SELECT * FROM repo WHERE url = ?", (repo_url,)).fetchone()
    if not repo:
        raise SystemExit(f"unknown repo: {repo_url}")

    horizon_raw = db.get_meta(conn, "horizon_ts")
    if horizon_raw is None:
        raise SystemExit("no horizon set; run `grail-xkv8 add` first")
    horizon_ts = int(horizon_raw)

    slugs = _slugs(conn.execute("SELECT * FROM repo").fetchall())
    repo_id = int(repo["id"])

    return {
        "export_schema": EXPORT_SCHEMA,
        "tool_version": db.TOOL_VERSION,
        "repo": _repo_obj(repo, slug or repo["name"]),
        "horizon_ts": horizon_ts,
        "horizon": db.epoch_to_iso(horizon_ts),
        "fingerprint": db.logical_hash(conn),
        "resolutions": _resolutions(conn, repo_id, horizon_ts),
        "commits": _commits(conn, repo_id),
        "references": _references(conn, repo_id, slugs),
        "referenced_by": _referenced_by(conn, repo_id, slugs),
        "categories": taxonomy.repo_categories(conn, repo_id),
        "tags": taxonomy.repo_tags(conn, repo_id),
    }


def _select_repos(conn, repo_url: str | None):
    if repo_url is None:
        return conn.execute("SELECT * FROM repo ORDER BY created_ts, url").fetchall()
    row = conn.execute(
        "SELECT * FROM repo WHERE url = ? OR name = ?", (repo_url, repo_url)
    ).fetchone()
    if not row:
        raise SystemExit(f"unknown repo: {repo_url}")
    return [row]


def _slugs(repos) -> dict[str, str]:
    counts: dict[str, int] = {}
    for repo in repos:
        counts[repo["name"]] = counts.get(repo["name"], 0) + 1
    return {
        repo["url"]: (
            f"{repo['name']}-{repo['owner']}" if counts[repo["name"]] > 1 else repo["name"]
        )
        for repo in repos
    }


def export(conn, out_dir: Path, repo_url: str | None = None) -> dict:
    out_dir = Path(out_dir)
    repos = _select_repos(conn, repo_url)
    slugs = _slugs(repos)
    fingerprint = db.logical_hash(conn)

    horizon_raw = db.get_meta(conn, "horizon_ts")
    if horizon_raw is None:
        raise SystemExit("no horizon set; run `grail-xkv8 add` first")
    horizon_ts = int(horizon_raw)

    repos_dir = out_dir / "repos"
    if repo_url is None:
        shutil.rmtree(repos_dir, ignore_errors=True)
    repos_dir.mkdir(parents=True, exist_ok=True)

    manifest_repos = []
    for repo in repos:
        slug = slugs[repo["url"]]
        obj = render_repo(conn, repo["url"], slug)
        data = canonical_bytes(obj)
        rel_path = f"repos/{slug}.json"
        (out_dir / rel_path).write_bytes(data)

        resolutions = [r["seconds"] for r in obj["resolutions"]]
        manifest_repos.append(
            {
                "slug": slug,
                "url": repo["url"],
                "host": repo["host"],
                "owner": repo["owner"],
                "name": repo["name"],
                "path": rel_path,
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
                "fingerprint": fingerprint,
                "resolutions": resolutions,
            }
        )

    graph = edges.graph_payload(conn, horizon_ts, 604800, include_all=True)
    graph["export_schema"] = EXPORT_SCHEMA
    facets = taxonomy.all_repo_facets(conn)
    repo_ids = {
        str(row["url"]): int(row["id"]) for row in conn.execute("SELECT id, url FROM repo")
    }
    for node in graph["nodes"]:
        repo_facets = facets.get(repo_ids.get(str(node["url"])), {})
        node["categories"] = list(repo_facets.get("categories", []))
        node["tags"] = list(repo_facets.get("tags", []))

    atlas_categories = []
    if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'category'"
    ).fetchone():
        atlas_categories = [
            {"slug": str(row["slug"]), "label": str(row["label"])}
            for row in conn.execute("SELECT slug, label FROM category ORDER BY slug")
        ]
    atlas_nodes = [
        {
            "slug": node["slug"],
            "categories": node["categories"],
            "tags": node["tags"],
            "in_degree": node["in_degree"],
        }
        for node in graph["nodes"]
    ]
    # Atlas coordinates are the only floating-point values in graph.json. The
    # layout rounds them to six decimals and serializes sorted collections, so
    # graph.json (and manifest.graph.sha256) stays deterministic.
    layout = atlas.build_atlas(atlas_nodes, atlas_categories)
    if layout["atlas"] is not None:
        graph["atlas"] = layout["atlas"]
        for node in graph["nodes"]:
            node["position"] = layout["positions"][node["slug"]]
            node["primary_category"] = layout["primary_category"][node["slug"]]

    graph_data = canonical_bytes(graph)
    (out_dir / "graph.json").write_bytes(graph_data)

    manifest = {
        "export_schema": EXPORT_SCHEMA,
        "tool_version": db.TOOL_VERSION,
        "horizon_ts": horizon_ts,
        "horizon": db.epoch_to_iso(horizon_ts),
        "repos": manifest_repos,
        "taxonomy": taxonomy.manifest_taxonomy(conn),
        "graph": {
            "path": "graph.json",
            "sha256": hashlib.sha256(graph_data).hexdigest(),
            "bytes": len(graph_data),
        },
    }
    (out_dir / "manifest.json").write_bytes(canonical_bytes(manifest))
    return manifest
