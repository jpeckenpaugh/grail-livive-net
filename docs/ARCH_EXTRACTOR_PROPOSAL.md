# Architecture Extractor — Proposal

Status: proposal, not implemented.
Scope: deterministic, time-aware derivation of an architecture graph from a repository at a commit.
Extractor version in this document: `arch-0.1.0`.

This document specifies:

1. the output schema,
2. per-ecosystem extraction rules,
3. the temporal model,
4. architecture-shift detection and caching,
5. the `arch/` module shape and CLI,
6. validation, and
7. limits.

`docs/ARCH_CH_CASE_STUDY.md` applies this design to the `ch` repository.

The design deliberately mirrors two existing GRAIL conventions:

- presence spans with `first_seen`, `last_seen`, `open`, and `occurrences`
  (`src/grail/edges.py`, `edge_span`);
- explicit, versioned rule sets with no runtime LLM
  (`src/grail/taxonomy.py`).

It does **not** change `export_schema: 4` or any existing source file. The
export integration is described in §10 and is additive.

---

## 1. Position and non-goals

The extractor answers one question:

> At commit `C`, what first-party components, runtime processes, data stores,
> third-party providers, and deployment surfaces existed, and what evidenced
> edges connected them?

It is **not**:

- a call graph or a data-flow analysis;
- a runtime tracer (no `strace`, no browser instrumentation);
- a package-vulnerability or licence scanner;
- an LLM classifier. An LLM may add an *annotation* offline (§9.4), never a
  graph node or edge.

The extractor is evaluated **at a commit**, never implicitly at `HEAD`. A
`HEAD` graph is just the graph for the commit that `HEAD` resolves to.

### 1.1 Determinism contract

Given the same bare clone, commit SHA, extractor version, and rule set, the
serialized graph must be byte-identical. Concretely:

- nodes and edges are sorted by stable natural key, then by ID;
- IDs are SHA-256 over canonical natural-key tuples, not over input order;
- JSON is emitted with `sort_keys=True`, `separators=(",", ":")`, and a
  trailing newline;
- no wall-clock value enters the graph or its hash; commit times come from git;
- confidence values come from the rule registry, not from heuristics that
  depend on machine state;
- paths are repository-relative, `/`-separated;
- extraction uses only the git tree and blobs at the commit, never the working
  tree, never the network;
- an optional annotation layer is stored outside the graph hash and marked
  `source: "annotation"`.

The graph hash is:

```
graph_sha256 = sha256(canonical_json({
  "arch_schema": 1,
  "extractor_version": "arch-0.1.0",
  "ruleset_hash": ruleset_hash,
  "repo": repo_key,
  "commit": commit_sha,
  "nodes": [...],   # snapshot-local, span excluded
  "edges": [...]    # snapshot-local, span excluded
}))
```

Spans are deliberately excluded from `graph_sha256`. A span is a property of
the repository history, not of one commit; including it would make an old
snapshot's hash change when a later commit is evaluated, which breaks
immutability and golden-file comparison. Spans are joined at read/export time
from the ordered snapshot list (§4.2).

`content_fingerprint` is separate from `graph_sha256`. The fingerprint answers
"did any architecture-relevant input change?"; the graph hash answers "is the
resulting graph identical?". They are intentionally different so a version
bump with no structural change is visible as `fingerprint_changed` and
`graph_unchanged`.

---

## 2. Output schema

The canonical artifact is one JSON document per `(repo, commit, extractor_version)`.
A repository-level index is a second artifact (§3.4).

### 2.1 Envelope

```json
{
  "arch_schema": 1,
  "extractor_version": "arch-0.1.0",
  "ruleset_hash": "sha256:6f2c…",
  "snapshot_id": "ch@66dc61a88769/arch-0.1.0",
  "repo": {
    "host": "github.com",
    "owner": "jpeckenpaugh",
    "name": "ch",
    "url": "github.com/jpeckenpaugh/ch",
    "key": "jpeckenpaugh/ch"
  },
  "commit": {
    "sha": "66dc61a8876931e1b007c7b781a3ef782166f54a",
    "ts": 1788713829,
    "time": "2026-09-06T16:57:09Z",
    "subject": "POC",
    "parents": []
  },
  "content_fingerprint": "sha256:…",
  "graph_sha256": "sha256:…",
  "reused_from": null,
  "window": {
    "first_commit": "66dc61a88769",
    "last_commit": "66dc61a88769"
  },
  "stats": {
    "node_count": 19,
    "edge_count": 18,
    "by_layer": {"code": 5, "runtime": 4, "provider": 6, "deployment": 2, "data": 2},
    "by_party": {"first": 10, "third": 9},
    "by_phase": {"runtime": 15, "build": 4, "dev": 0},
    "evidence_coverage": 1.0
  },
  "nodes": [],
  "edges": []
}
```

The envelope above is the **exported** view. The stored `payload_json` omits
every `span` object; spans are attached when the graph is exported or rendered,
as described in §4.2. `graph_sha256` is computed over the stored form.

### 2.2 Nodes

```json
{
  "id": "provider:transformers-js",
  "key": "provider/transformers-js",
  "kind": "provider",
  "layer": "provider",
  "party": "third",
  "phase": "runtime",
  "label": "Transformers.js",
  "status": "observed",
  "confidence": 0.95,
  "attributes": {
    "package": "@huggingface/transformers",
    "version": "4.2.0",
    "delivery": "esm-cdn",
    "host": "cdn.jsdelivr.net",
    "vendored": false
  },
  "evidence": [
    {
      "path": "poc-browser/js/news-ranking/model/gemma.js",
      "line": 6,
      "blob_sha": "…",
      "commit": "fb3f682d4b60…",
      "rule_id": "js.dynamic_import_url",
      "confidence": 0.95
    }
  ],
  "span": {
    "first_seen": "2bdb210e1b0e…",
    "first_seen_ts": 1788726612,
    "last_seen": "fb3f682d4b60…",
    "last_seen_ts": 1792322987,
    "occurrences": 6,
    "open": true
  }
}
```

Node kinds and their layer:

| `kind` | `layer` | Examples |
|---|---|---|
| `component` | `code` | `component:poc-browser`, `component:backend`, `component:poc-browser/db-worker` |
| `runtime` | `runtime` | `runtime:browser`, `runtime:web-worker`, `runtime:python-process`, `runtime:webgpu` |
| `store` | `data` | `store:sqlite`, `store:opfs`, `store:filesystem`, `store:seed-db` |
| `provider` | `provider` | `provider:fastapi`, `provider:sql.js`, `provider:gemma-4-e2b`, `provider:currents` |
| `deployment` | `deployment` | `deployment:docker-image`, `deployment:compose`, `deployment:github-pages` |
| `table` | `data` | `table:companies`, `table:alembic_version` |

`status` is one of:

- `observed` — directly parsed from a file;
- `declared` — named in documentation/config but not resolvable to code
  (`confidence ≤ 0.5`, and `phase` usually `build`/`dev`);
- `inferred` — derived from a declared value such as a package manager
  transitive (`confidence ≤ 0.6`);
- `unresolved` — a dynamic reference the extractor cannot resolve
  (`confidence ≤ 0.4`, `attributes.unresolved_reason` set).

`party` is `first` or `third`. `phase` is `runtime`, `build`, or `dev`.
`attributes` is a sorted, rule-owned map; rules may only emit keys listed in
their registry metadata, so the schema does not drift silently.

### 2.3 Edges

```json
{
  "id": "edge:1c9e…",
  "key": "component/poc-browser--downloads_model--provider/gemma-4-e2b",
  "from": "component:poc-browser",
  "to": "provider:gemma-4-e2b",
  "type": "downloads_model",
  "layer": "provider",
  "phase": "runtime",
  "status": "observed",
  "confidence": 0.95,
  "attributes": {
    "device": "webgpu",
    "dtype": "q4f16",
    "model_id": "onnx-community/gemma-4-E2B-it-ONNX",
    "delivery": "huggingface-hub"
  },
  "evidence": [
    {
      "path": "poc-browser/js/news-ranking/model/gemma.js",
      "line": 28,
      "blob_sha": "…",
      "commit": "fb3f682d4b60…",
      "rule_id": "js.pipeline_model",
      "confidence": 0.95
    }
  ],
  "span": {
    "first_seen": "2bdb210e1b0e…",
    "first_seen_ts": 1788726612,
    "last_seen": "fb3f682d4b60…",
    "last_seen_ts": 1792322987,
    "occurrences": 6,
    "open": true
  }
}
```

Edge type vocabulary (closed set, versioned with the rule set):

| Type | Meaning |
|---|---|
| `imports` | source-level module/package import |
| `requires` | manifest dependency declaration |
| `script_src` | HTML `<script src>` |
| `stylesheet` | HTML `<link rel=stylesheet>` |
| `spawns_worker` | `new Worker(...)` |
| `worker_rpc` | `postMessage`/`onmessage` bridge |
| `fetches` | `fetch(...)` / `EventSource(...)` to a host |
| `jsonp` | injected `<script src>` used as a data call |
| `sql_read` | SQL statement with a read shape |
| `sql_write` | SQL statement with a write shape |
| `reads_table` | declared table access |
| `writes_table` | declared table access |
| `seeds` | generator writes a seed artifact |
| `generates` | script writes an artifact |
| `serves` | process/host serves a component |
| `deploys` | CI/deploy config publishes a component |
| `hosts` | deployment surface hosts a component |
| `base_image` | Dockerfile `FROM` |
| `mounts` | compose volume / bind mount |
| `exposes` | compose/Docker port |
| `downloads_model` | runtime downloads model weights |
| `uses_runtime` | component requires a runtime capability (WebGPU, WASM) |
| `reads_env` | configuration dependency |
| `writes_file` / `reads_file` | filesystem interaction |
| `entrypoint` | runtime starts a component |

Edge ID:

```
id = "edge:" + sha256(from + "\0" + to + "\0" + type)[:16]
```

If the same `(from, to, type)` is evidenced in multiple files, the edge is
**one** edge with multiple evidence entries. This matters for `ch`, where two
identical GitHub Actions workflows both deploy the same Pages site.

### 2.4 Rendering projections

Rendering is a pure projection of the same graph, never a second extraction.

Ordering for both formats: layer order `code, runtime, data, provider,
deployment`; within a layer sort by `key`; edges by `(from, type, to)`.

Graphviz:

- subgraph cluster per layer;
- `shape=box` for `component`, `ellipse` for `runtime`, `cylinder` for
  `store`/`table`, `hexagon` for `provider`, `folder` for `deployment`;
- `style=dashed` when `status != observed`;
- `color` by party (`first` black, `third` grey);
- edge label is `type`, plus `?` when `status == unresolved`.

Mermaid:

- `flowchart LR`;
- sanitized node ids: `n_` + key with non-alphanumerics replaced by `_`;
- `classDef` per layer and party;
- unresolved edges rendered with `-.->`.

Both renderers accept `--as-of <ts|sha>` and `--layer` filters so that a
historical graph can be rendered without re-extraction.

---

## 3. Extraction rules

Rules live in a registry. Each rule declares:

```python
@rule(
    id="js.fetch.url",
    globs=["**/*.js", "**/*.mjs", "**/*.jsx", "**/*.ts", "**/*.tsx"],
    emits=["edge:fetches", "provider"],
    phase="runtime",
    confidence=0.90,
)
```

`ruleset_hash = sha256` of the sorted JSON of `(id, globs, emits, phase,
confidence)` for every registered rule. Adding a rule changes the hash and
therefore invalidates cached snapshots.

Rules are pure functions:

```
apply(ctx, path, blob_text) -> list[Finding]
```

`Finding` is either a node candidate or an edge candidate with evidence.
The graph builder resolves candidates, dedupes, classifies party/phase, and
computes spans. Rules never write SQL and never read other commits.

### 3.1 Path classes and default exclusions

Before rules run, every path is classified:

| Class | Default handling |
|---|---|
| `arch` | parsed (manifests, entrypoints, config, deploy, migrations) |
| `source` | parsed for imports/calls |
| `test` | `tests/`, `test-runner/`, `*.test.*`, `*.spec.*`, `bench/`; excluded unless `--include-dev` |
| `docs` | excluded unless `--include-docs`; then `status=declared`, `confidence ≤ 0.5` |
| `fixture` | excluded unless `--include-fixtures` |
| `vendor` | parsed only for inventory; emits `party=third`, `vendored=true` |
| `generated` | excluded by default; can be evidence for a generator |
| `binary` | inventory only (size, type), never parsed as text |

Exclusion is recorded in `stats.excluded_paths` so "no provider" is a positive
claim, not a silent omission.

### 3.2 Python

| Rule ID | Applies to | Emits | Confidence |
|---|---|---|---|
| `py.import` | `**/*.py` | `imports` edge from nearest component to module/package | 0.95 (absolute), 0.90 (relative resolved) |
| `py.entrypoint` | `app.py`, `main.py`, `__main__.py`, `[project.scripts]` | `entrypoint` edge, `runtime:python-process` | 0.90 |
| `py.requirements` | `requirements*.txt` | `provider` + `requires` edge; `phase=runtime` except `requirements-dev.txt` → `dev` | 0.95 |
| `py.pyproject` | `pyproject.toml` | `provider` + `requires`; build deps → `phase=build` | 0.95 |
| `py.fastapi_router` | `*.py` with `FastAPI()`/`APIRouter` | `component` role attribute, `serves` edge if `StaticFiles` | 0.90 |
| `py.sqlalchemy_engine` | `*.py` with `create_async_engine` / `create_engine` | `store:sqlite`/`store:postgres`, `uses_runtime` | 0.90 |
| `py.sqlalchemy_model` | `models/*.py` with `__tablename__` | `table` node + `reads_table`/`writes_table` (schema-level) | 0.85 |
| `py.seed_script` | `seed*.py`, `scripts/*seed*.py` | `component:…/seed-generator`, `seeds` edge | 0.85 |
| `py.subprocess` | `subprocess.*`, `os.system` | `runtime` node, `spawns` edge | 0.60 |

Python import resolution:

1. `import a.b` / `from a.b import c` → find `a/b.py` or `a/b/__init__.py` in
   the tree; if found, first-party `imports` edge.
2. relative imports resolve against the importing file's package.
3. unresolved absolute import → look up package in manifests; if present,
   third-party `imports` edge to that provider; otherwise `status=unresolved`.
4. standard-library names are dropped (a curated frozen list in
   `arch/rules/py_stdlib.py`), not emitted as providers.

No code is imported or executed. `ast.parse` only; on syntax error the file is
skipped with a `stats.parse_errors` entry.

### 3.3 JavaScript / TypeScript

| Rule ID | Applies to | Emits | Confidence |
|---|---|---|---|
| `js.import` | `*.js/mjs/cjs/jsx/ts/tsx` | `imports` (relative → first-party component; bare specifier → provider) | 0.95 |
| `js.dynamic_import` | `import(expr)` with a literal | `imports`; `phase=runtime` | 0.90 |
| `js.dynamic_import_url` | literal URL in `import()` | `provider` for the host/package, `fetches`/`imports` edge | 0.95 |
| `js.worker_spawn` | `new Worker(<literal or URL>)` | `runtime:web-worker`, `spawns_worker` | 0.90 |
| `js.worker_rpc` | `postMessage` / `onmessage` in worker pair | `worker_rpc` edge between page component and worker | 0.85 |
| `js.import_scripts` | `importScripts(<literal>)` | `imports` edge, `uses_runtime:wasm` when target is `.wasm` loader | 0.90 |
| `js.fetch` | `fetch(<literal>)` | `fetches` edge to host provider | 0.90 |
| `js.event_source` | `new EventSource(<literal>)` | `fetches` edge, `attributes.transport=sse` | 0.90 |
| `js.jsonp_script` | `script.src = <literal>` or `createElement("script")` + remote URL | `jsonp` edge | 0.80 |
| `js.script_tag_dynamic` | URL-bearing `script.src` assignment | `script_src` edge | 0.75 |
| `js.package_json` | `package.json` | `provider` + `requires`; `dependencies` → runtime, `devDependencies` → dev | 0.95 |
| `js.worker_scope` | file containing `self.onmessage` + `importScripts` | `runtime:web-worker` | 0.85 |
| `js.model_id` | known model-id shapes (`org/name`, `*-ONNX`, `.gguf`, `.onnx`) | `provider:model` node | 0.80 |
| `js.pipeline_model` | `pipeline("text-generation", <literal>, {...})` | `downloads_model` edge | 0.90 |
| `js.webgpu` | `navigator.gpu`, `device: "webgpu"` | `runtime:webgpu`, `uses_runtime` | 0.95 |
| `js.wasm_init` | `initSqlJs`, `WebAssembly.instantiate*`, `.wasm` reference | `runtime:wasm`, `uses_runtime` | 0.90 |
| `js.opfs` | `navigator.storage.getDirectory`, `createWritable` | `store:opfs`, `reads_file`/`writes_file` | 0.95 |
| `js.indexeddb` | `indexedDB.open` | `store:indexeddb` | 0.95 |
| `js.sql_prepare` | `database.prepare("<SQL>")` / `db.run("<SQL>")` | `sql_read`/`sql_write` + `reads_table`/`writes_table` | 0.85 |

Bare-specifier classification:

- starts with `./`, `../`, `/` → first-party if it resolves inside the repo;
  if it escapes the repo or does not resolve → `unresolved`.
- otherwise → third-party provider keyed by package name (`@scope/name` kept).
- a literal `https://host/...` → provider keyed by host plus, when present, the
  package path (`cdn.jsdelivr.net/npm/@huggingface/transformers@4.2.0` →
  `provider:transformers-js`, `attributes.version=4.2.0`).

SQL classification is deliberately shallow: the first keyword after optional
whitespace/`WITH` determines `SELECT`/`PRAGMA`/`EXPLAIN` → read; `INSERT`,
`UPDATE`, `DELETE`, `CREATE`, `ALTER`, `DROP`, `REPLACE` → write. Table names
are extracted by a small tokenizer, not by a SQL engine.

### 3.4 HTML

| Rule ID | Applies to | Emits | Confidence |
|---|---|---|---|
| `html.script_src` | `*.html` | `script_src` edge; local script → first-party component; remote → provider | 0.95 |
| `html.module_script` | `<script type=module src=…>` | same, `attributes.module=true` | 0.95 |
| `html.link_stylesheet` | `<link rel=stylesheet href=…>` | `stylesheet` edge | 0.95 |
| `html.inline_module` | `<script type=module>` | `imports` edges from inline imports, attributed to the page | 0.80 |
| `html.favicon` | `<link rel=icon>` | inventory only, no architecture node | 0.95 |

Parsing uses `html.parser` from the standard library. No DOM is built.

### 3.5 Manifest files

| File | Rule | Notes |
|---|---|---|
| `requirements.txt`, `requirements-*.txt` | `py.requirements` | `name==version`, extras, comments; one provider per requirement |
| `pyproject.toml` | `py.pyproject` | `[project.dependencies]`, `[project.optional-dependencies]`, `[build-system]` |
| `package.json` | `js.package_json` | dependencies vs devDependencies; `bin` → CLI component; `scripts` → build/dev commands |
| lockfiles (`package-lock.json`, `poetry.lock`, `uv.lock`) | `manifest.lock` | adds resolved versions and transitive providers; `phase` inherited |
| `.gitmodules` | `manifest.submodule` | third-party provider or first-party sibling repo |
| `Dockerfile` / `Containerfile` | `docker.*` | see below |
| `docker-compose.yml` | `compose.*` | see below |
| `.github/workflows/*.yml` | `gha.*` | see below |
| `CNAME` | `deploy.cname` | one `deployment:cname` node, host attribute |
| `alembic.ini`, `alembic/versions/*.py` | `sql.migration` | `table` nodes, `migration` edges, `schema_revision` attribute |
| `*.sql` | `sql.ddl` | `table` nodes, `reads_table`/`writes_table` if DML present |

### 3.6 Docker and compose

`Dockerfile`:

| Rule | Emits |
|---|---|
| `docker.base_image` | `deployment:docker-image`, `base_image` edge to `provider:<image>` |
| `docker.run_install` | `provider` nodes for package installs (`pip install -r`, `npm i -g`) with `phase=build` |
| `docker.expose` | `exposes` edge with `port` |
| `docker.cmd` | `entrypoint` edge; parse `CMD`/`ENTRYPOINT` JSON-array or shell form; map `uvicorn backend.app:app` to `component:backend` + `runtime:python-process` |
| `docker.copy` | `reads_file` edges (build context) |
| `docker.workdir` | attribute only |

`docker-compose.yml` (restricted indentation parser):

| Rule | Emits |
|---|---|
| `compose.service` | `deployment:compose`, one `component` per service name |
| `compose.build` | `builds` edge from service to image |
| `compose.ports` | `exposes` edge with host:container ports |
| `compose.volumes` | `mounts` edge; host path `./data:/app/data` also emits `store:filesystem` |
| `compose.environment` | `reads_env` edges, names only (values redacted unless they are non-secret defaults) |
| `compose.depends_on` | `depends_on` edge |

### 3.7 GitHub Actions and other deployment

| Rule | Emits |
|---|---|
| `gha.workflow` | `deployment:github-actions` (build), `deployment:<job name>` node |
| `gha.uses` | `provider:github-action:<owner>/<repo>@<ref>` with `phase=build` |
| `gha.run_shell` | limited: `cp`/`mkdir`/`npm`/`pip` lines; `deploys`/`generates` edges when the target is a repo path |
| `gha.pages` | detect `actions/configure-pages`, `upload-pages-artifact`, `deploy-pages`; emit `deployment:github-pages`, `deploys` edge from workflow to published component |
| `deploy.cname` | `deployment:cname` with `host` |
| `deploy.static_server` | `serve.py` / `http.server` → `runtime:static-server`, `serves` edge |

The `gha.pages` rule needs one semantic fact that plain YAML cannot express:
which path is copied into `_site`. It reads the `run:` block for
`cp -R <src> _site/` and `cp <src> _site/`. This is a deliberately restricted
shell parser, not a shell evaluator. Unrecognised commands produce
`status=unresolved` on the deploy edge rather than a guessed target.

### 3.8 Seed generators and data

| Rule | Emits |
|---|---|
| `seed.script` | component + `seeds` edge to `store:seed-db` |
| `seed.manifest` | `store:seed-db` attributes (`version`, `sha256`, `bytes`, `counts`, `tables`) |
| `seed.db` | `store:seed-db`; table list if the SQLite header is readable (read-only, no execution) |
| `sql.migration` | `table` nodes + `migration` edge; `schema_revision` from filename/`alembic_version` |
| `sql.schema_read` | `SELECT name FROM sqlite_master` / `alembic_version` → `reads_table` |

For a browser seed, the extractor also emits a **build-time** edge from the
seed generator to the backend module it imports. This is important for `ch`:
the browser app is runtime-independent of FastAPI, but the seed generator is
not. Flattening those into one "uses FastAPI" claim would be wrong.

### 3.9 First-party vs third-party

Classification order (first match wins):

1. path under `vendor/`, `node_modules/`, `third_party/`, `deps/` → **third**,
   `vendored=true`;
2. import specifier is a URL or a bare package → **third**;
3. import specifier resolves to a repo path → **first**;
4. manifest dependency named in a first-party manifest → **third**;
5. file is inside the repo and not in a vendor path → **first**;
6. documentation-only claim → **third** only if it names a known provider;
   otherwise `status=declared` and `party` set from the provider registry.

A provider registry (`arch/providers.json`) maps stable slugs to labels,
aliases, hosts, and known kinds:

```json
{
  "bootstrap": {"label": "Bootstrap", "kind": "provider", "hosts": []},
  "sql.js": {"label": "sql.js", "kind": "provider", "hosts": []},
  "transformers-js": {"label": "Transformers.js", "kind": "provider",
    "hosts": ["cdn.jsdelivr.net"], "packages": ["@huggingface/transformers"]},
  "gemma-4-e2b": {"label": "Gemma 4 E2B", "kind": "model",
    "model_ids": ["onnx-community/gemma-4-E2B-it-ONNX"]},
  "currents": {"label": "Currents", "kind": "provider",
    "hosts": ["api.currentsapi.services"]},
  "gdelt": {"label": "GDELT", "kind": "provider",
    "hosts": ["api.gdeltproject.org"]},
  "wikipedia": {"label": "Wikipedia API", "kind": "provider",
    "hosts": ["en.wikipedia.org"]},
  "github-pages": {"label": "GitHub Pages", "kind": "deployment",
    "hosts": ["*.github.io"]}
}
```

The registry is data, versioned with the rule set, and is the only place where
a host becomes a named provider. An unknown host becomes
`provider:host:<host>` with `status=observed`, never silently dropped.

### 3.10 Runtime vs build vs dev

| Evidence | Phase |
|---|---|
| `requirements.txt`, `package.json` `dependencies` | runtime |
| `requirements-dev.txt`, `devDependencies` | dev |
| `Dockerfile` `FROM`, `RUN pip install` | build |
| `Dockerfile` `CMD`/`ENTRYPOINT`, `EXPOSE` | runtime |
| `docker-compose.yml` service | runtime (deployment surface) |
| `.github/workflows/*` | build/deploy |
| `tests/`, `*.test.*`, `tests/**` | dev (excluded by default) |
| `<script src>` in a served page | runtime |
| model download / `fetch` at page load | runtime |
| `scripts/make_seed_db.py` | build (generator) |
| `poc-browser/data/seed.db` | runtime data artifact, produced at build |

A node can have one phase only. When the same provider appears in both a
runtime manifest and a dev manifest, the node is emitted once with
`phase=runtime` and `attributes.also_dev=true`; edges carry their own phase.

---

## 4. Temporal model

### 4.1 Snapshots

A snapshot is the tuple:

```
(repo_id, commit_sha, extractor_version, ruleset_hash)
```

with `content_fingerprint` as the reuse key. A change to the rule set is a new
snapshot identity even if the extractor version string is unchanged; the
implementer may also bump `extractor_version`, but correctness must not depend
on remembering to do so. Storage:

```sql
CREATE TABLE arch_snapshot (
  id                INTEGER PRIMARY KEY,
  repo_id           INTEGER NOT NULL REFERENCES repo(id) ON DELETE CASCADE,
  commit_sha        TEXT    NOT NULL,
  commit_ts         INTEGER NOT NULL,
  extractor_version TEXT    NOT NULL,
  ruleset_hash      TEXT    NOT NULL,
  fingerprint       TEXT    NOT NULL,
  graph_sha256      TEXT    NOT NULL,
  parent_sha        TEXT,
  reused_from_sha   TEXT,
  trigger_kind      TEXT    NOT NULL,  -- root|hard|soft|adopted
  trigger_detail    TEXT    NOT NULL,  -- sorted JSON, see §5
  payload_json      TEXT    NOT NULL,  -- snapshot-local graph, span excluded
  UNIQUE (repo_id, commit_sha, extractor_version, ruleset_hash)
);
CREATE INDEX idx_arch_snapshot_repo_ts ON arch_snapshot(repo_id, commit_ts);
```

`payload_json` is the snapshot-local graph: nodes/edges with evidence and
attributes but **no `span` field**. Spans are computed from the ordered
snapshot list and joined when a graph is read or exported. This is what makes
appending a new snapshot a pure insert: it never rewrites an older payload or
its `graph_sha256`.

`parent_sha` is the previous **evaluated** commit, not necessarily
`git rev-parse <sha>^`. That makes the chain robust to skipped commits and to
non-linear history (the extractor still records git parents separately in the
payload).

`reused_from_sha` is set whenever `graph_sha256` equals that of an earlier
snapshot, whether the payload was copied (`trigger_kind=adopted`) or
re-extracted under a hard trigger and found identical (`trigger_kind=hard`).
This keeps “the graph did not change” separate from “we did not run the
extractor”. A1 and A9 in the `ch` study are the re-extracted case.

### 4.2 Spans

Spans are derived from the ordered snapshot list, exactly as `edge_span` is
derived from per-anchor `edge` rows:

```sql
CREATE TABLE arch_node_span (
  id              INTEGER PRIMARY KEY,
  repo_id         INTEGER NOT NULL,
  node_key        TEXT    NOT NULL,
  first_seen_sha  TEXT    NOT NULL,
  last_seen_sha   TEXT    NOT NULL,
  first_seen_ts   INTEGER NOT NULL,
  last_seen_ts    INTEGER NOT NULL,
  occurrences     INTEGER NOT NULL,
  is_open         INTEGER NOT NULL DEFAULT 0,
  UNIQUE (repo_id, node_key)
);
-- identical shape for arch_edge_span, keyed by edge_key
```

Semantics are copied from `src/grail/edges.py`:

- `first_seen_ts`/`last_seen_ts` are the min/max commit timestamps where the
  natural key was observed;
- `occurrences` counts evaluated snapshots where it was present, so a gap
  (removed then re-added) is visible as `occurrences < span length`;
- `is_open` means present at the latest evaluated anchor for that repo;
- the span does **not** imply contiguity.

An edge's span is keyed by `(from, to, type)`; evidence is not part of the key.
If a dependency moves from `requirements.txt` to `pyproject.toml`, the edge
stays one span and its `evidence` list gains the new path. This is deliberate:
architecture presence is about the dependency, not the file.

### 4.3 As-of queries

Three supported forms:

1. **Exact snapshot**: `arch show --repo ch --rev <sha>`.
2. **As-of time**: `arch show --repo ch --as-of 2026-09-07T12:30:00Z` →
   the latest evaluated anchor with `commit_ts <= as_of`.
3. **As-of graph with live spans**: select the anchor, then filter spans by
   `first_seen_ts <= t AND (is_open OR last_seen_ts >= t)`.

The exported history is *anchor-granular*, not commit-granular. The exact
introducing commit is recoverable from `trigger_detail` and the evidence
commit on each node/edge, but the span endpoints are anchors.

### 4.4 Why a snapshot at every commit is wasteful

For `ch`, 27 commits produce 12 anchors. A naive every-commit scan
would:

- parse every blob in every tree: `ch` has ~350 files at HEAD and a large
  `archive/` + `instructions/` tree that never affects architecture;
- re-parse `backend/`, which is byte-identical from the root commit onward;
- store ~27 near-identical JSON graphs, most differing only by docs;
- make span computation depend on commit volume rather than architecture
  change, so a docs-only commit could create a false `first_seen`.

The fingerprint + trigger design below makes cost proportional to
architecture change, not commit count, while still examining every commit's
*tree* (cheap) to avoid missing a dependency that appears and disappears
between anchors.

The tradeoff is explicit: a dependency introduced and removed **within** one
anchor interval is not represented as a separate span unless the trigger
fires. Because the fingerprint covers every architecture-relevant file, such
a change still changes the fingerprint and is detected; if the soft score is
below threshold, the snapshot is marked `deferred` and the next anchor
re-evaluates the cumulative diff. The graph is never silently stale: a
`deferred` marker is exported and fails the "unverified drift" validation
when a later commit shows an architecture delta that was not anchored.

---

## 5. Architecture-shift criteria

Detection runs per commit, in two stages.

### 5.1 Stage 1 — hard triggers

A hard trigger is a boolean condition evaluated on the tree diff
`(parent_evaluated, candidate)`. Any true value forces extraction; no score is
consulted.

| ID | Hard trigger | Concrete detection |
|---|---|---|
| `H1` | manifest added/removed/version-changed | `requirements*.txt`, `pyproject.toml`, `package.json`, `Cargo.toml`, lockfiles; compare parsed dependency maps, not file bytes |
| `H2` | new/removed top-level runtime root | a top-level directory appears/disappears and either (a) contains an entrypoint, manifest, worker, or served HTML, or (b) matches the runtime-root lexicon in `providers.json` (`app`, `web`, `ui`, `server`, `api`, `worker`, `browser`, `poc-*`, `frontend`, `backend`, `service`, `cli`, `site`). A false positive costs one re-extract and yields an identical graph; a false negative is avoided by the lexicon |
| `H3` | Docker/compose change | any `Dockerfile`, `Containerfile`, `docker-compose*.yml`, `compose*.yml` add/remove/modify |
| `H4` | CI/deploy change | `.github/workflows/**`, `CNAME`, `netlify.toml`, `vercel.json`, `Procfile`, `fly.toml` |
| `H5` | new external host/API | new literal host in `fetch`/`EventSource`/`importScripts`/`import(url)`/`script.src`, not present in the previous snapshot |
| `H6` | new model/API identifier | new model id, API base, or provider SDK key |
| `H7` | new data store or process boundary | `sqlite`, `opfs`, `indexedDB`, `new Worker`, `subprocess`, queue/client appearance |
| `H8` | schema migration | new/changed `alembic/versions/*`, `*.sql` DDL, `schema.sql` |
| `H9` | entrypoint change | `CMD`, `ENTRYPOINT`, `[project.scripts]`, `package.json` `bin`, root `index.html` module entry, worker entry |
| `H10` | new runtime primitive | `WebGPU`, `WebAssembly`, `SharedArrayBuffer`, `EventSource`, JSONP script injection, service worker |
| `H11` | dependency crosses runtime/build | a package moves from `devDependencies` to `dependencies`, or from `requirements-dev.txt` to `requirements.txt` |
| `H12` | provider version change | pinned version in a manifest or URL changes (`transformers@3.8.0` → `4.2.0`) |

Hard triggers are stored as an array of IDs plus a detail map:

```json
{
  "hard": ["H2", "H7", "H10"],
  "detail": {
    "H2": ["poc-browser/ (new top-level runtime dir)"],
    "H7": ["poc-browser/js/db/client.js:4 new Worker"],
    "H10": ["poc-browser/js/db/worker.js:16 importScripts(sql-wasm.js)"]
  }
}
```

### 5.2 Stage 2 — soft score

Soft score is only consulted when no hard trigger fires. It catches gradual
drift that does not cross a manifest boundary: a new module imported into an
existing entrypoint, a provider referenced through a helper, a large
restructuring.

Components (each normalized to `[0, 1]`):

| Symbol | Component | Definition | Weight |
|---|---|---|---|
| `D` | dependency delta | `(added + removed + version_changed) / max(1, previous dependency count)` | 0.30 |
| `I` | import-graph distance | fraction of changed source files that are within 2 import hops of an entrypoint | 0.25 |
| `T` | tree churn | changed arch-relevant files / previous arch-relevant file count | 0.15 |
| `X` | external surface delta | `min(1, new_or_removed_hosts_and_models / 3)` | 0.15 |
| `E` | entrypoint change | `1` if an entrypoint path changed, else `0` | 0.10 |
| `C` | config churn | `1` if non-deploy config changed (env schema, ports), else `0` | 0.05 |

```
soft = 0.30*D + 0.25*I + 0.15*T + 0.15*X + 0.10*E + 0.05*C
recompile = soft >= 0.35
```

Why these weights: dependency and import changes are the strongest structural
signals; external surface is decisive when present but already hard-triggered,
so it gets a lower soft weight; churn alone must never cross the threshold
(a large docs/test move scores at most 0.15). The threshold 0.35 means no
single weak signal (churn 0.15 + config 0.05) can trigger, while two moderate
signals plus distance can.

Examples for `ch`:

| Commit | Hard trigger | Soft score | Decision | Result |
|---|---|---|---|---|
| `46d6ce9` new `poc-browser/` with docs only | H2 | — | recompile | graph identical; anchor retained, `reused_from=66dc61a` |
| `644bb52` worker + sql.js + OPFS | H2, H7, H10 | — | recompile | adds worker, sql.js, OPFS |
| `272690a` seed + read UI | H7, H9 | — | recompile | adds seed generator + seed store |
| `d5f9bfd` Pages workflow | H4 | — | recompile | adds Pages deployment |
| `2bdb210` Gemma | H5, H6, H10 | — | recompile | adds Gemma, Transformers.js, WebGPU |
| `32d9482` Transformers 4.2.0 | H12 | — | recompile | attribute-only version change |
| `f837b0b` GDELT | H5 | — | recompile | adds GDELT |
| `272bc29` GDELT JSONP | H10 | — | recompile | adds JSONP runtime + edge |
| `9710fdf` Currents | H5 | — | recompile | adds Currents |
| `01dd113` Wikipedia | H5 | — | recompile | adds Wikipedia |
| `71c463c` demo media + `test-runner/record_showcase.mjs` | none (test harness classified `dev`) | `T≈0.05` | reuse | graph unchanged; Playwright/ffmpeg are not architecture providers |
| `fb3f682` favicon + deploy copy | H4 | — | recompile | graph unchanged; `reused_from=01dd113` |
| `2cc6eb5` docs only | none | `I=0, T≈0.02` | reuse | no snapshot payload change |

Note the last two: a CI edit is a hard trigger even when the architecture is
unchanged. The extractor records a new snapshot with the same `graph_sha256`
and `reused_from` set. This keeps "when did the deployment definition change?"
answerable without pretending the architecture changed.

### 5.3 Content fingerprint

```
fingerprint = sha256(
  extractor_version || "\n" ||
  ruleset_hash || "\n" ||
  for each path in sorted(arch_paths(commit)):
      path || "\0" || blob_sha || "\0" || size || "\n"
)
```

`arch_paths` is the union of paths matched by any rule glob, plus:

- `Dockerfile`, `Containerfile`, `docker-compose*.yml`, `compose*.yml`;
- `.github/workflows/**`, `CNAME`, `Procfile`, `netlify.toml`, `vercel.json`;
- `requirements*.txt`, `pyproject.toml`, `package.json`, lockfiles;
- `**/index.html`, `**/serve.py`, `**/worker.js`, `**/seed*.py`,
  `**/make_seed*.py`, `alembic/**`, `**/*.sql`;
- binary artifacts referenced as seed/data (`*.db`, `*.sqlite`) by **path,
  blob SHA, and size**, never by content hash of the whole binary (large and
  already content-addressed by git).

Excluded paths (docs, tests, fixtures) are not in the fingerprint, so a docs
commit that creates no new runtime root does not invalidate the cache.

Cache decision:

```
hard = detect_hard(previous, candidate)

if hard:
    extract()                            # structure triggers may not change the fingerprint
elif fingerprint == previous.fingerprint:
    adopt(previous)                      # mathematically safe
elif soft_score >= 0.35:
    extract()
else:
    adopt(previous, deferred=True)       # recorded, rechecked next commit
```

Hard triggers run before the fingerprint check because a structure-only
trigger (a new runtime root containing only docs) does not change the
architecture-file fingerprint but must still produce a snapshot. In that case
extraction is cheap and returns `graph_sha256 == previous.graph_sha256`;
`reused_from_sha` records the equivalence. The fingerprint shortcut is for the
common case of a docs/test/media commit, which fires no hard trigger.

`adopt` copies `payload_json`, sets `reused_from_sha`, and recomputes the span
window only. The graph hash is unchanged by definition, so a downstream
consumer can dedupe by `graph_sha256`.

### 5.4 Stability guarantees

- A commit that changes only excluded paths cannot change the graph.
- A commit that changes an arch path always changes the fingerprint, so it is
  never silently skipped by the fingerprint cache.
- The trigger decision is a pure function of `(previous snapshot, previous
  tree, candidate tree, extractor version, rule set)`. It is stored in
  `trigger_detail` and can be replayed.
- `trigger_detail` is sorted JSON. Its hash is part of the snapshot audit
  trail, not part of `graph_sha256`.

---

## 6. `arch/` module shape

Proposed layout under `src/grail/` (no source changes in this task):

```
src/grail/arch/
  __init__.py
  version.py          # EXTRACTOR_VERSION, ARCH_SCHEMA
  model.py            # Node, Edge, Evidence, Span, Graph dataclasses
  keys.py             # natural keys, slugify, provider registry lookup
  paths.py            # path classes, glob matching, exclusions
  gitview.py          # thin read-only wrapper over gitio.tree_entries/blob
  registry.py         # @rule decorator, RULES, ruleset_hash
  providers.json      # stable provider registry (data)
  rules/
    __init__.py       # imports every rule module -> deterministic registry order
    python.py
    javascript.py
    html.py
    manifests.py
    docker.py
    compose.py
    actions.py
    deploy.py
    sql.py
    seeds.py
  snapshot.py         # build graph at a commit, canonical payload, graph hash
  cache.py            # arch_snapshot/arch_*_span tables, adopt/extract
  triggers.py         # hard triggers + soft score
  spans.py            # span derivation and as-of selection
  diff.py             # graph diff (nodes/edges/evidence/attributes)
  render.py           # graphviz + mermaid projections
  cli.py              # `python -m grail.arch ...`
  golden.py           # golden-file load/compare helpers (tests)
```

Dependency direction is one-way:

```
rules -> model
snapshot -> registry, paths, gitview, model
cache -> snapshot, triggers
spans/diff/render -> model
cli -> cache, spans, diff, render
```

No module imports `edges.py` or `taxonomy.py`; the architecture extractor is
independent of the repo-graph and taxonomy pipelines. It may share
`gitio.blob`/`gitio.tree_entries`, which are already read-only.

### 6.1 CLI

Legacy/current builder entrypoint (module/package still `grail`; target command: `grail-xkv8 arch ...`):

```
python -m grail.arch scan   --repo ch --rev <sha|date> --out build/arch/ch/<sha>.json
python -m grail.arch anchors --repo ch --since <date> [--json]
python -m grail.arch show   --repo ch --rev <sha> [--format json|graphviz|mermaid]
python -m grail.arch scan   --repo ch --as-of 2026-09-07T12:30:00Z
python -m grail.arch diff   --repo ch --from <sha> --to <sha> [--json]
python -m grail.arch spans  --repo ch [--as-of <ts>] [--layer provider]
python -m grail.arch render --repo ch --rev <sha> --format mermaid
python -m grail.arch verify --repo ch --golden tests/arch/golden/ch
```

Defaults and flags:

- `--rev` is required for `scan` unless `--as-of` is given; there is no
  implicit `HEAD` in scripts. The CLI may default to `HEAD` interactively but
  records the resolved SHA in the payload.
- `--repo` resolves to the cached bare clone via `gitio.RepoRef`, exactly like
  `edges.build_all`.
- `--include-dev`, `--include-docs`, `--include-fixtures` widen path classes
  and set `status=declared`/`phase=dev` as appropriate.
- `--no-cache` bypasses `arch_snapshot` but still writes the result.
- `--explain <node|edge key>` prints every evidence row and the rule that
  produced it. This is the human-facing answer to "why is this here?".

Exit codes: `0` success, `2` usage, `3` evidence validation failure, `4`
golden mismatch. `verify` is CI-safe and needs no network.

### 6.2 Rule registry sketch

```python
# registry.py
@dataclass(frozen=True)
class RuleMeta:
    id: str
    globs: tuple[str, ...]
    emits: tuple[str, ...]
    phase: str
    confidence: float

RULES: dict[str, RuleMeta] = {}

def rule(**kw):
    def deco(fn):
        meta = RuleMeta(**kw)
        if meta.id in RULES:
            raise ValueError(f"duplicate rule {meta.id}")
        RULES[meta.id] = meta
        fn.meta = meta
        return fn
    return deco

def ruleset_hash() -> str:
    return "sha256:" + hashlib.sha256(
        json.dumps(
            [asdict(RULES[k]) for k in sorted(RULES)],
            sort_keys=True, separators=(",", ":"),
        ).encode()
    ).hexdigest()
```

Registration order does not matter because the hash and application order are
sorted by rule id. A duplicate id is a hard failure, not a silent override.

### 6.3 Snapshot builder sketch

```python
def build(repo_dir, sha, *, include_dev=False, include_docs=False):
    meta = git.commit_meta(repo_dir, sha)
    entries = git.tree_entries(repo_dir, sha)
    classes = classify_paths(entries)
    findings = []
    for entry in sorted(entries, key=lambda e: e["path"]):
        cls = classes[entry["path"]]
        if cls.excluded(include_dev, include_docs):
            continue
        text = git.blob_text(repo_dir, entry, max_bytes=MAX_TEXT)
        if text is None:
            continue
        for rid in rules_for(entry["path"]):
            for finding in RULES[rid](ctx, entry["path"], text):
                findings.append(finding.with_evidence(entry, rid, sha))
    nodes, edges = resolve(findings, entries, providers)
    return Graph(meta=meta, nodes=sort_nodes(nodes), edges=sort_edges(edges))
```

`resolve` performs first-party/third-party classification, component roll-up,
dedupe by natural key, evidence concatenation, and confidence max (not sum).
Confidence max is important: ten weak regex hits must not outrank one static
import.

### 6.4 Diff

`diff.graphs(a, b)` returns:

```json
{
  "nodes_added": ["provider:gemma-4-e2b"],
  "nodes_removed": [],
  "nodes_changed": [{"key": "provider:transformers-js",
                     "attributes": {"version": {"from": "3.8.0", "to": "4.2.0"}}}],
  "edges_added": ["component/poc-browser--downloads_model--provider/gemma-4-e2b"],
  "edges_removed": [],
  "edges_changed": [],
  "evidence_added": [],
  "evidence_removed": []
}
```

All arrays are sorted. `diff --exit-code` returns `1` when any node or edge was
added or removed, `0` when only attributes/evidence changed (including the
`A5b` version bump), and `2` when the two snapshots have different
`extractor_version`/`ruleset_hash` (not comparable without a re-extract).

---

## 7. Validation

### 7.1 Golden graphs

`tests/arch/golden/ch/<sha>.json` stores the full canonical payload for each
anchor. `arch verify` re-extracts and compares:

- `graph_sha256` must match;
- node/edge key sets must match exactly;
- evidence lists must match after sorting by `(path, line, rule_id)`;
- attribute maps must match.

Golden files are reviewed like schema migrations: a diff is a deliberate
architecture claim. The `ch` anchors in the case study are the initial set.

### 7.2 Rule unit tests

Each rule gets a table-driven test with a tiny fixture string and expected
`Finding` tuples:

```python
("js.fetch.url", 'fetch("https://api.gdeltproject.org/api/v2/doc/doc")',
 [edge("component/x", "provider:gdelt", "fetches", line=1, confidence=0.9)])
```

Fixtures live under `tests/arch/fixtures/<rule_id>/` and are *not* part of any
real repo tree, so they cannot leak into production graphs.

### 7.3 Idempotency and determinism

- Run `scan` twice in the same process and in fresh processes; compare bytes.
- Run under `TZ=UTC`, `TZ=Pacific/Kiritimati`, and `LC_ALL=C`; compare bytes.
- Randomize dict insertion order in a test harness; compare bytes.
- Assert `graph_sha256` is unchanged when the output path, temp dir, and
  filesystem mtime change.
- Assert no `datetime.now`, `time.time`, `uuid`, or `random` in `arch/`
  (a grep-based test), except in test code.

### 7.4 Evidence coverage

Acceptance:

```
evidence_coverage = edges_with_nonempty_evidence / edges == 1.0
node_evidence_coverage = nodes_with_nonempty_evidence / nodes == 1.0
```

`verify` also checks, for every evidence row:

1. `path` exists in the tree at `commit`;
2. `blob_sha` equals `git rev-parse <commit>:<path>`;
3. `line` is within the blob's line count (or `null` only for binary/whole-file
   evidence, where `line=0` is allowed and rendered as `-`);
4. `rule_id` is registered and its `emits` includes the node/edge kind;
5. `confidence` equals the rule's declared confidence for that finding class
   (or is lower for `unresolved`);
6. the commit is the snapshot commit or an ancestor that introduced the
   evidence.

Any failure is exit code `3`. There is no "best effort" mode in `verify`.

### 7.5 No-phantom-provider test

A regression test walks the ordered snapshot list and asserts monotonic
introduction:

```
assert "provider:gemma-4-e2b" not in graph("2bdb210^")
assert "provider:sql.js"      not in graph("644bb52^")
assert "provider:currents"    not in graph("9710fdf^")
assert "provider:gdelt"       not in graph("f837b0b^")
assert "provider:wikipedia"   not in graph("01dd113^")
assert "deployment:github-pages" not in graph("d5f9bfd^")
assert "store:opfs"           not in graph("644bb52^")
```

The inverse ("provider still present after introduction unless a removal is
evidenced") is also checked. For `ch`, because the backend is never deleted,
most spans stay open; the test proves this explicitly rather than treating
`open` as a default.

### 7.6 As-of consistency

- `show --as-of <commit_ts>` equals `scan --rev <sha>` for an anchor commit.
- `show --as-of` between anchors equals the earlier anchor's graph plus only
  spans whose `first_seen <= t`.
- `diff` between consecutive anchors equals the span transitions (an edge
  cannot appear in `diff` without a matching span `first_seen`).

### 7.7 Cross-repo sanity

A small corpus test (`docker-sql-lessons`, `rag-poc`, `ch`) ensures the
extractor does not overfit `ch`: Python-only repos must not emit JS providers,
and a static HTML repo must not emit FastAPI.

---

## 8. Storage and performance

- One snapshot payload is ~10–60 KB for a repo of `ch`'s size. Twelve anchors
  are well under 1 MB.
- Tree walking is the dominant cost. Use `git ls-tree -r -l` once per commit
  and reuse blob SHAs; never check out a worktree.
- Blob reads are lazily cached by `(sha, blob_sha)` in an LRU owned by
  `gitview.py`. `ch`'s `archive/` and `instructions/` trees are excluded by
  path class before any blob read.
- A full 27-commit `ch` scan should be a few seconds on the existing cached
  clone; an every-commit full-blob scan is the avoidable cost this design
  removes.

---

## 9. Risks and limits

### 9.1 Dynamic imports and computed URLs

`import(someVar)`, template-literal URLs, and `fetch(BASE + path)` cannot be
resolved statically. Representation:

- emit `status=unresolved`, `confidence ≤ 0.4`, `attributes.expression` with
  the normalized source text;
- if the file also has a literal host, emit the host edge as `observed` and
  the computed path as `unresolved`;
- never guess the target. A missing edge is better than a phantom provider.

`ch` has a concrete case: `gdelt.js` builds a URL with `URL` and
`searchParams`, but the base is a literal constant, so the host edge is
observed and the query parameters are attributes.

### 9.2 Runtime-only dependencies

Environment-provided services (`REDIS_URL`), dynamically installed packages,
and browser capabilities (`navigator.gpu`) have no manifest. Rules:

- `reads_env` edges for env names; a known provider registry entry can upgrade
  `status=inferred` when the name matches (`*_API_KEY` does not by itself
  imply a provider);
- runtime capabilities become `runtime` nodes (`webgpu`, `wasm`) with
  `status=observed` when the API is called;
- unknown env-only services stay `unresolved`, not guessed.

### 9.3 Generated and vendored code

- `vendor/sql.js/sql-wasm.js` is third-party, `vendored=true`; the extractor
  records the vendored file and its version if a `README`/`LICENSE`/banner
  provides one, but does not parse the minified body for imports.
- Generated bundles (`dist/`, `_site/`) are excluded unless a rule explicitly
  names them as build outputs; the source is authoritative.
- `ch`'s `poc-browser/data/seed.db` is a binary artifact. It is a `store:seed-db`
  node with `attributes.tables` from `seed.manifest.json`, not a parsed
  dependency graph. Reading its SQLite header is optional and read-only.

### 9.4 Ambiguity and optional annotation

An optional offline annotation pass may attach labels (e.g., "ranking
controller") to observed components. It is stored in
`annotations_json`, keyed by natural key, with `source: "annotation"`,
`model`, `prompt_hash`, and `confidence`; it never creates nodes/edges and is
excluded from `graph_sha256`. The deterministic graph remains the source of
truth.

### 9.5 Monorepos, symlinks, submodules

- **Monorepos**: component key is the top-level directory by default; a
  `--component-depth` flag and per-directory manifests allow nested
  components. Cross-workspace imports resolve through the workspace map; an
  unresolved workspace import is `unresolved`, not third-party.
- **Symlinks**: `git ls-tree` preserves mode `120000`. A symlink is recorded
  as an attribute (`attributes.symlink_target`) and never followed, preventing
  path-escape and duplicate components.
- **Submodules**: `.gitmodules` yields a provider/sibling edge; the submodule
  tree is not scanned because its objects are not in this clone. This is a
  declared limit (`status=declared` for its internals).

### 9.6 False positives from docs, fixtures, tests

- Default exclusions: `docs/`, `*.md`, `tests/`, `fixtures/`, `examples/`.
- `--include-docs` yields `status=declared`, `confidence ≤ 0.5`; such nodes
  are rendered with a dashed border and are excluded from "provider present"
  assertions.
- A provider named only in a README is not an architecture dependency. This
  is the single most important guard against retroactive phantom providers.

### 9.7 History rewriting and force-pushes

Snapshots are keyed by SHA, so a rewritten history produces new SHAs and a
disjoint span chain. The extractor never assumes ancestry beyond what
`git rev-list` reports. A `parent_sha` that is no longer reachable is retained
as a dangling snapshot and flagged in `verify` (not deleted automatically).

### 9.8 Time granularity

Spans are anchor-granular. `first_seen_ts` is the commit timestamp of the
first *evaluated* anchor, which may be later than the exact introducing commit
when a soft-score decision deferred extraction. `trigger_detail` records the
candidate commit and the deferral, and the evidence rows point at the
introducing blob. Consumers that need commit-exact introduction must read
`evidence.commit`, not `span.first_seen`.

---

## 10. GRAIL export integration

Additive, not a change to `export_schema: 4`:

- per-repo sidecar `arch/<slug>.json` = the snapshot list and spans for one
  repo;
- manifest block:

```json
"architecture": {
  "extractor_version": "arch-0.1.0",
  "ruleset_hash": "sha256:…",
  "anchors": [
    {"sha": "66dc61a88769", "ts": 1788713829, "trigger": "root"},
    {"sha": "644bb52f91f7", "ts": 1788716359, "trigger": "hard:H2,H7,H10"}
  ],
  "graph_sha256": "sha256:…"
}
```

- graph nodes may gain an optional `arch` pointer
  (`{"snapshot": "...", "key": "component:poc-browser"}`) for clients that
  want to jump from the repo graph to the architecture graph. This is a pointer,
  not a merge of the two graphs.

If a future `export_schema: 5` is opened, the block above is the proposed
shape. Until then, nothing in `docs/EXPORT_CONTRACT_V4.md` changes.

---

## 11. Acceptance checklist

1. `arch scan --repo ch --rev 66dc61a` emits only the server graph; no
   `provider:gemma-4-e2b`, no `store:opfs`, no `deployment:github-pages`.
2. `arch scan --repo ch --rev fb3f682` emits the server graph *and* the
   browser graph, with `span.first_seen` at the commits named in the case
   study.
3. Two runs at the same SHA are byte-identical, including under different
   `TZ` and locale.
4. Every node and edge has ≥1 evidence row that passes §7.4.
5. `arch diff --from 66dc61a --to fb3f682` contains exactly the additions in
   the case study and no removals (the backend is not deleted).
6. `arch verify` fails if any golden file's `graph_sha256` changes without an
   explicit `--update-golden` review.
7. `arch anchors` reproduces the hard-trigger set for `ch` even when run from
   a fresh clone, with no network.
8. `arch show --as-of 2026-09-07T12:30:00Z` returns the GDELT-era graph, not
   the latest graph and not the root graph.
