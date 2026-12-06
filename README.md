# grail-livive-net

**GRAIL — Git Repository Anchor Index Layer.** A deterministic, appliance-shaped
crawler that indexes a GitHub repository from its oldest public commit, collapsing
activity bursts into anchored states and answering as-of queries at selectable time
resolutions. SQLite-backed, Python standard library only.

Live client: <https://grail.livive.net/>

## What v0.0.2 is

v0.0.2 is a **single-repo vertical slice** with a static web client and a versioned
JSON export. It ingests one repository, sessionizes its history into anchors, measures
each anchor, verifies the result, and exports the whole index as deterministic JSON
that a browser can read from `web/data/`.

The build is still deliberately narrow:

- **One repository** (`github.com/jpeckenpaugh/nexttext`).
- **Six fixed resolutions**: 1h, 1d, 2d, 7d, 30d, 90d.
- **No** cross-repo edges, no centrality or ranking, and no multi-repo discovery.

Guinea pig: [`jpeckenpaugh/nexttext`](https://github.com/jpeckenpaugh/nexttext) —
49 commits, 5 active days, one 380.7-day dormancy.

## Quickstart

Requires Python 3.14 and `git` on `PATH`. Network access is needed to clone the
repository during `make test` (integration test) and `make web`.

```sh
make test
make web
```

`make web` performs a clean rebuild: it removes `build/`, creates a fresh SQLite
database, ingests the repository at horizon `2026-11-06T23:59:59Z`, indexes all six
resolutions, runs `grail verify`, writes the JSON export to `web/data/`, and
regenerates `docs/nexttext-report.md`.

To preview the static client locally:

```sh
python3.14 -m http.server 8765 -d web
```

Then open <http://localhost:8765/>. The server must be rooted at `web/` because the
client fetches `data/manifest.json` and `data/repos/<slug>.json` relative to itself.

## The JSON export

The committed export lives in `web/data/`:

```
web/data/manifest.json        index of repos, horizon, resolutions, SHA-256 hashes
web/data/repos/nexttext.json  the full repo: anchors, metrics, languages, commits
```

The format is specified in [`docs/EXPORT_CONTRACT.md`](docs/EXPORT_CONTRACT.md).
`manifest.json` records the SHA-256 of each repo file; the client verifies the hash
before parsing. The export is deterministic — no wall-clock fields, canonical JSON,
and one trailing newline — so rebuilding the same DB with the same code produces
byte-identical files. CI rebuilds the export and fails if the committed files differ.

You can also run the pieces by hand:

```sh
export PYTHONPATH=src
python3.14 -m grail init   --db build/grail.db
python3.14 -m grail add    --db build/grail.db \
    --url github.com/jpeckenpaugh/nexttext --horizon 2026-11-06T23:59:59Z
python3.14 -m grail index  --db build/grail.db \
    --resolution 3600s --resolution 86400s --resolution 172800s \
    --resolution 604800s --resolution 2592000s --resolution 7776000s
python3.14 -m grail verify --db build/grail.db
python3.14 -m grail export --db build/grail.db --out web/data
python3.14 -m grail report --db build/grail.db \
    --repo github.com/jpeckenpaugh/nexttext --out docs/nexttext-report.md
```

Query a settled state or print the timeline:

```sh
python3.14 -m grail state    --db build/grail.db --repo nexttext --as-of 2026-01-01
python3.14 -m grail timeline --db build/grail.db --repo nexttext --resolution 7d
```

## The model

- A **burst** is a run of commits whose internal quiet gaps stay below the resolution
  threshold.
- A **burst settles** when the quiet gap reaches the resolution. The anchor is the last
  commit of the burst.
- An **anchor** owns a half-open calendar period `[period_start, period_end)`.
  Periods tile from the first public commit to the horizon.
- **Resolution is a parameter.** For `nexttext`, the curve is 4 anchors at 1d,
  3 at 2d, and 2 at 7d; longer resolutions collapse further.
- `state --as-of` resolves a timestamp to the anchor whose period contains it.

## Architecture

```
git (bare partial clone) -> gitio -> indexer/sessionize -> metrics -> SQLite
                                                                       |
                                        verify / report / export <----+
                                                                       |
                                   web/data/*.json -> static client
```

- `src/grail/cli.py` — command dispatch (`init`, `add`, `index`, `state`,
  `timeline`, `verify`, `report`, `export`).
- `src/grail/gitio.py` — repository URL parsing and the local bare partial clone.
- `src/grail/indexer.py`, `sessionize.py` — commit walk, bursts, anchors, periods.
- `src/grail/metrics.py` — files, bytes, LOC, languages, tests, docs, dependencies.
- `src/grail/verify.py` — invariant checks and the logical fingerprint.
- `src/grail/report.py`, `db.py` — report rendering, persistence, and JSON export support.
- `web/` — static client (`index.html`, `app.js`, `styles.css`) plus generated `data/`.
- `schema.sql` — SQLite schema.

Determinism is enforced by `grail verify`, which prints a logical fingerprint over
ordered natural-key rows. Row ids, wall-clock timestamps, and run metadata are
excluded, so two builds of the same input match.

## Layout

```
Makefile                    test, demo, web, clean targets
schema.sql                  SQLite schema
src/grail/                  CLI, git I/O, indexer, metrics, sessionize, verify, report
tests/                      unit + integration tests
web/                        static client, generated data/, CNAME, .nojekyll
docs/BUILD_PLAN.md          build plan and gates
docs/DECISIONS.md           design decisions and thresholds
docs/EXPORT_CONTRACT.md     JSON export contract
docs/TESTING.md             manual and automated test instructions
docs/nexttext-report.md     generated report (make web)
```

## Testing

See [`docs/TESTING.md`](docs/TESTING.md) for the full manual and automated checklist.
In short:

```sh
make test                 # unit + network integration tests
GRAIL_OFFLINE=1 make test # unit tests only (skips the clone)
make web                  # rebuild the DB, export, and report
```

## License

MIT. See [`LICENSE`](LICENSE).
