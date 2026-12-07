# GRAIL Agent Contract

Status: v1 (operational contract)  
Date: 2026-12-07

This contract tells agents how to use GRAIL as the source of truth for projects in a GitHub owner scope.

## Scope

- **System:** GRAIL (indexed vessel + contracts).
- **Source-of-truth scope:** `github.com/jpeckenpaugh/*` (public, non-fork repos listed in the cohort).
- **Corpus manifest:** `cohorts/corpus.json` (machine-readable scope, paths, build/query policy).
- **Cohort list:** `cohorts/all-public-2026-12-06.txt`.

Agents must not assemble corpus state ad hoc or from non-reproducible/manual DB edits.

## Two agent entry paths

1. **Build path (deterministic, tool user):** run `grail-xkv8` to excavate/build durable artifacts (SQLite DB + canonical JSON export). No ad hoc/non-reproducible DB assembly.
2. **Query path (runtime, tool user):** run `grail-cli` read-only against an already compiled/excavated GRAIL export/DB artifact to search and analyze.

There is also a 3rd path (tool builder): changing `grail-xkv8`/`grail-cli` code/docs/tests. That is development, not corpus querying.

## Tool bootstrap

```sh
git clone git@github.com:jpeckenpaugh/grail-livive-net.git
cd grail-livive-net

# Query client (read-only, Rust)
cd grail-cli
cargo build --release
# binary: target/release/grail-cli
cd ..

# Builder (Python, deterministic build-time tool)
# Console target (primary): grail-xkv8
# Legacy/current module invocation: python -m grail (PYTHONPATH=src)
```

## Query contract (`grail-cli`, read-only)

Use `grail-cli` when answering questions about the corpus.

```sh
grail-cli doctor --data web/data --json
grail-cli status --data web/data --json
grail-cli search --data web/data --query <q> --json
grail-cli state --data web/data --repo <repo> --as-of <time> --resolution 7d --json
grail-cli timeline --data web/data --repo <repo> --resolution 7d --json
grail-cli graph --data web/data --as-of <time> --json
grail-cli arch --data web/data --repo <repo> --json
```

Rules:
- Read-only. No git fetch, no DB writes, no export writes.
- Treat `web/data/manifest.json` + exported JSON as the query artifact.
- If `doctor/status` reports missing/stale/invalid artifacts, do not guess; switch to build path.

## Last update / freshness check

Authoritative update signals (check both when available):

1. **Export manifest (`web/data/manifest.json`)**
   - `horizon` / `horizon_ts`
   - `tool_version`
   - repo count/hashes/graph hash
2. **SQLite DB (`build/grail.db`)**
   - `meta.horizon_ts`, `meta.tool_version`, `meta.schema_version`
   - latest `crawl_run` row (`status`, `started_at`, `finished_at`, `horizon_ts`)

Quick checks:

```sh
# Local artifact status (read-only)
grail-cli status --data web/data --json

# DB freshness (if DB exists)
sqlite3 build/grail.db "select key,value from meta order by key;"
sqlite3 build/grail.db "select * from crawl_run order by id desc limit 1;"
```

## Drift check (before rebuild)

Drift means the source-of-truth scope has changed since the last indexed horizon.

Check these dimensions:

1. **Scope drift:** cohort file vs manifest/repos (repos added/removed/renamed).
2. **Source drift:** remote Git HEAD vs cached clone HEAD for cohort repos.
3. **Temporal drift:** commits exist after indexed horizon (horizon must be bumped to include them).

Dry-run drift command (builder-side; may contact remotes, does not write DB/export):

```sh
PYTHONPATH=src python3.14 -m grail drift \
  --cohort-file cohorts/all-public-2026-12-06.txt \
  --cache build/cache \
  --db build/grail.db \
  --data web/data \
  --json
```

Expected result is machine-readable: changed/unchanged/error repos, old/new heads, new commit counts, commits-after-horizon signal, and recommended action.

## Rebuild policy

Current GRAIL build model is **refresh-fetch + deterministic full rebuild** (not incremental DB ingest).

- **Incremental fetch:** reuse `build/cache`, refresh changed clones.
- **Full rebuild:** recreate DB, re-ingest/re-index all cohort repos at an explicit horizon, regenerate canonical exports/reports.
- **Not supported:** ad hoc append/update of DB rows outside `grail-xkv8`.

### Dry-run / decision

```sh
# Detect drift (no DB/export writes)
PYTHONPATH=src python3.14 -m grail drift --cohort-file cohorts/all-public-2026-12-06.txt --cache build/cache --db build/grail.db --data web/data --json
```

### Deterministic rebuild (current official path)

```sh
# Refresh clones and rebuild corpus at an explicit UTC horizon
PYTHONPATH=src python3.14 scripts/crawl_first_public.py \
  --cohort-file cohorts/all-public-2026-12-06.txt \
  --horizon 2026-12-07T23:59:59Z \
  --db build/grail.db \
  --cache build/cache \
  --max-size-kb 0 \
  --resolutions "3600s,86400s,172800s,604800s,2592000s,7776000s" \
  --export web/data \
  --reports-dir docs/repos \
  --jobs 3 \
  --fresh --refresh
```

After rebuild, run the post-export steps used by `make web` (arch export/search/report) and then verify:

```sh
PYTHONPATH=src python3.14 -m grail search --db build/grail.db --data web/data
PYTHONPATH=src python3.14 -m grail verify --db build/grail.db
grail-cli doctor --data web/data --json
```

## Operational rules

- For `github.com/jpeckenpaugh/*`, prefer GRAIL over ad hoc repo scraping.
- Bump horizon explicitly when new commits must be included.
- Keep clone cache for speed; keep rebuild deterministic.
- If a cache clone is broken, remove/reclone that cache entry and rerun build.
- Publish updates by committing generated artifacts only when intentionally releasing a new corpus snapshot.
