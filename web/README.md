# GRAIL web client

Zero-build static client. Vanilla HTML, CSS, and JavaScript only: no framework,
no CDN, no bundler, and no external network requests.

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
- Keeps `view`, `repo`, `res`, `asof`, `gasof`, `gcompare`, `cat`, and `tag` in
  the URL via `history.replaceState`, while preserving any `data` parameter. On
  load, those params are restored and checked against the taxonomy.
- Shows a timeline of anchor settle marks, anchor details, signed
  colour-neutral deltas, reference panels with v3 spans, and a
  collapsible/filterable commit list.
- When taxonomy is present, defaults to Browse; otherwise it keeps the previous
  Timeline default and hides Browse.

## Views

| View | What it shows |
|---|---|
| `browse` | Category tiles with unique-repo counts, an explicit Uncategorized bucket, tag chips grouped by facet, and a scoped repository list. Select a repository to open it in Timeline. |
| `timeline` | One repository, with taxonomy chips in the repo panel, anchor detail, deltas, references, and commits. |
| `constellation` | Every repository (or the current Browse scope) on one shared time axis. Lanes are ordered by `repo.created_ts`; marks are anchors at the selected resolution; dormancy appears as gaps. Select a lane to open that repo in Timeline. |
| `graph` | Cross-repository references from `graph.json`, loaded lazily and verified against `manifest.graph.sha256`. Circular layout, curved chords, component colours, and unresolved targets. Hover/focus highlights incident edges; select a node to open the source repository in Timeline. |

Browse is hidden when the manifest has no `taxonomy` object. The Graph tab is
hidden when the manifest has `export_schema: 1` or no `graph` object. Reference
panels show empty lists for v1 repository files.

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
| `view` | Active view | `browse`, `timeline`, `constellation`, or `graph` |
| `repo` | Repo slug from the manifest | `hub-repo` |
| `res` | Resolution in seconds (a label such as `7d` is also accepted) | `604800` |
| `asof` | Timeline as-of time as ISO-8601 UTC or unix seconds | `2026-10-20T01:49:11Z` |
| `gasof` | Graph as-of time as ISO-8601 UTC or unix seconds | `2026-12-07T05:19:59Z` |
| `gcompare` | Optional Graph comparison time (same formats) | `2026-11-20T00:00:00Z` |
| `cat` | Browse category scope: a taxonomy slug or `uncategorized` | `games` |
| `tag` | Browse tag scope: a taxonomy tag slug | `wasm` |

`?cat=games&tag=wasm` selects the intersection and survives reload. Invalid or
unknown scope values are ignored after the manifest loads. The default view is
`browse` when the manifest contains taxonomy, otherwise `timeline`.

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
Every repo and graph node has v4 category/tag slugs; repo files also carry tag
spans. `manifest.json` contains the SHA-256 and byte count of every repo file and
of `graph.json`, computed over the exact canonical bytes.

## Files

- `index.html` — static shell, tabs, and accessible controls.
- `app.js` — fetch, hash verification, state, rendering, URL state.
- `styles.css` — responsive dark/light styling; no external assets.
- `tests/fixtures/webdata/` — mock v4 manifest, repo files, and graph for local
  development only (copy to `web/_testdata/` for preview).
