# Export Contract v2 — additions for edges and overlay

`export_schema: 2` extends v1. All v1 fields keep their meaning; this file specifies
the new fields. See `docs/EXPORT_CONTRACT.md` for the base repo/anchor/commit shapes.

## New artifact: `graph.json`

Written next to `manifest.json`:

```json
{
  "export_schema": 2,
  "tool_version": "0.0.4",
  "horizon_ts": 1796620799,
  "horizon": "2026-12-06T23:59:59Z",
  "nodes": [
    {
      "slug": "llw-livive-net",
      "url": "github.com/jpeckenpaugh/llw-livive-net",
      "name": "llw-livive-net",
      "owner": "jpeckenpaugh",
      "created_ts": 1795000000,
      "created": "2026-12-05T08:08:40Z",
      "anchor_sha": "…",
      "anchor_state_ts": 1796000000,
      "anchor_state": "2026-12-05T14:26:21Z",
      "out_degree": 3,
      "in_degree": 1,
      "component": 0,
      "orphan": false
    }
  ],
  "edges": [
    {
      "from_slug": "llw-livive-net",
      "from_url": "github.com/jpeckenpaugh/llw-livive-net",
      "to_slug": "wasm-fb-livive-net",
      "to_url": "github.com/jpeckenpaugh/wasm-fb-livive-net",
      "to_in_catalog": true,
      "type": "submodule",
      "path": ".gitmodules",
      "confidence": 1.0
    }
  ]
}
```

Rules:

- `nodes[]` is ordered by `created_ts`, then `slug`.
- `edges[]` is ordered by `from_slug`, `to_slug`, `type`, `path`.
- `to_slug` may be `null` when the target is a known own-repo URL outside the current
  catalog; `to_in_catalog` is then `false`. The UI may render it as an external node.
- `component` is an integer id over the undirected graph restricted to catalog nodes.
- `orphan` is true when the node has no catalog in-degree and no catalog out-degree.
- Edge `type` is one of `submodule`, `link`, `mention`, `catalog`, `external`.
- `confidence`: submodule `1.0`, catalog `0.9`, link `0.7`, mention `0.4`, external `0.5`.

## Per-repo file additions

Each `repos/<slug>.json` gains:

```json
"references": [
  {
    "to_slug": "mines-sm",
    "to_url": "github.com/jpeckenpaugh/mines-sm",
    "to_in_catalog": true,
    "type": "submodule",
    "path": ".gitmodules",
    "confidence": 1.0
  }
]
```

and

```json
"referenced_by": [
  {
    "from_slug": "theseus-livive-net",
    "from_url": "github.com/jpeckenpaugh/theseus-livive-net",
    "type": "submodule",
    "path": ".gitmodules",
    "confidence": 1.0
  }
]
```

Sort `references` by `to_slug`/`to_url`, then `type`, then `path`. Sort
`referenced_by` by `from_slug`, then `type`, then `path`.

## Manifest additions

```json
{
  "export_schema": 2,
  "graph": { "path": "graph.json", "sha256": "<64 hex>", "bytes": 12345 }
}
```

`manifest.repos[]` and all hashes behave exactly as in v1. `graph.sha256` is over the
exact canonical bytes of `graph.json`.

## Edge extraction semantics (v0.0.4)

- Edges are extracted at the **latest anchor per repo** at a chosen resolution
  (default `604800s` / 7d), i.e. the state at the horizon.
- Sources scanned: `.gitmodules` (submodule), `projects.json` (catalog), and text
  files (`*.md`, `*.txt`, `*.html`, `*.yml`, `*.yaml`, `*.toml`, `*.json`, `*.py`)
  for `github.com/jpeckenpaugh/<name>` or `jpeckenpaugh/<name>.git` references.
- Self-references are dropped.
- Own-repo targets outside the catalog keep `dst_repo_id = NULL` and still appear as
  edges, so the graph can show external own-repo links.
