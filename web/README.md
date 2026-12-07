# GRAIL web client

Zero-build static client. Vanilla HTML, CSS, and JavaScript only: no framework,
no CDN, no bundler, and no external network requests.

## Preview locally

From the repository root:

```sh
python3.14 -m http.server 8765 -d web
```

Then open <http://localhost:8765/> for the committed export in `web/data/`.

The v2 mock fixture lives at `tests/fixtures/webdata/`. It is intentionally outside the
published export path. To preview it, copy it into the site root first:

```sh
cp -R tests/fixtures/webdata web/_testdata
# open http://localhost:8765/?data=_testdata/&view=constellation
```

The `web/_testdata/` directory is ignored by git. Re-copy it after changing the
mock. If port 8765 is already in use, pick another port; the client does not care
about the port or path prefix.

## What the client does

- Fetches `manifest.json` from `data/` (or the `data` query parameter).
- Fetches the selected repo file as an `ArrayBuffer` and verifies its SHA-256
  against `manifest.repos[].sha256` with `crypto.subtle.digest` before parsing.
  A mismatch is a hard error and the JSON is never displayed. Verified repo
  files are cached in memory so the Constellation view does not refetch them.
- Resolves the as-of time against half-open anchor periods
  `[period_start_ts, period_end_ts)` and reports a clear empty state before the
  first period, at/after the horizon, or in a gap.
- Keeps `view`, `repo`, `res`, and `asof` in the URL via `history.replaceState`,
  while preserving any `data` parameter. On load, those params are restored.
- Shows a timeline of anchor settle marks, anchor details, signed
  colour-neutral deltas, reference panels, and a collapsible/filterable commit
  list.

## Views

| View | What it shows |
|---|---|
| `timeline` | One repository, with anchor detail, deltas, references, and commits. |
| `constellation` | Every repository on one shared time axis. Lanes are ordered by `repo.created_ts`; marks are anchors at the selected resolution; dormancy appears as gaps. Select a lane to open that repo in Timeline. |
| `graph` | Cross-repository references from `graph.json`, loaded lazily and verified against `manifest.graph.sha256`. Circular layout, curved chords, component colours, and unresolved targets. Hover/focus highlights incident edges; select a node to open the source repository in Timeline. |

The Graph tab is hidden when the manifest has `export_schema: 1` or no `graph`
object. Reference panels show empty lists for v1 repository files.

### Graph filters

The Graph panel has two client-side filters. They only affect rendering; the
verified `graph.json` is never modified.

| Control | Default | Effect |
|---|---|---|
| `Show unresolved targets` | unchecked | When off, only edges whose target is a catalog repository (`to_in_catalog !== false` and `to_slug` is in `nodes`) are kept. Unresolved external nodes are not rendered. |
| `Hide mention edges` | checked | When on, edges with `type: "mention"` are omitted. |

Filtered edges drive node degrees, component colours, and the Graph stats line.

## URL parameters

| Param | Meaning | Example |
|---|---|---|
| `data` | Data directory prefix, trailing slash recommended | `data/` |
| `view` | Active view | `timeline`, `constellation`, or `graph` |
| `repo` | Repo slug from the manifest | `hub-repo` |
| `res` | Resolution in seconds (a label such as `7d` is also accepted) | `604800` |
| `asof` | As-of time as ISO-8601 UTC or unix seconds | `2026-10-20T01:49:11Z` |

## Fixture notes

`tests/fixtures/webdata/` is a hand-authored v2 fixture with four repositories, two
resolutions per repository (`7d` and `30d`), deliberately omitted anchor periods
to show dormancy, and a `graph.json` containing a hub, submodule edges, catalog
edges, one unresolved external target, and one orphan. `manifest.json` contains
the SHA-256 and byte count of every repo file and of `graph.json`, computed over
the exact canonical bytes.

## Files

- `index.html` — static shell, tabs, and accessible controls.
- `app.js` — fetch, hash verification, state, rendering, URL state.
- `styles.css` — responsive dark/light styling; no external assets.
- `testdata/` — mock v2 manifest, repo files, and graph for local development only.
