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
| 0. Bootstrap | Package skeleton, schema, CLI, Makefile, tests | `make test` runs; `grail init` creates a DB |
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

