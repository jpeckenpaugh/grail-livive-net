# Atlas Contract — deterministic 3D layout

`graph.json` gains an `atlas` block and per-node positions. The client renders it
with Three.js; the 2D Graph view remains.

## `graph.json` additions

```json
"atlas": {
  "schema": 1,
  "layout_version": "atlas-1",
  "bounds": { "min": [-3.2, -2.1, -2.8], "max": [3.1, 2.4, 2.9] },
  "categories": [
    {
      "slug": "games",
      "label": "Games",
      "center": [1.2, 0.4, -0.7],
      "radius": 1.35,
      "count": 31
    }
  ],
  "uncategorized": {
    "label": "Uncategorized",
    "center": [0, -2.2, 0],
    "radius": 0.65,
    "count": 3
  }
},
"nodes": [
  {
    "slug": "ch",
    "position": [0.4, -0.2, 1.1],
    "primary_category": "web-apps",
    "categories": ["web-apps"],
    "tags": ["wasm", "sqlite"]
  }
]
```

Rules:

- `atlas` is present only when category data exists; otherwise the client hides Atlas.
- `categories[]` is sorted by `slug`; `center` and `radius` are rounded to 6 decimals.
- `nodes[].position` is `[x, y, z]`, rounded to 6 decimals.
- Categories are spheres; repos are points. Overlap is approximate, never a claim of
  exact set-theoretic Venn regions.
- Coordinates are computed at build time and stored. They are independent of
  wall-clock time and of worker order.
- Repos with no category use `uncategorized.center` plus a deterministic offset.
- Positions are stable across rebuilds for the same input.

## Layout algorithm (`atlas-1`)

1. Category centers: deterministic Fibonacci-sphere initialization by category order,
   then a fixed number of force iterations using co-membership weight (Jaccard) as
   attraction and all-pairs repulsion. Normalize to a common scale.
2. Category radius: `0.55 + 0.14 * sqrt(count)` (documented, not tuned per render).
3. Repo position:
   - one category: category center + deterministic Fibonacci-sphere offset at
     `0.45 * radius`;
   - multiple: weighted centroid of category centers (primary weight 1.4, secondary
     1.0) + small deterministic offset;
   - none: uncategorized center + offset.
4. Fixed-iteration collision relaxation over all repos, deterministic order.
5. Bounds are the min/max over category sphere extents and repo positions.

No random source is allowed unless seeded from a fixed constant. Running the layout
twice on the same input must produce byte-identical coordinates.

## Client obligations

- Add an **Atlas** tab next to Graph.
- Lazy-load Three.js only when Atlas is opened; vendor it locally, no CDN.
- Render translucent category spheres, repo points, and active edges.
- Share `cat`, `tag`, `gasof`, and search scope with Graph.
- Click a repo → Timeline; hover → name/category/tag/badges.
- Show a clear fallback for missing WebGL or missing `atlas`.
- Keep the 2D Graph tab as the accessible fallback.

## Determinism

`graph.json` remains the hashed artifact. Positions are serialized floats with fixed
rounding, sorted. No timestamps. CI rebuilds and diffs `web/data`.
