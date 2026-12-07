# `ch` Architecture Case Study

Status: proposal evidence for `docs/ARCH_EXTRACTOR_PROPOSAL.md`.
Repository: `github.com/jpeckenpaugh/ch` (`ch.livive.net`), local bare clone
`build/cache/jpeckenpaugh__ch.git`.
Inspection method: read-only git commands on the bare clone; no network, no
worktree checkout, no state changes.

All line numbers below are from the blob at the named commit, not from the
current working tree.

---

## 1. Repository shape

`ch` has **27 commits** on `main`, no tags, no branches other than `main`, and
no `CNAME` in any commit (despite the site being `ch.livive.net`; the DNS
mapping is not in this repository's history).

Two facts dominate the case study:

1. **The root commit is a squash.** `66dc61a` has no parents and already
   contains the complete FastAPI/SQLAlchemy backend, the Bootstrap SPA,
   Dockerfile, compose file, and test suites. There is no visible server
   evolution before it.
2. **The backend is never modified or deleted.** `git log -- backend` returns
   only `66dc61a`; the same is true for `frontend` and `requirements.txt`.
   Everything after the root commit is additive, and the browser POC
   coexists with the server in every tree.

Consequences for temporal extraction:

- The extractor cannot show a clean "server replaced by browser" transition in
  this clone. It can show a clean "browser runtime appears alongside the
  server" transition, plus a deployment change that makes the browser the
  published surface.
- Any claim that FastAPI "disappeared" at a later commit is false. The correct
  claim is: the FastAPI graph remains present and runnable via Docker/compose,
  while GitHub Pages publishes only `poc-browser/`.
- The exact server→browser move is only representable as a **deployment
  activation** edge plus new browser runtime nodes, not as node removal.

This is exactly the kind of case where a time-aware extractor must not
retroactively or teleologically rewrite history.

---

## 2. Commit inventory

Chronological, with the path families that matter:

| # | Commit | Date (local) | Subject | Architecture signal |
|---|---|---|---|---|
| 1 | `66dc61a88769` | 2026-09-06 12:57 | POC | root: full server + SPA + Docker/compose |
| 2 | `46d6ce9fab57` | 2026-09-06 13:35 | docs: gate browser POC behavioral contract and staged workflow | new top-level dir `poc-browser/`, docs only |
| 3 | `644bb527f91f` | 2026-09-06 13:39 | feat: gate isolated SQLite worker and OPFS persistence probe | sql.js + Web Worker + OPFS |
| 4 | `272690ab091a` | 2026-09-06 13:44 | feat: gate canonical seed and browser-only Company Hub read UI | seed generator + `seed.db` + read data layer |
| 5 | `ac3a8855365d` | 2026-09-06 13:51 | feat: gate browser domain writes and measured OPFS saves | browser SQL writes |
| 6 | `df32424f67a2` | 2026-09-06 13:56 | feat: gate validated portable workspace import export and reset | workspace export/import over OPFS |
| 7 | `374a31a3c2a6` | 2026-09-06 14:00 | test: gate complete browser workspace lifecycle and document results | tests only |
| 8 | `d5f9bfd4a84e` | 2026-09-06 14:15 | github workflow | `.github/workflows/pages.yml` |
| 9 | `a4d0a6c95e2d` | 2026-09-06 14:17 | Add GitHub Actions workflow for deploying pages | duplicate `deploy-pages.yml` |
| 10 | `2bdb210e1b0e` | 2026-09-06 16:30 | Add browser-local Gemma news ranking benchmark | Transformers.js + Gemma + WebGPU + CDN |
| 11 | `32d9482e5053` | 2026-09-06 16:44 | Use Gemma 4 compatible browser runtime | provider version 3.8.0 → 4.2.0 |
| 12 | `dd80a278a31b` | 2026-09-06 16:51 | Show live Gemma loading diagnostics | UI only |
| 13 | `4712764a0655` | 2026-09-06 16:54 | Capture Gemma responses and enforce ranking prompt | behavior only |
| 14 | `2cc6eb5f1eb3` | 2026-09-06 16:55 | poc concept | docs only |
| 15 | `f837b0ba32da` | 2026-09-07 12:27 | Add live GDELT news ranking workflow | GDELT API via fetch |
| 16 | `272bc299d449` | 2026-09-07 12:30 | Use JSONP for browser GDELT searches | transport change |
| 17 | `ca2dcce28a9c` | 2026-09-07 12:37 | Throttle and cache GDELT news searches | caching only |
| 18 | `2ac5da170021` | 2026-09-07 13:13 | Add news source picker and overlays | UI only |
| 19 | `9710fdf3d6e2` | 2026-09-07 14:07 | Integrate Currents news ranking workflow | Currents API |
| 20 | `456622f75de6` | 2026-09-07 15:04 | Split news screening and ranking | behavior only |
| 21 | `01dd113798c2` | 2026-09-07 15:28 | Add Wikipedia company info finder | Wikipedia API |
| 22 | `03f5091c4f4a` | 2026-09-07 15:32 | Add company info extraction diagnostics | behavior only |
| 23 | `60adb3c8126e` | 2026-09-07 15:42 | Add website lookup to company finder | behavior only |
| 24 | `630c5c442357` | 2026-09-07 15:49 | Expand company info extraction output | behavior only |
| 25 | `6dc8c5f21114` | 2026-09-07 15:56 | Allow partial news rankings | behavior only |
| 26 | `71c463c4b811` | 2026-10-18 04:15 | Add standardized demo video and stills | media only |
| 27 | `fb3f682d4b60` | 2026-10-18 07:29 | Add category LV favicon.ico | favicon + deploy copy |

---

## 3. Proposed anchor commits

Twelve anchors, ordered. `A1` and `A9` are "trigger-only" anchors: they
recompile because a hard trigger fires, but the graph is identical to the
previous anchor and is stored with `reused_from`.

| Anchor | Commit | Trigger | Why it is an anchor |
|---|---|---|---|
| `A0` | `66dc61a88769` | `root` | establishes the complete server architecture |
| `A1` | `46d6ce9fab57` | `H2` (new top-level runtime dir, docs only) | first appearance of `poc-browser/`; graph unchanged |
| `A2` | `644bb527f91f` | `H2,H7,H10` | Web Worker, sql.js/WASM, OPFS; first browser runtime |
| `A3` | `272690ab091a` | `H7,H9` | seed generator, `seed.db`, browser data layer |
| `A4` | `d5f9bfd4a84e` | `H4` | GitHub Actions Pages deployment |
| `A5` | `2bdb210e1b0e` | `H5,H6,H10` | Transformers.js, Gemma 4 E2B, WebGPU, CDN |
| `A5b` | `32d9482e5053` | `H12` | Transformers.js 3.8.0 → 4.2.0 (attribute-only) |
| `A6` | `f837b0ba32da` | `H5` | GDELT API via `fetch` |
| `A6b` | `272bc299d449` | `H10` | JSONP transport for GDELT (script injection) |
| `A7` | `9710fdf3d6e2` | `H5` | Currents API |
| `A8` | `01dd113798c2` | `H5` | Wikipedia API |
| `A9` | `fb3f682d4b60` | `H4` (deploy copy of favicon) | latest commit; graph unchanged from `A8` |

`ac3a885`, `df32424`, and `374a31a` are real architecture changes in the
browser data path (writes, portability, lifecycle) but they do not cross a
hard trigger in this proposal. They score high on `I` (import-graph distance)
and `T` (tree churn) because they add `repo/company-writes.js`,
`repo/validation.js`, `db/schema.js`, and `workspace.js` under the
`poc-browser` entrypoint. If the soft threshold is 0.35 they should be
anchored too. The case study keeps the structural anchors above for clarity;
the implementation should emit soft anchors rather than hide the decision.

`ac3a885` is the strongest soft-anchor candidate: new write operations and
`make-metrics-fixture.py` change the data layer's capability, not just its
implementation. It is not enumerated separately here; enabling soft anchors
should insert it between `A2` and `A3`.

---

## 4. Graph at `A0` — server baseline (`66dc61a`)

### 4.1 Nodes

| Node key | Kind / layer | Party / phase | Evidence |
|---|---|---|---|
| `component:backend` | component / code | first / runtime | `backend/app.py:49` (`app = FastAPI(...)`), `:55-72` routers |
| `component:backend/auth` | component / code | first / runtime | `backend/app.py:20-23`, `backend/auth/routers.py` |
| `component:backend/seed-generator` | component / code | first / build | `backend/db/seed.py:434` (`seed_if_empty`) |
| `component:frontend` | component / code | first / runtime | `frontend/index.html:60` (`<script type=module src=js/app.js>`) |
| `runtime:python-process` | runtime / runtime | first / runtime | `Dockerfile:16` (`CMD ["uvicorn", "backend.app:app", ...]`) |
| `runtime:browser` | runtime / runtime | third / runtime | `backend/app.py:75` mounts frontend; `frontend/index.html:60` |
| `store:sqlite` | store / data | first / runtime | `backend/db/engine.py:33` (`sqlite+aiosqlite:///{DB_PATH}`) |
| `store:filesystem` | store / data | first / runtime | `docker-compose.yml:9` (`./data:/app/data`) |
| `provider:fastapi` | provider / provider | third / runtime | `requirements.txt:2` |
| `provider:uvicorn` | provider / provider | third / runtime | `requirements.txt:3`, `Dockerfile:16` |
| `provider:sqlalchemy` | provider / provider | third / runtime | `requirements.txt:8` |
| `provider:alembic` | provider / provider | third / runtime | `requirements.txt:9`, `backend/app.py:42` |
| `provider:aiosqlite` | provider / provider | third / runtime | `requirements.txt:10` |
| `provider:fastapi-users` | provider / provider | third / runtime | `requirements.txt:15-16` |
| `provider:bootstrap` | provider / provider | third / runtime | `frontend/index.html:8,59` |
| `provider:bootstrap-icons` | provider / provider | third / runtime | `frontend/index.html:9` |
| `provider:python-3.14-slim` | provider / provider | third / build | `Dockerfile:1` |
| `deployment:docker-image` | deployment / deployment | first / build | `Dockerfile:1,16` |
| `deployment:compose` | deployment / deployment | first / runtime | `docker-compose.yml:1-10` |

### 4.2 Edges

| From | Type | To | Evidence |
|---|---|---|---|
| `component:backend` | `imports` | `provider:fastapi` | `backend/app.py:17` |
| `component:backend` | `imports` | `provider:sqlalchemy` | `backend/db/engine.py:21,40` |
| `component:backend` | `uses_runtime` | `store:sqlite` | `backend/db/engine.py:33` |
| `component:backend` | `imports` | `provider:alembic` | `backend/app.py:42` (`run_migrations`) |
| `component:backend` | `serves` | `component:frontend` | `backend/app.py:75` (`StaticFiles`) |
| `component:backend/auth` | `imports` | `provider:fastapi-users` | `requirements.txt:15`, `backend/auth/routers.py` |
| `component:backend/seed-generator` | `writes_table` | `store:sqlite` | `backend/db/seed.py:434-528` |
| `component:frontend` | `script_src` | `provider:bootstrap` | `frontend/index.html:59` |
| `component:frontend` | `stylesheet` | `provider:bootstrap` | `frontend/index.html:8` |
| `component:frontend` | `stylesheet` | `provider:bootstrap-icons` | `frontend/index.html:9` |
| `deployment:docker-image` | `base_image` | `provider:python-3.14-slim` | `Dockerfile:1` |
| `deployment:docker-image` | `entrypoint` | `component:backend` | `Dockerfile:16` |
| `deployment:docker-image` | `requires` | `provider:fastapi` | `Dockerfile:11-12` |
| `deployment:compose` | `builds` | `deployment:docker-image` | `docker-compose.yml:2-3` |
| `deployment:compose` | `exposes` | `runtime:python-process` | `docker-compose.yml:4-5` (`8000:8000`) |
| `deployment:compose` | `mounts` | `component:backend` | `docker-compose.yml:7` |
| `deployment:compose` | `mounts` | `component:frontend` | `docker-compose.yml:8` |
| `deployment:compose` | `mounts` | `store:filesystem` | `docker-compose.yml:9` |

### 4.3 Explicit absences

At `A0` there is no node or edge for:

`poc-browser`, `web-worker`, `opfs`, `sql.js`, `seed.db`, `github-pages`,
`github-actions`, `transformers-js`, `gemma-4-e2b`, `webgpu`, `gdelt`,
`currents`, `wikipedia`, `cname`.

These absences are assertions the extractor must test, not merely omissions.

---

## 5. Graph at `A1` — docs-only trigger (`46d6ce9`)

Tree adds:

- `docs/poc-browser-only-plan.md`
- `poc-browser-only.md`
- `poc-browser/docs/contract.md`
- `poc-browser/docs/development.md`
- `poc-browser/docs/handoffs/stage-0-contract.md`

Hard trigger `H2` fires because a new top-level runtime directory appears.
But no source, manifest, worker, HTML, or data file is present, so:

- `nodes_added = []`
- `edges_added = []`
- `graph_sha256(A1) == graph_sha256(A0)`
- `reused_from_sha = 66dc61a…`

This is the evidence that "new directory" is a trigger, not a graph claim.
`poc-browser-only.md` is the intent document ("Can the existing Company Hub SPA
operate entirely inside the browser?"), but it is **not** evidence that the
browser runtime exists. The extractor must classify it as docs/declared at
most.

---

## 6. Graph at `A2` — browser data runtime (`644bb52`)

### 6.1 What appears

| Node key | Kind / layer | Party / phase | Evidence |
|---|---|---|---|
| `component:poc-browser` | component / code | first / runtime | `poc-browser/probe.html:7`, `poc-browser/js/db/client.js:4` |
| `component:poc-browser/db-worker` | component / code | first / runtime | `poc-browser/js/db/worker.js:1-24` |
| `runtime:web-worker` | runtime / runtime | first / runtime | `poc-browser/js/db/client.js:4` (`new Worker(url)`) |
| `runtime:wasm` | runtime / runtime | third / runtime | `poc-browser/js/db/worker.js:16-17` (`initSqlJs`, `.wasm`) |
| `store:opfs` | store / data | first / runtime | `poc-browser/js/db/persistence.js:5-7` (`navigator.storage.getDirectory()`) |
| `provider:sql.js` | provider / provider | third / runtime, `vendored=true` | `poc-browser/js/db/worker.js:16`, `poc-browser/vendor/sql.js/sql-wasm.js` |
| `store:sqlite` | store / data | first / runtime | `poc-browser/js/db/worker.js:12` (`new SQL.Database(bytes)`) |

### 6.2 Edges

| From | Type | To | Evidence |
|---|---|---|---|
| `component:poc-browser` | `spawns_worker` | `runtime:web-worker` | `client.js:4` |
| `component:poc-browser` | `worker_rpc` | `component:poc-browser/db-worker` | `client.js:7-20` (`postMessage`/`onmessage`) |
| `component:poc-browser/db-worker` | `imports` | `provider:sql.js` | `worker.js:16` (`importScripts`) |
| `component:poc-browser/db-worker` | `uses_runtime` | `runtime:wasm` | `worker.js:17` |
| `component:poc-browser/db-worker` | `sql_read` | `store:sqlite` | `worker.js:7-10` (`database.prepare`) |
| `component:poc-browser/db-worker` | `sql_write` | `store:sqlite` | `worker.js:12` (`db.run`) |
| `component:poc-browser/db-worker` | `reads_file` | `store:opfs` | `persistence.js:10-14` |
| `component:poc-browser/db-worker` | `writes_file` | `store:opfs` | `persistence.js:17-20` |

### 6.3 What does not change

The entire `A0` graph remains. `backend/`, `frontend/`, `requirements.txt`,
`Dockerfile`, and `docker-compose.yml` are unchanged. There is no
`deployment:github-pages` yet, and `poc-browser` is not yet served by
anything. `probe.html` is a probe, not the app entrypoint.

This is the first point where the graph is genuinely two runtime stacks. A
naive "latest wins" extractor would incorrectly drop the server here; the
commit does not.

---

## 7. Graph at `A3` — seed and browser app (`272690a`)

### 7.1 What appears

| Node key | Kind / layer | Party / phase | Evidence |
|---|---|---|---|
| `component:poc-browser/seed-generator` | component / code | first / build | `poc-browser/scripts/make_seed_db.py:54,63-64` |
| `store:seed-db` | store / data | first / runtime (artifact) | `poc-browser/data/seed.db`, `poc-browser/data/seed.manifest.json:1-33` |
| `component:poc-browser/data-layer` | component / code | first / runtime | `poc-browser/js/api.js:1-24`, `poc-browser/js/db/repo/*.js` |
| `component:poc-browser/ui` | component / code | first / runtime | `poc-browser/index.html:51`, `poc-browser/js/app.js:1-7` |
| `table:companies`, `table:industries`, `table:countries`, `table:locations`, `table:references`, `table:news_articles`, `table:artifacts`, `table:users`, `table:access_tokens`, `table:oauth_accounts`, `table:sqlite_sequence`, `table:alembic_version` | table / data | first / runtime | `seed.manifest.json` `tables` array; `db/schema.js:3-25`. Only tables named by first-party SQL get `reads_table`/`writes_table` edges. The empty auth tables do **not** imply browser auth. |

### 7.2 Edges

| From | Type | To | Evidence |
|---|---|---|---|
| `component:poc-browser/seed-generator` | `imports` | `component:backend` | `make_seed_db.py:63-64` (`backend.db.engine`, `backend.db.seed`) |
| `component:poc-browser/seed-generator` | `seeds` | `store:seed-db` | `make_seed_db.py:54` (default output), `:74-80` |
| `component:poc-browser/db-worker` | `reads_file` | `store:seed-db` | `seed.js:9` (`fetch('../../data/seed.db')`) |
| `component:poc-browser/data-layer` | `worker_rpc` | `component:poc-browser/db-worker` | `api.js:3-24` (`db.call(...)`) |
| `component:poc-browser/data-layer` | `reads_table` | `table:companies` etc. | `db/repo/companies.js:1-5` |
| `component:poc-browser/ui` | `imports` | `component:poc-browser/data-layer` | `app.js:5`, `list.js:1`, `form.js:1` |
| `component:poc-browser/db-worker` | `reads_table` | `table:alembic_version` | `db/schema.js:35` (`SELECT version_num FROM alembic_version`) |
| `store:seed-db` | `schema_revision` attribute | `0003_sprint03_roles` | `seed.manifest.json:3` |

### 7.3 The important distinction

The browser app is **runtime-independent** of FastAPI: no browser JS imports
`backend/`; all calls go through `db.call` to the worker. But the seed
generator is **build-time dependent** on the backend:

```text
poc-browser/scripts/make_seed_db.py:63
  from backend.db.engine import run_migrations, get_sessionmaker, get_engine
poc-browser/scripts/make_seed_db.py:64
  from backend.db.seed import seed_if_empty
```

The extractor must emit this as a `phase=build` edge from the seed generator
to `component:backend`, not as a runtime edge from `component:poc-browser`.
Flattening it would falsely claim the browser app calls FastAPI at runtime.

The seed manifest is also the source of truth for the browser schema. Its
`tables` array lists `users`, `access_tokens`, and `oauth_accounts`, but the
browser UI has no auth code; the tables are empty seed artifacts. The graph
may contain the tables but must not infer browser auth providers from them.
This is a concrete false-positive trap for a naive schema-based rule.

---

## 8. Graph at `A4` — deployment surface (`d5f9bfd`)

`d5f9bfd` adds `.github/workflows/pages.yml`. `a4d0a6c` adds an identical
`deploy-pages.yml`; from `a4d0a6c` onward both files exist. The extractor
dedupes them into one deployment edge with two evidence rows.

| Node key | Kind / layer | Party / phase | Evidence |
|---|---|---|---|
| `deployment:github-actions` | deployment / deployment | third / build | `pages.yml:1-42` |
| `deployment:github-pages` | deployment / deployment | third / runtime | `pages.yml:22,36-42` |
| `provider:actions/checkout@v4` | provider / provider | third / build | `pages.yml:25` |
| `provider:actions/configure-pages@v5` | provider / provider | third / build | `pages.yml:27` |
| `provider:actions/upload-pages-artifact@v3` | provider / provider | third / build | `pages.yml:36` |
| `provider:actions/deploy-pages@v5` | provider / provider | third / build | `pages.yml:42` |

Edges:

| From | Type | To | Evidence |
|---|---|---|---|
| `deployment:github-actions` | `deploys` | `deployment:github-pages` | `pages.yml:36-42` |
| `deployment:github-pages` | `hosts` | `component:poc-browser` | `pages.yml:31-34` (`cp` of `index.html`, `css`, `js`, `vendor`, `seed.db`) |
| `deployment:github-pages` | `serves` | `store:seed-db` | `pages.yml:34` (`cp poc-browser/data/seed.db _site/data/`) |
| `deployment:github-actions` | `requires` | `provider:actions/checkout@v4` | `pages.yml:25` |

The workflow is the first evidence that `poc-browser` is the **published**
architecture. Before this anchor, `poc-browser` is a local probe. After it,
`poc-browser` is the deployed surface, while `deployment:compose` still
describes the server. Both are true at the same commit.

The workflow does **not** deploy `backend/`, `frontend/`, or `seed.db`'s
generator. It copies only the static browser tree. This is the edge that
answers "what moved from server to browser": the served artifact, not the
codebase.

---

## 9. Graph at `A5` / `A5b` — Gemma and Transformers.js (`2bdb210`, `32d9482`)

### 9.1 `A5` additions

| Node key | Kind / layer | Party / phase | Evidence |
|---|---|---|---|
| `provider:transformers-js` | provider / provider | third / runtime | `poc-browser/js/news-ranking/model/gemma.js:4` (`TRANSFORMERS_URL`), `:13` (`import(TRANSFORMERS_URL)`) |
| `provider:gemma-4-e2b` | provider / provider | third / runtime | `gemma.js:3` (`MODEL_ID = "onnx-community/gemma-4-E2B-it-ONNX"`) |
| `runtime:webgpu` | runtime / runtime | third / runtime | `gemma.js:6` (`navigator.gpu`), `:19` (`device: "webgpu"`) |
| `provider:huggingface-hub` | provider / provider | third / runtime | implied by `MODEL_ID` (`onnx-community/...`), `gemma.js:15` ("Downloading or opening Gemma 4 E2B weights") |
| `provider:jsdelivr` | provider / provider | third / runtime | `gemma.js:4` (`cdn.jsdelivr.net`) |
| `component:poc-browser/news-ranking` | component / code | first / runtime | `poc-browser/js/news-ranking/*`, `app.js:7` |

Edges:

| From | Type | To | Evidence |
|---|---|---|---|
| `component:poc-browser/news-ranking` | `imports` | `provider:transformers-js` | `gemma.js:13` (dynamic `import()`) |
| `component:poc-browser/news-ranking` | `downloads_model` | `provider:gemma-4-e2b` | `gemma.js:18` (`pipeline("text-generation", MODEL_ID, ...)`) |
| `component:poc-browser/news-ranking` | `uses_runtime` | `runtime:webgpu` | `gemma.js:6,19` |
| `component:poc-browser/news-ranking` | `fetches` | `provider:jsdelivr` | `gemma.js:4,13` |
| `component:poc-browser` | `imports` | `component:poc-browser/news-ranking` | `app.js:7` (`renderNewsRanking`) |

There is no `<script>` tag for Gemma or Transformers.js. The dependency is a
literal URL inside a dynamic `import()`. A rule that only reads `<script src>`
will miss it; a rule that only reads static ES imports will miss it. This is
the case that justifies `js.dynamic_import_url`.

The model id is not a package in a manifest. `js.model_id` plus the provider
registry (`model_ids`) is the only deterministic way to name it. The edge
`downloads_model` is emitted from `pipeline(...)`, and `device: "webgpu"` is
the evidence for the runtime node.

### 9.2 `A5b` attribute-only change

`32d9482` changes:

```diff
-const TRANSFORMERS_URL = "https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.8.0/+esm";
+const TRANSFORMERS_URL = "https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.2.0/+esm";
```

This is hard trigger `H12` (provider version change). The graph structure is
unchanged:

```
nodes_added = []
edges_added = []
nodes_changed = [{
  "key": "provider:transformers-js",
  "attributes": {"version": {"from": "3.8.0", "to": "4.2.0"}}
}]
```

The comment in the same diff explains why the version matters (“Gemma 4
support was added in Transformers.js 4.0.1”). The extractor records the
comment only as evidence text, never as a semantic claim; the attribute change
is the deterministic fact.

`630c5c4` later changes `complete(prompt)` to `complete(prompt, {maxNewTokens})`
but does not change the provider surface, so it is not an anchor.

---

## 10. Graph at `A6` — GDELT via fetch (`f837b0b`)

| Node key | Kind / layer | Party / phase | Evidence |
|---|---|---|---|
| `provider:gdelt` | provider / provider | third / runtime | `poc-browser/js/news-ranking/gdelt.js:3` (`GDELT_DOC_URL`) |

Edges:

| From | Type | To | Evidence |
|---|---|---|---|
| `component:poc-browser/news-ranking` | `fetches` | `provider:gdelt` | `gdelt.js:35` (`fetchImpl(gdeltUrl(...))`) |

At `f837b0b` the call is a normal CORS `fetch` with `Accept: application/json`
(`gdelt.js:35`). There is no JSONP yet. The provider node appears here; the
transport node does not.

### 10.1 `A6b` — JSONP transport (`272bc29`)

`272bc29` adds script-injection transport while keeping `fetch` as a server /
test fallback:

| Node key | Kind / layer | Party / phase | Evidence |
|---|---|---|---|
| `runtime:jsonp` | runtime / runtime | third / runtime | `gdelt.js:23-36` (`requestGdeltJsonp`, `createElement("script")`) |

Edges added:

| From | Type | To | Evidence |
|---|---|---|---|
| `component:poc-browser/news-ranking` | `jsonp` | `provider:gdelt` | `gdelt.js:23-36`, `script.src` at `:35` |
| `component:poc-browser/news-ranking` | `uses_runtime` | `runtime:jsonp` | `gdelt.js:26,35` |

The original `fetch` edge remains as a fallback (`gdelt.js:60`), so the graph
has both `fetches` and `jsonp` edges to the same provider. Deduping by
`(from, to, type)` keeps them distinct; they are different transports, and a
consumer filtering on `type=jsonp` must not see the server path.

`ca2dcce` adds caching and throttling in the same file; it changes attributes
(`cache_ttl_ms`, `request_gap_ms`, `rate_limit_cooldown_ms`) but not the
provider or edge types. Soft score is below threshold; no anchor.

---

## 11. Graph at `A7` — Currents (`9710fdf`)

| Node key | Kind / layer | Party / phase | Evidence |
|---|---|---|---|
| `provider:currents` | provider / provider | third / runtime | `poc-browser/js/news-ranking/currents.js:3` (`SEARCH_URL`) |
| `component:poc-browser/workspace` | component / code | first / runtime | `poc-browser/js/workspace.js:1-4`, `settings.js` |

Edges:

| From | Type | To | Evidence |
|---|---|---|---|
| `component:poc-browser/news-ranking` | `fetches` | `provider:currents` | `currents.js:39` (`fetchImpl(currentsSearchUrl(...))`) |
| `component:poc-browser/news-ranking` | `reads_env` | `provider:currents` | `currents.js:36` (API key from workspace settings), `:39` (`Authorization: Bearer`) |
| `component:poc-browser/workspace` | `writes_table` | `table:workspace_settings` | `worker.js:14-18`, `repo/settings.js` |

The API key is a workspace setting, not an environment variable. `reads_env`
is used here as the generic "configuration dependency" edge; the attribute
records `source=workspace_setting`, not `process.env`. This distinction
matters for the "no secret value in the graph" rule: only the setting **name**
is emitted, never the value.

`456622f` splits screening and ranking and changes `controller.js`/`ranker.js`
behavior; it is not a provider change.

---

## 12. Graph at `A8` — Wikipedia (`01dd113`)

| Node key | Kind / layer | Party / phase | Evidence |
|---|---|---|---|
| `provider:wikipedia` | provider / provider | third / runtime | `poc-browser/js/company-info/wikipedia.js:1` (`https://en.wikipedia.org/w/api.php`) |
| `component:poc-browser/company-info` | component / code | first / runtime | `poc-browser/js/company-info/wikipedia.js`, `extractor.js` |

Edges:

| From | Type | To | Evidence |
|---|---|---|---|
| `component:poc-browser/company-info` | `fetches` | `provider:wikipedia` | `wikipedia.js:6` (`fetch(url)`) |
| `component:poc-browser/profile` | `imports` | `component:poc-browser/company-info` | `profile.js` (company info finder) |
| `component:poc-browser/company-info` | `writes_table` | `table:companies` | `extractor.js` output applied via profile form / `api.js` |

The Wikipedia call is a CORS `fetch` with `origin=*`, not JSONP. The edge type
must stay `fetches`; a rule that treats all remote script insertion as JSONP
would misclassify it.

---

## 13. Graph at `A9` — latest (`fb3f682`)

`fb3f682` adds `poc-browser/favicon.ico` and one line to
`.github/workflows/deploy-pages.yml`:

```diff
+cp poc-browser/favicon.ico _site/ 2>/dev/null || true
```

Hard trigger `H4` fires (deploy config change), so a snapshot is recorded.
The graph is identical to `A8`:

```
graph_sha256(fb3f682) == graph_sha256(01dd113)
reused_from_sha = 01dd113798c2…
```

`71c463c` adds `demos/latest/*.webm`, gallery PNGs, `thumbnails/`, and
`test-runner/record_showcase.mjs`. The media is excluded by path class. The
recording harness is classified `dev` (`test-runner/`), so its dynamic
`import('playwright')`, `spawn('which', ...)`, and local HTTP server do not
become architecture providers. If it were treated as source, the graph would
gain Playwright, ffmpeg, and a second static server — a false positive that
would also make `A9` non-identical to `A8`. The `dev` classification is the
reason the latest snapshot is `reused_from=01dd113` apart from the favicon
deploy line.

If the extractor treated `favicon.ico` as a first-party component, it would
add noise to every later graph. It must be inventory-only (`html.favicon`).

---

## 14. Expected diff: first anchor vs latest anchor

`arch diff --from 66dc61a --to fb3f682`

### 14.1 Nodes added (grouped)

**Code / first-party**

- `component:poc-browser`
- `component:poc-browser/db-worker`
- `component:poc-browser/data-layer`
- `component:poc-browser/news-ranking`
- `component:poc-browser/company-info`
- `component:poc-browser/seed-generator`
- `component:poc-browser/workspace`

**Runtime**

- `runtime:web-worker`
- `runtime:wasm`
- `runtime:webgpu`
- `runtime:jsonp`
- `runtime:static-server` (optional: `poc-browser/serve.py:5,22`)

**Data**

- `store:opfs`
- `store:seed-db`
- `table:companies`, `table:industries`, `table:countries`, `table:locations`,
  `table:references`, `table:news_articles`, `table:workspace_settings`,
  `table:alembic_version`

**Providers (third-party)**

- `provider:sql.js`
- `provider:transformers-js`
- `provider:gemma-4-e2b`
- `provider:huggingface-hub`
- `provider:jsdelivr`
- `provider:gdelt`
- `provider:currents`
- `provider:wikipedia`
- `provider:actions/checkout@v4`
- `provider:actions/configure-pages@v5`
- `provider:actions/upload-pages-artifact@v3`
- `provider:actions/deploy-pages@v5`

**Deployment**

- `deployment:github-actions`
- `deployment:github-pages`

### 14.2 Nodes removed

**None.**

This is the headline result. The backend, frontend, Bootstrap, FastAPI,
SQLAlchemy, SQLite, Docker, and compose nodes all remain present at
`fb3f682`. The architecture did not replace the server; it added a second
runtime and a new published surface.

### 14.3 Edges added (grouped)

- browser/worker boundary: `spawns_worker`, `worker_rpc`
- browser imports: `imports` → `sql.js`, `transformers-js`
- browser SQL: `sql_read`, `sql_write` → `store:sqlite`
- browser persistence: `reads_file`, `writes_file` → `store:opfs`
- seed pipeline: `seeds` (generator → `store:seed-db`),
  `reads_file` (worker → `store:seed-db`), `imports` with
  `phase=build` (generator → `component:backend`)
- deployment: `deploys` (actions → pages), `hosts` (pages → poc-browser),
  `serves` (pages → seed.db)
- external calls: `fetches` → `gdelt`, `currents`, `wikipedia`; `jsonp` →
  `gdelt`; `downloads_model` → `gemma-4-e2b`; `uses_runtime` → `webgpu`,
  `jsonp`
- UI composition: `app.js` → `news-ranking`, `company-info`, `workspace`

### 14.4 Edges removed

**None.**

### 14.5 Edges changed

- none in the server graph; the backend/frontend evidence rows are identical
  at both anchors.
- `provider:transformers-js` has an attribute change at `A5b`
  (`version 3.8.0 → 4.2.0`), not at the endpoints.

### 14.6 What actually "moved"

| Concern | `A0` (server) | latest (browser) | Graph representation |
|---|---|---|---|
| UI | `component:frontend`, Bootstrap | `component:poc-browser`, Bootstrap | two components, same provider |
| Data access | SQLAlchemy ORM | JS repo layer + prepared SQL | `imports` vs `worker_rpc`/`sql_*` |
| Database | `store:sqlite` via `aiosqlite` | `store:sqlite` via `sql.js` WASM | two runtimes, one logical store kind |
| Persistence | `store:filesystem` (`./data`) | `store:opfs` | different store nodes |
| Seed | `backend/db/seed.py` at startup | build-time `make_seed_db.py` → `seed.db` | `phase=build` edge |
| Serving | FastAPI `StaticFiles` | GitHub Pages static host | `serves` edge target changes per deployment |
| Auth | `fastapi-users` runtime | absent in browser; empty tables only | no browser auth provider |
| News/ranking | absent | GDELT, Currents, Gemma, Wikipedia | new provider layer |
| Deployment | Docker + compose | GitHub Pages (+ Docker still valid) | additive deployment nodes |

The phrase "moved from server to browser" is accurate only for the **published
runtime surface** and the **data store implementation**. The server code is
still in the graph, and `deployment:compose` still asserts a valid server
runtime at the latest commit.

---

## 15. No-phantom-provider evidence table

These are assertions for `tests/arch/test_ch_history.py`.

| Provider / node | Must be absent at | First appears at | Evidence |
|---|---|---|---|
| `component:poc-browser` | `66dc61a` | `644bb52` | `poc-browser/js/db/client.js:4`, `probe.html:7`; `46d6ce9` has docs only, `status=declared` under `--include-docs` |
| `runtime:web-worker` | `46d6ce9` | `644bb52` | `js/db/client.js:4` |
| `provider:sql.js` | `46d6ce9` | `644bb52` | `js/db/worker.js:16`, `vendor/sql.js/sql-wasm.js` |
| `store:opfs` | `46d6ce9` | `644bb52` | `js/db/persistence.js:5-7` |
| `store:seed-db` | `644bb52` | `272690a` | `data/seed.db`, `data/seed.manifest.json` |
| `component:poc-browser/seed-generator` | `644bb52` | `272690a` | `scripts/make_seed_db.py:54,63-64` |
| `deployment:github-pages` | `374a31a` | `d5f9bfd` | `.github/workflows/pages.yml:1-42` |
| `provider:transformers-js` | `a4d0a6c` | `2bdb210` | `js/news-ranking/model/gemma.js:4,13` |
| `provider:gemma-4-e2b` | `a4d0a6c` | `2bdb210` | `gemma.js:3,18` |
| `runtime:webgpu` | `a4d0a6c` | `2bdb210` | `gemma.js:6,19` |
| `provider:gdelt` | `2cc6eb5` | `f837b0b` | `js/news-ranking/gdelt.js:3` |
| `runtime:jsonp` | `f837b0b` | `272bc29` | `js/news-ranking/gdelt.js:23-36` |
| `provider:currents` | `f837b0b` | `9710fdf` | `js/news-ranking/currents.js:3` |
| `provider:wikipedia` | `9710fdf` | `01dd113` | `js/company-info/wikipedia.js:1` |
| `deployment:cname` | never | — | no `CNAME` in any commit |

Inverse assertions:

- `provider:bootstrap` is present at `A0` and still present at `A9`; it must
  not be treated as a browser-POC-only provider.
- `provider:fastapi` is present at `A0` and still present at `A9`; it must not
  be dropped because Pages does not deploy it.
- `store:sqlite` is present at both ends but with different runtimes
  (`aiosqlite` vs `sql.js`); a single node keyed only by "sqlite" must carry
  both runtime edges, or two nodes must be keyed by runtime. This proposal
  recommends **one `store:sqlite` node with two `uses_runtime` edges**
  (`runtime:python-process`, `runtime:wasm`) so “SQLite is used” remains true
  across the shift, while the implementation detail is visible.

---

## 16. Evidence ledger (selected, exact)

All `path:line` pairs were read from the named commit.

```text
66dc61a requirements.txt:2               fastapi==0.141.1
66dc61a requirements.txt:8               sqlalchemy[asyncio]==2.0.52
66dc61a requirements.txt:9               alembic==1.19.2
66dc61a requirements.txt:10              aiosqlite==0.22.1
66dc61a backend/app.py:17                from fastapi import FastAPI
66dc61a backend/app.py:42                await asyncio.to_thread(run_migrations)
66dc61a backend/app.py:49-53             app = FastAPI(...)
66dc61a backend/app.py:55-72             include_router(... /api)
66dc61a backend/app.py:75                app.mount("/", StaticFiles(...))
66dc61a backend/db/engine.py:33          sqlite+aiosqlite:///{DB_PATH}
66dc61a backend/db/seed.py:434           async def seed_if_empty(session)
66dc61a Dockerfile:1                     FROM python:3.14-slim
66dc61a Dockerfile:12                    pip install -r requirements.txt
66dc61a Dockerfile:14                    EXPOSE 8000
66dc61a Dockerfile:16                    CMD ["uvicorn", "backend.app:app", ...]
66dc61a docker-compose.yml:3             build: .
66dc61a docker-compose.yml:4-5           ports: "8000:8000"
66dc61a docker-compose.yml:7-9           volumes: backend, frontend, data
66dc61a frontend/index.html:8            bootstrap.min.css
66dc61a frontend/index.html:9            bootstrap-icons.min.css
66dc61a frontend/index.html:59           bootstrap.bundle.min.js
66dc61a frontend/index.html:60           js/app.js (type=module)

644bb52 poc-browser/js/db/client.js:4    new Worker(url)
644bb52 poc-browser/js/db/client.js:7-20 postMessage / onmessage
644bb52 poc-browser/js/db/worker.js:16   importScripts(.../sql-wasm.js)
644bb52 poc-browser/js/db/worker.js:17   initSqlJs({locateFile: ...wasm})
644bb52 poc-browser/js/db/persistence.js:5  navigator.storage.getDirectory()
644bb52 poc-browser/js/db/persistence.js:17 createWritable()

272690a poc-browser/data/seed.manifest.json:1-33  seed metadata + tables
272690a poc-browser/scripts/make_seed_db.py:54    default output data/seed.db
272690a poc-browser/scripts/make_seed_db.py:63-64 backend imports
272690a poc-browser/js/db/seed.js:9               fetch('../../data/seed.db')
272690a poc-browser/js/db/schema.js:35            SELECT version_num FROM alembic_version

d5f9bfd .github/workflows/pages.yml:25     actions/checkout@v4
d5f9bfd .github/workflows/pages.yml:27     actions/configure-pages@v5
d5f9bfd .github/workflows/pages.yml:31-34  cp index.html, css, js, vendor, seed.db
d5f9bfd .github/workflows/pages.yml:36     actions/upload-pages-artifact@v3
d5f9bfd .github/workflows/pages.yml:42     actions/deploy-pages@v5

2bdb210 poc-browser/js/news-ranking/model/gemma.js:3   MODEL_ID = onnx-community/gemma-4-E2B-it-ONNX
2bdb210 poc-browser/js/news-ranking/model/gemma.js:4   TRANSFORMERS_URL = ...transformers@3.8.0...
2bdb210 poc-browser/js/news-ranking/model/gemma.js:6   navigator.gpu
2bdb210 poc-browser/js/news-ranking/model/gemma.js:13  await import(TRANSFORMERS_URL)
2bdb210 poc-browser/js/news-ranking/model/gemma.js:18  pipeline("text-generation", MODEL_ID, {...})
2bdb210 poc-browser/js/news-ranking/model/gemma.js:19  device: "webgpu", dtype: "q4f16"
2bdb210 poc-browser/js/app.js:7                        import renderNewsRanking

32d9482 poc-browser/js/news-ranking/model/gemma.js:6   transformers@4.2.0

f837b0b poc-browser/js/news-ranking/gdelt.js:3    https://api.gdeltproject.org/api/v2/doc/doc
f837b0b poc-browser/js/news-ranking/gdelt.js:35   fetchImpl(gdeltUrl(...), {Accept: application/json})

272bc29 poc-browser/js/news-ranking/gdelt.js:23   requestGdeltJsonp(...)
272bc29 poc-browser/js/news-ranking/gdelt.js:26   createElement("script")
272bc29 poc-browser/js/news-ranking/gdelt.js:35   script.src = requestUrl.toString()
272bc29 poc-browser/js/news-ranking/gdelt.js:60   fetchImpl(...) fallback

9710fdf poc-browser/js/news-ranking/currents.js:3      https://api.currentsapi.services/v1/search
9710fdf poc-browser/js/news-ranking/currents.js:36     API key required from Workspace
9710fdf poc-browser/js/news-ranking/currents.js:39     fetchImpl(..., Authorization: Bearer ...)

01dd113 poc-browser/js/company-info/wikipedia.js:1     https://en.wikipedia.org/w/api.php
01dd113 poc-browser/js/company-info/wikipedia.js:6     fetch(url)

fb3f682 .github/workflows/deploy-pages.yml:33          cp poc-browser/favicon.ico _site/
```

---

## 17. Expected graph sizes

Approximate, for sanity checks rather than golden equality:

| Anchor | Nodes | Edges | Notes |
|---|---:|---:|---|
| `A0` | 19 | 18 | server only |
| `A1` | 19 | 18 | reused, docs only |
| `A2` | 26 | 26 | browser data runtime |
| `A3` | ~42 | ~34 | seed + 12 tables + data layer |
| `A4` | ~48 | ~38 | deployment |
| `A5` | ~54 | ~43 | Gemma/Transformers/WebGPU |
| `A5b` | ~54 | ~43 | attribute-only |
| `A6` | ~55 | ~45 | GDELT via fetch |
| `A6b` | ~56 | ~47 | JSONP transport |
| `A7` | ~58 | ~50 | Currents |
| `A8` | ~60 | ~53 | Wikipedia |
| `A9` | ~60 | ~53 | reused, favicon only |

If measured counts differ from these, the golden files win; the table exists
to catch a rule that suddenly emits hundreds of nodes (for example, one table
node per seed row or one provider per line in a vendored bundle).

---

## 18. What this case study proves and does not prove

**Proves:**

- The extractor can distinguish a docs-only directory from a runtime directory.
- It can name a provider introduced only through a dynamic import URL.
- It can model a browser data store without pretending the server store is
  gone.
- It can model a deployment surface that publishes one component while
  another component remains buildable.
- It can represent an attribute-only dependency version change as an anchor
  without structural churn.
- The phantom-provider test has real teeth: each named provider has a
  commit-before-absence assertion and a first-appearance line.

**Does not prove:**

- A clean server-to-browser replacement. The history is compressed at the
  root commit and never deletes the backend. A different repository with a
  real migration would be needed to test removal spans.
- That `ch` ever stopped using FastAPI. It did not, in this clone.
- That the `poc-browser` copy is the same UI as `frontend/`. It is a fork with
  different data access; the graph keeps them as separate components.
- Anything about DNS/CNAME for `ch.livive.net`; there is no `CNAME` file in
  the history, so the extractor must not invent one.

The honest summary for the architecture timeline is:

> `ch` begins as a FastAPI + SQLAlchemy + SQLite + Bootstrap server app. From
> `644bb52` onward it also contains a browser-only SQLite stack (sql.js + Web
> Worker + OPFS), seeded at build time from the server schema. From
> `d5f9bfd` onward GitHub Pages publishes only the browser stack. From
> `2bdb210` onward that browser stack gains a WebGPU Gemma ranking path, and
> from `f837b0b`/`9710fdf`/`01dd113` it gains GDELT, Currents, and Wikipedia
> providers. The server stack remains in the repository and in the graph
> throughout.
