# Arch UI and Search Contracts

## Architecture node additions

Every architecture node may carry:

```json
"reachable": true,
"deployed": false,
"runtime_role": "server",
"reachable_from": ["entrypoint:backend/app.py"]
```

- `reachable`: the node is reachable from at least one declared entrypoint
  (FastAPI app, static `index.html`, CLI script, worker entry).
- `deployed`: the node is included by an actual deployment surface
  (GitHub Pages workflow + CNAME). Docker/Compose alone are **build/deployable**,
  not necessarily live.
- `runtime_role`: one of `server`, `static`, `worker`, `build`, `dev`, `data`,
  `provider`.
- `reachable_from`: entrypoint node keys, sorted.

`stats` gains `reachable_nodes`, `deployed_nodes`, and `by_runtime_role`.

Expected for `ch` at the latest snapshot:

- `component:backend` — reachable from `backend/app.py`, **deployed false**.
- `component:poc-browser` — reachable from `poc-browser/index.html`,
  **deployed true** (GitHub Pages workflow copies it to `_site`).
- `provider:sql.js`, `provider:gemma-4-e2b`, `provider:currents`, `provider:gdelt`,
  `provider:wikipedia` — runtime providers on the deployed static path.
- FastAPI/SQLAlchemy/aiosqlite/fpdf2 — present and reachable from the server
  entrypoint, but not deployed by the live Pages workflow.

## `web/data/arch/<slug>/index.json`

```json
{
  "arch_schema": 1,
  "extractor_version": "arch-0.1.0",
  "repo": {
    "slug": "ch",
    "url": "github.com/jpeckenpaugh/ch",
    "name": "ch"
  },
  "latest": "fb3f682",
  "anchors": [
    {
      "commit": "66dc61a88769…",
      "short": "66dc61a",
      "ts": 1788713829,
      "time": "2026-09-06T16:57:09Z",
      "subject": "POC",
      "kind": "root",
      "reasons": [
        {"trigger": "root", "evidence": []}
      ],
      "node_count": 40,
      "edge_count": 51,
      "graph": "snapshots/66dc61a.json",
      "diff": null
    }
  ],
  "diffs": ["diffs/66dc61a-644bb52.json"]
}
```

- Anchors are chronological.
- `kind` is `root`, `hard`, or `reused`.
- `reused` anchors point at the snapshot they reuse (the graph hash and node/edge
  counts are identical); `graph` may point to the reused snapshot.
- `diff` is relative to the previous non-reused anchor, or `null`.

## `web/data/arch/<slug>/snapshots/<short>.json`

The existing architecture snapshot JSON, plus the reachability fields above.
No separate shape.

## `web/data/arch/<slug>/diffs/<a>-<b>.json`

```json
{
  "a": "66dc61a",
  "b": "644bb52",
  "nodes_added": [{"key": "provider/sql.js", "label": "sql.js", "layer": "provider", "party": "third", "phase": "runtime", "reachable": true, "deployed": true}],
  "nodes_removed": [],
  "nodes_changed": [{"key": "provider/transformers-js", "changes": {"version": "3.8.0 → 4.2.0"}}],
  "edges_added": [{"from": "component:poc-browser", "type": "imports", "to": "provider/sql.js"}],
  "edges_removed": [],
  "providers_added": ["provider/sql.js"],
  "providers_removed": []
}
```

All arrays sorted by stable keys. `changes` is an object of field → before → after.

## `web/data/search.json`

```json
{
  "schema": 1,
  "generated_from": "manifest+repo files",
  "entries": [
    {
      "slug": "ch",
      "name": "ch",
      "url": "github.com/jpeckenpaugh/ch",
      "primary_category": "web-apps",
      "categories": ["web-apps"],
      "tags": ["article", "browser", "sqlite", "wasm"],
      "has_arch": true,
      "commits": 337,
      "first": "2026-09-06T16:57:09Z",
      "last": "2026-10-18T…"
    }
  ]
}
```

- One entry per exported repo.
- `categories`/`tags` are slugs, sorted.
- `has_arch` is true when `arch/<slug>/index.json` exists.
- Entries sorted by `name`, then `slug`.

## UI obligations

- **Search** input in the header; matches name, slug, categories, tags; results
  link to the repo Timeline. Preserve `q` in the URL. Keyboard `/` or `Ctrl+K`
  focuses search.
- **Architecture tab** visible only when the selected repo has an arch index.
  Show anchor timeline, snapshot graph (layered SVG), reachable/deployed badges,
  and the diff against the previous anchor. No external JS.
- Missing arch data is an empty state, not an error.

## Determinism

- `web/data/arch/**` and `web/data/search.json` are generated at build time and
  included in the committed export. `make web` must regenerate them.
- No wall-clock fields in arch index/snapshots/search.
- CI continues to diff `web/data`.
