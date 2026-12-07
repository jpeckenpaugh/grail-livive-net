# Export Contract v3 — temporal edges and spans

`export_schema: 3` extends v2. Base shapes remain in `docs/EXPORT_CONTRACT.md`;
graph/reference additions remain in `docs/EXPORT_CONTRACT_V2.md`. This file specifies
the v3 changes.

## Why

v2 extracted edges at one anchor. v3 scans **every anchor at the edge resolution**
(default `604800s`) and records each edge as a span:

- `first_seen_ts` / `first_seen`: earliest anchor where the edge was observed
- `last_seen_ts` / `last_seen`: latest anchor where the edge was observed
- `occurrences`: number of anchors where it was observed

A span is a **presence interval** (min..max), not a claim of contiguity. An edge that
appears, disappears, and reappears reports one span and an occurrence count. This is
deliberate for v0.0.5; contiguous sub-spans are a later refinement.

## Per-repo `references` / `referenced_by`

Each entry adds:

```json
{
  "first_seen_ts": 1793000000,
  "first_seen": "2026-10-24T00:00:00Z",
  "last_seen_ts": 1796000000,
  "last_seen": "2026-12-05T00:00:00Z",
  "occurrences": 3,
  "open": false
}
```

Sorting is unchanged: `references` by `to_slug`/`to_url`, then `type`, then `path`;
`referenced_by` by `from_slug`, then `type`, then `path`.

## `graph.json`

Adds a window and span fields on every edge:

```json
{
  "export_schema": 3,
  "window": {
    "first_ts": 1793000000,
    "first": "2026-10-24T00:00:00Z",
    "last_ts": 1796000000,
    "last": "2026-12-05T00:00:00Z"
  },
  "edges": [
    {
      "from_slug": "llw-livive-net",
      "from_url": "github.com/jpeckenpaugh/llw-livive-net",
      "to_slug": "wasm-fb-livive-net",
      "to_url": "github.com/jpeckenpaugh/wasm-fb-livive-net",
      "to_in_catalog": true,
      "type": "submodule",
      "path": ".gitmodules",
      "confidence": 1.0,
      "first_seen_ts": 1795000000,
      "first_seen": "2026-12-05T00:00:00Z",
      "last_seen_ts": 1796000000,
      "last_seen": "2026-12-06T00:00:00Z",
      "occurrences": 2,
      "open": true
    }
  ]
}
```

`nodes[]` keep their v2 shape and degrees are computed **at the latest anchor**
(as-of the horizon). Clients that need degrees for another date recompute them from
the active spans.

An edge is **active at `T`** when `first_seen_ts <= T` and either `open` is true or
`T <= last_seen_ts`. `open` means the edge was present at the repo's latest anchor
at the edge resolution, so it remains valid through the horizon; it is not evidence
that the edge still exists today.

## Alias resolution

Own-repo names found in text may be short forms. Resolution order:

1. exact repo name, case-insensitive;
2. explicit alias from `cohorts/aliases.txt` (`alias target` per line, `#` comments);
3. a unique repo whose name is `<alias>-livive-net`;
4. otherwise unresolved (`to_slug: null`, `to_in_catalog: false`).

Aliases never create edges; they only resolve existing references. Self references are
still dropped.

## Determinism

No wall-clock fields. Spans are derived from anchor timestamps and sorted
deterministically. `manifest.graph.sha256` still covers the exact `graph.json` bytes.
