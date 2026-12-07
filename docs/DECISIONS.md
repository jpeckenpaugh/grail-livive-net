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
`grail verify` hashes ordered natural-key rows across repos, commits, bursts, anchors, metrics, and languages. Row ids, `observed_at`, `first_seen_ts`, and run metadata are excluded so two builds of the same input match.

## D008 — v0.0.1 has no edges or ranking
The graph is a single repo family in isolation. Cross-repo reference extraction, edge typing, and centrality are build 2. `verify` treats the degenerate graph as valid.

## D009 — Rebuilds are destructive per (repo, resolution)
`index` deletes and rebuilds anchors for the requested repo and resolution inside one transaction. Multiple resolutions can coexist. Commits and repo identity are append-only.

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

