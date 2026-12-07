from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from grail.arch import scan  # noqa: E402
from grail.arch.rules import rule_fn  # noqa: E402


class FakeCtx:
    def __init__(self, paths):
        self.paths = set(paths)

    def has_path(self, path):
        value = path.lstrip("./")
        return value in self.paths or any(item.startswith(value.rstrip("/") + "/") for item in self.paths)

    def component(self, path):
        return scan.component_for_path(path)

    def component_phase(self, path):
        return scan.component_phase(path)


def _facts(rule_id, path, text, paths=()):
    return rule_fn(rule_id)(FakeCtx(paths), path, text)


class PythonRuleTest(unittest.TestCase):
    def test_python_import_emits_a_resolvable_spec(self):
        facts = _facts("py.import", "backend/app.py", "from fastapi import FastAPI\nimport asyncio\n")
        specs = [fact.edge.dst for fact in facts if fact.edge]
        self.assertIn("fastapi", specs)
        self.assertIn("asyncio", specs)
        edge = next(fact.edge for fact in facts if fact.edge and fact.edge.dst == "fastapi")
        self.assertEqual(edge.dst_mode, "python_import")
        self.assertEqual(edge.type, "imports")

    def test_fastapi_app_and_staticfiles(self):
        text = "from fastapi import FastAPI\nfrom fastapi.staticfiles import StaticFiles\napp = FastAPI()\napp.mount('/', StaticFiles(directory='frontend'))\n"
        facts = _facts("py.fastapi", "backend/app.py", text, ["frontend/index.html"])
        self.assertTrue(any(fact.node and fact.node.attributes.get("framework") == "fastapi" for fact in facts))
        self.assertTrue(
            any(
                fact.edge and fact.edge.type == "serves" and fact.edge.dst == "component/frontend"
                for fact in facts
            )
        )


class JavaScriptRuleTest(unittest.TestCase):
    def test_static_import_and_fetch(self):
        text = (
            "import { normalize } from './normalize.js';\n"
            'fetch("https://api.gdeltproject.org/api/v2/doc/doc");\n'
        )
        imports = _facts("js.import", "poc-browser/js/news-ranking/gdelt.js", text, ["poc-browser/js/news-ranking/normalize.js"])
        self.assertTrue(any(fact.edge and fact.edge.type == "imports" for fact in imports))
        fetches = _facts("js.fetch", "poc-browser/js/news-ranking/gdelt.js", text)
        self.assertTrue(any(fact.node and fact.node.slug == "gdelt" for fact in fetches))
        self.assertTrue(any(fact.edge and fact.edge.type == "fetches" for fact in fetches))

    def test_dynamic_import_url_and_model(self):
        text = (
            'const MODEL_ID = "onnx-community/gemma-4-E2B-it-ONNX";\n'
            'const URL = "https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.2.0/+esm";\n'
            "await import(URL);\n"
            'await pipeline("text-generation", MODEL_ID, {device: "webgpu"});\n'
        )
        facts = _facts("js.dynamic_import_url", "poc-browser/js/news-ranking/model/gemma.js", text)
        slugs = {fact.node.slug for fact in facts if fact.node}
        self.assertIn("transformers-js", slugs)
        self.assertIn("jsdelivr", slugs)
        models = _facts("js.pipeline_model", "poc-browser/js/news-ranking/model/gemma.js", text)
        self.assertTrue(any(fact.edge and fact.edge.type == "downloads_model" for fact in models))


class HtmlRuleTest(unittest.TestCase):
    def test_module_script_resolves_to_component(self):
        text = '<script type="module" src="js/app.js"></script>\n'
        facts = _facts(
            "html.module_script",
            "poc-browser/index.html",
            text,
            ["poc-browser/js/app.js"],
        )
        edges = [fact.edge for fact in facts if fact.edge]
        self.assertTrue(any(edge.type == "script_src" and edge.dst == "component/poc-browser" for edge in edges))

    def test_stylesheet_vendor_and_remote(self):
        text = (
            '<link rel="stylesheet" href="vendor/bootstrap/bootstrap.min.css">\n'
            '<link rel="stylesheet" href="https://cdn.example.com/x.css">\n'
        )
        facts = _facts("html.link_stylesheet", "frontend/index.html", text, ["frontend/vendor/bootstrap/bootstrap.min.css"])
        self.assertTrue(any(fact.node and fact.node.slug == "bootstrap" for fact in facts))
        self.assertTrue(any(fact.edge and fact.edge.type == "stylesheet" for fact in facts))


class ConfigRuleTest(unittest.TestCase):
    def test_docker_base_image_and_entrypoint(self):
        text = (
            "FROM python:3.14-slim\n"
            "EXPOSE 8000\n"
            'CMD ["uvicorn", "backend.app:app", "--host", "0.0.0.0"]\n'
        )
        facts = _facts("docker.file", "Dockerfile", text, ["backend/app.py"])
        self.assertTrue(any(fact.edge and fact.edge.type == "base_image" for fact in facts))
        self.assertTrue(any(fact.edge and fact.edge.type == "entrypoint" and fact.edge.dst == "component/backend" for fact in facts))
        self.assertTrue(any(fact.edge and fact.edge.type == "exposes" for fact in facts))

    def test_gha_pages_deploy_and_publish(self):
        text = (
            "steps:\n"
            "  - uses: actions/checkout@v4\n"
            "  - uses: actions/configure-pages@v5\n"
            "  - run: |\n"
            "      mkdir -p _site/data\n"
            "      cp poc-browser/index.html _site/\n"
            "      cp poc-browser/favicon.ico _site/ 2>/dev/null || true\n"
            "      cp poc-browser/data/seed.db _site/data/\n"
            "  - uses: actions/upload-pages-artifact@v3\n"
            "  - uses: actions/deploy-pages@v5\n"
        )
        facts = _facts(
            "gha.workflow",
            ".github/workflows/pages.yml",
            text,
            ["poc-browser/index.html", "poc-browser/data/seed.db"],
        )
        nodes = {fact.node.slug for fact in facts if fact.node}
        self.assertIn("github-pages", nodes)
        self.assertIn("actions/checkout@v4", nodes)
        self.assertTrue(any(fact.edge and fact.edge.type == "deploys" for fact in facts))
        self.assertTrue(any(fact.edge and fact.edge.type == "hosts" and fact.edge.dst == "component/poc-browser" for fact in facts))
        self.assertFalse(any(fact.node and "favicon" in fact.node.slug for fact in facts))

    def test_cname_is_a_deployment_node(self):
        facts = _facts("deploy.cname", "CNAME", "ch.livive.net\n")
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0].node.kind, "deployment")
        self.assertEqual(facts[0].node.slug, "cname")
        self.assertEqual(facts[0].node.attributes["host"], "ch.livive.net")

    def test_requirements_and_docker_requires_edge(self):
        facts = _facts(
            "py.requirements",
            "requirements.txt",
            "fastapi==0.141.1\nsqlalchemy[asyncio]==2.0.52\n",
            ["Dockerfile"],
        )
        slugs = {fact.node.slug for fact in facts if fact.node}
        self.assertEqual(slugs, {"fastapi", "sqlalchemy"})
        self.assertTrue(any(fact.edge and fact.edge.type == "requires" for fact in facts))


if __name__ == "__main__":
    unittest.main()
