# GRAIL web client

Zero-build static client. Vanilla HTML, CSS, and JavaScript only: no framework,
no CDN, no bundler, and no external network requests.

## Preview locally

From the repository root:

```sh
python3.14 -m http.server 8765 -d web
```

Then open <http://localhost:8765/> for the committed export in `web/data/`.

The mock fixture lives outside the published site at `tests/fixtures/webdata/`.
To preview it, copy it into the site root first:

```sh
cp -R tests/fixtures/webdata web/_testdata
# open http://localhost:8765/?data=_testdata/
```

If port 8765 is already in use, pick another port — the client does not care
about the port or path prefix.

## What the client does

- Fetches `manifest.json` from `data/` (or the `data` query parameter).
- Fetches the selected repo file as an `ArrayBuffer` and verifies its SHA-256
  against `manifest.repos[].sha256` with `crypto.subtle.digest` before parsing.
  A mismatch is a hard error and the JSON is never displayed.
- Resolves the as-of time against half-open anchor periods
  `[period_start_ts, period_end_ts)` and reports a clear empty state before the
  first period, at/after the horizon, or in a gap.
- Keeps `repo`, `res`, and `asof` in the URL via `history.replaceState`, while
  preserving any `data` parameter. On load, those params are restored.
- Shows a timeline of anchor settle marks, anchor details, signed
  colour-neutral deltas, and a collapsible/filterable commit list.

## URL parameters

| Param | Meaning | Example |
|---|---|---|
| `data` | Data directory prefix, trailing slash recommended | `data/` |
| `repo` | Repo slug from the manifest | `nexttext` |
| `res` | Resolution in seconds (a label such as `7d` is also accepted) | `604800` |
| `asof` | As-of time as ISO-8601 UTC or unix seconds | `2026-10-20T01:49:11Z` |

## Fixture notes

`tests/fixtures/webdata/` is generated from `build/grail.db` and `docs/nexttext-report.md`.
The two `7d` anchors use the DB's measured metrics directly. Other resolutions
use the same commit burst algorithm; intermediate snapshot metrics are
interpolated between the known 7d states so the timeline and delta views have
realistic values to exercise. The manifest's `sha256` and `bytes` match the
canonical repo-file bytes exactly.

## Files

- `index.html` — static shell and accessible controls.
- `app.js` — fetch, hash verification, state, rendering, URL state.
- `styles.css` — responsive dark/light styling; no external assets.
- `../tests/fixtures/webdata/` — mock manifest and repo export for local development only.
