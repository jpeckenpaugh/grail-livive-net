from __future__ import annotations

import json
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from grail import atlas  # noqa: E402


def _nodes():
    return [
        {"slug": "a1", "categories": ["alpha"], "tags": [], "in_degree": 0},
        {"slug": "a2", "categories": ["alpha"], "tags": ["wasm"], "in_degree": 2},
        {"slug": "b1", "categories": ["beta"], "tags": [], "in_degree": 1},
        {"slug": "b2", "categories": ["beta"], "tags": [], "in_degree": 0},
        {"slug": "multi", "categories": ["alpha", "beta"], "tags": [], "in_degree": 3},
        {"slug": "loose", "categories": [], "tags": [], "in_degree": 0},
    ]


def _categories():
    return [
        {"slug": "alpha", "label": "Alpha"},
        {"slug": "beta", "label": "Beta"},
    ]


def _distance(left, right):
    return math.sqrt(sum((left[k] - right[k]) ** 2 for k in range(3)))


class AtlasBuildTest(unittest.TestCase):
    def setUp(self):
        self.result = atlas.build_atlas(_nodes(), _categories())
        self.block = self.result["atlas"]

    def test_deterministic_bytes(self):
        first = atlas.build_atlas(_nodes(), _categories())
        second = atlas.build_atlas(_nodes(), _categories())
        self.assertEqual(first, second)
        self.assertEqual(
            json.dumps(first, sort_keys=True).encode("utf-8"),
            json.dumps(second, sort_keys=True).encode("utf-8"),
        )

    def test_sorted_categories_and_positions(self):
        slugs = [category["slug"] for category in self.block["categories"]]
        self.assertEqual(slugs, sorted(slugs))
        self.assertEqual(list(self.result["positions"]), sorted(self.result["positions"]))
        self.assertEqual(
            list(self.result["primary_category"]),
            sorted(self.result["primary_category"]),
        )

    def test_coordinates_rounded_and_finite(self):
        points = list(self.result["positions"].values())
        points.append(self.block["bounds"]["min"])
        points.append(self.block["bounds"]["max"])
        for category in self.block["categories"]:
            points.append(category["center"])
        points.append(self.block["uncategorized"]["center"])

        for point in points:
            for value in point:
                self.assertTrue(math.isfinite(value))
                self.assertEqual(value, round(value, 6), value)
        for category in self.block["categories"]:
            self.assertTrue(math.isfinite(category["radius"]))
            self.assertEqual(category["radius"], round(category["radius"], 6))

    def test_bounds_contain_points_and_spheres(self):
        low = self.block["bounds"]["min"]
        high = self.block["bounds"]["max"]
        for point in self.result["positions"].values():
            for k in range(3):
                self.assertLessEqual(low[k], point[k])
                self.assertGreaterEqual(high[k], point[k])
        for category in self.block["categories"]:
            for k in range(3):
                self.assertLessEqual(
                    low[k], round(category["center"][k] - category["radius"], 6)
                )
                self.assertGreaterEqual(
                    high[k], round(category["center"][k] + category["radius"], 6)
                )

    def test_counts_are_derived(self):
        counts = {
            category["slug"]: category["count"]
            for category in self.block["categories"]
        }
        self.assertEqual(counts, {"alpha": 3, "beta": 3})
        self.assertEqual(self.block["uncategorized"]["count"], 1)

    def test_primary_category(self):
        self.assertEqual(self.result["primary_category"]["multi"], "alpha")
        self.assertIsNone(self.result["primary_category"]["loose"])

    def test_multi_category_repo_between_centers(self):
        centers = {
            category["slug"]: category["center"]
            for category in self.block["categories"]
        }
        left = centers["alpha"]
        right = centers["beta"]
        weighted = [
            (left[k] * atlas.PRIMARY_WEIGHT + right[k] * atlas.SECONDARY_WEIGHT)
            / (atlas.PRIMARY_WEIGHT + atlas.SECONDARY_WEIGHT)
            for k in range(3)
        ]
        position = self.result["positions"]["multi"]
        self.assertLess(
            _distance(position, weighted), 0.5 * _distance(left, right)
        )
        self.assertGreater(_distance(position, left), 0.0)
        self.assertGreater(_distance(position, right), 0.0)

    def test_uncategorized_uses_uncategorized_region(self):
        region = self.block["uncategorized"]
        self.assertEqual(region["label"], "Uncategorized")
        self.assertEqual(region["count"], 1)
        position = self.result["positions"]["loose"]
        self.assertLessEqual(
            _distance(position, region["center"]), region["radius"]
        )

    def test_layout_changes_when_membership_changes(self):
        changed_nodes = _nodes()
        changed_nodes[0]["categories"] = ["beta"]
        changed = atlas.build_atlas(changed_nodes, _categories())
        self.assertNotEqual(self.result["positions"], changed["positions"])
        self.assertEqual(
            json.dumps(self.result, sort_keys=True),
            json.dumps(atlas.build_atlas(_nodes(), _categories()), sort_keys=True),
        )
        self.assertNotEqual(
            json.dumps(self.result, sort_keys=True),
            json.dumps(changed, sort_keys=True),
        )

    def test_no_categories(self):
        result = atlas.build_atlas(_nodes(), [])
        self.assertIsNone(result["atlas"])
        self.assertEqual(result["positions"], {})
        self.assertEqual(result["primary_category"], {})

    def test_no_uncategorized_block_when_all_assigned(self):
        nodes = [node for node in _nodes() if node["slug"] != "loose"]
        result = atlas.build_atlas(nodes, _categories())
        self.assertNotIn("uncategorized", result["atlas"])

    def test_unknown_categories_are_ignored(self):
        nodes = [
            {"slug": "known", "categories": ["alpha"], "tags": [], "in_degree": 0},
            {"slug": "unknown", "categories": ["nope"], "tags": [], "in_degree": 0},
        ]
        result = atlas.build_atlas(nodes, _categories())
        self.assertEqual(result["primary_category"]["unknown"], None)
        self.assertEqual(result["atlas"]["uncategorized"]["count"], 1)


if __name__ == "__main__":
    unittest.main()
