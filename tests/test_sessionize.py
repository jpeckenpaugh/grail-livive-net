from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from grail import sessionize  # noqa: E402


def commit(ts: int, sha: str, tree: str = "t") -> dict:
    return {
        "sha": sha,
        "committer_ts": ts,
        "author_ts": ts,
        "parent_count": 0,
        "is_merge": 0,
        "is_bot": 0,
        "message": sha,
        "additions": 1,
        "deletions": 0,
        "tree_sha": tree,
    }


class SessionizeTest(unittest.TestCase):
    def test_gap_breaks_burst(self):
        commits = [commit(0, "a"), commit(60, "b"), commit(120, "c")]
        bursts = sessionize.build_bursts(commits, 60)
        self.assertEqual(len(bursts), 3)
        bursts = sessionize.build_bursts(commits, 61)
        self.assertEqual(len(bursts), 1)

    def test_nexttext_shape(self):
        # Mirrors nexttext's observed gaps: one huge dormancy, then a week of work.
        commits = [
            commit(0, "a"), commit(3600, "b"), commit(7200, "c"),
            commit(7200 + 380 * 86400, "d"),
            commit(7200 + 380 * 86400 + 3 * 86400, "e"),
            commit(7200 + 380 * 86400 + 4 * 86400, "f"),
        ]
        self.assertEqual(len(sessionize.build_bursts(commits, 86400)), 4)
        self.assertEqual(len(sessionize.build_bursts(commits, 2 * 86400)), 3)
        self.assertEqual(len(sessionize.build_bursts(commits, 7 * 86400)), 2)
        self.assertEqual(len(sessionize.build_bursts(commits, 365 * 86400)), 2)

    def test_anchors_tile(self):
        commits = [commit(10, "a"), commit(20, "b"), commit(100000, "c")]
        bursts = sessionize.build_bursts(commits, 50)
        anchors = sessionize.build_anchors(bursts, commits, 200000)
        self.assertEqual(len(anchors), 2)
        self.assertEqual(anchors[0].period_start_ts, 10)
        self.assertEqual(anchors[0].period_end_ts, anchors[1].period_start_ts)
        self.assertEqual(anchors[-1].period_end_ts, 200000)
        self.assertEqual(anchors[0].is_genesis, 1)
        self.assertEqual(anchors[1].is_genesis, 0)
        self.assertEqual(anchors[0].sha, "b")


if __name__ == "__main__":
    unittest.main()
