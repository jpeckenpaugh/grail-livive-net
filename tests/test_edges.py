from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from grail import db, edges  # noqa: E402
from helpers import build_nexttext_db  # noqa: E402


class ParseGitmodulesTest(unittest.TestCase):
    def test_url_and_path_pairs_in_file_order(self):
        text = """
[submodule "alpha"]
\tpath = vendor/alpha
\turl = https://github.com/jpeckenpaugh/alpha.git
[submodule "beta"]
\turl = git@github.com:jpeckenpaugh/beta.git
\tpath = libs/beta
"""
        self.assertEqual(
            edges.parse_gitmodules(text),
            [
                ("https://github.com/jpeckenpaugh/alpha.git", "vendor/alpha"),
                ("git@github.com:jpeckenpaugh/beta.git", "libs/beta"),
            ],
        )

    def test_incomplete_sections_are_ignored(self):
        text = "[submodule \"x\"]\n\turl = ../x.git\n"
        self.assertEqual(edges.parse_gitmodules(text), [])


class ExtractRefsTest(unittest.TestCase):
    def test_all_forms_strip_git_and_dedupe_in_order(self):
        text = """
https://github.com/jpeckenpaugh/alpha
git@github.com:jpeckenpaugh/beta.git
see jpeckenpaugh/gamma.git
https://github.com/jpeckenpaugh/alpha.git
https://github.com/jpeckenpaugh/delta/tree/main
https://github.com/jpeckenpaugh/epsilon.github.io
https://github.com/other/ignored
"""
        self.assertEqual(
            edges.extract_refs(text),
            ["alpha", "beta", "gamma", "delta", "epsilon.github.io"],
        )

    def test_no_matches(self):
        self.assertEqual(edges.extract_refs("https://example.com/foo/bar"), [])


class ClassifyTest(unittest.TestCase):
    def test_text_candidate_extensions(self):
        for path in ("README.md", "a/b.txt", "index.html", "ci.yml", "x.json", "m.py"):
            self.assertTrue(edges.text_candidate(path), path)
        for path in ("image.png", "archive.zip", "Makefile", "src/app.js"):
            self.assertFalse(edges.text_candidate(path), path)

    def test_markdown_link_and_plain_mention(self):
        text = (
            "See [alpha](https://github.com/jpeckenpaugh/alpha) and "
            "contact jpeckenpaugh/beta.git."
        )
        self.assertEqual(
            edges.classify_text_refs("README.md", text),
            [("alpha", "link", 0.7), ("beta", "mention", 0.4)],
        )

    def test_html_href_is_a_link(self):
        text = '<a href="https://github.com/jpeckenpaugh/alpha">alpha</a>'
        self.assertEqual(
            edges.classify_text_refs("docs/index.html", text),
            [("alpha", "link", 0.7)],
        )

    def test_plain_url_in_yaml_is_a_mention(self):
        text = "homepage: https://github.com/jpeckenpaugh/alpha\n"
        self.assertEqual(
            edges.classify_text_refs("mkdocs.yml", text),
            [("alpha", "mention", 0.4)],
        )

    def test_external_url_normalization(self):
        self.assertEqual(
            edges.normalize_external_url("https://GitHub.com/Foo/Bar.git"),
            "github.com/Foo/Bar",
        )
        self.assertEqual(
            edges.normalize_external_url("git@example.com:org/tool.git"),
            "example.com/org/tool",
        )


class AliasResolutionTest(unittest.TestCase):
    def setUp(self):
        self.targets = {
            "nexttext": {"id": 1, "name": "nexttext"},
            "theseus-livive-net": {"id": 2, "name": "theseus-livive-net"},
            "foo-livive-net": {"id": 3, "name": "foo-livive-net"},
        }

    def test_exact_name_is_case_insensitive(self):
        row = edges.resolve_name("NextText", self.targets, {})
        self.assertEqual(row["id"], 1)

    def test_explicit_alias_resolves(self):
        aliases = {"theseus": "theseus-livive-net"}
        row = edges.resolve_name("theseus", self.targets, aliases)
        self.assertEqual(row["id"], 2)

    def test_unique_livive_net_suffix_resolves(self):
        row = edges.resolve_name("foo", self.targets, {})
        self.assertEqual(row["id"], 3)

    def test_unresolved_name_is_none(self):
        self.assertIsNone(edges.resolve_name("nope", self.targets, {}))

    def test_alias_target_missing_is_unresolved(self):
        aliases = {"mines": "mines-livive-net"}
        self.assertIsNone(edges.resolve_name("mines", self.targets, aliases))

    def test_load_aliases_comments_and_blanks(self):
        tmp = Path(tempfile.mkdtemp(prefix="grail-aliases-"))
        try:
            path = tmp / "aliases.txt"
            path.write_text(
                "# comment\ntheseus   theseus-livive-net\n\ncp cp-livive-net # tail\n",
                encoding="utf-8",
            )
            self.assertEqual(
                edges.load_aliases(path),
                {
                    "theseus": "theseus-livive-net",
                    "cp": "cp-livive-net",
                },
            )
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_missing_alias_file_is_empty(self):
        self.assertEqual(edges.load_aliases(Path("/no/such/aliases.txt")), {})


class EnsureSchemaTest(unittest.TestCase):
    def test_is_idempotent(self):
        tmp = Path(tempfile.mkdtemp(prefix="grail-edges-schema-"))
        try:
            conn = db.init_db(tmp / "grail.db")
            edges.ensure_schema(conn)
            edges.ensure_schema(conn)
            for table in ("edge", "edge_span"):
                row = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                    (table,),
                ).fetchone()
                self.assertIsNotNone(row, table)
            conn.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TemporalSpanTest(unittest.TestCase):
    """Edge occurrences at several anchors become one min..max presence span."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="grail-spans-"))
        conn = db.init_db(cls.tmp / "grail.db")
        ids = {}
        for name, created in (("a", 50), ("b", 60)):
            cur = conn.execute(
                "INSERT INTO repo(host, owner, name, url, clone_url, created_ts, first_seen_ts) "
                "VALUES('github.com', 'jpeckenpaugh', ?, ?, ?, ?, 1)",
                (
                    name,
                    f"github.com/jpeckenpaugh/{name}",
                    f"https://github.com/jpeckenpaugh/{name}.git",
                    created,
                ),
            )
            ids[name] = int(cur.lastrowid)
        cls.anchor_ids = {}
        for state_ts in (100, 200, 300):
            cur = conn.execute(
                "INSERT INTO anchor(repo_id, resolution_s, sha, tree_sha, state_ts, "
                "                    period_start_ts, period_end_ts, observed_at, is_genesis) "
                "VALUES(?, 604800, ?, ?, ?, ?, ?, 1, 0)",
                (ids["a"], f"{state_ts:040d}", f"{state_ts:040d}", state_ts, state_ts, state_ts),
            )
            cls.anchor_ids[state_ts] = int(cur.lastrowid)
        conn.execute(
            "INSERT INTO anchor(repo_id, resolution_s, sha, tree_sha, state_ts, "
            "                   period_start_ts, period_end_ts, observed_at, is_genesis) "
            "VALUES(?, 604800, ?, ?, 300, 300, 300, 1, 0)",
            (ids["b"], "b" * 40, "b" * 40),
        )
        cls.ids = ids

        rows = [
            # (state_ts, dst_name, dst_url, type, path)
            (100, "b", f"github.com/jpeckenpaugh/b", "submodule", ".gitmodules"),
            (300, "b", f"github.com/jpeckenpaugh/b", "submodule", ".gitmodules"),
            (200, "b", f"github.com/jpeckenpaugh/b", "link", "README.md"),
            (300, None, "github.com/jpeckenpaugh/ghost", "mention", "README.md"),
        ]
        for state_ts, dst, dst_url, edge_type, path in rows:
            conn.execute(
                "INSERT INTO edge(src_repo_id, src_anchor_id, src_sha, dst_repo_id, dst_url, "
                "                 edge_type, evidence_path, confidence, observed_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, 1.0, ?)",
                (
                    ids["a"],
                    cls.anchor_ids[state_ts],
                    f"{state_ts:040d}",
                    ids[dst] if dst else None,
                    dst_url,
                    edge_type,
                    path,
                    state_ts,
                ),
            )
        edges.build_spans(conn)
        conn.commit()
        cls.conn = conn

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _span(self, edge_type, path):
        return self.conn.execute(
            "SELECT * FROM edge_span WHERE edge_type = ? AND evidence_path = ?",
            (edge_type, path),
        ).fetchone()

    def test_span_presence_interval_and_occurrences(self):
        span = self._span("submodule", ".gitmodules")
        self.assertEqual(span["first_seen_ts"], 100)
        self.assertEqual(span["last_seen_ts"], 300)
        self.assertEqual(span["occurrences"], 2)
        self.assertEqual(span["first_anchor_id"], self.anchor_ids[100])
        self.assertEqual(span["last_anchor_id"], self.anchor_ids[300])

    def test_single_observation_span(self):
        span = self._span("link", "README.md")
        self.assertEqual((span["first_seen_ts"], span["last_seen_ts"]), (200, 200))
        self.assertEqual(span["occurrences"], 1)

    def test_as_of_selects_active_spans(self):
        at_150 = edges.graph_payload(self.conn, 300, as_of_ts=150)
        self.assertEqual(
            [(e["to_url"], e["type"]) for e in at_150["edges"]],
            [("github.com/jpeckenpaugh/b", "submodule")],
        )
        at_200 = edges.graph_payload(self.conn, 300, as_of_ts=200)
        self.assertEqual(
            [(e["to_url"], e["type"]) for e in at_200["edges"]],
            [
                ("github.com/jpeckenpaugh/b", "link"),
                ("github.com/jpeckenpaugh/b", "submodule"),
            ],
        )
        at_350 = edges.graph_payload(self.conn, 300, as_of_ts=350)
        self.assertEqual(len(at_350["edges"]), 2)
        self.assertTrue(all(e["open"] for e in at_350["edges"]))
        at_50 = edges.graph_payload(self.conn, 300, as_of_ts=50)
        self.assertEqual(at_50["edges"], [])

    def test_graph_window_covers_all_spans(self):
        payload = edges.graph_payload(self.conn, 300)
        self.assertEqual(
            payload["window"],
            {
                "first_ts": 100,
                "first": db.epoch_to_iso(100),
                "last_ts": 300,
                "last": db.epoch_to_iso(300),
            },
        )

    def test_graph_edge_carries_span_fields(self):
        payload = edges.graph_payload(self.conn, 300, as_of_ts=150)
        edge = payload["edges"][0]
        self.assertEqual(edge["first_seen_ts"], 100)
        self.assertEqual(edge["first_seen"], db.epoch_to_iso(100))
        self.assertEqual(edge["last_seen_ts"], 300)
        self.assertEqual(edge["last_seen"], db.epoch_to_iso(300))
        self.assertEqual(edge["occurrences"], 2)

    def test_active_spans_drive_degrees(self):
        payload = edges.graph_payload(self.conn, 300, as_of_ts=150)
        nodes = {n["slug"]: n for n in payload["nodes"]}
        self.assertEqual(nodes["a"]["out_degree"], 1)
        self.assertEqual(nodes["b"]["in_degree"], 1)


class GraphPayloadTest(unittest.TestCase):
    """Synthetic graph: checks ordering, degrees, components, and orphan flags."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="grail-graph-"))
        conn = db.init_db(cls.tmp / "grail.db")
        seeds = [
            ("a", 100),
            ("b", 200),
            ("c", 300),
        ]
        ids = {}
        for name, created in seeds:
            cur = conn.execute(
                "INSERT INTO repo(host, owner, name, url, clone_url, created_ts, first_seen_ts) "
                "VALUES('github.com', 'jpeckenpaugh', ?, ?, ?, ?, 1)",
                (
                    name,
                    f"github.com/jpeckenpaugh/{name}",
                    f"https://github.com/jpeckenpaugh/{name}.git",
                    created,
                ),
            )
            repo_id = int(cur.lastrowid)
            ids[name] = repo_id
            conn.execute(
                "INSERT INTO anchor(repo_id, resolution_s, sha, tree_sha, state_ts, "
                "                    period_start_ts, period_end_ts, observed_at, is_genesis) "
                "VALUES(?, 604800, ?, ?, ?, 0, 10, 1, 1)",
                (repo_id, f"{name * 40}", f"{name * 40}", 100),
            )
        edges.ensure_schema(conn)
        rows = [
            # from, to, dst_url, type, path
            ("a", "b", f"github.com/jpeckenpaugh/b", "submodule", ".gitmodules"),
            ("a", "b", f"github.com/jpeckenpaugh/b", "link", "README.md"),
            ("a", None, "github.com/jpeckenpaugh/ghost", "mention", "README.md"),
            ("b", "a", f"github.com/jpeckenpaugh/a", "catalog", "projects.json"),
        ]
        for src, dst, dst_url, edge_type, path in rows:
            anchor = conn.execute(
                "SELECT * FROM anchor WHERE repo_id = ?", (ids[src],)
            ).fetchone()
            conn.execute(
                "INSERT INTO edge(src_repo_id, src_anchor_id, src_sha, dst_repo_id, dst_url, "
                "                 edge_type, evidence_path, confidence, observed_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, 1.0, 1)",
                (
                    ids[src],
                    anchor["id"],
                    anchor["sha"],
                    ids[dst] if dst else None,
                    dst_url,
                    edge_type,
                    path,
                ),
            )
        edges.build_spans(conn)
        conn.commit()
        cls.conn = conn
        cls.payload = edges.graph_payload(conn, 100)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_nodes_ordered_by_created_then_slug(self):
        self.assertEqual([n["slug"] for n in self.payload["nodes"]], ["a", "b", "c"])

    def test_edges_ordered(self):
        self.assertEqual(
            [
                (e["from_slug"], e["to_slug"], e["type"])
                for e in self.payload["edges"]
            ],
            [
                ("a", None, "mention"),
                ("a", "b", "link"),
                ("a", "b", "submodule"),
                ("b", "a", "catalog"),
            ],
        )

    def test_degrees_components_and_orphans(self):
        nodes = {n["slug"]: n for n in self.payload["nodes"]}
        self.assertEqual((nodes["a"]["out_degree"], nodes["a"]["in_degree"]), (2, 1))
        self.assertEqual((nodes["b"]["out_degree"], nodes["b"]["in_degree"]), (1, 2))
        self.assertEqual(nodes["a"]["component"], nodes["b"]["component"])
        self.assertNotEqual(nodes["c"]["component"], nodes["a"]["component"])
        self.assertTrue(nodes["c"]["orphan"])
        self.assertFalse(nodes["a"]["orphan"])

    def test_external_edge_shape(self):
        external = self.payload["edges"][0]
        self.assertIsNone(external["to_slug"])
        self.assertFalse(external["to_in_catalog"])
        self.assertEqual(external["to_url"], "github.com/jpeckenpaugh/ghost")

    def test_types(self):
        for node in self.payload["nodes"]:
            self.assertIs(type(node["orphan"]), bool)
            for key in ("out_degree", "in_degree", "component", "created_ts"):
                self.assertIs(type(node[key]), int)
        for edge in self.payload["edges"]:
            self.assertIs(type(edge["to_in_catalog"]), bool)
            self.assertIs(type(edge["confidence"]), float)


@unittest.skipIf(os.environ.get("GRAIL_OFFLINE") == "1", "network disabled")
class NexttextEdgesIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="grail-edges-"))
        cls.conn = build_nexttext_db(cls.tmp / "db", ["7d"])
        cls.counts = edges.build_all(cls.conn, cls.tmp / "db" / "cache", 604800)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_no_self_edges(self):
        n = self.conn.execute(
            "SELECT COUNT(*) FROM edge WHERE dst_repo_id = src_repo_id"
        ).fetchone()[0]
        self.assertEqual(n, 0)

    def test_counts_by_type(self):
        self.assertEqual(
            self.counts,
            {
                "submodule": 0,
                "catalog": 0,
                "link": 0,
                "mention": 0,
                "external": 0,
            },
        )

    def test_single_node_orphan_graph(self):
        horizon = int(db.get_meta(self.conn, "horizon_ts"))
        payload = edges.graph_payload(self.conn, horizon)
        self.assertEqual(payload["export_schema"], 3)
        self.assertEqual(payload["window"]["first_ts"], 0)
        self.assertEqual(payload["window"]["last_ts"], 0)
        self.assertEqual(payload["nodes"][0]["slug"], "nexttext")
        self.assertEqual(payload["nodes"][0]["out_degree"], 0)
        self.assertEqual(payload["nodes"][0]["in_degree"], 0)
        self.assertEqual(payload["nodes"][0]["component"], 0)
        self.assertIs(payload["nodes"][0]["orphan"], True)
        self.assertEqual(payload["edges"], [])

    def test_graph_node_anchor_is_latest(self):
        horizon = int(db.get_meta(self.conn, "horizon_ts"))
        payload = edges.graph_payload(self.conn, horizon)
        latest = self.conn.execute(
            "SELECT sha FROM anchor WHERE repo_id = 1 "
            "ORDER BY state_ts DESC, resolution_s ASC, sha DESC LIMIT 1"
        ).fetchone()
        self.assertEqual(payload["nodes"][0]["anchor_sha"], latest["sha"])


if __name__ == "__main__":
    unittest.main()
