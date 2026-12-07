from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from grail.arch import model, render, repo, scan  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT / "build" / "cache" / "jpeckenpaugh__ch.git"
ANCHORS = {
    "A0": "66dc61a8876931e1b007c7b781a3ef782166f54a",
    "A2": "644bb527f91f76ac14d4ae7d01017b832efaddaa",
    "A4": "d5f9bfd4a84e",
    "A5": "2bdb210e1b0e7414d5393bcc87ac5243f9109025",
    "A6": "f837b0ba32da9061a44c6cfc8e4dba34decc36fa",
    "A7": "9710fdf3d6e2c8d374d0aec412f911981f40b345",
    "A8": "01dd113798c216228bd728df8261e89ba7337acb",
    "A9": "fb3f682d4b605945ab3e0f6f967f9e58afaba82c",
}


class _GraphCache:
    graphs: dict[str, dict] = {}

    @classmethod
    def get(cls, anchor: str) -> dict:
        if anchor not in cls.graphs:
            cls.graphs[anchor] = scan.build_graph(REPO, ANCHORS[anchor])
        return cls.graphs[anchor]


def _keys(graph: dict) -> set[str]:
    return {node["key"] for node in graph["nodes"]}


@unittest.skipUnless(REPO.exists(), "ch bare clone not present")
class PhantomProviderTest(unittest.TestCase):
    def test_gemma_and_transformers_are_absent_then_present(self):
        for anchor in ("A0", "A2"):
            keys = _keys(_GraphCache.get(anchor))
            self.assertNotIn("provider/gemma-4-e2b", keys, anchor)
            self.assertNotIn("provider/transformers-js", keys, anchor)
        for anchor in ("A5", "A6", "A7", "A8", "A9"):
            keys = _keys(_GraphCache.get(anchor))
            self.assertIn("provider/gemma-4-e2b", keys, anchor)
            self.assertIn("provider/transformers-js", keys, anchor)

    def test_currents_is_absent_before_a7(self):
        for anchor in ("A0", "A2", "A5", "A6"):
            self.assertNotIn("provider/currents", _keys(_GraphCache.get(anchor)), anchor)
        self.assertIn("provider/currents", _keys(_GraphCache.get("A7")))

    def test_gdelt_is_absent_before_a6(self):
        for anchor in ("A0", "A2", "A5"):
            self.assertNotIn("provider/gdelt", _keys(_GraphCache.get(anchor)), anchor)
        self.assertIn("provider/gdelt", _keys(_GraphCache.get("A6")))

    def test_opfs_and_sqljs_are_absent_before_a2(self):
        a0 = _keys(_GraphCache.get("A0"))
        self.assertNotIn("store/opfs", a0)
        self.assertNotIn("provider/sql.js", a0)
        a2 = _keys(_GraphCache.get("A2"))
        self.assertIn("store/opfs", a2)
        self.assertIn("provider/sql.js", a2)

    def test_pages_is_absent_before_a4(self):
        self.assertNotIn("deployment/github-pages", _keys(_GraphCache.get("A2")))
        self.assertIn("deployment/github-pages", _keys(_GraphCache.get("A4")))

    def test_backend_survives_to_latest(self):
        for anchor in ("A0", "A9"):
            keys = _keys(_GraphCache.get(anchor))
            self.assertIn("component/backend", keys)
            self.assertIn("provider/fastapi", keys)
            self.assertIn("provider/bootstrap", keys)


@unittest.skipUnless(REPO.exists(), "ch bare clone not present")
class DeterminismTest(unittest.TestCase):
    def test_two_scans_are_byte_identical(self):
        first = scan.build_graph(REPO, ANCHORS["A5"])
        second = scan.build_graph(REPO, ANCHORS["A5"])
        self.assertEqual(model.dumps(first), model.dumps(second))
        self.assertEqual(first["graph_sha256"], second["graph_sha256"])

    def test_graph_hash_is_reproducible(self):
        graph = scan.build_graph(REPO, ANCHORS["A0"])
        self.assertEqual(graph["graph_sha256"], model.graph_sha256(graph))
        self.assertEqual(model.dumps(graph), model.canonical_json(graph) + "\n")


@unittest.skipUnless(REPO.exists(), "ch bare clone not present")
class GraphSchemaTest(unittest.TestCase):
    def test_nodes_and_edges_are_sorted_with_valid_ids(self):
        graph = _GraphCache.get("A9")
        node_keys = [node["key"] for node in graph["nodes"]]
        edge_keys = [edge["key"] for edge in graph["edges"]]
        self.assertEqual(node_keys, sorted(node_keys))
        self.assertEqual(edge_keys, sorted(edge_keys))
        for node in graph["nodes"]:
            self.assertTrue(node["id"].startswith(node["kind"] + ":"))
            self.assertEqual(node["id"], model.node_id(node["key"]))
            self.assertIn(node["layer"], model.LAYER_ORDER)
            self.assertIn(node["party"], {"first", "third"})
            self.assertIn(node["phase"], {"runtime", "build", "dev"})
        for edge in graph["edges"]:
            self.assertTrue(edge["id"].startswith("edge:"))
            self.assertEqual(edge["id"], model.edge_id(edge["from"].replace(":", "/", 1), edge["type"], edge["to"].replace(":", "/", 1)))
            self.assertGreaterEqual(len(edge["evidence"]), 1)

    def test_evidence_coverage_and_commit_shape(self):
        graph = _GraphCache.get("A9")
        self.assertEqual(graph["stats"]["evidence_coverage"], 1.0)
        self.assertEqual(graph["stats"]["node_evidence_coverage"], 1.0)
        self.assertEqual(graph["commit"]["sha"], ANCHORS["A9"])
        self.assertEqual(graph["arch_schema"], 1)
        entries = {entry["path"]: entry for entry in repo.tree_entries(REPO, ANCHORS["A9"])}
        for node in graph["nodes"]:
            for item in node["evidence"]:
                self.assertIn(item["path"], entries)
                self.assertEqual(item["blob_sha"], entries[item["path"]]["blob_sha"])
                self.assertEqual(item["commit"], ANCHORS["A9"])
                self.assertGreaterEqual(item["line"], 1)

    def test_no_wall_clock_fields(self):
        raw = model.dumps(_GraphCache.get("A0"))
        self.assertNotIn("generated_at", raw)
        self.assertNotIn("created_at", raw)
        self.assertNotIn('"span"', raw)


@unittest.skipUnless(REPO.exists(), "ch bare clone not present")
class ReachabilityTest(unittest.TestCase):
    def test_every_node_carries_status_fields(self):
        graph = _GraphCache.get("A9")
        for node in graph["nodes"]:
            self.assertIsInstance(node["reachable"], bool)
            self.assertIsInstance(node["deployed"], bool)
            self.assertIn(node["runtime_role"], model.RUNTIME_ROLES)
            self.assertEqual(node["reachable_from"], sorted(node["reachable_from"]))
            self.assertEqual(bool(node["reachable_from"]), node["reachable"])
        stats = graph["stats"]
        self.assertIn("reachable_nodes", stats)
        self.assertIn("deployed_nodes", stats)
        self.assertIn("by_runtime_role", stats)
        self.assertEqual(
            stats["reachable_nodes"],
            sum(1 for node in graph["nodes"] if node["reachable"]),
        )
        self.assertEqual(
            stats["deployed_nodes"],
            sum(1 for node in graph["nodes"] if node["deployed"]),
        )

    def test_backend_is_reachable_but_not_deployed(self):
        for anchor in ("A0", "A9"):
            graph = _GraphCache.get(anchor)
            backend = next(node for node in graph["nodes"] if node["key"] == "component/backend")
            self.assertTrue(backend["reachable"], anchor)
            self.assertFalse(backend["deployed"], anchor)
            self.assertEqual(backend["runtime_role"], "server")
            self.assertIn("entrypoint:backend/app.py", backend["reachable_from"])
            for key in ("provider/fastapi", "provider/sqlalchemy", "provider/aiosqlite", "provider/fpdf2"):
                provider = next(node for node in graph["nodes"] if node["key"] == key)
                self.assertTrue(provider["reachable"], f"{key} {anchor}")
                self.assertFalse(provider["deployed"], f"{key} {anchor}")

    def test_poc_browser_and_static_providers_are_deployed(self):
        a0 = _GraphCache.get("A0")
        self.assertEqual(a0["stats"]["deployed_nodes"], 0)
        self.assertNotIn("component/poc-browser", _keys(a0))

        a9 = _GraphCache.get("A9")
        poc = next(node for node in a9["nodes"] if node["key"] == "component/poc-browser")
        self.assertTrue(poc["reachable"])
        self.assertTrue(poc["deployed"])
        self.assertIn("entrypoint:poc-browser/index.html", poc["reachable_from"])
        for key in (
            "provider/sql.js",
            "provider/gemma-4-e2b",
            "provider/currents",
            "provider/gdelt",
            "provider/wikipedia",
        ):
            provider = next(node for node in a9["nodes"] if node["key"] == key)
            self.assertTrue(provider["reachable"], key)
            self.assertTrue(provider["deployed"], key)
        self.assertGreater(a9["stats"]["deployed_nodes"], 0)
        self.assertGreaterEqual(a9["stats"]["by_runtime_role"]["static"], 1)
        self.assertGreaterEqual(a9["stats"]["by_runtime_role"]["provider"], 1)
        self.assertGreaterEqual(a9["stats"]["by_runtime_role"]["data"], 1)


@unittest.skipUnless(REPO.exists(), "ch bare clone not present")
class A0versusA9Test(unittest.TestCase):
    def test_server_graph_is_additive_not_replaced(self):
        a0 = _GraphCache.get("A0")
        a9 = _GraphCache.get("A9")
        self.assertTrue({n["key"] for n in a0["nodes"]} <= {n["key"] for n in a9["nodes"]})
        self.assertTrue({e["key"] for e in a0["edges"]} <= {e["key"] for e in a9["edges"]})
        self.assertGreater(a9["stats"]["node_count"], a0["stats"]["node_count"])
        self.assertGreater(a9["stats"]["edge_count"], a0["stats"]["edge_count"])
        self.assertGreater(a9["stats"]["by_party"]["third"], a0["stats"]["by_party"]["third"])


@unittest.skipUnless(REPO.exists(), "ch bare clone not present")
class RenderTest(unittest.TestCase):
    def test_mermaid_is_deterministic_and_supports_layer_filter(self):
        graph = _GraphCache.get("A2")
        first = render.render_mermaid(graph)
        second = render.render_mermaid(graph)
        self.assertEqual(first, second)
        self.assertTrue(first.startswith("flowchart LR\n"))
        provider_only = render.render_mermaid(graph, layer="provider")
        self.assertNotIn("component/backend", provider_only)
        self.assertIn('n_provider_sql_js["sql.js"]', provider_only)


if __name__ == "__main__":
    unittest.main()
