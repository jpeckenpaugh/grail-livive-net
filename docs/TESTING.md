# Testing GRAIL v0.4.0

This document covers the automated suite, the deterministic site build, local
preview, live-site checks, export hash verification, inspection of the SQLite
artifact, and common failures.

Run every command from the repository root (`grail-livive-net/`).

## 0. Prerequisites

```sh
python3.14 --version   # must be 3.14.x
git --version
```

`make` is assumed to be GNU make (macOS and Linux are both fine). The project uses
the Python standard library only — there is nothing to `pip install`.

Network access is required by the integration test and by `make web`, because both
clone repositories (`make web` clones the ecosystem cohort; `make test` clones
`nexttext`).

## 1. Automated tests — `make test`

```sh
make test
```

This runs `python3.14 -m unittest discover -s tests -v` with `PYTHONPATH=src`.
The exact test count is whatever the run reports; do not hardcode it here.

- `tests/test_sessionize.py` — pure unit tests for gap/burst boundaries, the
  `nexttext` shape, and period tiling. These never touch the network.
- `tests/test_nexttext.py` — integration tests covering commit count, the
  resolution curve (4 anchors at 1d, 3 at 2d, 2 at 7d), as-of dormancy, golden
  anchor fixtures, `verify`, report generation, fingerprint stability, and
  corruption detection.
- `tests/test_export.py` — export tests for the manifest, graph hash, SHA-256 and
  byte counts, canonical serialization, ordering, reference lists, and a golden hash.
  These clone the repository and are skipped offline.
- `tests/test_edges.py` — edge-parser unit tests plus a nexttext integration pass
  that asserts an empty graph, one orphan node, and deterministic ordering.

Expected result: every test `ok`, exit status 0. Integration classes are built once
in temporary directories; they do not touch `build/` or `web/`.

Corpus counts change whenever the cohort, horizon, or edge extraction changes. Read
them from the crawl summary or `web/data/manifest.json`. For the committed v0.4.0
snapshot: 89 repos (90 non-fork cohort entries, one empty repo skipped), 2,684
commits, 1,262 anchors, 862 edge occurrences -> 458 spans (457 open). Taxonomy:
86/89 categorized, 39 multi-assignment, 3 uncategorized, 30 tags, 684 tag spans.
Default Graph at the horizon: 210 active edges; as-of 2026-11-06: 84.
Search index: 89 entries. Architecture (ch): 13 anchors, 12 diffs.
Atlas: 8 category spheres + uncategorized, 89 node positions, deterministic `atlas-1`.

### Offline mode

```sh
GRAIL_OFFLINE=1 make test
```

The integration classes are decorated with `@unittest.skipIf(GRAIL_OFFLINE == "1")`, so
this runs only the unit tests and reports the network-backed tests as skipped. Use it
on a plane or when GitHub is unavailable; it is not a substitute for the full suite
in CI.

## 2. Deterministic site build — `make web`

```sh
make web
```

The target rebuilds the DB but preserves the clone cache:

1. `rm -f build/grail.db` — the DB only. `build/cache/*.git` is left in place.
   The crawler also receives `--fresh`, which deletes the DB if present.
2. `scripts/crawl_first_public.py --cohort-file cohorts/ecosystem-2026-12-06.txt`
   — reads the ordered repo URLs (comments/duplicates skipped); the size cap
   (`--max-size-kb`, default 100,000 KB, `0` disables) drops oversized entries and
   prints them.
3. One **full bare clone per repo** into `build/cache/`; an existing clone is reused
   (pass `--refresh` to fetch). No refetch per resolution.
4. Ingest each repo at horizon `2026-12-06T23:59:59Z`, with per-repo failure
   isolation and a commit per repo.
5. Index at **3600s, 86400s, 172800s, 604800s, 2592000s, 7776000s**
   (1h, 1d, 2d, 7d, 30d, 90d) using the per-(repo, SHA) metric cache.
6. `edges.build_all(conn, cache, 604800)` — extract cross-repo edges at **every**
   7d anchor and record `first_seen`/`last_seen`/`occurrences`; the crawler prints
   internal and external own-repo counts.
7. `grail-xkv8` verify (legacy/current entrypoint: `python -m grail verify`) — check invariants; prints `OK fingerprint=<64 hex>`.
8. `grail-xkv8` export (legacy/current entrypoint: `python -m grail export`) — write `web/data/` (manifest, `graph.json` with window and
   spans, per-repo files).
9. Per-repo reports — regenerate `docs/repos/<slug>.md`.

`make clean` remains the full wipe: it removes all of `build/` (DB and clone cache)
and `__pycache__` directories.

### Clone-cache reuse check

Run the build twice and confirm the second run does not re-clone:

```sh
make web
make web
```

On the second run `build/cache/` is already populated, so the crawler should reuse
each `<owner>__<name>.git` rather than hitting the network for them. Watch the crawl
output: a reused clone takes a fraction of the time and there should be no fresh
clone traffic for a repo that already exists. If you want to confirm independently,
record `ls -l build/cache` (or the mtimes) before the second run — they should not
change. Deleting `build/grail.db` alone must not delete any `.git` directory.

If a repo was force-pushed or you need new commits, run
`python3.14 scripts/crawl_first_public.py --refresh ...` (or `make clean` first).

Files produced or refreshed:

| Path | What it is |
|---|---|
| `build/grail.db` | SQLite index (not committed; `build/` is ignored) |
| `build/cache/<owner>__<name>.git` | local bare clones (not committed; reused across `make web`) |
| `web/data/manifest.json` | export index: repos, horizon, resolutions, sha256, bytes, fingerprint |
| `web/data/graph.json` | ecosystem nodes, `window`, and typed edges with spans |
| `web/data/repos/<slug>.json` | one repo export: anchors, metrics, languages, commits, references |
| `docs/repos/<slug>.md` | generated markdown report per repo (committed) |

The export is deterministic. Running `make web` twice should leave
`git status --short -- web/data docs/repos` empty. CI enforces this with
`git diff --exit-code -- web/data docs/repos docs/nexttext-report.md`.

The crawler prints a summary when it finishes: number of cohort URLs, entries
skipped by the size cap, per-repo commit and anchor counts, edge counts, failure
count, and the logical fingerprint. Read the corpus size from that summary (or from
`web/data/manifest.json`) rather than from a number baked into this document.

## 3. Local preview

```sh
python3.14 -m http.server 8765 -d web
```

Open <http://localhost:8765/>.

The server must be rooted at `web/` (the `-d web` flag). Do not open
`web/index.html` via `file://`: browsers block `fetch()` for local files and
`crypto.subtle` requires a secure context (localhost counts as secure).

What to check:

1. The page loads and the repo selector lists every repo from the cohort file in
   file order; `nexttext` is selected by default.
2. Switching repo (try `EuchreGame` and `jpeckenpaugh.github.io`) reloads that
   repo's file and verifies its hash.
3. The resolution control offers **1h, 1d, 2d, 7d, 30d, 90d**. Switching resolution
   changes the anchor count (shorter windows produce more anchors).
4. Clicking an anchor selects it and shows its settled commit SHA, period, and
   metrics (files, bytes, LOC, languages, commits).
5. The timeline/periods tile without gaps from the first public commit to the
   horizon, and the dormancy around 2026 is visible at wide resolutions.
6. The **constellation** view renders one lane per cohort repo on one shared axis
   and lets you open a lane in Timeline. The **graph** view shows catalog nodes and
   typed edges; unchecking **Hide mention edges** and enabling **Show unresolved
   targets** changes the edge/node counts as labeled by the panel (read the counts
   from the panel rather than a fixed number).
7. The **graph as-of** control filters to edges active at the chosen timestamp:
   moving it earlier should drop edges that did not exist yet (`first_seen` after
   the timestamp) and later edges that had not appeared.
8. **Graph compare** two timestamps and confirm the added/removed edge lists match
   the per-edge `first_seen`/`last_seen` spans: an edge is active at `T` when
   `first_seen_ts <= T <= last_seen_ts`.
9. Hover or select an edge: the panel shows `first_seen`, `last_seen`, and
   `occurrences`. A span is a presence interval, so an edge that disappeared and
   reappeared still reports one span with a lower occurrence count — that is
   expected for v0.0.5.
10. **Alias resolution**: references written with a short name resolve to the
    catalog repo when `cohorts/aliases.txt` maps it (or when the name matches
    exactly, or uniquely matches `<name>-livive-net`). Unresolvable names are shown
    as unresolved own-repo targets and are not counted as catalog edges.
11. A repo's panel shows its `references` and `referenced_by` lists from the export,
    each with span fields.
12. The as-of lookup, `2026-01-01` resolves to the first
    settled 7d anchor (the 2025-09-29 state).
13. Opening DevTools → Network confirms `data/manifest.json` is fetched first, then
    `data/graph.json` and the selected repo's `data/repos/<slug>.json`; there should
    be no failed requests.

Stop the server with `Ctrl-C`.

## 4. Live URL checks

The site is published from `web/` to GitHub Pages at
<https://grail.livive.net/>. `web/CNAME` pins the domain and `web/.nojekyll` tells
Pages to serve the files verbatim (important because `web/data/` is not a Jekyll
asset path).

```sh
curl -I https://grail.livive.net/
curl -fsS https://grail.livive.net/data/manifest.json | head
curl -fsS https://grail.livive.net/data/graph.json | head
curl -fsS https://grail.livive.net/data/repos/nexttext.json | head
```

Checks:

- `/` returns `200` and an HTML content type.
- `data/manifest.json` returns `200` and parses as JSON.
- `data/repos/nexttext.json` returns `200` and matches the local export.
- The TLS certificate is valid for `grail.livive.net`.
- The page renders the same data as the local preview. If the live page is stale,
  see the Pages cache notes in Troubleshooting.

Compare local and live manifests:

```sh
curl -fsS https://grail.livive.net/data/manifest.json -o /tmp/live-manifest.json
diff -u web/data/manifest.json /tmp/live-manifest.json
```

A non-empty diff usually means the last deploy has not finished or the committed
export is out of date.

## 5. Hash verification

`manifest.json` records `repos[].sha256` as the SHA-256 of the exact repo-file
bytes. Verify it manually with the platform tools:

```sh
shasum -a 256 web/data/repos/nexttext.json        # macOS
sha256sum web/data/repos/nexttext.json            # Linux
```

Then read the expected value:

```sh
python3.14 - <<'PY'
import json
m = json.load(open("web/data/manifest.json"))
for r in m["repos"]:
    print(r["slug"], r["sha256"], r["bytes"])
PY
```

A portable one-shot check that compares both hash and byte count:

```sh
python3.14 - <<'PY'
import hashlib, json
from pathlib import Path

manifest = json.loads(Path("web/data/manifest.json").read_text())
for repo in manifest["repos"]:
    data = (Path("web/data") / repo["path"]).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    assert digest == repo["sha256"], (repo["slug"], digest, repo["sha256"])
    assert len(data) == repo["bytes"], (repo["slug"], len(data), repo["bytes"])
    print(f"{repo['slug']}: sha256 OK ({len(data)} bytes)")
PY
```

The client performs the same check with `crypto.subtle.digest` before parsing. If
you edit an exported file by hand, the client must reject it with a clear error —
that is the expected behavior, not a bug.

`manifest.graph` carries the same `sha256`/`bytes` pair for `graph.json`; verify it
the same way:

```sh
python3.14 - <<'PY'
import hashlib, json
from pathlib import Path

g = json.loads(Path("web/data/manifest.json").read_text())["graph"]
data = Path("web/data", g["path"]).read_bytes()
assert hashlib.sha256(data).hexdigest() == g["sha256"]
assert len(data) == g["bytes"]
print("graph.json: sha256 OK")
PY
```

### Span and alias checks

`graph.json` must carry a `window` and every edge must carry a well-formed span.
This script checks the invariants without assuming any particular totals:

```sh
python3.14 - <<'PY'
import json
from pathlib import Path

g = json.loads(Path("web/data/graph.json").read_text())
assert g.get("export_schema") == 3, g.get("export_schema")
w = g["window"]
assert w["first_ts"] <= w["last_ts"], w
for e in g["edges"]:
    assert e["first_seen_ts"] <= e["last_seen_ts"], e
    assert e["occurrences"] >= 1, e
    assert w["first_ts"] <= e["first_seen_ts"] and e["last_seen_ts"] <= w["last_ts"], e
print(f"graph window OK; {len(g['edges'])} edges carry valid spans")
PY
```

Alias resolution is data-driven, so verify it through the export rather than a
hardcoded expectation. A reference that used a short name should have a catalog
target (`to_in_catalog: true`) when `cohorts/aliases.txt` maps it (or the name is
exact / uniquely `<name>-livive-net`); otherwise it stays unresolved
(`to_slug: null`, `to_in_catalog: false`). Spot-check one known alias from the file:

```sh
python3.14 - <<'PY'
import json
from pathlib import Path

alias, target = None, None
for line in Path("cohorts/aliases.txt").read_text().splitlines():
    line = line.split("#", 1)[0].strip()
    if line:
        alias, target = line.split()[:2]
        break
if alias is None:
    print("no aliases.txt entries; nothing to check")
else:
    g = json.loads(Path("web/data/graph.json").read_text())
    hits = [e for e in g["edges"] if str(e.get("to_slug", "")).lower() == target.lower()]
    print(f"alias {alias!r} -> {target!r}: {len(hits)} edge(s) resolved at the horizon")
PY
```

## 6. Inspecting the SQLite artifact

`make web` (or `make demo`) leaves `build/grail.db`. Use the `sqlite3` CLI if you
have it:

```sh
sqlite3 build/grail.db '.tables'
sqlite3 build/grail.db 'SELECT key, value FROM meta;'
sqlite3 build/grail.db 'SELECT COUNT(*) AS commits FROM commit_event;'
sqlite3 build/grail.db 'SELECT resolution_s, COUNT(*) AS anchors FROM anchor GROUP BY resolution_s ORDER BY resolution_s;'
sqlite3 build/grail.db 'SELECT COUNT(*) AS edges FROM edge;'
```

Expected highlights:

- `commit_event` has one row per ingested commit at or before the horizon; read the
  total from the query (or the crawler summary), not from a hardcoded number.
- The anchor-count query returns six rows, for `3600, 86400, 172800, 604800,
  2592000, 7776000`, with the count generally shrinking as the resolution grows.
- `edge` holds one row per temporal cross-repo edge; its span is derived from the
  7d anchors where it was observed, and `first_seen`/`last_seen`/`occurrences`
  surface in the export. Read the totals from the query or crawl summary.
- `meta` contains `schema_version`, `tool_version`, and `horizon_ts` (which should be
  the epoch for `2026-12-06T23:59:59Z`).

If `sqlite3` is not installed, use Python:

```sh
python3.14 - <<'PY'
import sqlite3
conn = sqlite3.connect("build/grail.db")
print(conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall())
print(conn.execute("SELECT resolution_s, COUNT(*) FROM anchor GROUP BY resolution_s ORDER BY resolution_s").fetchall())
print(conn.execute("SELECT key, value FROM meta ORDER BY key").fetchall())
PY
```

To confirm the database is internally consistent, rerun:

```sh
PYTHONPATH=src python3.14 -m grail verify --db build/grail.db  # legacy/current builder entrypoint; target: grail-xkv8
```

It prints `OK fingerprint=<64 hex>`. Corrupting a period (for example with an
`UPDATE`) should make it print `FAIL` and exit non-zero — the test suite covers
this.

## 7. Troubleshooting

### Port already in use

`OSError: [Errno 48] Address already in use` means something is on port 8765.

```sh
lsof -nP -iTCP:8765 -sTCP:LISTEN
```

Stop that process, or use another port:

```sh
python3.14 -m http.server 8766 -d web
```

Then open <http://localhost:8766/>. Remember that the path after the port stays `/`
because the server is rooted at `web/`.

### Wrong or missing Python

If `make test` fails with `python3.14: command not found`, the interpreter is not on
`PATH`. Confirm with `python3.14 --version`, install Python 3.14 (for example with
`pyenv install 3.14` or python.org), or override the Makefile variable:

```sh
make test PY=/path/to/python3.14
make web  PY=/path/to/python3.14
```

Python 3.13 or older is not supported: `pyproject.toml` requires `>=3.14`. Symptoms
include syntax/feature errors or `grail` refusing to start.

### GitHub Pages cache / stale live site

After a push, Pages can serve the previous deployment for a minute or two.

1. Check the Actions run for the Pages deployment completed successfully.
2. Hard-reload: `Cmd-Shift-R` (macOS) or `Ctrl-Shift-R` (Linux/Windows).
3. Bypass caches with `curl -H 'Cache-Control: no-cache' -fsS https://grail.livive.net/data/manifest.json`.
4. Confirm `web/.nojekyll` and `web/CNAME` are present in the deployed tree.
5. Confirm DNS for `grail.livive.net` points at GitHub Pages and the certificate is
   issued.
6. If the JSON is stale but the deployment is new, the committed export is probably
   behind the code — run `make web` locally, commit `web/data/` and
   `docs/nexttext-report.md`, and push.

### `make web` fails during clone or tests fail on network

`make test` clones `nexttext`; `make web` clones every repo in
`cohorts/ecosystem-2026-12-06.txt`. Check connectivity with
`git ls-remote https://github.com/jpeckenpaugh/nexttext` (or the failing repo).
Offline, run `GRAIL_OFFLINE=1 make test`; `make web` has no offline mode because it
must ingest the repositories. If one repo is deleted or unreadable, the crawler
records it as a failure, keeps the rest, and prints the failing URL in the summary.

### Export looks different after rebuild

If `git diff --exit-code -- web/data docs/repos docs/nexttext-report.md` fails, the
committed export is stale relative to the code or the horizon. Run `make web` and
commit the refreshed files. Do not hand-edit `web/data/*.json`; the hash check and CI
will reject it.
