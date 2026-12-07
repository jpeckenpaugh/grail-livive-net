from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from grail import export  # noqa: E402
from helpers import REPO, build_nexttext_db  # noqa: E402

FIXTURE = Path(__file__).parent / "fixtures" / "nexttext_export_7d.sha256"


def _assert_no_floats(testcase, value, path="root"):
    if isinstance(value, dict):
        for k, v in value.items():
            if k == "confidence":
                # Contract v2 defines confidence as a JSON number (1.0, 0.9, ...).
                testcase.assertIs(type(v), float, f"{path}.confidence")
                continue
            _assert_no_floats(testcase, v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _assert_no_floats(testcase, v, f"{path}[{i}]")
    elif isinstance(value, float):
        testcase.fail(f"float found at {path}: {value!r}")


@unittest.skipIf(os.environ.get("GRAIL_OFFLINE") == "1", "network disabled")
class ExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="grail-export-"))
        cls.conn = build_nexttext_db(cls.tmp / "db", ["7d"])
        cls.out = cls.tmp / "out"
        cls.manifest = export.export(cls.conn, cls.out)
        cls.entry = cls.manifest["repos"][0]
        cls.repo_path = cls.out / cls.entry["path"]
        cls.repo_bytes = cls.repo_path.read_bytes()
        cls.obj = json.loads(cls.repo_bytes)
        cls.graph_path = cls.out / cls.manifest["graph"]["path"]
        cls.graph_bytes = cls.graph_path.read_bytes()
        cls.graph = json.loads(cls.graph_bytes)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_manifest_repo(self):
        self.assertEqual(len(self.manifest["repos"]), 1)
        self.assertEqual(self.entry["slug"], "nexttext")
        self.assertEqual(self.entry["url"], REPO)
        self.assertEqual(self.entry["path"], "repos/nexttext.json")
        self.assertEqual(self.entry["resolutions"], [604800])
        self.assertEqual(self.manifest["export_schema"], 2)

    def test_manifest_hashes_file(self):
        data = self.repo_bytes
        self.assertEqual(self.entry["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(self.entry["bytes"], len(data))

    def test_manifest_hashes_graph(self):
        self.assertEqual(self.manifest["graph"]["path"], "graph.json")
        self.assertEqual(
            self.manifest["graph"]["sha256"],
            hashlib.sha256(self.graph_bytes).hexdigest(),
        )
        self.assertEqual(self.manifest["graph"]["bytes"], len(self.graph_bytes))

    def test_graph_file(self):
        self.assertTrue(self.graph_path.exists())
        self.assertEqual(self.graph["export_schema"], 2)
        self.assertEqual(len(self.graph["nodes"]), 1)
        node = self.graph["nodes"][0]
        self.assertEqual(node["slug"], "nexttext")
        self.assertEqual(node["out_degree"], 0)
        self.assertEqual(node["in_degree"], 0)
        self.assertIs(node["orphan"], True)
        self.assertEqual(self.graph["edges"], [])

    def test_repo_file_parses(self):
        self.assertTrue(self.repo_path.exists())
        self.assertEqual(self.obj["export_schema"], 2)
        self.assertEqual(self.obj["repo"]["slug"], "nexttext")
        self.assertEqual(self.obj["repo"]["url"], REPO)
        self.assertIsInstance(self.obj["references"], list)
        self.assertIsInstance(self.obj["referenced_by"], list)

    def test_resolution_order(self):
        seconds = [r["seconds"] for r in self.obj["resolutions"]]
        self.assertEqual(seconds, sorted(seconds))
        for res in self.obj["resolutions"]:
            anchors = res["anchors"]
            self.assertEqual(
                [(a["period_start_ts"], a["sha"]) for a in anchors],
                sorted((a["period_start_ts"], a["sha"]) for a in anchors),
            )

    def test_commits_order(self):
        commits = self.obj["commits"]
        self.assertEqual(
            [(c["ts"], c["sha"]) for c in commits],
            sorted((c["ts"], c["sha"]) for c in commits),
        )
        self.assertEqual(len(commits), 49)

    def test_anchor_count(self):
        anchors = self.obj["resolutions"][0]["anchors"]
        self.assertEqual(len(anchors), 2)
        self.assertEqual([a["is_genesis"] for a in anchors], [True, False])

    def test_languages_sorted(self):
        for res in self.obj["resolutions"]:
            for anchor in res["anchors"]:
                langs = anchor["languages"]
                keys = [(-lang["loc"], lang["name"]) for lang in langs]
                self.assertEqual(keys, sorted(keys))

    def test_canonical_bytes_stable(self):
        a = export.canonical_bytes(export.render_repo(self.conn, REPO))
        b = export.canonical_bytes(export.render_repo(self.conn, REPO))
        self.assertEqual(a, b)

        out2 = self.tmp / "out2"
        manifest2 = export.export(self.conn, out2)
        self.assertEqual(
            (out2 / manifest2["repos"][0]["path"]).read_bytes(),
            self.repo_bytes,
        )
        self.assertEqual(
            (out2 / manifest2["graph"]["path"]).read_bytes(),
            self.graph_bytes,
        )
        self.assertEqual(
            (out2 / "manifest.json").read_bytes(),
            (self.out / "manifest.json").read_bytes(),
        )

    def test_is_genesis_is_boolean(self):
        for res in self.obj["resolutions"]:
            for anchor in res["anchors"]:
                self.assertIs(type(anchor["is_genesis"]), bool)

    def test_no_floats(self):
        _assert_no_floats(self, self.obj)
        _assert_no_floats(self, self.manifest)
        _assert_no_floats(self, self.graph)

    def test_golden_hash(self):
        expected = FIXTURE.read_text(encoding="utf-8").strip()
        actual = hashlib.sha256(self.repo_bytes).hexdigest()
        self.assertEqual(actual, expected)


if __name__ == "__main__":
    unittest.main()
