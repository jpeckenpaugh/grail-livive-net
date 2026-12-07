# GRAIL web client

Zero-build static client. Vanilla HTML, CSS, and JavaScript only: no framework,
no CDN, no bundler, and no external network requests. Three.js is vendored under
`vendor/three/` and loaded lazily by the Atlas view through an import map.

## Preview locally

From the repository root:

```sh
python3.14 -m http.server 8765 -d web
```

Then open <http://localhost:8765/> for the committed export in `web/data/`.

The v4 mock fixture lives at `tests/fixtures/webdata/`. It is intentionally outside the
published export path. To preview it, copy it into the site root first:

```sh
cp -R tests/fixtures/webdata web/_testdata
# open http://localhost:8765/?data=_testdata/
# or a scoped Browse view: http://localhost:8765/?data=_testdata/&view=browse&cat=games&tag=wasm
```

The `web/_testdata/` directory is ignored by git. Re-copy it after changing the
mock. If port 8765 is already in use, pick another port; the client does not care
about the port or path prefix.

## What the client does

- Fetches `manifest.json` from `data/` (or the `data` query parameter).
- Fetches the selected repo file as an `ArrayBuffer` and verifies its SHA-256
  against `manifest.repos[].sha256` with `crypto.subtle.digest` before parsing.
  A mismatch is a hard error and the JSON is never displayed. Verified repo
  files are cached in memory so Browse, Constellation, and Timeline do not
  refetch them.
- Builds the Browse index from `graph.json` node facets when a graph is present,
  or from verified repo files when it is not. `graph.json` is verified against
  `manifest.graph.sha256` before parsing.
- Resolves the as-of time against half-open anchor periods
  `[period_start_ts, period_end_ts)` and reports a clear empty state before the
  first period, at/after the horizon, or in a gap.
- Keeps `view`, `repo`, `res`, `asof`, `gasof`, `gcompare`, `cat`, `tag`, and
  `combo` in the URL via `history.replaceState`, while preserving any `data`
  parameter. On load, those params are restored and checked against the taxonomy.
- Shows a timeline of anchor settle marks, anchor details, signed
  colour-neutral deltas, reference panels with v3 spans, and a
  collapsible/filterable commit list.
- When taxonomy is present, defaults to Browse; otherwise it keeps the previous
  Timeline default and hides Browse.
- Loads `search.json` once after the manifest for the header search. The search
  input is hidden when the file is absent, so older exports keep working.
- Loads `arch/<slug>/index.json` for the selected repository. The Architecture
  tab is hidden unless that index exists. If a manifest entry supplies an
  index SHA-256 (under `manifest.arch[slug]`, `manifest.arch.repos[slug]`, or a
  repo entry's `arch` object), the index bytes are verified before parsing.

## Views

| View | What it shows |
|---|---|
| `browse` | Category tiles with unique-repo counts, an explicit Uncategorized bucket, tag chips grouped by facet, and a scoped repository list. Select a repository to open it in Timeline. |
| `timeline` | One repository, with taxonomy chips in the repo panel, anchor detail, deltas, references, and commits. |
| `architecture` | One repository's architecture anchors, layered snapshot graph, reachable/deployed badges, and a diff against the previous anchor. Visible only when `arch/<slug>/index.json` exists. |
| `constellation` | Every repository (or the current Browse scope) on one shared time axis. Lanes are ordered by `repo.created_ts`; marks are anchors at the selected resolution; dormancy appears as gaps. Select a lane to open that repo in Timeline. |
| `graph` | Cross-repository references from `graph.json`, loaded lazily and verified against `manifest.graph.sha256`. Circular layout, curved chords, component colours, and unresolved targets. Hover/focus highlights incident edges; select a node to open the source repository in Timeline. |
| `atlas` | Three-dimensional `atlas-1` layout from `graph.json`. Translucent category spheres, category-coloured repo points sized by in-degree, glow for multi-category/live repos, and active reference edges at the same as-of time and filters as Graph. Below the stage, an exact category-intersection (UpSet-style) panel counts repositories by their full category set. Hover shows name/category/tags; select opens Timeline. Visible only when `graph.json` contains an `atlas` block. |

Browse is hidden when the manifest has no `taxonomy` object. The Graph and Atlas
tabs are hidden when the manifest has `export_schema: 1` or no `graph` object;
Atlas is additionally hidden unless the verified graph has an `atlas` block. The
Architecture tab is hidden when the selected repository has no architecture
index. Reference panels show empty lists for v1 repository files.

### Global search

The header search loads `search.json` once after the manifest. It does a
case-insensitive substring match over each entry's repository name, slug,
category slugs and labels, and tag slugs and labels. Rows show the repository
name, primary category, up to three tags, and an **Architecture** badge when
`has_arch` is true.

- Press `/` outside an editable field, or `Ctrl+K` / `Cmd+K`, to focus search.
- `Escape` closes the results; `↑` / `↓` move the active row; `Enter` opens it.
- Selecting a result opens that repository in Timeline and preserves the
  current `cat`, `tag`, `res`, and `asof` parameters. When the Atlas tab is
  active, selecting a result instead flies the Atlas camera to that repository
  without leaving the view.
- The current query is kept in the URL as `q`.
- If `search.json` is absent, the entire search block is hidden. Empty and
  no-match states are rendered inline.

### Architecture

`arch/<slug>/index.json` lists chronological anchors. Each anchor has a commit,
date, kind (`root`, `hard`, or `reused`), reasons, node/edge counts, and a graph
path. Reused anchors are labelled and share the earlier snapshot. Selecting an
anchor loads its snapshot and the diff against the previous anchor.

The snapshot is drawn as five SVG columns in layer order: `code`, `runtime`,
`data`, `provider`, `deployment`. Edges are curves; first-party nodes use a
solid accent border, third-party nodes use a dashed border, and unresolved
nodes/edges are more heavily dashed. `R` badges mark reachable nodes and `D`
badges mark deployed nodes. Hovering or focusing a node shows its key, role,
party, status, reachability source, and attributes. Layer buttons filter the
rendered nodes and edges without refetching.

The diff panel reports nodes added/removed/changed, edges added/removed, and
providers added/removed from `diffs/<a>-<b>.json`. Root anchors have no diff;
reused anchors with an identical graph show a “No structural change” state.
The selected anchor is kept in the URL as `archsha`.

### Browse scope and counts

Category tiles count distinct repositories assigned to that category, including
secondary assignments. The summary line reports unique repositories, total
category assignments, the Uncategorized count, and the number of multi-category
repositories. The Uncategorized bucket is always shown, even when empty.

The tag chips count distinct repositories carrying each tag (within the active
category scope) and are grouped by the taxonomy facet (`artifact`, `platform`,
`technique`). Selecting a category
and/or a tag narrows the repository list with AND semantics; selecting the same
tile or chip again clears it. Browse scope also filters the Timeline repository
picker and Constellation lanes. If the currently selected Timeline repository
is outside the scope, it stays selected and is labelled “outside current
filter” rather than disappearing.

Repo detail (Timeline) shows the primary and secondary category chips and tag
chips. Tag chips include the observed span as `seen … → … · N occurrences ·
open` when the v4 fields are present. Category and tag chips link back to a
matching Browse scope.

### Graph as-of and comparison

`graph.json` v3 edges carry `first_seen_ts` / `last_seen_ts` spans. The Graph
panel has an **As of** date/time input (defaults to the export horizon). An edge
is drawn when `first_seen_ts <= T <= last_seen_ts`. Node in/out degrees,
component colours and ids, orphans, and the stats line are all recomputed from
the active span set at `T`, after the filters below are applied. Edges from v2
exports without span fields are treated as active at every date.

The optional **Compare to** input adds a second date. The summary line reports
the two active sets and their set difference. In the summary, **A** is the
comparison date and **B** is the as-of date:

- **Added (B−A)** edges are active at B but not at A. They are drawn dashed in
  the "added" colour.
- **Removed (A−B)** edges are active at A but not at B. They are drawn as solid
  "removed" lines and are ghosted for comparison; they do not contribute to the
  as-of degrees, components, or orphan count.

If the comparison date is later than the as-of date, the same set definitions
still apply.

### Graph filters

The Graph panel has client-side category, tag, and edge filters. They only
affect rendering; the verified `graph.json` is never modified. They compose
with the as-of and comparison dates.

| Control | Default | Effect |
|---|---|---|
| `Category` | all | When set, only catalog nodes whose `categories` array contains that slug are visible. `Uncategorized` matches nodes with an empty array. |
| `Tag` | all | When set, only catalog nodes whose `tags` array contains that slug are visible. |
| `Show unresolved targets` | unchecked | When off, only edges whose target is a visible catalog repository (`to_in_catalog !== false` and `to_slug` is in the visible nodes) are kept. Unresolved external nodes are not rendered. |
| `Hide mention edges` | checked | When on, edges with `type: "mention"` are omitted. |

Category and tag choices are the same `cat` / `tag` URL scope used by Browse.
Filtered edges drive node degrees, component colours, comparison counts, and the
Graph stats line. The stats line reports “N of M repositories” when a filter is
active, and an empty state explains when nothing matches.

### Atlas

The Atlas tab renders the deterministic build-time layout stored in
`graph.json.atlas` and `nodes[].position`. It is loaded lazily: opening the tab
dynamically imports `atlas.js`, which in turn imports the locally vendored
Three.js and OrbitControls modules through the import map in `index.html`. No
Three.js bytes are requested on the initial page load, and no CDN is used.

- Each entry in `atlas.categories` becomes a translucent sphere at its `center`
  with its `radius`; the optional `uncategorized` sphere is drawn too.
- Repo points use `nodes[].position`. Colour follows `primary_category`, size
  follows in-degree, and a glow marks multi-category or live/deployed repos.
- Edges use the same filtered, as-of graph as the Graph tab: category/tag scope,
  `gasof`, unresolved-target visibility, and mention hiding all apply.
  Submodule/catalog edges are strong; link/mention edges are weak. Edges that
  stay within one category are drawn at low opacity, while cross-category edges
  are stronger. Unresolved targets are dashed.
- **Camera preset** selects the overview or flies to any category sphere (plus
  Uncategorized). **Reset view** returns to the overview and clears the shared
  category/tag scope. OrbitControls keep working after a fly-to.
- **Explode** (0–100%) moves category spheres outward from the origin. Repo
  points follow the weighted centroid of their category memberships (primary
  category weighted higher); uncategorized repos move with the Uncategorized
  sphere and unresolved targets follow their anchor. Edges are repositioned
  live. Polylines keep their base positions, so the source graph is never
  mutated.
- **Show repo labels** reveals repository names while zoomed in. Labels for the
  hovered or selected repo always show; category labels are always visible.
  Labels behind the camera or beyond the label distance are hidden.
- **Cross-category only** hides intra-category edges. **Edge opacity** scales all
  edge opacities, and **Show edges** hides the edge layer entirely.
- OrbitControls provide drag-orbit, scroll-zoom, and pan. Hovering a point shows
  its name, categories, tags, degree, and badges; hovering a category sphere
  highlights it and dims unrelated spheres and points. Selecting a catalog repo
  opens it in Timeline; selecting a category sphere applies that category to the
  shared `cat` scope and focuses the sphere.
- Category, tag, as-of, and edge-filter changes rebuild points and edges without
  resetting the camera.
- Search results fly the camera to the matching node while Atlas is active.
- If `atlas` is absent, the tab is hidden and the Graph view remains the
  fallback. If WebGL is unavailable or the renderer cannot start, the Atlas panel
  shows a clear fallback with a button to open Graph.

### Exact category intersections (UpSet)

The Atlas tab includes an UpSet-style panel below the 3D stage. It is exact: it
groups `graph.nodes[]` by their full `categories` array, counts repositories per
combination, and sorts by count descending then by the category-slug tuple. Empty
category sets are ignored here; Uncategorized remains the separate Browse bucket.
The top 12 combinations are shown, with an aggregate **Other** row when needed.
Other is informational unless it represents a single combination.

- Bars are repository counts; the matrix dots mark category membership. Dot
  colours match the Atlas sphere colours, and category labels match Browse.
- Each combination is a keyboard-focusable button with a count and an accessible
  label listing its included categories. Selecting it applies an exact
  intersection filter: a node must contain **all** slugs in the combination.
- The filter composes with `cat`, `tag`, `gasof`, mention hiding, and unresolved
  target visibility. It applies to Atlas, Graph, and the Browse repository list.
- Selecting the active combination again clears it. An active combo pill shows
  its total and visible counts with a clear button.
- The URL keeps `combo` as sorted slugs joined by `+`, e.g.
  `?combo=games+web-apps`. All other parameters are preserved.
- If the active combo plus the other filters yields no visible repositories, the
  panel and graph show an explicit empty state instead of a blank chart.
- The panel explains that exact intersections are authoritative while the
  surrounding Atlas spheres are an approximate spatial layout.

## References and repo taxonomy

Repository files from v3 include `first_seen` / `last_seen` and `occurrences` on
each `references` and `referenced_by` entry. The Timeline reference panels show
the span and occurrence count below the evidence path, while keeping the type
badge and catalog link. Files from v2 render the previous badge/path layout
without a span line.

v4 files add `categories` and `tags`. The Timeline repo panel renders primary and
secondary category chips plus tag chips with spans. Files from v1–v3 have no
taxonomy fields; the panel is hidden and the rest of the client behaves as
before.

## URL parameters

| Param | Meaning | Example |
|---|---|---|
| `data` | Data directory prefix, trailing slash recommended | `data/` |
| `view` | Active view | `browse`, `timeline`, `architecture`, `constellation`, `graph`, or `atlas` |
| `repo` | Repo slug from the manifest | `hub-repo` |
| `res` | Resolution in seconds (a label such as `7d` is also accepted) | `604800` |
| `asof` | Timeline as-of time as ISO-8601 UTC or unix seconds | `2026-10-20T01:49:11Z` |
| `archsha` | Selected architecture anchor short SHA | `2222222` |
| `q` | Global search query | `wasm` |
| `gasof` | Graph as-of time as ISO-8601 UTC or unix seconds | `2026-12-07T05:19:59Z` |
| `gcompare` | Optional Graph comparison time (same formats) | `2026-11-20T00:00:00Z` |
| `cat` | Browse category scope: a taxonomy slug or `uncategorized` | `games` |
| `tag` | Browse tag scope: a taxonomy tag slug | `wasm` |
| `combo` | Exact category intersection: sorted category slugs joined by `+` | `games+web-apps` |

`?cat=games&tag=wasm` selects the intersection and survives reload. Invalid or
unknown scope values are ignored after the manifest loads. The default view is
`browse` when the manifest contains taxonomy, otherwise `timeline`. A deep link
to `view=architecture` for a repository without an index shows a clear empty
state and keeps the tab hidden.

## Fixture notes

`tests/fixtures/webdata/` is a hand-authored v4 fixture with four repositories,
two resolutions per repository (`7d` and `30d`), deliberately omitted anchor
periods to show dormancy, and a `graph.json` containing a hub, submodule edges,
catalog edges, one unresolved external target, and one orphan. Edges and
references carry `first_seen`/`last_seen`/`occurrences` spans. One catalog edge
ends before the horizon so comparison removals are visible, while later link and
mention edges start mid-window so comparison additions are visible.

The fixture taxonomy has four categories and eight tags. Its four repos produce
five category assignments (two multi-category repos) and one Uncategorized repo.
The exact-intersection panel therefore shows three combinations, each with one
repository: `dev-tools`, `dev-tools+infrastructure`, and `games+web-apps`.
Every repo and graph node has v4 category/tag slugs; repo files also carry tag
spans. `manifest.json` contains the SHA-256 and byte count of every repo file and
of `graph.json`, computed over the exact canonical bytes. The graph fixture also
contains an `atlas` block (`atlas-1`) with four sorted category spheres, an
uncategorized sphere, bounds, and rounded positions/primary categories for all
four repos.

The fixture also includes global search and architecture mocks:

- `search.json` — one entry per repo, with `has_arch: true` for `hub-repo`.
- `arch/hub-repo/index.json` — four anchors: a root anchor, two hard anchors,
  and one reused anchor that shares the third snapshot.
- `arch/hub-repo/snapshots/` — three snapshots with 9, 11, and 13 nodes. They
  include a reachable-but-not-deployed backend (`component/backend`), a deployed
  static component (`component/poc-browser` at the latest anchor), an unresolved
  dynamic provider, and a first/second/third-party mix across all five layers.
- `arch/hub-repo/diffs/` — a populated diff for each hard anchor and an empty
  diff for the reused anchor.

Architecture snapshots and diffs are relative to the repository's `arch/<slug>/`
directory. They are not listed in the manifest, so the client fetches them
directly; the optional manifest hash path is supported when present.

## Files

- `index.html` — static shell, tabs, search, and accessible controls; import map
  for the vendored Three.js modules.
- `app.js` — fetch, hash verification, state, search, architecture and graph
  rendering, Atlas orchestration, URL state.
- `atlas.js` — lazily imported Three.js/OrbitControls Atlas renderer with
  categories, points, edges, hover, camera fly-to, and fallbacks.
- `upset.js` — dependency-free exact-intersection helpers for the Atlas UpSet
  panel: grouping, sorting, top-12 + Other aggregation, and `combo` parsing.
- `styles.css` — responsive dark/light styling; no external assets.
- `vendor/three/` — vendored Three.js `0.170.0`, OrbitControls, and licence.
- `tests/fixtures/webdata/` — mock v4 manifest, repo files, graph (including
  atlas layout), search, and architecture data for local development only (copy
  to `web/_testdata/` for preview).
