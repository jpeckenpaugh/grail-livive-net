from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from grail.arch import anchors, diff, export, model, repo, scan  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT / "build" / "cache" / "jpeckenpaugh__ch.git"

CH_EXPECTED = {
    "A0": "66dc61a8876931e1b007c7b781a3ef782166f54a",
    "A2": "644bb527f91f76ac14d4ae7d01017b832efaddaa",
    "A5": "2bdb210e1b0e7414d5393bcc87ac5243f9109025",
    "A6": "f837b0ba32da9061a44c6cfc8e4dba34decc36fa",
    "A7": "9710fdf3d6e2c8d374d0aec412f911981f40b345",
    "A8": "01dd113798c216228bd728df8261e89ba7337acb",
}
A1 = "46d6ce9fab57cf09b5c15f18223a319d6a9a50c6"
A5B = "32d9482e5053cb58a240eb64b0eb94ef896ed558"
A9 = "fb3f682d4b605945ab3e0f6f967f9e58afaba82c"


def snap(files: dict[str, str | None]) -> anchors.TreeSnapshot:
    return anchors.TreeSnapshot.synthetic(files)


def triggers(prev: dict[str, str | None], cand: dict[str, str | None]) -> dict:
    return anchors.detect_hard(snap(prev), snap(cand))


class HardTriggerTest(unittest.TestCase):
    """One synthetic case per hard-trigger class."""

    def test_h1_manifest_added(self):
        result = triggers({"src/app.py": "print('hi')\n"}, {"package.json": '{"dependencies":{"left-pad":"1.0.0"}}\n'})
        self.assertIn("H1", result["hard"])

    def test_h1_dependency_added(self):
        result = triggers(
            {"requirements.txt": "fastapi==1.0\n"},
            {"requirements.txt": "fastapi==1.0\nuvicorn==2.0\n"},
        )
        self.assertEqual(result["hard"], ["H1"])

    def test_h2_new_runtime_root(self):
        result = triggers({"README.md": "x\n"}, {"web/index.html": "<html></html>\n"})
        self.assertEqual(result["hard"], ["H2"])
        self.assertTrue(any("web/" in item for item in result["detail"]["H2"]))

    def test_h2_ignores_non_runtime_directory(self):
        result = triggers({"README.md": "x\n"}, {"scratch/notes.txt": "x\n"})
        self.assertNotIn("H2", result["hard"])

    def test_h3_docker_change(self):
        result = triggers({"Dockerfile": "FROM python:3.14\n"}, {"Dockerfile": "FROM python:3.14-slim\n"})
        self.assertIn("H3", result["hard"])

    def test_h4_ci_change(self):
        result = triggers({"README.md": "x\n"}, {".github/workflows/pages.yml": "on: push\n"})
        self.assertIn("H4", result["hard"])

    def test_h5_new_external_host(self):
        result = triggers(
            {"app.js": "fetch('https://api.one.test/x')\n"},
            {"app.js": "fetch('https://api.two.test/x')\n"},
        )
        self.assertEqual(result["hard"], ["H5"])
        self.assertTrue(any("api.two.test" in item for item in result["detail"]["H5"]))

    def test_h5_ignores_data_urls(self):
        result = triggers(
            {"data.py": "URL = 'https://en.wikipedia.org/wiki/X'\n"},
            {"data.py": "URL = 'https://en.wikipedia.org/wiki/X'\nNAME = 'y'\n"},
        )
        self.assertNotIn("H5", result["hard"])

    def test_h6_new_model_identifier(self):
        result = triggers(
            {"a.js": "const X = 1;\n"},
            {"a.js": 'const M = "onnx-community/gemma-4-E2B-it-ONNX";\n'},
        )
        self.assertEqual(result["hard"], ["H6"])

    def test_h7_new_process_boundary(self):
        result = triggers(
            {"worker.js": "export const x = 1;\n"},
            {"worker.js": "const w = new Worker('./w.js');\n"},
        )
        self.assertEqual(result["hard"], ["H7"])

    def test_h8_schema_migration(self):
        result = triggers(
            {"README.md": "x\n"},
            {"alembic/versions/0004_roles.py": "revision = '0004'\n"},
        )
        self.assertEqual(result["hard"], ["H8"])

    def test_h9_entrypoint_change(self):
        result = triggers(
            {"Dockerfile": 'CMD ["uvicorn", "backend.app:app"]\n'},
            {"Dockerfile": 'CMD ["uvicorn", "other.app:app"]\n'},
        )
        self.assertIn("H9", result["hard"])

    def test_h10_new_runtime_primitive(self):
        result = triggers(
            {"a.js": "const x = 1;\n"},
            {"a.js": "if (navigator.gpu) device = 'gpu';\n"},
        )
        self.assertEqual(result["hard"], ["H10"])

    def test_h11_dependency_crosses_runtime_dev(self):
        result = triggers(
            {"package.json": '{"devDependencies":{"vite":"1.0.0"}}\n'},
            {"package.json": '{"dependencies":{"vite":"1.0.0"}}\n'},
        )
        self.assertIn("H11", result["hard"])

    def test_h12_version_change_is_version_only(self):
        result = triggers(
            {"gemma.js": 'const U = "https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.8.0/+esm";\n'},
            {"gemma.js": 'const U = "https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.2.0/+esm";\n'},
        )
        self.assertEqual(result["hard"], ["H12"])
        self.assertTrue(result["version_only"])
        self.assertEqual(result["attribute_changes"][0]["from"], "3.8.0")
        self.assertEqual(result["attribute_changes"][0]["to"], "4.2.0")

    def test_docs_change_has_no_hard_trigger(self):
        result = triggers({"app.py": "x = 1\n"}, {"app.py": "x = 1\n", "docs/design.md": "text\n"})
        self.assertEqual(result["hard"], [])


class DecisionTest(unittest.TestCase):
    def test_version_only_never_anchors(self):
        prev = snap({"gemma.js": 'const U = "https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.8.0/+esm";\n'})
        cand = snap({"gemma.js": 'const U = "https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.2.0/+esm";\n'})
        decision = anchors.decide(prev, cand, previous_fingerprint=anchors.content_fingerprint(prev))
        self.assertEqual(decision.action, "attribute_change")
        self.assertTrue(decision.reasons["version_only"])

    def test_docs_or_tests_only_reuse(self):
        prev = snap({"app.py": "x = 1\n"})
        cand = snap({"app.py": "x = 1\n", "tests/test_app.py": "def test_x(): pass\n", "docs/x.md": "x\n"})
        decision = anchors.decide(prev, cand, previous_fingerprint=anchors.content_fingerprint(prev))
        self.assertEqual(decision.action, "skip")
        self.assertEqual(decision.kind, "no_op")
        self.assertEqual(decision.fingerprint, anchors.content_fingerprint(prev))

    def test_hard_trigger_with_unchanged_fingerprint_adopts(self):
        prev = snap({"app.py": "x = 1\n"})
        cand = snap({"app.py": "x = 1\n", "poc-browser/docs/plan.md": "docs only\n"})
        decision = anchors.decide(prev, cand, previous_fingerprint=anchors.content_fingerprint(prev))
        self.assertEqual(decision.action, "adopt")
        self.assertIn("H2", decision.reasons["hard"])


def _payload(sha: str, node_keys: list[str], *, subject: str = "s", ts: int = 1) -> dict:
    nodes = [
        model.Node(kind=key.split("/", 1)[0], slug=key.split("/", 1)[1], label=key).to_dict()
        for key in node_keys
    ]
    for node in nodes:
        node["evidence"] = [
            {
                "path": "app.py",
                "line": 1,
                "blob_sha": "0" * 40,
                "commit": sha,
                "rule_id": "py.import",
                "confidence": 0.9,
            }
        ]
    commit = {
        "sha": sha,
        "ts": ts,
        "time": "2026-01-01T00:00:00Z",
        "subject": subject,
        "parents": [],
    }
    return model.build_payload(
        repo={"host": "github.com", "owner": "o", "name": "r", "url": "github.com/o/r", "key": "o/r"},
        commit=commit,
        nodes=nodes,
        edges=[],
        ruleset_hash="sha256:test",
        content_fingerprint="sha256:test",
        excluded={},
    )


class SyntheticAnchorIndexTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo_dir = Path(self.tmp.name) / "o__r.git"
        self.repo_dir.mkdir()

        self.shas = ["a" * 40, "b" * 40, "c" * 40, "d" * 40, "e" * 40]
        self.views = {
            self.shas[0]: snap({"requirements.txt": "fastapi==1.0\n", "app.py": "from fastapi import FastAPI\n"}),
            self.shas[1]: snap({"requirements.txt": "fastapi==1.0\n", "app.py": "from fastapi import FastAPI\n", "docs/x.md": "x\n"}),
            self.shas[2]: snap({"requirements.txt": "fastapi==2.0\n", "app.py": "from fastapi import FastAPI\n"}),
            self.shas[3]: snap({"requirements.txt": "fastapi==2.0\n", "app.py": "from fastapi import FastAPI\n", "web/index.html": "<html></html>\n"}),
            self.shas[4]: snap({"requirements.txt": "fastapi==2.0\n", "app.py": "from fastapi import FastAPI\n", "web/index.html": "<html></html>\n", ".github/workflows/p.yml": "on: push\n"}),
        }
        self.graphs = {
            self.shas[0]: _payload(self.shas[0], ["component/app", "provider/fastapi"]),
            self.shas[1]: _payload(self.shas[0], ["component/app", "provider/fastapi"]),
            self.shas[2]: _payload(self.shas[0], ["component/app", "provider/fastapi"]),
            self.shas[3]: _payload(self.shas[3], ["component/app", "component/web", "provider/fastapi"]),
            self.shas[4]: _payload(self.shas[3], ["component/app", "component/web", "provider/fastapi"]),
        }
        self.metas = {
            sha: {
                "sha": sha,
                "ts": 100 + index,
                "time": f"2026-01-0{index + 1}T00:00:00Z",
                "subject": f"commit {index}",
                "parents": [],
            }
            for index, sha in enumerate(self.shas)
        }

    def _run(self):
        def fake_extract(repo_dir, sha, **kwargs):
            return self.graphs[sha]

        with mock.patch.object(anchors, "commits_between", return_value=self.shas), mock.patch.object(
            anchors.repo, "commit_meta", side_effect=lambda _repo, sha: self.metas[sha]
        ), mock.patch.object(
            anchors.TreeSnapshot, "build", side_effect=lambda _repo, sha: self.views[sha]
        ):
            return anchors.detect_anchors(
                self.repo_dir,
                self.shas[0],
                self.shas[-1],
                cache_dir=Path(self.tmp.name) / "cache",
                extract=fake_extract,
            )

    def test_anchor_index_reuse_and_attribute_change(self):
        index = self._run()
        self.assertEqual([item["commit"] for item in index["anchors"]], [self.shas[0], self.shas[3], self.shas[4]])
        self.assertEqual(index["anchors"][0]["kind"], "root")
        self.assertEqual(index["skipped"][0]["commit"], self.shas[1])
        self.assertEqual(index["skipped"][0]["kind"], "no_op")
        self.assertEqual(len(index["attribute_changes"]), 1)
        self.assertEqual(index["attribute_changes"][0]["commit"], self.shas[2])
        self.assertEqual(index["attribute_changes"][0]["reused_from"], self.shas[0])
        self.assertEqual(index["anchors"][2]["reused_from"], self.shas[3])
        self.assertFalse(index["anchors"][2]["recompiled"])

    def test_anchor_index_is_deterministic(self):
        first = anchors.index_json(self._run())
        second = anchors.index_json(self._run())
        self.assertEqual(first, second)

    def test_skipped_docs_do_not_change_fingerprint(self):
        index = self._run()
        skipped = index["skipped"][0]
        self.assertEqual(skipped["reasons"], [])
        self.assertEqual(skipped["reused_from"], self.shas[0])


class DiffTest(unittest.TestCase):
    def _node(self, key: str, *, version: str | None = None) -> dict:
        attrs = {"version": version} if version else {}
        return {
            "id": model.node_id(key),
            "key": key,
            "kind": key.split("/", 1)[0],
            "layer": model.layer_for_kind(key.split("/", 1)[0]),
            "party": "third",
            "phase": "runtime",
            "label": key,
            "status": "observed",
            "confidence": 0.9,
            "attributes": attrs,
            "evidence": [
                {
                    "path": "a.js",
                    "line": 1,
                    "blob_sha": "0" * 40,
                    "commit": "a" * 40,
                    "rule_id": "js.import",
                    "confidence": 0.9,
                }
            ],
        }

    def _edge(self, src: str, edge_type: str, dst: str) -> dict:
        from_key = src
        to_key = dst
        return {
            "id": model.edge_id(from_key, edge_type, to_key),
            "key": model.edge_key(from_key, edge_type, to_key),
            "from": model.node_id(from_key),
            "to": model.node_id(to_key),
            "type": edge_type,
            "layer": "provider",
            "phase": "runtime",
            "status": "observed",
            "confidence": 0.9,
            "attributes": {},
            "evidence": [
                {
                    "path": "a.js",
                    "line": 2,
                    "blob_sha": "1" * 40,
                    "commit": "a" * 40,
                    "rule_id": "js.import",
                    "confidence": 0.9,
                }
            ],
        }

    def _graph(self, sha: str, nodes: list[dict], edges: list[dict]) -> dict:
        return {
            "extractor_version": "arch-0.1.0",
            "ruleset_hash": "sha256:x",
            "commit": {"sha": sha},
            "graph_sha256": f"sha256:{sha[:8]}",
            "nodes": nodes,
            "edges": edges,
        }

    def test_added_removed_providers_and_edges(self):
        a = self._graph(
            "a" * 40,
            [self._node("component/app"), self._node("provider/old")],
            [self._edge("component/app", "imports", "provider/old")],
        )
        b = self._graph(
            "b" * 40,
            [self._node("component/app"), self._node("provider/new", version="2.0")],
            [self._edge("component/app", "imports", "provider/new")],
        )
        result = diff.graphs(a, b)
        self.assertEqual([row["key"] for row in result["nodes_added"]], ["provider/new"])
        self.assertEqual([row["key"] for row in result["nodes_removed"]], ["provider/old"])
        self.assertEqual(result["providers_added"], ["provider/new"])
        self.assertEqual(result["providers_removed"], ["provider/old"])
        self.assertEqual(len(result["edges_added"]), 1)
        self.assertEqual(len(result["edges_removed"]), 1)
        self.assertTrue(result["structural_change"])
        self.assertTrue(all(row["evidence"] for row in result["nodes_added"]))

    def test_attribute_only_version_change(self):
        a = self._graph("a" * 40, [self._node("provider/transformers-js", version="3.8.0")], [])
        b = self._graph("b" * 40, [self._node("provider/transformers-js", version="4.2.0")], [])
        result = diff.graphs(a, b)
        self.assertEqual(result["nodes_added"], [])
        self.assertEqual(result["nodes_removed"], [])
        self.assertEqual(len(result["nodes_changed"]), 1)
        change = result["nodes_changed"][0]
        self.assertEqual(change["changes"]["attributes"]["version"], {"from": "3.8.0", "to": "4.2.0"})
        self.assertFalse(result["structural_change"])
        markdown = diff.render_markdown(result)
        self.assertIn("4.2.0", markdown)
        self.assertIn("Nodes changed", markdown)

    def test_diff_is_deterministic(self):
        nodes_a = [self._node("component/app"), self._node("provider/z"), self._node("provider/a")]
        nodes_b = [self._node("component/app"), self._node("provider/a", version="2"), self._node("provider/b")]
        a = self._graph("a" * 40, nodes_a, [])
        b = self._graph("b" * 40, nodes_b, [])
        first = model.dumps(diff.graphs(a, b))
        second = model.dumps(diff.graphs({"commit": a["commit"], "extractor_version": a["extractor_version"], "ruleset_hash": a["ruleset_hash"], "graph_sha256": a["graph_sha256"], "nodes": list(reversed(nodes_a)), "edges": []}, b))
        self.assertEqual(first, second)


@unittest.skipUnless(REPO.exists(), "ch bare clone not present")
class ChAnchorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.cache_dir = Path(cls.tmp.name) / "cache"
        cls.index = anchors.detect_anchors(
            REPO,
            "66dc61a",
            "fb3f682",
            cache_dir=cls.cache_dir,
        )
        cls.cache = anchors.SnapshotCache(cls.cache_dir)
        cls.by_sha = {item["commit"]: item for item in cls.index["anchors"]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _keys(self, sha: str) -> set[str]:
        full = repo.resolve_sha(REPO, sha)
        cached = self.cache.load(self.index["repo"]["key"], full)
        self.assertIsNotNone(cached)
        payload = cached[0]
        return {node["key"] for node in payload["nodes"]}

    def test_expected_anchors_are_present(self):
        for label, sha in CH_EXPECTED.items():
            self.assertIn(sha, self.by_sha, f"{label} missing")

    def test_docs_only_and_deploy_copy_are_reused(self):
        docs = self.by_sha[A1]
        self.assertEqual(docs["kind"], "reused")
        self.assertEqual(docs["reused_from"], CH_EXPECTED["A0"])
        self.assertEqual(docs["graph_sha256"], self.by_sha[CH_EXPECTED["A0"]]["graph_sha256"])

        latest = self.by_sha[A9]
        self.assertEqual(latest["kind"], "reused")
        self.assertEqual(latest["reused_from"], CH_EXPECTED["A8"])
        self.assertEqual(latest["graph_sha256"], self.by_sha[CH_EXPECTED["A8"]]["graph_sha256"])

    def test_version_only_is_attribute_change_not_anchor(self):
        self.assertNotIn(A5B, self.by_sha)
        changes = {item["commit"]: item for item in self.index["attribute_changes"]}
        self.assertIn(A5B, changes)
        change = changes[A5B]
        self.assertEqual(change["key"], "provider/transformers-js")
        self.assertEqual((change["from"], change["to"]), ("3.8.0", "4.2.0"))
        self.assertEqual(change["reused_from"], CH_EXPECTED["A5"])

    def test_phantom_providers(self):
        cases = {
            "provider/gemma-4-e2b": ("644bb52", "2bdb210"),
            "provider/gdelt": ("2bdb210", "f837b0b"),
            "provider/currents": ("f837b0b", "9710fdf"),
            "provider/wikipedia": ("9710fdf", "01dd113"),
        }
        for key, (before, after) in cases.items():
            self.assertNotIn(key, self._keys(before), f"{key} before {before}")
            self.assertIn(key, self._keys(after), f"{key} at {after}")

    def test_reused_payloads_are_not_reextracted(self):
        for sha in (A1, A9):
            cached = self.cache.load(self.index["repo"]["key"], sha)
            self.assertIsNotNone(cached)
            payload, reused_from = cached
            self.assertIsNotNone(reused_from)
            self.assertEqual(payload["commit"]["sha"], reused_from)


@unittest.skipUnless(REPO.exists(), "ch bare clone not present")
class ChArchExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / "arch"
        cls.cache = Path(cls.tmp.name) / "cache"
        cls.index = export.export_arch(
            REPO,
            cls.out,
            "66dc61a",
            "fb3f682",
            cache_dir=cls.cache,
        )
        cls.by_short = {item["short"]: item for item in cls.index["anchors"]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_index_shape_and_anchor_order(self):
        self.assertEqual(self.index["arch_schema"], model.ARCH_SCHEMA)
        self.assertEqual(self.index["repo"]["slug"], "ch")
        self.assertEqual(self.index["repo"]["url"], "github.com/jpeckenpaugh/ch")
        self.assertEqual(self.index["latest"], self.index["anchors"][-1]["short"])
        times = [item["ts"] for item in self.index["anchors"]]
        self.assertEqual(times, sorted(times))
        for item in self.index["anchors"]:
            self.assertEqual(
                set(item),
                {
                    "commit", "short", "ts", "time", "subject", "kind", "reasons",
                    "node_count", "edge_count", "graph", "diff",
                },
            )
            self.assertIn(item["kind"], {"root", "hard", "reused"})
            if item["kind"] == "root":
                self.assertEqual(item["reasons"], [{"trigger": "root", "evidence": []}])
                self.assertIsNone(item["diff"])
            else:
                self.assertTrue(item["graph"].startswith("snapshots/"))
                self.assertTrue(times and item["diff"].startswith("diffs/"))

    def test_snapshot_and_diff_shape(self):
        first = self.index["anchors"][0]
        snapshot_path = self.out / first["graph"]
        payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
        self.assertEqual(payload["arch_schema"], model.ARCH_SCHEMA)
        for node in payload["nodes"]:
            self.assertIn("reachable", node)
            self.assertIn("deployed", node)
            self.assertIn("runtime_role", node)
            self.assertIn("reachable_from", node)
        self.assertEqual(payload["stats"]["node_count"], first["node_count"])

        for rel in self.index["diffs"]:
            diff_payload = json.loads((self.out / rel).read_text(encoding="utf-8"))
            self.assertEqual(
                set(diff_payload),
                {
                    "a", "b", "nodes_added", "nodes_removed", "nodes_changed",
                    "edges_added", "edges_removed", "providers_added", "providers_removed",
                },
            )
            self.assertEqual(diff_payload["nodes_added"], sorted(
                diff_payload["nodes_added"], key=lambda item: item["key"]
            ))
            self.assertEqual(diff_payload["edges_added"], sorted(
                diff_payload["edges_added"], key=lambda item: (item["from"], item["type"], item["to"])
            ))
            for node in diff_payload["nodes_added"]:
                self.assertIn("reachable", node)
                self.assertIn("deployed", node)

    def test_reused_anchors_point_at_reused_snapshot(self):
        reused = [item for item in self.index["anchors"] if item["kind"] == "reused"]
        self.assertTrue(reused)
        for item in reused:
            self.assertNotEqual(item["graph"], f"snapshots/{item['short']}.json")
            self.assertTrue((self.out / item["graph"]).exists())
            reused_graph = json.loads((self.out / item["graph"]).read_text(encoding="utf-8"))
            self.assertEqual(item["node_count"], reused_graph["stats"]["node_count"])
            self.assertEqual(item["edge_count"], reused_graph["stats"]["edge_count"])
        latest = self.index["anchors"][-1]
        self.assertEqual(latest["kind"], "reused")
        self.assertEqual(latest["graph"], f"snapshots/{CH_EXPECTED['A8'][:7]}.json")

    def test_export_is_deterministic(self):
        other = Path(self.tmp.name) / "arch2"
        export.export_arch(REPO, other, "66dc61a", "fb3f682", cache_dir=self.cache)
        files = sorted(path.relative_to(self.out) for path in self.out.rglob("*.json"))
        other_files = sorted(path.relative_to(other) for path in other.rglob("*.json"))
        self.assertEqual(files, other_files)
        for rel in files:
            self.assertEqual(
                (self.out / rel).read_bytes(),
                (other / rel).read_bytes(),
                str(rel),
            )


if __name__ == "__main__":
    unittest.main()
