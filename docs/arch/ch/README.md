# `ch` architecture artifacts

Deterministic, time-aware extraction for `github.com/jpeckenpaugh/ch` at
`build/cache/jpeckenpaugh__ch.git`. No network; no worktree checkout; no
repository code is executed.

## Index

| Artifact | Contents |
|---|---|
| [`anchors.json`](anchors.json) | full anchor index: triggers, evidence, fingerprints, graph hashes, reuse links, soft scores, attribute-only changes, skipped commits |
| [`timeline.md`](timeline.md) | human-readable timeline and reconciliation with the expected A0/A2/A5/A6/A7/A8 set |
| [`diffs/`](diffs/) | Markdown diff between consecutive detected anchors |
| `<short-sha>.json` / `.mmd` | canonical snapshot and Mermaid projection for the original scan anchors |

## Anchor snapshots

Detector labels are sequential. Cross-reference by commit:

| Commit | Detector | Kind | Trigger | Graph |
|---|---|---|---|---|
| `66dc61a` | A0 | root | — | server baseline |
| `46d6ce9` | A1 | reused | `H2` | same as `66dc61a` (docs only) |
| `644bb52` | A2 | hard | `H7,H10` | browser worker + OPFS + sql.js/WASM |
| `272690a` | A3 | hard | `H7,H9` | seed DB + browser app entrypoint |
| `df32424` | A4 | hard | `H9` | workspace/schema startup imports |
| `d5f9bfd` | A5 | hard | `H4` | GitHub Pages deployment |
| `a4d0a6c` | A6 | reused | `H4` | duplicate deploy workflow; same graph as `d5f9bfd` |
| `2bdb210` | A7 | hard | `H5,H6,H9,H10` | Gemma + Transformers.js + WebGPU |
| `f837b0b` | A8 | hard | `H5` | GDELT |
| `272bc29` | A9 | hard | `H10` | JSONP transport |
| `9710fdf` | A10 | hard | `H5` | Currents |
| `01dd113` | A11 | hard | `H5` | Wikipedia |
| `fb3f682` | A12 | reused | `H4` | favicon deploy copy; same graph as `01dd113` |

`32d9482` (Transformers.js `3.8.0 → 4.2.0`) is an `attribute_change`, not an
anchor; its graph is reused from `2bdb210`.

## Regenerate

Builder commands below use the legacy/current entrypoint (`python -m grail ...`; module/package still `grail`; target command: `grail-xkv8`).

```sh
PYTHONPATH=src python3.14 -m grail arch anchors \
  --repo build/cache/jpeckenpaugh__ch.git \
  --from 66dc61a --to fb3f682 \
  --out docs/arch/ch/anchors.json \
  --cache-dir build/arch-cache
```

Add a one-off Markdown/JSON diff with:

```sh
PYTHONPATH=src python3.14 -m grail arch diff \
  --repo build/cache/jpeckenpaugh__ch.git \
  --a 66dc61a --b fb3f682 \
  --markdown /tmp/ch-66dc61a-fb3f682.md \
  --cache-dir build/arch-cache
```
