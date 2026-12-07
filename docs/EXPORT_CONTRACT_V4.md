# Export Contract v4 — categories and tags

`export_schema: 4` extends v3. All prior fields keep their meaning. This file
specifies the taxonomy additions.

## Per-repo file

```json
"categories": [
  { "slug": "games", "label": "Games", "primary": true },
  { "slug": "ai-ml", "label": "AI/ML", "primary": false }
],
"tags": [
  {
    "slug": "wasm",
    "label": "WebAssembly",
    "facet": "technique",
    "first_seen_ts": 1793000000,
    "first_seen": "2026-10-24T00:00:00Z",
    "last_seen_ts": 1796000000,
    "last_seen": "2026-12-05T00:00:00Z",
    "occurrences": 3,
    "open": true
  }
]
```

- `categories` is sorted primary first, then `label`.
- `tags` is sorted by `facet`, then `label`.
- A tag is a presence span over the 7d anchors where the rule matched, with the same
  `open` semantics as edges.
- Repos with no category still appear in the manifest; they are uncategorized in the
  client.

## Manifest

```json
"taxonomy": {
  "categories": [
    { "slug": "games", "label": "Games", "description": "…", "order": 1 }
  ],
  "tags": [
    { "slug": "wasm", "label": "WebAssembly", "facet": "technique" }
  ]
}
```

Categories are ordered by `order`, then `slug`. Tags are ordered by `facet`, then
`slug`.

## `graph.json` nodes

Each node gains:

```json
"categories": ["games", "dev-tools"],
"tags": ["wasm", "rust", "webgpu"]
```

- `categories` lists slugs, primary first.
- `tags` lists slugs, sorted.
- These are current/editorial categories and the tags observed at the node's latest
  anchor. Clients filter the graph locally.

## Provenance

- `cohorts/taxonomy.json` is the source of category definitions and assignments.
- Tag rules live in `src/grail/taxonomy.py`; every tag has `source: "rule"` and a
  stable slug.
- No wall-clock fields. Category assignments are current in v0.2.0; tag spans are
  temporal.

## Determinism

`manifest.graph.sha256` still covers `graph.json`. Per-repo hashes cover the new
fields. Tag spans are derived from anchor timestamps and sorted deterministically.


## Atlas extension

`graph.json` also carries an `atlas` block and per-node `position` /
`primary_category` fields. The layout contract is `docs/ATLAS_CONTRACT.md`.
Coordinates are the only floats in the export and are rounded to six decimals.
