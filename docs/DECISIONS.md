# Decisions

## D001 — Time ordering uses `committer_ts`
Commits are ordered by commit time, not author time, because the public archive reveals commits in the order they were recorded. `author_ts` is stored alongside for later analysis. All timestamps are unix seconds UTC.

## D002 — Bursts are defined by a single settle threshold
A burst continues while gaps between consecutive commits are below the resolution. A new burst starts when the gap is `>= resolution`. This makes resolution the user-facing knob and keeps the state machine trivial.

## D003 — Anchors are settled states, not every commit
An anchor is the last commit of a burst. Its `state_ts` is the burst end. Its period runs from the previous settle (or the first public commit) to the next settle (or the horizon). This is what makes "as of" queries meaningful.

## D004 — Periods tile, including the opening burst
The first period starts at the first public commit, even though the first anchor settles later. This guarantees gaps never exist in the timeline. A query inside the opening burst returns the settled tree; this is documented, not hidden.

## D005 — Metrics are computed at anchors, with explicit exclusions
LOC excludes `vendor/`, `node_modules/`, `third_party/`, `dist/`, `build/`, `target/`, `*.min.*`, and lockfiles. File counts and byte counts include everything. Binary files are detected by extension or a NUL byte in the first 8 KiB.

## D006 — Dependencies are declared, not resolved
`direct_deps` counts entries in `pyproject.toml`, `requirements*.txt`, `package.json`, and `Cargo.toml`. It is a surface metric, not a dependency graph.

## D007 — Determinism is a logical fingerprint
`grail-xkv8` verify (legacy/current builder entrypoint: `python -m grail verify`; module/package still `grail`) hashes ordered natural-key rows across repos, commits, bursts, anchors, metrics, and languages. Row ids, `observed_at`, `first_seen_ts`, and run metadata are excluded so two builds of the same input match.

## D008 — v0.0.1 has no edges or ranking
The graph is a single repo family in isolation. Cross-repo reference extraction, edge typing, and centrality are build 2. `verify` treats the degenerate graph as valid.

## D009 — Rebuilds are destructive per (repo, resolution)
`grail-xkv8 index` (`python -m grail index`, legacy/current builder entrypoint) deletes and rebuilds anchors for the requested repo and resolution inside one transaction. Multiple resolutions can coexist. Commits and repo identity are append-only.

## D010 — Python 3.14, stdlib only
No third-party dependencies, so `make test` works on a clean machine with `git` and `python3.14`. LOC counting is implemented in-tree rather than depending on `tokei`.

## D011 — One full clone per repo for the first cohort

Superseded for v0.0.4 by D014 (explicit ordered cohort); the full-clone rule still
applies to every entry.
`--numstat` needs blob content, so a filtered clone would lazily fetch the same bytes
per commit. For every cohort entry we take one full bare clone per repo. Partial
clone remains available for the eventual 90-repo scale run.

## D012 — Size cap for the first cohort

Superseded for v0.0.4 by D016 (per-entry cap, `0` disables).
The crawler skips repos above `--max-size-kb` (default 100,000 KB) so the first
experiment stays reproducible in minutes. `lumentera` (490 MB), `aom` (142 MB), and
`rigd-livive-net` (1.4 GB) are deferred, not rejected.

## D013 — Metric cache keyed by (repo, anchor SHA)
Metrics are computed once per unique settled SHA and reused across resolutions.
Anchors are resolution-specific; measurements are not.

## D014 — v0.0.4 cohort is an explicit, ordered file
The ecosystem cohort lives in `cohorts/ecosystem-2026-12-06.txt` rather than being
derived from creation order. `--cohort-file` reads repo URLs once each in file order
and supersedes the API cohort; the API path remains the fallback. This freezes the
26-repo scope and makes the graph reproducible independent of later repo creation.

## D015 — Edges are extracted at the latest 7d anchor

Superseded for v0.0.5 by D017 (every 7d anchor, span fields).
Cross-repo references are read from each repo's state at the **latest anchor at
`604800s` (7d)** — the horizon state — via `edges.build_all(conn, cache, 604800)`.
The crawler calls it after ingest/index and before `verify`, then prints internal
and external own-repo edge counts. Sources, typing, confidence, and self-reference
rules are specified in `docs/EXPORT_CONTRACT_V2.md` (D008's no-edge posture is
superseded for v0.0.4).

## D016 — Size cap is per cohort entry, zero disables it
`--max-size-kb` (default 100,000 KB) is applied to cohort-file entries before
cloning; oversized entries are printed as skipped. `--max-size-kb 0` disables the
cap, so the entire file is attempted. The cap protects the build from multi-GB
repos without silently dropping them from the record.

## D017 — Edges are temporal spans, extracted at every 7d anchor
Supersedes D015's single-anchor extraction for v0.0.5. `edges.build_all` scans
**every** anchor at the edge resolution (`604800s`) and records each edge as a
presence interval: `first_seen_ts`/`first_seen` (earliest anchor where it appeared),
`last_seen_ts`/`last_seen` (latest), and `occurrences` (number of anchors where it
was observed). The span is a min..max interval, not a claim of contiguity: an edge
that appears, disappears, and reappears reports one span plus a lower occurrence
count. Contiguous sub-spans are deferred. Graph node degrees stay defined at the
latest anchor (the horizon); any other date is recomputed from the active spans,
where an edge is active at `T` when `first_seen_ts <= T <= last_seen_ts`. This is
what powers the Graph as-of and compare views (D015 kept the horizon state as one
point in that history). Sorting and the `manifest.graph.sha256` byte hash are
unchanged.

## D018 — Alias resolution is an explicit file, applied after exact names
Own-repo names found in text are often short forms. Resolution order is: (1) exact
repo name, case-insensitive; (2) an explicit `alias target` pair from
`cohorts/aliases.txt` (`#` comments, blank lines ignored); (3) a unique repo whose
name is `<alias>-livive-net`; (4) unresolved (`to_slug: null`,
`to_in_catalog: false`). The alias file is an input to reference resolution only:
it never creates an edge, and self references are still dropped. Keeping the map in
the cohort directory makes the catalog's vocabulary reviewable and reproducible
instead of encoding per-repo special cases in code.

## D019 — Builds preserve the clone cache
`make web` removes only the database (`rm -f build/grail.db`) and leaves
`build/cache/*.git` in place. The crawler already runs with `--fresh`, which deletes
the DB, so a rebuild still starts from a clean index; only the expensive bare clones
are reused. `ensure_clone` touches the network only on first use or an explicit
`--refresh`, so a second `make web` skips cloning entirely. `make clean` remains the
full wipe (DB, clone cache, `__pycache__`). CI mirrors this with
`actions/cache@v4` on `build/cache`, keyed by
`hashFiles('cohorts/*.txt','scripts/crawl_first_public.py')` with a
`grail-clones-` restore prefix; the DB and `web/data` are deliberately not cached,
so the committed export is always rebuilt from the cohort inputs rather than from a
stale index.


## D020 — Parallel crawl uses per-repo shards, then a deterministic merge
`--jobs N` runs `build_shard` in worker processes, each writing a standalone SQLite
file. The parent merges shards in `(created_ts, url)` order. No two processes write
the same database; completion order cannot leak into the export. A 10-repo `--jobs 1`
vs `--jobs 3` test produces byte-identical exports.

## D021 — Empty repositories are skipped, not failed
A repo with no HEAD/commits (`sd-langtutor.github.io`) is reported as skipped. The
run exits successfully if there are no real failures.

## D022 — Full public corpus is the default build
`make build` / `make web` use `cohorts/all-public-2026-12-06.txt`, no size cap, and
`--jobs 3`. `make build-cohort` / `make web-cohort` retain the 26-repo ecosystem loop.
Forks remain excluded. The three large repos are full-cloned; line stats stay exact.

## D023 — Independent taxonomy, not the portfolio's
`cohorts/taxonomy.json` is the source of category definitions and assignments. The
livive categories were treated as candidate evidence only. Eight flat categories,
one primary per repo, optional secondaries, explicit uncategorized.

## D024 — Tags are content-derived and temporal
Thirty tags across technique/artifact/platform facets are derived by deterministic
rules from tree paths, manifests, README text, and selected file content at every 7d
anchor. Tag spans use the same first/last/occurrences/open semantics as edges.
Categories are editorial and current in v0.2.0.

## D025 — Browse is a scope, not a fourth graph
`cat` and `tag` are URL-scoped filters that apply to Browse, Timeline, Constellation,
and Graph. They never create fake dependency edges; the graph remains the reference
layer.

## D026 — Architecture graphs distinguish reachable from deployed
`reachable` means reachable from a declared entrypoint. `deployed` means included by
an actual deployment surface. Docker/Compose are build/deployable, not necessarily
live. This prevents HEAD from claiming the FastAPI backend is the live `ch` runtime.

## D027 — Search is a build-time index
`web/data/search.json` is generated from the export (name, slug, categories, tags,
commit counts, arch availability). The client filters it locally; no server search.

## D028 — Architecture is a repo-level tab, not corpus-wide
Architecture data is exported per repo (`web/data/arch/<slug>`), initially only for
`ch`. The tab is hidden when no index exists; other repos keep Browse/Timeline/
Constellation/Graph.

## D029 — Atlas coordinates are build-time deterministic
The 3D layout is computed in Python at export time using fixed constants and stored
in `graph.json` as rounded coordinates. The client never runs a physics layout, so
positions are stable across reloads, snapshots, and machines.

## D030 — Atlas is an additive view, not a replacement
Atlas is a lazy-loaded Three.js tab. The 2D Graph remains the accessible fallback and
the authoritative edge view. Three.js is vendored locally; no CDN at runtime.
