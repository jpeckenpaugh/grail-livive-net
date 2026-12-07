# Testing GRAIL v0.0.4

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

Reference counts for the committed v0.0.4 export (useful for spot checks):

| Metric | Value |
|---|---:|
| Repos | 26 |
| Commits | 1,183 |
| Anchors | 470 |
| Raw edges | 357 (submodule 6, catalog 74, link 87, mention 188, external 2) |
| Catalog nodes / components / orphans | 26 / 3 / 2 |
| Default Graph view | 26 repos · 57 edges · 2 orphans · 3 components |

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

The target is intentionally destructive and starts from a clean `build/`:

1. `rm -rf build`
2. `scripts/crawl_first_public.py --cohort-file cohorts/ecosystem-2026-12-06.txt`
   — reads the 26 ordered repo URLs (comments/duplicates skipped); the size cap
   (`--max-size-kb`, default 100,000 KB, `0` disables) drops oversized entries and
   prints them.
3. One **full bare clone per repo** into `build/cache/`; no refetch per resolution.
4. Ingest each repo at horizon `2026-12-06T23:59:59Z`, with per-repo failure
   isolation and a commit per repo.
5. Index at **3600s, 86400s, 172800s, 604800s, 2592000s, 7776000s**
   (1h, 1d, 2d, 7d, 30d, 90d) using the per-(repo, SHA) metric cache.
6. `edges.build_all(conn, cache, 604800)` — extract cross-repo edges at the latest
   7d anchor; the crawler prints internal and external own-repo counts.
7. `grail verify` — check invariants; prints `OK fingerprint=<64 hex>`.
8. `grail export` — write `web/data/` (manifest, `graph.json`, per-repo files).
9. Per-repo reports — regenerate `docs/repos/<slug>.md`.

Files produced or refreshed:

| Path | What it is |
|---|---|
| `build/grail.db` | SQLite index (not committed; `build/` is ignored) |
| `build/cache/<owner>__<name>.git` | local bare clones (not committed) |
| `web/data/manifest.json` | export index: repos, horizon, resolutions, sha256, bytes, fingerprint |
| `web/data/graph.json` | ecosystem nodes and typed edges |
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
6. The **constellation** view renders 26 lanes on one shared axis and lets you open
   a lane in Timeline. The **graph** view defaults to
   `26 repositories · 57 edges · 2 orphans · 3 components` (unresolved targets and
   `mention` edges hidden). Unchecking **Hide mention edges** raises the edge count
   to 357; enabling **Show unresolved targets** adds the external own-repo nodes.
7. A repo's panel shows its `references` and `referenced_by` lists from the export.
8. The as-of lookup, `2026-01-01` resolves to the first
   settled 7d anchor (the 2025-09-29 state).
9. Opening DevTools → Network confirms `data/manifest.json` is fetched first, then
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
- `edge` holds the cross-repo edges extracted at the latest 7d anchor.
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
PYTHONPATH=src python3.14 -m grail verify --db build/grail.db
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
