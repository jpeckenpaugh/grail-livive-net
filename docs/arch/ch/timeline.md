# jpeckenpaugh/ch architecture timeline

Range `66dc61a` → `fb3f682`, 27 commits evaluated, 13 anchor snapshots, 1 attribute-only change(s), 13 skipped commit(s).

Soft threshold: `0.35`. Extractor: `arch-0.1.0`.

## Anchors

| # | Commit | Date | Kind | Hard | Soft | Nodes | Edges | Reused from | Subject |
|---|---|---|---|---|---:|---:|---:|---|---|
| A0 | `66dc61a` | 2026-09-06 | root | — | — | 40 | 51 | — | POC |
| A1 | `46d6ce9` | 2026-09-06 | reused | H2 | — | 40 | 51 | 66dc61a | docs: gate browser POC behavioral contract and staged workflow |
| A2 | `644bb52` | 2026-09-06 | hard | H10, H7 | — | 49 | 65 | — | feat: gate isolated SQLite worker and OPFS persistence probe |
| A3 | `272690a` | 2026-09-06 | hard | H7, H9 | — | 54 | 76 | — | feat: gate canonical seed and browser-only Company Hub read UI |
| A4 | `df32424` | 2026-09-06 | hard | H9 | — | 56 | 81 | — | feat: gate validated portable workspace import export and reset |
| A5 | `d5f9bfd` | 2026-09-06 | hard | H4 | — | 62 | 88 | — | github workflow |
| A6 | `a4d0a6c` | 2026-09-06 | reused | H4 | — | 62 | 88 | d5f9bfd | Add GitHub Actions workflow for deploying pages |
| A7 | `2bdb210` | 2026-09-06 | hard | H10, H5, H6, H9 | — | 67 | 95 | — | Add browser-local Gemma news ranking benchmark |
| A8 | `f837b0b` | 2026-09-07 | hard | H5 | — | 68 | 96 | — | Add live GDELT news ranking workflow |
| A9 | `272bc29` | 2026-09-07 | hard | H10 | — | 69 | 98 | — | Use JSONP for browser GDELT searches |
| A10 | `9710fdf` | 2026-09-07 | hard | H5 | — | 70 | 100 | — | Integrate Currents news ranking workflow |
| A11 | `01dd113` | 2026-09-07 | hard | H5 | — | 72 | 102 | — | Add Wikipedia company info finder |
| A12 | `fb3f682` | 2026-10-18 | reused | H4 | — | 72 | 102 | 01dd113 | Add Electric Indigo Web Apps category LV favicon.ico |

## Reasons

### A0 `66dc61a` — POC

- `root`: initial commit evaluated as the baseline.

### A1 `46d6ce9` — docs: gate browser POC behavioral contract and staged workflow

- `H2` (1 evidence row(s))
  - `poc-browser/: new top-level runtime root`
- reused `66dc61a`; graph `sha256:d71d6880482a8b51e9d24f7f7903c6529c60bd202492ab663fa3a6c0234ca9d7`
- note: hard trigger but architecture-content fingerprint unchanged

### A2 `644bb52` — feat: gate isolated SQLite worker and OPFS persistence probe

- `H10` (4 evidence row(s))
  - `poc-browser/js/db/seed.js: new runtime primitive wasm`
  - `poc-browser/js/db/worker.js: new runtime primitive wasm`
  - `poc-browser/serve.py: new runtime primitive wasm`
  - `poc-browser/vendor/sql.js/sql-wasm.wasm: new runtime primitive wasm`
- `H7` (5 evidence row(s))
  - `poc-browser/js/db/client.js: new new Worker`
  - `poc-browser/js/db/persistence.js: new OPFS`
  - `poc-browser/js/db/seed.js: new sql.js database`
  - `poc-browser/js/db/worker.js: new sql.js database`
  - `poc-browser/probe.html: new OPFS`

### A3 `272690a` — feat: gate canonical seed and browser-only Company Hub read UI

- `H7` (1 evidence row(s))
  - `poc-browser/data/seed.db: new persistent store artifact`
- `H9` (6 evidence row(s))
  - `poc-browser/index.html: entrypoint added module js/app.js`
  - `poc-browser/index.html: entrypoint added module-import poc-browser/js/app.js ./db/client.js`
  - `poc-browser/index.html: entrypoint added module-import poc-browser/js/app.js ./form.js`
  - `poc-browser/index.html: entrypoint added module-import poc-browser/js/app.js ./industries.js`
  - `poc-browser/index.html: entrypoint added module-import poc-browser/js/app.js ./list.js`
  - `poc-browser/index.html: entrypoint added module-import poc-browser/js/app.js ./profile.js`

### A4 `df32424` — feat: gate validated portable workspace import export and reset

- `H9` (1 evidence row(s))
  - `poc-browser/index.html: entrypoint added module-import poc-browser/js/app.js ./workspace.js`

### A5 `d5f9bfd` — github workflow

- `H4` (1 evidence row(s))
  - `.github/workflows/pages.yml: deploy config A`

### A6 `a4d0a6c` — Add GitHub Actions workflow for deploying pages

- `H4` (1 evidence row(s))
  - `.github/workflows/deploy-pages.yml: deploy config A`
- reused `d5f9bfd`; graph `sha256:e3c0f29766c69d0c28759247affd1f9962df26388484c5e16ef7b8397efc989f`

### A7 `2bdb210` — Add browser-local Gemma news ranking benchmark

- `H10` (1 evidence row(s))
  - `poc-browser/js/news-ranking/model/gemma.js: new runtime primitive webgpu`
- `H5` (1 evidence row(s))
  - `poc-browser/js/news-ranking/model/gemma.js: new external host cdn.jsdelivr.net`
- `H6` (1 evidence row(s))
  - `poc-browser/js/news-ranking/model/gemma.js: new model identifier onnx-community/gemma-4-E2B-it-ONNX`
- `H9` (1 evidence row(s))
  - `poc-browser/index.html: entrypoint added module-import poc-browser/js/app.js ./news-ranking/ui.js`

### A8 `f837b0b` — Add live GDELT news ranking workflow

- `H5` (1 evidence row(s))
  - `poc-browser/js/news-ranking/gdelt.js: new external host api.gdeltproject.org`

### A9 `272bc29` — Use JSONP for browser GDELT searches

- `H10` (1 evidence row(s))
  - `poc-browser/js/news-ranking/gdelt.js: new runtime primitive jsonp`

### A10 `9710fdf` — Integrate Currents news ranking workflow

- `H5` (1 evidence row(s))
  - `poc-browser/js/news-ranking/currents.js: new external host api.currentsapi.services`

### A11 `01dd113` — Add Wikipedia company info finder

- `H5` (1 evidence row(s))
  - `poc-browser/js/company-info/wikipedia.js: new external host en.wikipedia.org`

### A12 `fb3f682` — Add Electric Indigo Web Apps category LV favicon.ico

- `H4` (1 evidence row(s))
  - `.github/workflows/deploy-pages.yml: deploy config M`
- reused `01dd113`; graph `sha256:73b35090b8576ab86e217b42a5cf68524e181b0b0d530be2c4d3030b50bf0e49`

## Attribute-only changes (not anchors)

| Commit | Date | Change | From | To | Reused graph | Subject |
|---|---|---|---|---|---|---|
| `32d9482` | 2026-09-06 | `provider/transformers-js` | `3.8.0` | `4.2.0` | `2bdb210` | Use Gemma 4 compatible browser runtime |

## Skipped commits

| Commit | Date | Kind | Soft | Reused from | Subject |
|---|---|---|---:|---|---|
| `ac3a885` | 2026-09-06 | deferred | 0.043 | `272690a` | feat: gate browser domain writes and measured OPFS saves |
| `374a31a` | 2026-09-06 | deferred | 0.251 | `df32424` | test: gate complete browser workspace lifecycle and document results |
| `dd80a27` | 2026-09-06 | deferred | 0.253 | `2bdb210` | Show live Gemma loading diagnostics |
| `4712764` | 2026-09-06 | deferred | 0.170 | `2bdb210` | Capture Gemma responses and enforce ranking prompt |
| `2cc6eb5` | 2026-09-06 | deferred | 0.170 | `2bdb210` | poc concept |
| `ca2dcce` | 2026-09-07 | deferred | 0.251 | `272bc29` | Throttle and cache GDELT news searches |
| `2ac5da1` | 2026-09-07 | deferred | 0.128 | `272bc29` | Add news source picker and overlays |
| `456622f` | 2026-09-07 | deferred | 0.130 | `9710fdf` | Split news screening and ranking |
| `03f5091` | 2026-09-07 | deferred | 0.252 | `01dd113` | Add company info extraction diagnostics |
| `60adb3c` | 2026-09-07 | deferred | 0.252 | `01dd113` | Add website lookup to company finder |
| `630c5c4` | 2026-09-07 | deferred | 0.254 | `01dd113` | Expand company info extraction output |
| `6dc8c5f` | 2026-09-07 | deferred | 0.192 | `01dd113` | Allow partial news rankings |
| `71c463c` | 2026-10-18 | deferred | 0.192 | `01dd113` | Add standardized ~30.5s 720p demo video, 6 gallery stills, and card thumbnail |

## Notes

- Anchor numbers are sequential detector output, not fixed labels from any prose case study. Use the commit column, not `A<n>`, to cross-reference.
- A hard trigger always records a snapshot. If the architecture-content fingerprint or structural graph is unchanged, the payload is adopted and `reused_from` names the earlier anchor.
- Provider version-only changes are recorded in the attribute table above and never create a new anchor.
- A snapshot beyond a minimal provider/runtime set is still a legitimate hard-trigger anchor (`H3`/`H4`/`H7`/`H9`/`H10`); suppressing it would make the deployment, store, or primitive change unrecorded.
