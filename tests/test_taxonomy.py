from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from grail import db, taxonomy  # noqa: E402


def _tags(entries, readme="", manifests=None, source=""):
    return taxonomy.evaluate_tags(
        [{"path": path} for path in entries],
        readme,
        manifests or {},
        source,
    )


class TaxonomyDefinitionTest(unittest.TestCase):
    def test_default_taxonomy(self):
        data = taxonomy.load_taxonomy()
        self.assertEqual(len(data["categories"]), 8)
        self.assertEqual(len(data["tags"]), 30)
        self.assertIn("repo_categories", data)
        self.assertEqual(data["repo_categories"]["nexttext"]["primary"], "dev-tools")

    def test_schema_is_idempotent(self):
        tmp = Path(tempfile.mkdtemp(prefix="grail-taxonomy-schema-"))
        try:
            conn = db.init_db(tmp / "grail.db")
            taxonomy.ensure_schema(conn)
            taxonomy.ensure_schema(conn)
            for table in ("category", "tag", "repo_category", "repo_tag_span"):
                row = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                    (table,),
                ).fetchone()
                self.assertIsNotNone(row, table)
            conn.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TagRuleTest(unittest.TestCase):
    def test_wasm_by_extension_and_readme(self):
        self.assertIn("wasm", _tags(["web/app.wasm"]))
        self.assertIn("wasm", _tags([], readme="Runs in WebAssembly."))
        self.assertNotIn("wasm", _tags([], readme="Plain text tools."))

    def test_rust_by_source_and_cargo(self):
        self.assertIn("rust", _tags(["src/main.rs"]))
        self.assertIn("rust", _tags(["Cargo.toml"], manifests={"cargo.toml": "[package]\n"}))

    def test_no_std_from_source(self):
        tags = _tags(["src/lib.rs"], source="no_std")
        self.assertIn("no_std", tags)
        self.assertNotIn("no_std", _tags(["src/lib.rs"]))

    def test_webgpu_from_readme(self):
        self.assertIn("webgpu", _tags([], readme="A WebGPU compute demo."))

    def test_onnx_from_artifact_and_text(self):
        self.assertIn("onnx", _tags(["models/model.onnx"]))
        self.assertIn("onnx", _tags([], manifests={"cargo.toml": "onnxruntime"}))

    def test_asl_from_readme(self):
        self.assertIn("asl", _tags([], readme="ASL fingerspelling practice."))
        self.assertIn("asl", _tags([], readme="A sign language reader."))

    def test_tts_from_readme(self):
        self.assertIn("tts", _tags([], readme="A text-to-speech experiment."))
        self.assertIn("tts", _tags([], readme="Speech synthesis with Kokoro."))

    def test_rag_from_readme(self):
        self.assertIn("rag", _tags([], readme="A RAG pipeline over local notes."))
        self.assertIn(
            "rag", _tags([], readme="retrieval-augmented generation over notes")
        )

    def test_sqlite_from_artifact_and_readme(self):
        self.assertIn("sqlite", _tags(["data/app.db"]))
        self.assertIn("sqlite", _tags([], readme="Stored in SQLite."))

    def test_godot_from_project_files(self):
        self.assertIn("godot", _tags(["project.godot"]))
        self.assertIn("godot", _tags(["scenes/main.tscn"]))

    def test_mcp_from_readme_and_manifest(self):
        self.assertIn("mcp", _tags([], readme="Implements the Model Context Protocol."))
        self.assertIn("mcp", _tags([], manifests={"package.json": "mcp-server"}))


class CategoryAssignmentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="grail-taxonomy-categories-"))
        self.conn = db.init_db(self.tmp / "grail.db")
        for name in ("nexttext", "jpeckenpaugh", "mystery"):
            self.conn.execute(
                "INSERT INTO repo(host, owner, name, url, clone_url, created_ts, first_seen_ts) "
                "VALUES('github.com', 'jpeckenpaugh', ?, ?, ?, 1, 1)",
                (
                    name,
                    f"github.com/jpeckenpaugh/{name}",
                    f"https://github.com/jpeckenpaugh/{name}.git",
                ),
            )
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _categories(self, name):
        return self.conn.execute(
            "SELECT c.slug, rc.is_primary FROM repo_category rc "
            "JOIN category c ON c.id = rc.category_id "
            "JOIN repo r ON r.id = rc.repo_id "
            "WHERE r.name = ? ORDER BY c.slug",
            (name,),
        ).fetchall()

    def test_primary_secondary_and_uncategorized(self):
        cov = taxonomy.build_all(self.conn, self.tmp / "cache", 604800)

        self.assertEqual(
            [(row["slug"], row["is_primary"]) for row in self._categories("nexttext")],
            [("ai-ml", 0), ("dev-tools", 1)],
        )
        self.assertEqual(self._categories("jpeckenpaugh"), [])
        self.assertEqual(self._categories("mystery"), [])

        self.assertEqual(cov["repos"], 3)
        self.assertEqual(cov["categorized"], 1)
        self.assertEqual(cov["uncategorized"], 2)
        self.assertEqual(cov["multi_assignment"], 1)
        by_slug = {category["slug"]: category for category in cov["categories"]}
        self.assertEqual(by_slug["dev-tools"]["primary"], 1)
        self.assertEqual(by_slug["ai-ml"]["secondary"], 1)
        self.assertEqual(len(cov["tags"]), 30)


class TagSpanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="grail-taxonomy-spans-"))
        self.conn = db.init_db(self.tmp / "grail.db")
        cur = self.conn.execute(
            "INSERT INTO repo(host, owner, name, url, clone_url, created_ts, first_seen_ts) "
            "VALUES('github.com', 'jpeckenpaugh', 'alpha', "
            "       'github.com/jpeckenpaugh/alpha', "
            "       'https://github.com/jpeckenpaugh/alpha.git', 1, 1)"
        )
        self.repo_id = int(cur.lastrowid)
        self.shas = {}
        for state_ts in (100, 200, 300):
            sha = f"{state_ts:040d}"
            self.shas[sha] = state_ts
            self.conn.execute(
                "INSERT INTO anchor(repo_id, resolution_s, sha, tree_sha, state_ts, "
                "                    period_start_ts, period_end_ts, observed_at, is_genesis) "
                "VALUES(?, 604800, ?, ?, ?, ?, ?, 1, 0)",
                (self.repo_id, sha, sha, state_ts, state_ts, state_ts + 100),
            )
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _span(self, slug):
        return self.conn.execute(
            "SELECT s.* FROM repo_tag_span s JOIN tag t ON t.id = s.tag_id "
            "WHERE s.repo_id = ? AND t.slug = ?",
            (self.repo_id, slug),
        ).fetchone()

    def test_spans_and_open_semantics(self):
        by_ts = {
            100: {"wasm"},
            200: {"wasm", "rust"},
            300: {"rust"},
        }
        matches = {sha: by_ts[ts] for sha, ts in self.shas.items()}
        with (
            mock.patch.object(
                taxonomy.gitio, "ensure_clone", return_value=self.tmp / "repo"
            ),
            mock.patch.object(
                taxonomy, "derive_tags", side_effect=lambda _dir, sha: matches[sha]
            ),
        ):
            cov = taxonomy.build_all(self.conn, self.tmp / "cache", 604800)

        wasm = self._span("wasm")
        self.assertEqual(
            (
                wasm["first_seen_ts"],
                wasm["last_seen_ts"],
                wasm["occurrences"],
                wasm["is_open"],
            ),
            (100, 200, 2, 0),
        )
        rust = self._span("rust")
        self.assertEqual(
            (
                rust["first_seen_ts"],
                rust["last_seen_ts"],
                rust["occurrences"],
                rust["is_open"],
            ),
            (200, 300, 2, 1),
        )
        self.assertEqual(cov["tag_spans"], 2)
        by_slug = {tag["slug"]: tag for tag in cov["tags"]}
        self.assertEqual(by_slug["wasm"]["repos"], 1)
        self.assertEqual(by_slug["wasm"]["open"], 0)
        self.assertEqual(by_slug["rust"]["open"], 1)


if __name__ == "__main__":
    unittest.main()
