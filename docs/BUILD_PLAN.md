# GRAIL — Build Plan

Status: approved and executed 2026-12-06.

## Decisions

| Decision | Choice |
|---|---|
| Guinea pig | `github.com/jpeckenpaugh/nexttext` |
| Language | Python 3.14, stdlib only |
| Horizon | `2026-11-06T23:59:59Z` |
| Release | single final push, tag `v0.0.1` |
| Scope | single-repo vertical slice: primary index only |

`nexttext` was chosen because it is the first **original** repo (not a fork), small enough to hand-verify (49 commits, 79 files, ~1 MB), and shaped like the problem: one 380.7-day dormancy and two activity campaigns.

## Gates

| Phase | Work | Gate |
|---|---|---|
| 0. Bootstrap | Package skeleton, schema, CLI, Makefile, tests | `make test` runs; `grail-xkv8 init` (legacy/current: `python -m grail init`) creates a DB |
| 1. Ingest | Bare partial clone; commit walk; numstat | 49 commits; first `2025-09-29`, last `2026-10-20` |
| 2. Sessionize | Hysteresis; anchors; period sealing | 7d → 2 anchors; 2d → 3; 1d → 4; periods tile |
| 3. Metrics | Files/bytes/LOC/languages/tests/docs/deps | Metrics match `git ls-tree`; vendored/generated excluded |
| 4. Query | `state`, `timeline` | As-of boundaries resolve correctly |
| 5. Verify | Invariants; rebuild determinism | Corrupt DB fails; rebuild fingerprint matches |
| 6. Report | Generated markdown report | Regenerates from DB; tag and push |

## Acceptance criteria

1. Fresh clone → `make test` green.
2. `add` + `index --resolution 7d` → exactly 2 anchors with the expected SHAs.
3. Resolution curve 4 / 3 / 2 asserted.
4. `state --as-of 2026-01-01` returns the 2025-09-29 settled SHA.
5. `verify` passes; a corrupted period fails it.
6. Rebuild is logically identical (fingerprint excludes wall-clock and row ids).
7. `docs/nexttext-report.md` is generated, not hand-written.
8. `v0.0.1` tagged and pushed.

## Non-goals

Cross-repo edges, centrality/ranking, multi-repo discovery, surfaces, web UI.

## Risks

- API rate limits → local bare partial clone, not REST history walks.
- Timestamp ambiguity → order by `committer_ts` (UTC); `author_ts` retained.
- Fork contamination → `repo.is_fork` field reserves the case; `nexttext` is safe.
- Metric drift → `meta.tool_version` + rebuildable metrics.
- Nondeterminism → logical fingerprint over natural keys.

## v0.0.3 — 10-repo cohort (2026-12-06)

- Cohort: first 10 public, non-fork repos by creation under `jpeckenpaugh`.
- Size cap: 100 MB (skips lumentera, aom, rigd-livive-net).
- Network: one GitHub API request; one full clone per repo; no refetch per resolution.
- Determinism: metric cache keyed by (repo, anchor SHA); export excludes wall-clock.
- Gate: verify OK, `web/data` stable across a clean rebuild, client switches repos.

## v0.0.4 — 26-repo ecosystem cohort (2026-12-06)

Status: shipped 2026-12-06.

| Decision | Choice |
|---|---|
| Cohort | `cohorts/ecosystem-2026-12-06.txt` (26 ordered repo URLs) |
| Horizon | `2026-12-06T23:59:59Z` |
| Resolutions | 1h, 1d, 2d, 7d, 30d, 90d |
| Edges | extracted at the latest 7d anchor (horizon state) |
| Surfaces | timeline, constellation, graph |
| Release | `v0.0.4` |

Gates:

1. Cohort file is authoritative: `--cohort-file` preserves order and de-duplicates;
   the API cohort remains the fallback when no file is given.
2. Size cap (`--max-size-kb`, default 100,000 KB, `0` disables) is applied before
   cloning; skipped entries are printed in the crawl summary.
3. One clone per repo and a per-(repo, SHA) metric cache; no refetch per resolution.
4. Per-repo failure isolation: one failed repo does not sink the cohort and the run
   is marked `partial`.
5. `edges.build_all(conn, cache, 604800)` runs after indexing and before `verify`;
   internal and external own-repo edge counts are printed.
6. `make web` writes `web/data` (manifest, `graph.json`, per-repo files),
   `docs/repos/`, and `docs/nexttext-report.md`.
7. CI runs `make test`, `make web`, and
   `git diff --exit-code -- web/data docs/repos docs/nexttext-report.md`.

Result: 26 repos, 1,183 commits, 470 anchors, 357 raw edges (6 submodule, 74
catalog, 87 link, 188 mention, 2 external), 3 components, 2 orphans. Default Graph
view: 26 repos, 57 edges. Export: 1.7 MB, schema 2.

## v0.0.5 — temporal edges and cache-preserving builds

Status: shipped 2026-12-06.

| Decision | Choice |
|---|---|
| Edges | extracted at **every** 7d anchor, not only the horizon state |
| Edge shape | presence span: `first_seen`/`last_seen`/`occurrences` (D017) |
| Aliases | `cohorts/aliases.txt` `alias target` map (D018) |
| Graph UI | as-of filter and compare between two timestamps |
| Build cache | `make web` removes only the DB; clones survive (D019) |
| CI cache | `actions/cache@v4` over `build/cache`, keyed on cohort inputs |
| Export | `export_schema: 3`, `docs/EXPORT_CONTRACT_V3.md` |
| Release | `v0.0.5` |

Gates:

1. `edges.build_all(conn, cache, 604800)` walks every 7d anchor and writes one edge
   row per (source, target, type, path) with a min/max presence span and an
   occurrence count; a re-seen edge extends its span, it does not duplicate.
2. `graph.json` carries `export_schema: 3` and a `window` whose bounds contain every
   edge span; per-repo `references`/`referenced_by` entries carry the same span
   fields. An edge is active at `T` when `first_seen_ts <= T` and either `open` is
   true or `T <= last_seen_ts`.
3. `cohorts/aliases.txt` resolves short names before falling back to the
   `<alias>-livive-net` convention; aliases only resolve existing references and
   never create edges, and self references are still dropped.
4. The Graph view filters edges by as-of time and diffs two timestamps using spans;
   degrees remain computed at the latest anchor.
5. `make web` deletes only `build/grail.db`; `build/cache/*.git` survives and a
   second run reuses the clones. `make clean` is still a full wipe.
6. CI (`ci.yml` and `pages.yml`) restores `build/cache` with `actions/cache@v4`
   before `make web`; the DB and `web/data` are never cached.
7. The export stays deterministic (`manifest.graph.sha256` covers `graph.json`) and
   CI still runs `git diff --exit-code -- web/data docs/repos docs/nexttext-report.md`.

Result: 26 repos, 1,183 commits, 470 anchors, 750 edge occurrences -> 355 spans
(354 open), 57 active edges at the horizon, 18 active at 2026-11-06, `+39` added
between the two. 2 orphans, 3 components at the horizon; 13 components at the
earlier date. Export: schema 3.


## v0.1.0 — full public corpus with parallel shards (2026-12-06)

Status: shipped 2026-12-06.

| Decision | Choice |
|---|---|
| Cohort | `cohorts/all-public-2026-12-06.txt` (90 non-fork public URLs) |
| Indexed repos | 89 (one empty repo skipped) |
| Forks | excluded (`dwarf`, `tiny-rs-livive-net`, `arm-js`) |
| Size cap | none (`MAX_SIZE_KB=0`); giants use full clones |
| Parallelism | `--jobs 3`, one SQLite shard per repo, deterministic merge |
| Default build | `make build` = full corpus; `make build-cohort` = 26-repo loop |
| Release | `v0.1.0` |

Gates:

1. A 10-repo run with `--jobs 1` and `--jobs 3` produces byte-identical exports and
   the same logical fingerprint.
2. Shards are merged in `(created_ts, url)` order; worker completion order cannot
   affect output.
3. Empty repositories are skipped, not failures; a single bad repo does not sink the
   cohort.
4. `make build` runs tests, the full crawl/export, and `make review`.
5. CI and Pages use the same full defaults.

Result: 89 repos, 2,684 commits, 1,262 anchors, 862 edge occurrences -> 458 spans
(457 open). Default Graph at horizon: 210 active edges; 84 at 2026-11-06. Export is
4.5 MB, schema 3.

## v0.2.0 — categories, tags, and Browse (2026-12-06)

Status: shipped 2026-12-06.

| Decision | Choice |
|---|---|
| Taxonomy | independent 8-category / 30-tag scheme (`cohorts/taxonomy.json`) |
| Categories | one primary, optional secondaries; current/editorial |
| Tags | deterministic rules over every 7d anchor; temporal spans |
| Coverage | 86/89 categorized, 3 uncategorized, 39 multi-assignment, 684 tag spans |
| Export | `export_schema: 4` (`docs/EXPORT_CONTRACT_V4.md`) |
| Client | Browse tab, category/tag scopes, chips, graph filters |
| Release | `v0.2.0` |

Gates:

1. `cohorts/taxonomy.json` covers every repo (explicit uncategorized allowed).
2. Tag rules are deterministic and evidence-based; no livive taxonomy inheritance.
3. Tag spans have first/last/occurrences/open semantics.
4. Export v4 carries repo categories/tags, manifest taxonomy, and graph node facets.
5. Browse defaults correctly, scopes the views, and preserves `cat`/`tag` in URLs.
6. `make build` remains the full-corpus one-command handoff.

## v0.3.0 — Search and Architecture (2026-12-06)

Status: shipped.

| Decision | Choice |
|---|---|
| Search | build-time `web/data/search.json`, client-side substring index |
| Architecture | `arch-0.1.0` snapshots/anchors/diffs for `ch`, exported to `web/data/arch/ch` |
| Reachability | nodes marked `reachable` and `deployed`; backend present but not live |
| Client | Search in header, Architecture tab with layered SVG and diffs |
| Tests | 144 |

Gates:

1. Search index has one entry per repo, sorted, with category/tag slugs.
2. Architecture export is deterministic; reused anchors point to reused snapshots.
3. At latest `ch`, backend is reachable but not deployed; static POC providers are deployed.
4. Architecture tab hides for repos without an index; v1–v4 compatibility preserved.
5. `make web` regenerates arch + search; CI diff covers `web/data`.

## v0.4.0 — deterministic 3D Atlas (2026-12-06)

Status: shipped.

| Decision | Choice |
|---|---|
| Layout | `atlas-1`, build-time deterministic, stored in `graph.json` |
| Visual | translucent category spheres, repo points, edges, Three.js |
| Client | lazy-loaded Atlas tab; 2D Graph fallback |
| Vendor | Three.js 0.170.0 + OrbitControls, local only |
| Tests | 159 |

Gates:

1. Layout is byte-identical across rebuilds; coordinates rounded to 6 decimals.
2. 89/89 nodes have positions; 8 category spheres plus uncategorized.
3. Atlas shares `cat`, `tag`, `gasof`, search scope with Graph.
4. Missing WebGL/atlas falls back to Graph with a clear message.
5. `make web` regenerates atlas in `web/data/graph.json`; CI diff covers it.
