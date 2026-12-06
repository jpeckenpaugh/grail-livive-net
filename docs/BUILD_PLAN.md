# GRAIL v0.0.1 — Build Plan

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
