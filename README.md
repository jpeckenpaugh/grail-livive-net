# grail-livive-net

**GRAIL — Git Repository Anchor Index Layer.** A deterministic, appliance-shaped crawler that indexes a GitHub account from its oldest public commit, collapsing bursts into anchored states and answering as-of queries at selectable time resolutions. SQLite-backed. Part of LodaLite tooling family.

Live: https://grail.livive.net

## What v0.0.1 does

The first build is a **single-repo vertical slice**: one repository, ingested in isolation, sessionized into anchors, measured at each anchor, and queryable "as of" any date. There are no cross-repo edges, no centrality ranking, and no multi-repo discovery yet — those are build 2.

Guinea pig: [`jpeckenpaugh/nexttext`](https://github.com/jpeckenpaugh/nexttext) — 49 commits, 5 active days, one 380.7-day dormancy.

## Quickstart

Requires Python 3.14 and `git`.

```sh
make test
make demo
```

`make demo` creates `build/grail.db`, ingests `nexttext` at horizon `2026-11-06T23:59:59Z`, indexes at `7d`, verifies invariants, prints the timeline, and writes `docs/nexttext-report.md`.

Manual:

```sh
export PYTHONPATH=src
python3.14 -m grail init   --db build/grail.db
python3.14 -m grail add    --db build/grail.db --url github.com/jpeckenpaugh/nexttext \
                           --horizon 2026-11-06T23:59:59Z
python3.14 -m grail index  --db build/grail.db --resolution 7d
python3.14 -m grail verify --db build/grail.db
python3.14 -m grail state  --db build/grail.db --repo nexttext --as-of 2026-01-01
python3.14 -m grail timeline --db build/grail.db --repo nexttext --resolution 7d
python3.14 -m grail report --db build/grail.db --repo nexttext --out docs/nexttext-report.md
```

## The model

- A **burst** is a run of commits whose internal quiet gaps stay below the resolution threshold.
- A **burst settles** when the quiet gap reaches the resolution. The anchor is the last commit of the burst.
- An **anchor** owns a half-open calendar period `[period_start, period_end)`. Periods tile from the first public commit to the horizon.
- **Resolution is a parameter**: `30m`, `48h`, `7d`, `90d`. For `nexttext`, the curve is 4 anchors at `1d`, 3 at `2d`, 2 at `7d`.
- `state --as-of` resolves a timestamp to the anchor whose period contains it.

## Scope

v0.0.1 implements the primary index only: `repo`, `commit`, `burst`, `anchor`, `anchor_metric`, `anchor_language`. Edges, surfaces, and rankings are deliberately deferred.

## Layout

```
schema.sql              SQLite schema
src/grail/              cli, db, gitio, indexer, metrics, sessionize, verify, report
tests/                  unit + integration tests
docs/BUILD_PLAN.md      build plan and gates
docs/DECISIONS.md       design decisions and thresholds
docs/nexttext-report.md generated report (make demo)
```

## Determinism

Rebuilding the same repo at the same horizon and resolution produces the same logical fingerprint (`grail verify` prints it). The fingerprint covers natural keys only — no row ids, wall-clock timestamps, or run metadata.

## License

MIT. See `LICENSE`.
