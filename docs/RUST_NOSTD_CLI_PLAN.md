# Build A — `grail-rs`, a `#![no_std]` native CLI

Status: scoped, not implemented.
Target: a native OS binary that does not link Rust `std`, runs offline against SQLite
and/or canonical JSON, can translate between them, and carries its own manual.

## Premise

"`no_std`" here means **no Rust standard library**, not bare metal. The binary still
uses the platform C runtime (`libc`) and a SQLite C library (`libsqlite3`). It is a
normal OS process with explicit, auditable dependencies:

```
grail-rs (Rust, #![no_std] + alloc)
  ├── libc: argv, files, stdout/stderr, exit, malloc
  ├── libsqlite3: SQLite file access (dynamic first; bundled optional)
  ├── allocator: libc malloc-backed
  ├── panic handler: write a deterministic error and exit non-zero
  └── embedded manual: Markdown + JSON capabilities + AGENTS/SKILL text
```

This is not a freestanding kernel image and does not implement SQLite in Rust.

## Non-goals

- Replacing the Python crawler, clone logic, metrics, taxonomy, or architecture scan.
- Generic arbitrary-schema SQLite↔JSON conversion.
- Network access of any kind.
- Executing repository code.
- Bare-metal targets without libc/SQLite.
- Bit-for-bit parity with every Python command in the first phase.

## Deliverables

### 1. `grail-rs-core` (`#![no_std]` + `alloc`)

- Canonical view-model types: repo, commit, anchor, metric, edge, span, category,
  tag, arch snapshot, search entry.
- Canonical JSON reader/writer: sorted keys, 2-space indent, one trailing newline,
  fixed float rounding, no wall-clock.
- Schema constants: export schema, graph schema, arch schema, manual version.
- Translation rules for the GRAIL schema (SQLite → view model → JSON, JSON → rows).
- Hashing: SHA-256 over canonical bytes; logical fingerprint helpers.
- Query logic over an abstract `Store` trait: state as-of, timeline, search, graph,
  arch lookup, review.

### 2. `grail-rs-sqlite`

- Direct `libsqlite3` FFI (no `rusqlite`; it is std).
- Open read-only by default; `--write` required for import.
- Prepared statements for fixed queries; no string-built SQL.
- Schema/version check; `PRAGMA integrity_check` on import; foreign keys on.
- Dynamic linking first (system SQLite); optional bundled C later.

### 3. `grail-rs` binary (`#![no_std]`)

- libc-backed argv/env/files/stdout/stderr/exit.
- `--help`, `--version`, `--schema`, `--json`.
- Commands:
  - `verify --db`
  - `export --db --out`
  - `import --data --db` (explicit write)
  - `state --db|--data --repo --as-of --json`
  - `timeline --db|--data --repo --resolution --json`
  - `search --db|--data --query --json`
  - `graph --db|--data --as-of --json`
  - `arch --db|--data --repo --at --json`
  - `review --db --data --json`
  - `doctor`
  - `manual`
  - `capabilities`
- Stable exit codes and JSON error objects.

### 4. The manual, compiled in

Single source directory:

```
manual/
  manual.md          # human manual: install, commands, examples, limits
  capabilities.json  # command/flag/schema/exit-code manifest
  AGENTS.md          # agent operating instructions
  SKILL.md           # trigger/use guidance for agent skills
  errors.md          # error taxonomy
```

Build-time `include_bytes!` embeds all five. The binary exposes:

- `grail-rs manual` — human manual (embedded Markdown)
- `grail-rs manual --json` — structured sections/examples
- `grail-rs manual --agents` — embedded AGENTS.md
- `grail-rs manual --skill` — embedded SKILL.md
- `grail-rs capabilities` — JSON manifest
- `grail-rs doctor` — verifies binary version, manual hash, schema versions,
  linked SQLite version, read-only default, and JSON canonicalization self-test
- `grail-rs --schema` — machine-readable output schemas
- `grail-rs --help` — generated from the same command metadata

No manual file on disk is required at runtime. `capabilities` reports the manual
hash so an agent can verify it is reading the manual that belongs to that binary.

## "Instruction manual included" — what it means here

For a `no_std` binary in this corpus, it means the manual is **part of the artifact**,
not a README that drifts beside it:

- **Offline by construction.** No docs server, no network, no external file. The
  manual travels inside the binary.
- **Versioned with the binary.** The manual hash and binary version are emitted
  together; a mismatch is a `doctor` failure.
- **Three audiences, one source.**
  - humans: `--help`, `manual`, examples;
  - agents: `capabilities`, `manual --agents`, `manual --skill`, `--json`;
  - machines: `--schema`, exit codes, JSON errors.
- **No hidden behavior.** Every command, flag, schema, error code, and limit is
  listed in `capabilities.json`; the help text is generated from it.
- **Deterministic prose.** The embedded manual is a fixed byte string with a hash;
  it does not depend on locale, time, or environment.
- **Agent-safe defaults.** Read-only unless `--write`; no network; no execution;
  bounded results; explicit `doctor` and `capabilities` checks.
- **Corpus-native.** The manual states provenance, limits, and failure modes rather
  than presenting a polished façade. "No vanity machines" applies to the docs too.

This is what "comes with the instruction manual included" means in your world: a
self-describing appliance, not a binary plus a wiki.

## Acceptance criteria

1. **No Rust std linkage:** `otool -L` / `ldd` shows libc and libsqlite3, not
   `libstd`/`libstd-*`.
2. **Byte parity:** Rust export of the current DB matches the committed Python
   `web/data` bytes, including `manifest.json`, `graph.json`, per-repo files,
   `search.json`, and arch artifacts.
3. **Round trip:** Python export → Rust import → Rust export is byte-identical.
4. **Manual evidence:** `doctor` verifies manual hash, schema versions, SQLite
   version, and canonicalization self-test; exits non-zero on mismatch.
5. **Agent contract:** `capabilities --json` lists every command/flag/exit code;
   `manual --agents` and `manual --skill` are non-empty and version-matched.
6. **Read-only by default:** export/query cannot write; import requires `--write`.
7. **Determinism:** repeated runs produce identical bytes; no wall-clock, locale, or
   hash-map iteration in output.
8. **Failure behavior:** malformed JSON, missing tables, wrong schema, missing
   SQLite, and unsupported flags all return stable JSON errors and documented codes.
9. **Size/startup:** target small binary; record size and startup time in `doctor`.
10. **Platforms:** macOS arm64 first; Linux x86_64 second; Windows documented as
    untested or out of scope.

## Phases

1. **Core + manual skeleton** — types, canonical JSON, command metadata, embedded
   manual/capabilities, `doctor`, `--help`, `--schema`.
2. **SQLite read** — FFI, fixed queries, `verify`, `state`, `timeline`, `search`,
   `graph`, `arch`, `review`.
3. **SQLite → JSON export** — byte parity with Python on one repo, then 89.
4. **JSON → SQLite import** — schema validation, transaction, round-trip parity.
5. **Hardening** — JSON-only mode, malformed inputs, size, Linux, manual review.

## Risks

- Canonical JSON differences (`serde_json` formatting vs Python).
- libsqlite3 version/linkage variance across platforms.
- `no_std` panic/allocator/file error handling.
- Manual drift if generated text is not checked in `doctor`.
- Scope creep toward the crawler.
- "No_std" may still be interpreted as freestanding by others; the manual must state
  the libc/SQLite dependency explicitly.

## Open decisions

1. Dynamic `libsqlite3` vs bundled C for the first binary.
2. Exact command subset for phase 1 (`verify` + `state` + `manual` recommended).
3. Whether `manual.html`/roff output is needed, or Markdown + JSON is enough.
4. Whether the Rust binary should ever write `web/data` directly or only to `--out`.
