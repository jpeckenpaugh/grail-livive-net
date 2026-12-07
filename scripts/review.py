#!/usr/bin/env python3
"""Read-only review of a completed GRAIL build.

Run after `make web` (or a manual crawl). Writes build/review.json and prints a
compact summary. It never rebuilds, fetches, or writes into web/data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from grail import db, verify  # noqa: E402

PREV_AS_OF = 1794009599  # 2026-11-06T23:59:59Z


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git_dirty(paths: list[str]) -> list[str]:
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "status", "--porcelain", "--", *paths],
            check=True, capture_output=True, text=True,
        ).stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        return ["git status unavailable"]
    return [line for line in out.splitlines() if line.strip()]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="build/grail.db")
    ap.add_argument("--data", default="web/data")
    ap.add_argument("--json", default="build/review.json")
    args = ap.parse_args()

    db_path = Path(args.db)
    data_dir = Path(args.data)
    report: dict = {"db": str(db_path), "data": str(data_dir), "errors": []}

    if not db_path.exists():
        report["errors"].append("database missing; run `make web`")
        Path(args.json).write_text(json.dumps(report, indent=2) + "\n")
        print("review: database missing")
        return 1

    conn = db.connect(db_path)
    report["verify_errors"] = verify.check(conn)
    report["fingerprint"] = db.logical_hash(conn)
    horizon = db.get_meta(conn, "horizon_ts")
    report["horizon_ts"] = int(horizon) if horizon else None

    report["counts"] = {
        "repos": conn.execute("SELECT COUNT(*) FROM repo").fetchone()[0],
        "commits": conn.execute("SELECT COUNT(*) FROM commit_event").fetchone()[0],
        "anchors": conn.execute("SELECT COUNT(*) FROM anchor").fetchone()[0],
    }
    report["anchors_by_resolution"] = {
        str(r[0]): r[1]
        for r in conn.execute(
            "SELECT resolution_s, COUNT(*) FROM anchor GROUP BY resolution_s ORDER BY resolution_s"
        )
    }

    tables = {
        r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    if "edge" in tables:
        report["counts"]["edge_occurrences"] = conn.execute(
            "SELECT COUNT(*) FROM edge"
        ).fetchone()[0]
    if "edge_span" in tables:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(edge_span)")}
        open_expr = "is_open" if "is_open" in cols else "0"
        report["counts"]["edge_spans"] = conn.execute(
            "SELECT COUNT(*) FROM edge_span"
        ).fetchone()[0]
        report["counts"]["open_spans"] = conn.execute(
            f"SELECT COALESCE(SUM({open_expr}),0) FROM edge_span"
        ).fetchone()[0]
        report["counts"]["unresolved_spans"] = conn.execute(
            "SELECT COUNT(*) FROM edge_span WHERE dst_repo_id IS NULL"
        ).fetchone()[0]

        def active(ts: int) -> int:
            return conn.execute(
                f"SELECT COUNT(*) FROM edge_span WHERE first_seen_ts <= ? "
                f"AND ({open_expr}=1 OR last_seen_ts >= ?)",
                (ts, ts),
            ).fetchone()[0]

        def active_filtered(ts: int) -> int:
            # Matches the client's default graph filters: no mentions, catalog only.
            return conn.execute(
                f"SELECT COUNT(*) FROM edge_span WHERE first_seen_ts <= ? "
                f"AND ({open_expr}=1 OR last_seen_ts >= ?) "
                f"AND edge_type != 'mention' AND dst_repo_id IS NOT NULL",
                (ts, ts),
            ).fetchone()[0]

        if report["horizon_ts"]:
            report["active_at_horizon"] = active(report["horizon_ts"])
            report["active_filtered_at_horizon"] = active_filtered(report["horizon_ts"])
        report["active_at_2026_11_06"] = active(PREV_AS_OF)
        report["active_filtered_at_2026_11_06"] = active_filtered(PREV_AS_OF)

    manifest_path = data_dir / "manifest.json"
    if not manifest_path.exists():
        report["errors"].append(f"missing {manifest_path}")
    else:
        manifest = json.loads(manifest_path.read_text())
        report["export"] = {
            "tool_version": manifest.get("tool_version"),
            "export_schema": manifest.get("export_schema"),
            "repos": len(manifest.get("repos", [])),
            "horizon": manifest.get("horizon"),
        }
        mismatches = []
        for entry in manifest.get("repos", []):
            path = data_dir / entry["path"]
            if not path.exists():
                mismatches.append(f"missing {entry['path']}")
            elif sha256(path) != entry.get("sha256"):
                mismatches.append(f"sha mismatch {entry['path']}")
            elif path.stat().st_size != entry.get("bytes"):
                mismatches.append(f"size mismatch {entry['path']}")
        graph_entry = manifest.get("graph")
        graph_path = data_dir / graph_entry["path"] if graph_entry else None
        if graph_entry and graph_path:
            if not graph_path.exists():
                mismatches.append("missing graph.json")
            elif sha256(graph_path) != graph_entry.get("sha256"):
                mismatches.append("graph.json sha mismatch")
            else:
                graph = json.loads(graph_path.read_text())
                report["graph"] = {
                    "nodes": len(graph.get("nodes", [])),
                    "edges": len(graph.get("edges", [])),
                    "window": graph.get("window"),
                }
        report["export"]["hash_mismatches"] = mismatches
        if mismatches:
            report["errors"].extend(mismatches)

    dirty = git_dirty(["web/data", "docs/repos", "docs/nexttext-report.md"])
    report["uncommitted_export_files"] = dirty
    if dirty:
        report["errors"].append("export/report files differ from the committed version")

    if report["verify_errors"]:
        report["errors"].extend(report["verify_errors"])

    Path(args.json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.json).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")

    c = report["counts"]
    print(
        f"review: repos={c['repos']} commits={c['commits']} anchors={c['anchors']} "
        f"occurrences={c.get('edge_occurrences', 0)} spans={c.get('edge_spans', 0)} "
        f"open={c.get('open_spans', 0)}"
    )
    print(
        f"active raw: horizon={report.get('active_at_horizon', 'n/a')} "
        f"2026-11-06={report.get('active_at_2026_11_06', 'n/a')}"
    )
    print(
        f"active default filters: horizon={report.get('active_filtered_at_horizon', 'n/a')} "
        f"2026-11-06={report.get('active_filtered_at_2026_11_06', 'n/a')}"
    )
    if "graph" in report:
        g = report["graph"]
        print(f"graph: nodes={g['nodes']} edges={g['edges']} window={g.get('window')}")
    if report["errors"]:
        print(f"ERRORS ({len(report['errors'])}):")
        for err in report["errors"]:
            print(f"  - {err}")
    else:
        print("OK: hashes, invariants, and committed export all match")
    print(f"wrote {args.json}")
    conn.close()
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
