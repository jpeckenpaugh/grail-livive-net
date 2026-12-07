# Handoff protocol

The heavy work is the crawl. Run it yourself, then hand back the artifacts; the
reviewer reads one small JSON file instead of re-running the pipeline.

## Run

```sh
mkdir -p build
make test > build/test.log 2>&1; echo "test exit=$?"
make web  > build/run.log  2>&1; echo "web exit=$?"
make review
```

- `make web` removes only `build/grail.db`; `build/cache/*.git` is reused.
- `make review` is read-only: it checks invariants, manifest/graph hashes, span
  counts, active-edge counts, and whether the committed export is current.
- It writes `build/review.json` and prints a compact summary.

## Hand back

Say "done" and leave these in place:

| Path | Why |
|---|---|
| `build/review.json` | one-file summary: counts, hashes, active edges, errors |
| `build/run.log` | crawl output, including skipped repos and failure lines |
| `build/test.log` | test pass/skip/fail evidence |
| `build/grail.db` | source of truth for any deeper query |
| `web/data/` | exported manifest, graph, and per-repo JSON |
| `docs/repos/` | generated per-repo reports |

Do not delete `build/cache/`; it is what makes the next run fast.

## Reviewer behavior

1. Read `build/review.json`.
2. If `errors` is empty and the key counts look right, inspect only the artifacts
   needed for the question.
3. If something is off, query `build/grail.db` and the logs rather than rebuilding.
4. Only re-run the crawl when source, cohort, horizon, or aliases changed.
