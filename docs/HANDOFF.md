# Handoff protocol

One command:

```sh
make build
```

It runs the test suite, the crawl/export, and the read-only review. Logs go to
`build/test.log` and `build/run.log`; the review writes `build/review.json` and
prints the summary. It stops at the first failure and shows the tail of that log.

Then say **done**. The reviewer reads `build/review.json` first and only opens the
database or logs if something looks wrong.

## Full public corpus

```sh
make build-all
```

This uses `cohorts/all-public-2026-12-06.txt` (90 non-fork public repos), disables
the size cap, and runs 3 repo workers. Expect a much longer first run (multi-GB
clones); reruns reuse `build/cache`.

## Artifacts to leave in place

| Path | Why |
|---|---|
| `build/review.json` | one-file summary: counts, hashes, active edges, errors |
| `build/test.log` | test pass/skip/fail evidence |
| `build/run.log` | crawl output, skipped repos, failures |
| `build/grail.db` | source of truth for deeper queries |
| `web/data/` | exported manifest, graph, and per-repo JSON |
| `docs/repos/` | generated per-repo reports |

Do not delete `build/cache/`; it makes the next build fast.

## Granular commands (only if needed)

```sh
make test
make web
make review
```

## When a rebuild is required

Only when source, cohort, horizon, or aliases change. Documentation-only changes do
not require a new crawl.
