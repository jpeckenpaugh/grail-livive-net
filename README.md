[![Livive](docs/assets/livive-banner.png)](https://www.livive.net/)

# grail-livive-net

**GRAIL — Git Repository Anchor Index Layer** is a deterministic, SQLite-backed indexing system for Git repositories. It captures history from the oldest public commit, collapses activity bursts into anchored states, and answers as-of queries at selectable time resolutions.

Live client: <https://grail.livive.net/>

[![GRAIL Demo](docs/assets/demos/latest/demo.gif)](https://grail.livive.net/)

## Components

- **GRAIL** — the indexed vessel, contracts, and query model
- **grail-xkv8** (`python3.14 -m grail`) — deterministic Python indexer and exporter (stdlib only)
- **grail-cli** (`grail-cli/`) — read-only Rust CLI client

## Quickstart

Requires Python 3.14 and `git` on `PATH`.

```sh
make test          # run Python unit & integration tests
make build-cohort  # fast 26-repo ecosystem cohort
make build         # tests + full corpus + review
```

Preview the static client locally:

```sh
python3.14 -m http.server 8765 -d web
```

Or with Docker:

```sh
docker compose -f docker/compose.yaml up --build
```

## Documentation

- [Overview & Architecture](docs/OVERVIEW.md) — v0.4.0 3D Atlas, JSON export, and manual CLI usage
- [Build Plan](docs/BUILD_PLAN.md) & [Decisions](docs/DECISIONS.md)
- [Export Contracts](docs/EXPORT_CONTRACT.md) ([v2](docs/EXPORT_CONTRACT_V2.md), [v3](docs/EXPORT_CONTRACT_V3.md), [v4](docs/EXPORT_CONTRACT_V4.md))
- [Taxonomy](docs/TAXONOMY.md) & [Testing](docs/TESTING.md)

-----

[![Mapped by AI-Atlas](https://getaiatlas.com/api/badge/jpeckenpaugh/grail-livive-net)](https://getaiatlas.com/projects/jpeckenpaugh/grail-livive-net)
