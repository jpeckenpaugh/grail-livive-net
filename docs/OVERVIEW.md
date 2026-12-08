# grail-livive-net

**GRAIL — Git Repository Anchor Index Layer** is a deterministic, appliance-shaped
indexing system for Git repositories: it captures history from the oldest public
commit, collapses activity bursts into anchored states, and answers as-of queries at
selectable time resolutions. SQLite-backed, Python standard library only.

Live client: <https://grail.livive.net/>

## Naming

- **GRAIL** — the system/architecture/concept: the indexed vessel, its contracts, and query model.
- **grail-xkv8** — the Python excavator/builder/indexer (build-time deterministic producer). Legacy/current invocation: `python -m grail ...` (module/package still `grail`; console command target: `grail-xkv8`; Makefile/scripts still use the module form intentionally).
- **grail-cli** — the Rust read-only command-line interface client (runtime query over an excavated GRAIL DB/export).

Agent paths: (1) run `grail-xkv8` deterministically to build artifacts; (2) run `grail-cli` read-only against compiled/excavated GRAIL; (3) revise tooling code/docs/tests.

## What v0.4.0 is

v0.4.0 adds a **3D Atlas**: deterministic category spheres with repos placed in
their overlaps, rendered by a locally vendored Three.js. The 2D Graph remains the
accessible fallback. The cohort remains
[`cohorts/all-public-2026-12-06.txt`](cohorts/all-public-2026-12-06.txt) — 90 non-fork
public repos at horizon `2026-12-06T23:59:59Z`; one empty repo is skipped, so the
export contains **89 repos**.

- **Browse tab** (default when taxonomy exists): category tiles, tag chips, scoped
  repo lists, and an explicit Uncategorized bucket.
- **8 categories, 30 tags** from an independent evaluation — not copied from the
  livive portfolio. See [`docs/TAXONOMY.md`](docs/TAXONOMY.md) and
  [`docs/TAXONOMY_EVAL.md`](docs/TAXONOMY_EVAL.md).
- **86/89 repos categorized**, 39 with multiple category assignments; 3 are
  explicitly uncategorized.
- **Temporal tags**: rules derive tags at every 7d anchor from tree/README/manifest
  evidence; tag spans carry `first_seen`, `last_seen`, `occurrences`, and `open`.
- **Categories are editorial and current** in v0.2.0; temporal category spans are a
  later refinement.
- **Parallel crawl**: `--jobs 3`, one SQLite shard per repo, deterministic merge.
- **Temporal edges and graph as-of/compare** remain from v0.0.5/v0.1.0.
- **Global Search**: one `search.json` index over names, categories, and tags;
  `/` or Ctrl/Cmd+K focuses, results open the repo Timeline.
- **Architecture tab** for `ch`: 13 architecture anchors, snapshots, diffs, and
  Mermaid/SVG graphs. Nodes are marked `reachable` and `deployed`, so the FastAPI
  backend is visibly present but **not** on the live static path.
- **Architecture extractor** `arch-0.1.0` in `src/grail/arch/`, with the `ch`
  case study under `docs/arch/ch/`.
- **3D Atlas**: 8 category spheres plus an uncategorized region, 89 repo positions,
  deterministic `atlas-1` layout stored in `graph.json`. Three.js and OrbitControls
  are vendored locally and lazy-loaded; no CDN.
- **Atlas controls**: camera presets, explode slider, label decluttering,
  cross-category edge highlighting, sphere-click category scope.
- **UpSet panel**: exact category-intersection counts and matrix, with a `combo`
  URL filter shared by Atlas, Graph, and Browse.
- Forks are excluded (`dwarf`, `tiny-rs-livive-net`, `arm-js`).
## Quickstart

Requires Python 3.14 and `git` on `PATH`. Network access is needed to clone the
repository during `make test` (integration test) and `make web`.

```sh
make build        # tests + full corpus + review
make build-cohort # fast 26-repo ecosystem cohort
```

`make web` removes only `build/grail.db` (not the clone cache), reads the ordered
cohort file, clones each repo once into `build/cache/`, ingests at horizon
`2026-12-06T23:59:59Z`, indexes all six resolutions, extracts edges and tags at every 7d
anchor, regenerates the `ch` architecture export, writes the search index, runs
`grail verify`, writes the JSON export to `web/data/`, and regenerates one report per repo under `docs/repos/`. Because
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
- `docs/arch/ch/` — `ch` architecture snapshots, anchors, diffs, and Mermaid graphs.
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

## Architecture extractor

`src/grail/arch/` derives a deterministic architecture graph from a commit:
components, runtimes, data stores, third-party providers, deployment surfaces, and
evidenced edges. It is commit-specific, so providers appear only after the commit
that introduced them.

```sh
PYTHONPATH=src python3.14 -m grail arch scan \
  --repo build/cache/jpeckenpaugh__ch.git --at 2bdb210 \
  --out docs/arch/ch/2bdb210.json --mermaid docs/arch/ch/2bdb210.mmd

PYTHONPATH=src python3.14 -m grail arch anchors \
  --repo build/cache/jpeckenpaugh__ch.git --from 66dc61a --to fb3f682 \
  --out docs/arch/ch/anchors.json

PYTHONPATH=src python3.14 -m grail arch diff \
  --repo build/cache/jpeckenpaugh__ch.git --a 2bdb210 --b f837b0b \
  --markdown docs/arch/ch/diffs/2bdb210-f837b0b.md
```

See `docs/ARCH_IMPLEMENTATION.md` and `docs/arch/ch/README.md`.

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
