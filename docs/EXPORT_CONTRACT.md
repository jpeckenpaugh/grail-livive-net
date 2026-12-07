# Export Contract — `export_schema: 1`

This file is the interface between the `grail-xkv8` builder export (SQLite → JSON) and the static client.
Both sides must implement it exactly. Extend only by adding fields; never rename or
change types within a major schema.

## Command (builder)

Legacy/current entrypoint (module/package still `grail`; target command: `grail-xkv8`):

```
python -m grail export --db <path> --out <dir> [--repo <url-or-name>]
```

Writes:

```
<dir>/manifest.json
<dir>/repos/<slug>.json
```

`slug` is the repo `name` (`nexttext`). If a name ever collides, the exporter appends
`-<owner>`; the slug is always declared in the manifest.

## Determinism

- Repo files contain **no wall-clock or transaction-time fields** (`first_seen` stays in SQLite).
- Serialization is canonical: `json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False)`
  followed by exactly one trailing newline.
- `manifest.repos[].sha256` is the SHA-256 of the exact repo-file bytes.
- The same DB + same code must produce byte-identical files.

## `manifest.json`

```json
{
  "export_schema": 1,
  "tool_version": "0.2.0",
  "horizon_ts": 1794009599,
  "horizon": "2026-11-06T23:59:59Z",
  "repos": [
    {
      "slug": "nexttext",
      "url": "github.com/jpeckenpaugh/nexttext",
      "host": "github.com",
      "owner": "jpeckenpaugh",
      "name": "nexttext",
      "path": "repos/nexttext.json",
      "sha256": "<64 hex>",
      "bytes": 12345,
      "fingerprint": "<64 hex>",
      "resolutions": [3600, 86400, 172800, 604800, 2592000, 7776000]
    }
  ]
}
```

`resolutions` lists the `resolution_s` values present for that repo, ascending.

## `repos/<slug>.json`

```json
{
  "export_schema": 1,
  "tool_version": "0.2.0",
  "repo": {
    "slug": "nexttext",
    "url": "github.com/jpeckenpaugh/nexttext",
    "host": "github.com",
    "owner": "jpeckenpaugh",
    "name": "nexttext",
    "is_fork": false,
    "created_ts": 1759125571,
    "created": "2025-09-29T05:59:31Z"
  },
  "horizon_ts": 1794009599,
  "horizon": "2026-11-06T23:59:59Z",
  "fingerprint": "<64 hex>",
  "resolutions": [
    {
      "seconds": 604800,
      "label": "7d",
      "anchors": [
        {
          "sha": "<40 hex>",
          "short": "<8 hex>",
          "tree_sha": "<40 hex>",
          "state_ts": 1759151279,
          "state": "2025-09-29T13:07:59Z",
          "period_start_ts": 1759125571,
          "period_start": "2025-09-29T05:59:31Z",
          "period_end_ts": 1792460951,
          "period_end": "2026-10-20T01:49:11Z",
          "is_genesis": true,
          "commits": 27,
          "metrics": {
            "files": 20,
            "bytes": 52158,
            "loc": 1375,
            "binary_files": 0,
            "vendored_files": 0,
            "generated_files": 0,
            "dir_depth_max": 2,
            "largest_file_bytes": 12000,
            "tests": { "files": 3, "loc": 214 },
            "docs_bytes": 24423,
            "readme_bytes": 8000,
            "has_agents_md": false,
            "ci_workflows": 0,
            "submodules": { "own": 0, "external": 0 },
            "direct_deps": 2,
            "artifacts_bytes": 0
          },
          "languages": [
            { "name": "Python", "files": 12, "loc": 1080, "bytes": 48210 }
          ]
        }
      ]
    }
  ],
  "commits": [
    {
      "sha": "<40 hex>",
      "short": "<8 hex>",
      "ts": 1759125571,
      "iso": "2025-09-29T05:59:31Z",
      "message": "initial commit",
      "additions": 120,
      "deletions": 0,
      "files_changed": 7,
      "is_merge": false,
      "is_bot": false
    }
  ]
}
```

## Ordering and labels

- `resolutions[]`: ascending `seconds`.
- `anchors[]`: ascending `period_start_ts`, then `sha`.
- `languages[]`: descending `loc`, then ascending `name`.
- `commits[]`: ascending `ts`, then `sha`.
- Resolution label: exact days → `Nd`; exact hours → `Nh`; exact minutes → `Nm`; else `Ns`.

## Types

- Timestamps: integers (unix seconds, UTC) in `*_ts`; ISO-8601 `Z` strings in the sibling field.
- Booleans are real JSON booleans (`is_genesis`, `is_fork`, `is_merge`, `is_bot`, `has_agents_md`).
- Counts and sizes are integers. No floats anywhere. (v2 relaxes this for
  `confidence` only; see `docs/EXPORT_CONTRACT_V2.md`.)

## Client obligations

1. Fetch `manifest.json` first.
2. Select a repo; fetch its file as `ArrayBuffer`.
3. Verify `sha256(bytes) === manifest.repos[].sha256` with `crypto.subtle.digest`.
4. Parse only after verification succeeds; show a clear error otherwise.
5. Never write to `data/`.
