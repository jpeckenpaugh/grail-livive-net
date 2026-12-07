# grail-livive-net

**GRAIL — Git Repository Anchor Index Layer.** A deterministic, appliance-shaped
crawler that indexes a GitHub repository from its oldest public commit, collapsing
activity bursts into anchored states and answering as-of queries at selectable time
resolutions. SQLite-backed, Python standard library only.

Live client: <https://grail.livive.net/>

## What v0.0.5 is

v0.0.5 makes the ecosystem graph **temporal**. The v0.0.4 cohort in
[`cohorts/ecosystem-2026-12-06.txt`](cohorts/ecosystem-2026-12-06.txt) is indexed at
six resolutions as before, but cross-repo references are now extracted at **every 7d
anchor**, not just the horizon state. Each edge becomes a span over the anchors where
it was observed, and the client can view or compare the graph as of a chosen time.

- **Ordered repositories** from the cohort file (with a size cap; see below).
- **Six fixed resolutions**: 1h, 1d, 2d, 7d, 30d, 90d.
- **Temporal cross-repo edges** (`submodule`, `link`, `mention`, `catalog`,
  `external`): extracted at every 7d anchor and recorded with `first_seen`,
  `last_seen`, and `occurrences`. See
  [`docs/EXPORT_CONTRACT_V3.md`](docs/EXPORT_CONTRACT_V3.md).
- **Graph as-of / compare**: `graph.json` carries a `window` and per-edge spans, so
  the Graph view can show the edges active at a timestamp and diff two points in
  time. Node degrees are computed at the latest anchor; other dates are recomputed
  from active spans.
- **Alias resolution** via [`cohorts/aliases.txt`](cohorts/aliases.txt): short names
  found in text resolve through an explicit `alias target` map (the file is optional;
  exact names and the `<name>-livive-net` convention still apply).
- One **full local clone per repo**; no re-fetches across resolutions.
- **Cache-preserving build**: `make web` deletes only `build/grail.db`, so
  `build/cache/*.git` is reused on the next run. `make clean` remains the full wipe.
- **Deterministic export** including `graph.json`.

The cohort file is the source of order; `--max-size-kb` (default 100,000 KB, `0`
disables the cap) still skips oversized entries before cloning and prints them in
the crawl summary.

## Quickstart

Requires Python 3.14 and `git` on `PATH`. Network access is needed to clone the
repository during `make test` (integration test) and `make web`.

```sh
make test
make web
```

`make web` removes only `build/grail.db` (not the clone cache), reads the ordered
cohort file, clones each repo once into `build/cache/`, ingests at horizon
`2026-12-06T23:59:59Z`, indexes all six resolutions, extracts edges at every 7d
anchor, runs `grail verify`, writes the JSON export (including `graph.json`) to
`web/data/`, and regenerates one report per repo under `docs/repos/`. Because
`build/cache/` survives, a second `make web` reuses the existing clones and makes no
network requests for them. `make clean` is the full wipe (DB, cache, `__pycache__`).

The crawl summary printed at the end reports repo/commit/anchor/edge counts and any
entries skipped by the size cap; read corpus counts from the summary or
`web/data/manifest.json` rather than from this document. `make web1` retains the
single-repo `nexttext` build.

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
web/data/graph.json           ecosystem nodes, window, and typed edges with spans
web/data/repos/<slug>.json    one repo: anchors, metrics, languages, commits, references
```

The base format is specified in [`docs/EXPORT_CONTRACT.md`](docs/EXPORT_CONTRACT.md);
the v2 additions (graph, references, referenced_by) are in
[`docs/EXPORT_CONTRACT_V2.md`](docs/EXPORT_CONTRACT_V2.md); the v3 additions
(temporal spans, graph `window`, alias-resolved targets) are in
[`docs/EXPORT_CONTRACT_V3.md`](docs/EXPORT_CONTRACT_V3.md).
`manifest.json` records the SHA-256 of each repo file and of `graph.json`; the client
verifies each hash before parsing. The export is deterministic — no wall-clock
fields, canonical JSON, and one trailing newline — so rebuilding the same DB with the
same code produces byte-identical files. CI rebuilds the export and fails if the
committed files differ.

You can also run the pieces by hand:

```sh
export PYTHONPATH=src
python3.14 -m grail init   --db build/grail.db
python3.14 -m grail add    --db build/grail.db \
    --url github.com/jpeckenpaugh/nexttext --horizon 2026-12-06T23:59:59Z
python3.14 -m grail index  --db build/grail.db \
    --resolution 3600s --resolution 86400s --resolution 172800s \
    --resolution 604800s --resolution 2592000s --resolution 7776000s
python3.14 -m grail edges  --db build/grail.db --resolution 7d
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

## The client views

- **Timeline** — one repo at a time: anchors, as-of state, metrics, deltas, commits,
  and the repo's outgoing/incoming references.
- **Constellation** — every cohort repo on one shared axis, one lane per repo, with
  anchors at the selected resolution; click a lane to open it in Timeline.
- **Graph** — the cross-repo network from `graph.json`, laid out as a circle with
  catalog nodes sized by in-degree and colored by component. By default it hides
  unresolved own-repo targets and `mention` edges; both can be enabled in the panel.
  A time control (as-of) shows only edges whose span covers the chosen timestamp,
  and a compare mode diffs the active edge set between two points in time using the
  per-edge `first_seen`/`last_seen` spans.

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
git (one full bare clone/repo) -> gitio -> indexer/sessionize -> metrics -> SQLite
                                                                       |
                                        verify / report / export <----+
                                                                       |
                                   web/data/*.json -> static client
```

- `src/grail/cli.py` — command dispatch (`init`, `add`, `index`, `edges`, `state`,
  `timeline`, `verify`, `report`, `export`).
- `src/grail/gitio.py` — repository URL parsing and the local bare clone (partial optional).
- `src/grail/indexer.py`, `sessionize.py` — commit walk, bursts, anchors, periods.
- `src/grail/metrics.py` — files, bytes, LOC, languages, tests, docs, dependencies.
- `src/grail/verify.py` — invariant checks and the logical fingerprint.
- `src/grail/edges.py` — cross-repo reference extraction at every 7d anchor; records
  edge spans and resolves aliases from `cohorts/aliases.txt`.
- `src/grail/report.py`, `db.py` — report rendering, persistence, and JSON export support.
- `scripts/crawl_first_public.py` — cohort-file or API cohort, one clone per repo,
  six resolutions, edges.
- `cohorts/ecosystem-2026-12-06.txt` — ordered repo list.
- `cohorts/aliases.txt` — optional `alias target` map for text reference resolution.
- `web/` — static client (`index.html`, `app.js`, `styles.css`) plus generated `data/`
  (timeline, constellation, and graph views).
- `docs/repos/` — generated per-repo reports.
- `schema.sql` — SQLite schema.

Determinism is enforced by `grail verify`, which prints a logical fingerprint over
ordered natural-key rows. Row ids, wall-clock timestamps, and run metadata are
excluded, so two builds of the same input match.

## Layout

```
Makefile                    test, demo, web, web1, clean targets
schema.sql                  SQLite schema
cohorts/                    ordered cohort files + aliases.txt
src/grail/                  CLI, git I/O, indexer, metrics, sessionize, verify, report, edges
tests/                      unit + integration tests
web/                        static client, generated data/, CNAME, .nojekyll
docs/BUILD_PLAN.md          build plan and gates
docs/DECISIONS.md           design decisions and thresholds
docs/EXPORT_CONTRACT.md     JSON export contract (v1 base)
docs/EXPORT_CONTRACT_V2.md  graph/references additions
docs/EXPORT_CONTRACT_V3.md  temporal edge spans, graph window, aliases
docs/QUERIES.md             SQL and JSON recipes for the six canonical questions
docs/TESTING.md             manual and automated test instructions
docs/nexttext-report.md     generated report (make web)
```

## Handoff

Run `make build`. It runs tests, the crawl/export, and the read-only review, then
prints the handoff summary. The reviewer reads `build/review.json` and the logs
instead of rebuilding. See [`docs/HANDOFF.md`](docs/HANDOFF.md).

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
