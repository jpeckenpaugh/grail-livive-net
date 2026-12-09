<p align="center">
  <a href="https://www.livive.net/">
    <img src="docs/assets/livive-banner.png" alt="Livive — interactive portfolio of games, AI/ML, vision, language, and dev tools" width="100%">
  </a>
</p>

# grail-livive-net

**GRAIL — Git Repository Anchor Index Layer** turns raw Git history into a
deterministic, SQLite-backed index of *anchored states* — so you can ask what any
repository looked like at a point in time, at six resolutions from hourly to quarterly.

[![CI](https://github.com/jpeckenpaugh/grail-livive-net/actions/workflows/ci.yml/badge.svg)](https://github.com/jpeckenpaugh/grail-livive-net/actions/workflows/ci.yml)
[![Pages](https://github.com/jpeckenpaugh/grail-livive-net/actions/workflows/pages.yml/badge.svg)](https://grail.livive.net/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](#license)

**▶ [Explore the atlas in the browser](https://grail.livive.net/)** — scrub anchored
timelines, compare repositories in the graph, and browse 89 indexed repos by category.

<p align="center">
  <a href="https://grail.livive.net/">
    <img src="docs/assets/demos/latest/demo.gif" alt="GRAIL static client demo: repo timelines, anchored states, constellation and graph views, taxonomy browsing, and the 3D Atlas" width="100%">
  </a>
</p>
<p align="center"><sub>Client walkthrough · <a href="https://grail.livive.net/">Open live</a> · <a href="https://www.livive.net/p/grail-livive-net/">Livive project page</a></sub></p>

## What it is

- **History → anchors.** Walks every commit from the oldest public commit; a burst
  settles once the quiet gap reaches the chosen resolution, and anchors tile the
  timeline up to the horizon.
- **As-of queries at six resolutions.** `1h`, `1d`, `2d`, `7d`, `30d`, and `90d`
  views over the same history, with per-repo metrics, deltas, languages, tests,
  docs, and dependencies.
- **SQLite + Python 3.14 stdlib only.** Parallel crawl with one shard per repo and a
  deterministic merge; `grail verify` prints a logical fingerprint over natural-key
  rows.
- **Deterministic static client.** A committed JSON export with SHA-256 manifest
  hashes drives Timeline, Constellation, Graph, Browse, UpSet, and a
  vendored-Three.js 3D Atlas — no backend, no CDN.
- **Proven in CI.** Python and Rust test suites plus a byte-for-byte rebuild check
  that fails when the committed export drifts.

## Quick start

Requires Python 3.14 and `git` on `PATH`. Network access is needed for the
integration test and cohort builds.

```sh
make test          # 167 Python unit & integration tests
make build-cohort  # fast 26-repo ecosystem cohort
make build         # tests + full 89-repo corpus + review
```

Preview the committed static client (the server must be rooted at `web/`):

```sh
python3.14 -m http.server 8765 -d web   # http://localhost:8765
```

Or serve it with Docker:

```sh
docker compose -f docker/compose.yaml up --build
```

## Documentation

| Doc | Contents |
| --- | --- |
| [Overview](docs/OVERVIEW.md) | architecture, anchor model, client views, v0.4.0 3D Atlas |
| [Agent contract](docs/AGENT_CONTRACT.md) | using GRAIL as a source of truth for an owner scope |
| [Queries](docs/QUERIES.md) | SQL and JSON equivalents for the six client questions |
| [Export contract](docs/EXPORT_CONTRACT.md) | v1 base schema, plus [v2](docs/EXPORT_CONTRACT_V2.md), [v3](docs/EXPORT_CONTRACT_V3.md), [v4](docs/EXPORT_CONTRACT_V4.md) additions |
| [Taxonomy](docs/TAXONOMY.md) | 8 categories and 30 evidence-derived tags; [evaluation](docs/TAXONOMY_EVAL.md) |
| [Testing](docs/TESTING.md) | automated suites, site build, export hashes, common failures |
| [Build plan](docs/BUILD_PLAN.md) & [decisions](docs/DECISIONS.md) | gates, thresholds, and design rationale |
| [Architecture extractor](docs/ARCH_IMPLEMENTATION.md) | deterministic static graphs at explicit commits |

## Project layout

```
src/grail/     Python indexer: git I/O, sessionizer, metrics, edges, verify, export, arch
grail-cli/     read-only Rust CLI client
scripts/       cohort crawler, build orchestration, review tooling
cohorts/       ordered repo lists, aliases, taxonomy data
web/           static client, committed JSON export, CNAME
tests/         unit and integration suites
docs/          contracts, decisions, taxonomy, testing, generated reports
docker/        Dockerfile and compose service
schema.sql     SQLite schema
```

## License

MIT © 2026 Jarad Peckenpaugh. See [LICENSE](LICENSE).

-----

[![Mapped by AI-Atlas](https://getaiatlas.com/api/badge/jpeckenpaugh/grail-livive-net)](https://getaiatlas.com/projects/jpeckenpaugh/grail-livive-net)
