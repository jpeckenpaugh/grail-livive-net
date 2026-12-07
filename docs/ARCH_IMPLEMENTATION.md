# Architecture Extractor — Implementation Notes

Status: implemented core (`arch-0.1.0`), static snapshot extraction only.
Date: 2026-12-06.
Scope: `src/grail/arch/`, the `grail arch` CLI group, and `ch` anchor artifacts.

This is the first implementation of `docs/ARCH_EXTRACTOR_PROPOSAL.md`.  It
implements the deterministic static graph at an explicit commit, evidence rows,
rule registration/hashing, path classification, Mermaid rendering, the CLI, the
`ch` anchor artifacts, and the temporal layer (hard/soft architecture-shift
detection, content fingerprints, snapshot reuse, anchor index, timeline, and
graph diff).  It deliberately does **not** implement the SQLite span tables,
as-of span queries, or annotation layers; those remain follow-up work from the
proposal.

## Usage

```sh
PYTHONPATH=src python3.14 -m grail arch scan \
  --repo build/cache/jpeckenpaugh__ch.git \
  --at 66dc61a \
  --out docs/arch/ch/66dc61a.json \
  --mermaid docs/arch/ch/66dc61a.mmd
```

Flags:

- `--at <rev>` is required.  A bare clone path is expected; there is no implicit
  `HEAD` in scripts.
- `--include-dev` includes `tests/`, `test-runner/`, and local tooling
  (excluded by default).
- `--include-docs` includes documentation paths (their rules generally do not
  match, so this is mainly fingerprint/inventory widening).
- `--mermaid <path>` writes a Mermaid flowchart projection.
- `--layer <code|runtime|data|provider|deployment>` filters the optional
  Mermaid output.

The command reads only `git ls-tree -r -l`, `git show -s`, `git rev-parse` and
`git cat-file` at the requested commit.  It never checks out a worktree, runs
repository code, or uses the network.

## Schema and determinism

`src/grail/arch/model.py` owns the canonical schema:

- natural node key `kind/slug`, node id `kind:slug`;
- edge id `edge:` + first 16 hex chars of
  `sha256(from_id + "\0" + to_id + "\0" + type)`;
- nodes sorted by key, edges sorted by key;
- canonical JSON (`sort_keys`, compact separators) with a trailing newline;
- `graph_sha256` over `arch_schema`, extractor version, ruleset hash, repo key,
  commit, nodes, and edges (no spans, no wall-clock);
- `content_fingerprint` over `(path, blob_sha, size)` for included paths;
- stats: counts by layer/party/phase, evidence coverage, excluded paths by
  class.

Every node and edge carries at least one evidence row with `path`, `line`,
`blob_sha`, `commit`, `rule_id`, and `confidence`.  Two scans of the same commit
are byte-identical.

## Rule registry

`src/grail/arch/rules/` registers rules by id.  `ruleset_hash` is the SHA-256 of
the sorted rule metadata, so adding/changing a rule invalidates a snapshot even
without an extractor version bump.  Implemented families:

- Python: `ast` imports, FastAPI/StaticFiles, SQLAlchemy engines/models, seed
  scripts, static servers, optional subprocesses;
- manifests: `requirements*.txt`, `pyproject.toml`, `package.json`;
- JavaScript/TypeScript: static and dynamic imports, URL imports, workers,
  worker RPC, `importScripts`, fetch/EventSource/JSONP, WebGPU, WASM, OPFS,
  IndexedDB, SQLite prepare/run, model ids, `pipeline(...)`;
- HTML: script src, module script, stylesheet, inline module imports, favicon
  inventory;
- deployment/config: Dockerfile, compose, GitHub Actions (including Pages
  publish/copy detection), CNAME, `.gitmodules`, Alembic migrations, SQL DDL,
  seed manifests, vendor inventory.

Tests: 23 new tests in `tests/test_arch_scan.py` and
`tests/test_arch_rules.py`.  The full suite is 104 tests.

## `ch` history caveat

The `ch` root commit `66dc61a` is a squash.  It already contains the complete
FastAPI/SQLAlchemy/SQLite backend, the Bootstrap frontend SPA, Dockerfile, and
compose file.  It does **not** contain `poc-browser`; that top-level runtime
appears at `644bb52` (A2).  The backend is never modified or deleted, so the
correct timeline is additive: browser runtime and then a browser deployment are
added alongside the server, not in place of it.  The phantom-provider tests
(`tests/test_arch_scan.py`) are the primary temporal proof.

## Generated `ch` artifacts

`docs/arch/ch/<short>.json` and `.mmd` exist for the original scan anchors:

| Anchor | Commit |
|---|---|
| A0 | `66dc61a` |
| A2 | `644bb52` |
| A5 | `2bdb210` |
| A6 | `f837b0b` |
| A7 | `9710fdf` |
| A8 | `01dd113` |
| A9 | `fb3f682` |

Temporal artifacts add `docs/arch/ch/anchors.json`,
`docs/arch/ch/timeline.md`, `docs/arch/ch/diffs/*.md`, and a short
`docs/arch/ch/README.md` index.

## Temporal layer

Implemented in `src/grail/arch/anchors.py` and `src/grail/arch/diff.py`.
`anchors.py` evaluates every commit in `--from..--to` but only recompiles when a
hard trigger fires or the soft score crosses `0.35`.

### Hard triggers and evidence

The detector implements `H1`–`H12` from proposal §5.1 against a
`TreeSnapshot` (tree metadata plus text of `arch`/`source` paths only; vendor
and generated blobs are never parsed):

| ID | Detection |
|---|---|
| `H1` | manifest add/remove or dependency-set add/remove |
| `H2` | new/removed top-level runtime root (lexicon or runtime-file probe) |
| `H3` | `Dockerfile`/`Containerfile`/compose add/remove/modify |
| `H4` | `.github/workflows/**`, CNAME, Netlify/Vercel/Procfile/Fly change |
| `H5` | new external host used by `fetch`/`fetchImpl`/`EventSource`/`importScripts`/`script.src`/dynamic import |
| `H6` | new model identifier (`*-ONNX`, `.onnx`, `.gguf`, registry `model_ids`) |
| `H7` | new Worker, OPFS, IndexedDB, sql.js database, subprocess, or `.db`/`.sqlite` artifact |
| `H8` | migration, `schema.sql`, or `*.sql` change |
| `H9` | Docker `CMD`/`ENTRYPOINT`, project scripts, package `bin`, `index.html` module entry, or the module entrypoint's direct imports change |
| `H10` | new WebGPU/WASM/SharedArrayBuffer/EventSource/JSONP/service-worker primitive |
| `H11` | dependency crosses runtime ↔ dev |
| `H12` | provider version pin or literal CDN `package@version` change |

Every trigger stores an ID plus sorted evidence strings of the form
`path: detail`. `H5` deliberately requires a runtime access marker in the same
file and ignores URL literals in seed data; this prevents Wikipedia being
declared present merely because `backend/db/seed.py` contains wikipedia.org
company links.

`H12` by itself is classified as `attribute_change`, never as a new anchor.
The index records the provider key, `from`, `to`, evidence path, and the graph
it reuses.

### Soft score

When no hard trigger fires and the fingerprint changed, the proposal's
transparent score is used:

```text
0.30*dependency_delta + 0.25*import_distance + 0.15*tree_churn
+ 0.15*external_surface + 0.10*entrypoint_change + 0.05*config_churn
```

`import_distance` is the fraction of changed source files within two hops of an
entrypoint in the static import graph. The threshold is `0.35`; below it the
commit is recorded as `deferred` and the cumulative diff is rechecked on the
next commit.

### Fingerprint, cache and reuse

`content_fingerprint` reuses the scan fingerprint: `(path, blob_sha, size)` for
every non-excluded entry, prefixed by extractor version and ruleset hash. It
excludes docs, tests, fixtures, generated output, and binaries. A commit whose
architecture-relevant content is unchanged is adopted without extraction.

Snapshots are cached under `build/arch-cache/<owner__name>/` as
`<sha>--<version>--<ruleset-prefix>.json`, keyed by
`(commit, extractor_version, ruleset_hash)`. A second `arch anchors` run loads
the cached payload instead of rescanning extracted commits. Every anchor stores
`commit`, `ts`, `subject`, trigger ids + evidence, `graph_sha256`,
`structural_sha256`, `content_fingerprint`, `reused_from`, and `soft_score`
where applicable.

`structural_sha256` excludes evidence rows. It is used to distinguish "the graph
structurally changed" from "the same graph was re-extracted at a new commit and
the evidence commit was re-attributed". When the structural hash is unchanged,
the earlier payload is adopted and `reused_from` is set, so
`graph_sha256(fb3f682) == graph_sha256(01dd113)`.

### CLI and diff

```sh
PYTHONPATH=src python3.14 -m grail arch anchors \
  --repo build/cache/jpeckenpaugh__ch.git \
  --from 66dc61a --to fb3f682 \
  --out docs/arch/ch/anchors.json \
  --cache-dir build/arch-cache

PYTHONPATH=src python3.14 -m grail arch diff \
  --repo build/cache/jpeckenpaugh__ch.git \
  --a 66dc61a --b fb3f682 \
  --markdown docs/arch/ch/diffs/66dc61a-fb3f682.md \
  --cache-dir build/arch-cache
```

`arch anchors` writes `timeline.md` next to `--out`, prints a compact
anchor/reason/node/edge summary, and (unless `--no-diffs`) writes deterministic
Markdown diffs between consecutive anchors. `arch diff` emits Markdown or JSON
with nodes added/removed/changed, edges added/removed/changed, highlighted
provider additions/removals, and evidence for every entry. `arch scan` is
unchanged.

### `ch` timeline result

The detector evaluates all 27 commits from `66dc61a` to `fb3f682` and produces
13 anchor snapshots plus one attribute-only change:

- all six expected provider/runtime anchors are present: `66dc61a`, `644bb52`,
  `2bdb210`, `f837b0b`, `9710fdf`, `01dd113`;
- `46d6ce9` (docs-only `H2`) and `fb3f682` (favicon/deploy-copy `H4`) are
  `reused` anchors with `reused_from` set and identical `graph_sha256`;
- `32d9482` is an `attribute_change` (`transformers-js` 3.8.0 → 4.2.0), not an
  anchor;
- additional hard-trigger anchors are `272690a` (`H7,H9` seed DB/app),
  `df32424` (`H9` startup import change), `d5f9bfd` (`H4` Pages),
  `a4d0a6c` (`H4` duplicate workflow, reused), and `272bc29` (`H10` JSONP).
  These are required by the proposal's hard-trigger rules and are documented in
  `docs/arch/ch/timeline.md`, which explains the difference from the shorter
  expected set.

Phantom-provider checks pass: Gemma absent before `2bdb210`, GDELT before
`f837b0b`, Currents before `9710fdf`, Wikipedia before `01dd113`.

## Limitations / deviations

- Spans are not materialized in SQLite tables yet; the anchor index is the
  temporal artifact. `structural_sha256` is used for reuse because the current
  extractor attributes evidence to the snapshot commit, which makes
  `graph_sha256` differ on a structurally identical re-extraction.
- Hard-trigger detection reads source/arch blobs for every evaluated commit to
  derive hosts/models/primitives. The snapshot cache avoids re-extraction, not
  the cheap tree/text scan needed to decide reuse.
- `H5` is file-scoped: a file with a runtime access marker contributes all its
  literal hosts. This is conservative and avoids seed-data false positives, but
  a file mixing an API call and documentation URLs could over-report by one
  host.
- `ac3a885` (browser writes/metrics) is skipped by the soft score (`0.095`) and
  has the same structural graph under the current rules. It is recorded as
  `deferred`, not silently dropped.
- Dynamic references that cannot be resolved statically become
  `status=unresolved` nodes/edges with a reason; there is no guessing.
- Vendor code is inventory-only. Minified bundles are never parsed for
  imports; HTML/script references still name their vendored provider.
- The provider registry is data in `providers.py`, not a model. Unknown
  packages become `provider:<package>` and unknown hosts become
  `provider:host:<host>`.

