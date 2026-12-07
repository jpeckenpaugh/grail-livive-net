"""Deterministic repository search index for the static web client."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import db, taxonomy

SEARCH_SCHEMA = 1
GENERATED_FROM = "manifest+repo files"
UNCATEGORIZED = "uncategorized"


def canonical_bytes(value: Any) -> bytes:
    text = json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False)
    return (text + "\n").encode("utf-8")


def _slugs(repos: list[Any]) -> dict[str, str]:
    counts: dict[str, int] = {}
    for repo in repos:
        counts[repo["name"]] = counts.get(repo["name"], 0) + 1
    return {
        repo["url"]: (
            f"{repo['name']}-{repo['owner']}" if counts[repo["name"]] > 1 else repo["name"]
        )
        for repo in repos
    }


def _manifest_repos(data_dir: Path) -> list[dict[str, Any]] | None:
    manifest_path = data_dir / "manifest.json"
    if not manifest_path.exists():
        return None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    repos = manifest.get("repos")
    if not isinstance(repos, list):
        return None
    return [
        {"slug": str(repo["slug"]), "url": str(repo["url"])}
        for repo in repos
        if repo.get("slug") and repo.get("url")
    ]


def _commit_span(conn, repo_id: int) -> tuple[int, int | None, int | None]:
    row = conn.execute(
        "SELECT COUNT(*), MIN(committer_ts), MAX(committer_ts) "
        "FROM commit_event WHERE repo_id = ?",
        (repo_id,),
    ).fetchone()
    return int(row[0] or 0), row[1], row[2]


def build(conn, data_dir: str | Path) -> dict[str, Any]:
    """Build the search payload from the DB and the exported web data tree."""
    data_dir = Path(data_dir)
    manifest_repos = _manifest_repos(data_dir)
    if manifest_repos is not None:
        repo_specs = manifest_repos
    else:
        rows = conn.execute("SELECT * FROM repo ORDER BY name, url").fetchall()
        slugs = _slugs(rows)
        repo_specs = [{"slug": slugs[row["url"]], "url": row["url"]} for row in rows]

    entries: list[dict[str, Any]] = []
    for spec in repo_specs:
        row = conn.execute("SELECT * FROM repo WHERE url = ?", (spec["url"],)).fetchone()
        if row is None:
            continue
        repo_id = int(row["id"])
        category_rows = taxonomy.repo_categories(conn, repo_id)
        categories = [item["slug"] for item in category_rows]
        tags = sorted({item["slug"] for item in taxonomy.repo_tags(conn, repo_id)})
        primary = next(
            (item["slug"] for item in category_rows if item["primary"]),
            categories[0] if categories else UNCATEGORIZED,
        )
        commits, first_ts, last_ts = _commit_span(conn, repo_id)
        slug = spec["slug"]
        entries.append(
            {
                "slug": slug,
                "name": str(row["name"]),
                "url": str(row["url"]),
                "primary_category": primary,
                "categories": sorted(set(categories)),
                "tags": tags,
                "has_arch": (data_dir / "arch" / slug / "index.json").exists(),
                "commits": commits,
                "first": db.epoch_to_iso(first_ts) if first_ts is not None else None,
                "last": db.epoch_to_iso(last_ts) if last_ts is not None else None,
            }
        )

    entries.sort(key=lambda item: (item["name"], item["slug"]))
    return {
        "schema": SEARCH_SCHEMA,
        "generated_from": GENERATED_FROM,
        "entries": entries,
    }


def write(conn, data_dir: str | Path) -> dict[str, Any]:
    data_dir = Path(data_dir)
    payload = build(conn, data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "search.json").write_bytes(canonical_bytes(payload))
    return payload
