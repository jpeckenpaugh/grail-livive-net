from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from grail import db, gitio, indexer, report, verify  # noqa: E402

HORIZON = "2026-11-06T23:59:59Z"
REPO = "github.com/jpeckenpaugh/nexttext"


def build_db(path: Path, resolutions: list[str]) -> sqlite3.Connection:
    conn = db.init_db(path)
    ref = gitio.parse_repo_url(REPO)
    horizon_ts = db.iso_to_epoch(HORIZON)
    db.set_meta(conn, "horizon_ts", str(horizon_ts))
    run_id = db.start_run(conn, horizon_ts)
    indexer.ingest(conn, ref, path.parent / "cache", horizon_ts, run_id)
    for r in resolutions:
        row = conn.execute("SELECT * FROM repo WHERE url = ?", (REPO,)).fetchone()
        indexer.index_repo(conn, row, path.parent / "cache", db.parse_resolution(r), horizon_ts, run_id)
    db.finish_run(conn, run_id)
    conn.commit()
    return conn


@unittest.skipIf(os.environ.get("GRAIL_OFFLINE") == "1", "network disabled")
class NexttextIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="grail-test-"))
        cls.conn = build_db(cls.tmp / "grail.db", ["7d", "2d", "1d"])

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_commit_count(self):
        n = self.conn.execute("SELECT COUNT(*) FROM commit_event").fetchone()[0]
        self.assertEqual(n, 49)

    def test_resolution_curve(self):
        counts = dict(self.conn.execute(
            "SELECT resolution_s, COUNT(*) FROM anchor GROUP BY resolution_s"
        ).fetchall())
        self.assertEqual(counts[7 * 86400], 2)
        self.assertEqual(counts[2 * 86400], 3)
        self.assertEqual(counts[86400], 4)

    def test_state_as_of_dormancy(self):
        res = 7 * 86400
        at = db.iso_to_epoch("2026-01-01T00:00:00Z")
        row = self.conn.execute(
            "SELECT sha FROM anchor WHERE resolution_s = ? AND ? >= period_start_ts "
            "AND ? < period_end_ts",
            (res, at, at),
        ).fetchone()
        self.assertIsNotNone(row)
        first = self.conn.execute(
            "SELECT sha FROM anchor WHERE resolution_s = ? ORDER BY period_start_ts LIMIT 1",
            (res,),
        ).fetchone()
        self.assertEqual(row["sha"], first["sha"])

    def test_golden_anchors(self):
        fixture = json.loads(
            (Path(__file__).parent / "fixtures" / "nexttext_anchors_7d.json").read_text()
        )
        rows = self.conn.execute(
            "SELECT a.sha, a.state_ts, a.period_start_ts, a.period_end_ts, a.is_genesis, "
            "       b.commit_count "
            "FROM anchor a LEFT JOIN burst b ON b.id = a.burst_id "
            "WHERE a.resolution_s = ? ORDER BY a.period_start_ts",
            (fixture["resolution_s"],),
        ).fetchall()
        got = [
            {
                "sha": r["sha"],
                "state_ts": db.epoch_to_iso(r["state_ts"]),
                "period_start_ts": db.epoch_to_iso(r["period_start_ts"]),
                "period_end_ts": db.epoch_to_iso(r["period_end_ts"]),
                "is_genesis": bool(r["is_genesis"]),
                "commit_count": r["commit_count"],
            }
            for r in rows
        ]
        self.assertEqual(got, fixture["anchors"])

    def test_verify_ok(self):
        self.assertEqual(verify.check(self.conn), [])

    def test_report(self):
        text = report.render(self.conn, REPO)
        self.assertIn("nexttext", text)
        self.assertIn("Resolution curve", text)
        self.assertIn("Anchors @ 604800s", text)

    def test_fingerprint_stable(self):
        other = build_db(self.tmp / "other.db", ["7d", "2d", "1d"])
        try:
            self.assertEqual(db.logical_hash(self.conn), db.logical_hash(other))
        finally:
            other.close()

    def test_verify_detects_corruption(self):
        copy = self.tmp / "corrupt.db"
        shutil.copy(self.tmp / "grail.db", copy)
        bad = db.connect(copy)
        try:
            row = bad.execute(
                "SELECT id, period_end_ts FROM anchor ORDER BY period_start_ts LIMIT 1"
            ).fetchone()
            bad.execute(
                "UPDATE anchor SET period_end_ts = ? WHERE id = ?",
                (row["period_end_ts"] + 1000, row["id"]),
            )
            bad.commit()
            errors = verify.check(bad)
            self.assertTrue(any("gap" in e or "overlap" in e for e in errors), errors)
        finally:
            bad.close()


if __name__ == "__main__":
    unittest.main()
