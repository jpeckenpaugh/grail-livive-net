# Rename / Split: `grail-xkv8` (builder) and `grail-cli` (query client)

Status: naming decided; migration partially applied (2026-12-07)
Date: 2026-12-07

## Summary

**GRAIL** is the system/architecture/concept (the indexed vessel + its contracts). The tooling splits into two explicitly named roles:

- **`grail-xkv8`** — the Python **excavator/builder/indexer** tool. It does the upfront build-time work: clone git history, walk commits, settle anchors, compute metrics/edges/taxonomy, verify, and export durable canonical artifacts (DB + JSON).
- **`grail-cli`** — the Rust **read-only command-line interface client**. It lets an agent/user run queries across an excavated GRAIL database/export at runtime.

Short form:

> Run `grail-xkv8` to excavate and assemble the grail. Use `grail-cli` to draw answers from it.

## Reasoning

### Role split (GSA analogy)

- **`grail-xkv8` = indexer/crawler/builder** (like Google Search Appliance indexer bots): periodic, operational, state-producing.
- **`grail-cli` = search/analysis client** (like a search API/CLI): primary runtime surface, read-only, agent-facing.

The primary use case is not indexing git repos; it is analyzing and understanding code and how components work together over time. The builder exists to produce the trustworthy artifact that the CLI queries.

### Agent entry paths (important)

1. **Build path (deterministic, tool user):** an agent runs `grail-xkv8` as a deterministic toolset call to excavate/build durable artifacts (DB + canonical export). It should not assemble GRAIL data ad hoc or in non-reproducible ways.
2. **Query path (runtime, tool user):** an agent runs `grail-cli` against an already compiled/excavated GRAIL (DB/export) to search and analyze it. This is read-only and does not rebuild the corpus.
3. **Tooling path (tool builder):** an agent works on the `grail-xkv8` or `grail-cli` code/docs/tests themselves (changing the tools, not using them as runtime interfaces). This path follows normal development workflow and should preserve the deterministic/read-only contracts of paths 1 and 2.

### Why `xkv8`

`xkv8` is a compact token for **excavate**:

- `excavate` = 8 letters (`e x c a v a t e`).
- `x` = cross/examine across domains (interrogate X to find Y).
- `kv` = key/value traces extracted from evidence.
- `8` = the 8-letter word; also echoes “-ate”. (Nice resonance: current taxonomy has 8 categories, but the name is not bound to that count.)

The excavator metaphor fits the builder’s job: dig through sedimented git history, recover scattered fragments (commits, trees, manifests, architecture traces), examine how they fit, and reconstruct the structure/purpose of systems that cannot be observed directly.

### Why `grail-cli` for the read-only client

**GRAIL** is the vessel/artifact/system being consulted. `grail-cli` is the runtime command-line client that reads it. The name makes the role explicit (CLI/query client) while keeping “GRAIL” as the primary concept. “Draw from the grail” maps naturally to read-only queries (state/as-of/search/graph/arch/timeline).

## Collision (current state)

Today the name `grail` is overloaded and points at the Python builder.

### Current Python builder identities

- Python package name: `grail` (`pyproject.toml` `[project].name = "grail"`)
- Console script: `grail = "grail.cli:main"` (`pyproject.toml` `[project.scripts]`)
- Module path: `src/grail/...` (`python -m grail ...`)
- CLI prog: `prog="grail"` (`src/grail/cli.py`)
- Tool meta key: `[tool.grail]` (`pyproject.toml`)
- DB default path: `build/grail.db` (Makefile/scripts/docs)
- Env/import path: `PYTHONPATH=src` + `from grail ...`

### Where it appears (migration surface)

- `pyproject.toml` — package/script/tool metadata.
- `Makefile` — `python -m grail ...` targets (`init/add/index/verify/export/search/report/arch`).
- `scripts/*.py` — `from grail ...`, DB paths, user-facing strings.
- `src/grail/**` — package name, imports, CLI program name, help text.
- `tests/**` — imports and CLI invocations.
- `schema.sql` / DB naming / artifact names — `grail.db`, fingerprints/manifests (evaluate carefully; may keep as artifact name).
- `docs/**` and `README.md` — command examples and terminology.
- `web/**` — product copy may say “GRAIL”; UI labels should distinguish builder vs. query client only where relevant.
- `.github/workflows/**` (if present) — CI commands.

### Current Rust read-only client seed

- `grail-cli/` crate/binary (milestone 1) — pure-Rust, zero-dep, read-only CLI over canonical `web/data` exports. Former `grail-rs` name is obsolete.

### Name collision to avoid

- **Do not use `grail-agent`** for the builder. “Agent” is overloaded (AI agent = consumer of GRAIL).
- **Do not keep `grail` meaning the builder** once the runtime CLI is introduced; that makes the maintenance pipeline look primary.
- **Do not call both tools `grail`** in docs without a qualifier during transition.
- **Prefer `grail-cli` (not `grail-rs`)** for the Rust read-only client name in docs/code.

## Target state

| Concept | Name | Role |
|---|---|---|
| System/architecture/concept | **GRAIL** | The indexed vessel, contracts, and query model |
| Builder/indexer pipeline | `grail-xkv8` | Python, excavates git history and builds durable canonical DB/export artifacts |
| Runtime query client | `grail-cli` | Rust, read-only command-line interface for agents/users to query excavated GRAIL data |
| Python module (transitional) | `grail` or `grail_xkv8` | Implementation detail; decide during migration (alias first) |
| DB artifact | `build/grail.db` (keep, optional alias later) | Canonical local index artifact; renaming is low value/high churn |
| Web export | `web/data/*` | Canonical query artifact consumed by `grail-cli` and web UI |

### Command identity

Builder (Python, build-time, mutating/building):

```sh
grail-xkv8 init --db build/grail.db
grail-xkv8 add --url ... --horizon ...
grail-xkv8 index --resolution 7d
grail-xkv8 edges --resolution 7d
grail-xkv8 taxonomy --resolution 7d
grail-xkv8 export --db build/grail.db --out web/data
grail-xkv8 verify --db build/grail.db
```

Query client (Rust, runtime, read-only):

```sh
grail-cli state --data web/data --repo nexttext --as-of 2026-01-01 --resolution 7d --json
grail-cli timeline --data web/data --repo nexttext --resolution 7d
grail-cli search --data web/data --query wasm
grail-cli graph --data web/data --as-of 2026-12-07T00:00:00Z
grail-cli arch --data web/data --repo ch
grail-cli doctor --data web/data
```

## Migration plan

### Phase 0 — Document and freeze vocabulary (this doc)

- Use **GRAIL Builder / `grail-xkv8`** and **GRAIL CLI / `grail-cli`** in new docs.
- Stop calling the Python builder “the CLI” without qualification.

### Phase 1 — Rename the Rust read-only client to `grail-cli` (done for seed)

- Renamed `grail-rs/` package/binary to `grail-cli/` (`grail-cli`).
- Help banner: “GRAIL CLI (read-only query/analysis client)”.
- `grail-rs` name is obsolete (no temporary alias kept).
- Add/keep `capabilities`, `manual`, `doctor` as agent-facing contract (follow-up as needed).

### Phase 2 — Introduce `grail-xkv8` as Python builder entrypoint (partially done)

- Console script `grail-xkv8 = "grail.cli:main"` is primary. (done)
- `grail = ...` remains as a temporary deprecated console alias that prints a warning pointing to `grail-xkv8`. (done)
- Python module/package remains `grail` (`python -m grail ...` still works). (current/intentional)
- Makefile/scripts/CI/docs still invoke `python -m grail` in places; migrate invocations deliberately when ready (not this docs-only pass).

### Phase 3 — Rename Python package/module (optional, higher churn)

- Decide whether to keep internal package `grail` (low churn) or rename to `grail_xkv8` (fully consistent).
- Recommended: **defer module rename** until entrypoint/docs are migrated; module rename touches every import/test.

### Phase 4 — Docs and contract cleanup

- README: “GRAIL” = system/architecture/concept; “`grail-xkv8`” = builder/excavator pipeline; “`grail-cli`” = read-only query client.
- Add `docs/CLI_QUERY.md` (agent-facing) and `docs/CLI_BUILDER.md` (operator-facing).
- Update `docs/RUST_NOSTD_CLI_PLAN.md` naming to `grail-cli` (query client) and `grail-xkv8` (producer).

## Compatibility / guardrails

- No behavior changes during rename phases except command names/warnings.
- Keep `build/grail.db` path stable initially to avoid breaking scripts.
- Do not make the read-only `grail-cli` write DB/files or fetch git.
- Do not reuse “agent” for builder naming.
- Preserve deterministic build/export behavior and existing tests.

## Open decisions

1. Rust crate layout: ~~rename `grail-rs/` dir to `grail-cli/`~~ resolved (`grail-cli/`).
2. Python compatibility alias period: keep deprecated `grail` builder alias for one release or until docs/CI are migrated.
3. Internal Python module rename (`grail` -> `grail_xkv8`): defer or do.
4. Artifact rename (`grail.db` -> `xkv8.db`/other): likely not worth it; treat as “grail index artifact”.
5. Whether builder should also gain a `query` subcommand later (not needed; separate binaries are clearer).
