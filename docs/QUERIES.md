# Querying GRAIL JSON

The static client answers six questions directly from `manifest.json` and
`repos/<slug>.json`; these SQL statements show the same answers against the
SQLite source. In the JSON, `R` is a resolution in seconds (for example
`604800`) and the matching object is
`resolutions[seconds == R]`.

## 1. Repo as-of a time at a resolution

```sql
SELECT r.url, a.sha, a.state_ts, a.period_start_ts, a.period_end_ts, a.is_genesis
FROM anchor a
JOIN repo r ON r.id = a.repo_id
WHERE r.url = :repo
  AND a.resolution_s = :res
  AND :at >= a.period_start_ts
  AND :at <  a.period_end_ts
ORDER BY r.url;
```

JSON: `resolutions[seconds == R].anchors[]` where
`period_start_ts <= at < period_end_ts`; use `sha`, `state_ts`, `state`,
`is_genesis`.

## 2. Full timeline at a resolution

```sql
SELECT a.sha, a.state_ts, a.period_start_ts, a.period_end_ts,
       a.is_genesis, b.commit_count
FROM anchor a
LEFT JOIN burst b ON b.id = a.burst_id
WHERE a.repo_id = :repo_id AND a.resolution_s = :res
ORDER BY a.period_start_ts, a.sha;
```

JSON: `resolutions[seconds == R].anchors[]` in order, reading `sha`, `state_ts`,
`period_start_ts`, `period_end_ts`, `is_genesis`, `commits`.

## 3. Anchor detail (metrics + languages)

```sql
SELECT a.sha, a.tree_sha, a.state_ts, a.is_genesis,
       m.files, m.bytes, m.loc_total, m.test_files, m.test_loc,
       m.docs_bytes, m.readme_bytes, m.direct_deps, m.artifact_bytes
FROM anchor a
JOIN anchor_metric m ON m.anchor_id = a.id
WHERE a.repo_id = :repo_id AND a.sha = :sha;

SELECT language, files, loc, bytes
FROM anchor_language
WHERE anchor_id = :anchor_id
ORDER BY loc DESC, language;
```

JSON: `resolutions[].anchors[sha == S].metrics.*` and
`.languages[]` (`name`, `files`, `loc`, `bytes`).

## 4. Resolution curve (anchors per resolution)

```sql
SELECT resolution_s, COUNT(*) AS anchors
FROM anchor
WHERE repo_id = :repo_id
GROUP BY resolution_s
ORDER BY resolution_s;
```

JSON: `resolutions[]` (`seconds`, `label`) with one element per resolution;
each element's `anchors` array length is the count. `manifest.repos[].resolutions`
lists the same ascending resolution values.

## 5. Language mix at an anchor

```sql
SELECT l.language, l.files, l.loc, l.bytes
FROM anchor_language l
JOIN anchor a ON a.id = l.anchor_id
WHERE a.repo_id = :repo_id AND a.sha = :sha
ORDER BY l.loc DESC, l.language ASC;
```

JSON: `resolutions[].anchors[sha == S].languages[]`, already sorted by
descending `loc` then ascending `name`.

## 6. Delta between two anchors (files/bytes/loc/tests/docs)

```sql
WITH a AS (
  SELECT m.* FROM anchor_metric m
  JOIN anchor x ON x.id = m.anchor_id
  WHERE x.repo_id = :repo_id AND x.sha = :sha_a
), b AS (
  SELECT m.* FROM anchor_metric m
  JOIN anchor x ON x.id = m.anchor_id
  WHERE x.repo_id = :repo_id AND x.sha = :sha_b
)
SELECT b.files       - a.files       AS files_delta,
       b.bytes       - a.bytes       AS bytes_delta,
       b.loc_total   - a.loc_total   AS loc_delta,
       b.test_files  - a.test_files  AS test_files_delta,
       b.test_loc    - a.test_loc    AS test_loc_delta,
       b.docs_bytes  - a.docs_bytes  AS docs_bytes_delta
FROM a, b;
```

JSON: subtract the same fields from two anchor objects at
`resolutions[].anchors[sha == S].metrics`: `files`, `bytes`, `loc`,
`tests.files`, `tests.loc`, `docs_bytes`.

## 7. Outgoing references for a repo

Every edge is a span over the anchors where it was observed (export contract v3).

```sql
SELECT COALESCE(dr.name, s.dst_url) AS to_name,
       s.dst_url                       AS to_url,
       s.dst_repo_id IS NOT NULL       AS to_in_catalog,
       s.edge_type                     AS type,
       s.evidence_path                 AS path,
       s.first_seen_ts, s.last_seen_ts, s.occurrences
FROM edge_span s
LEFT JOIN repo dr ON dr.id = s.dst_repo_id
WHERE s.src_repo_id = :repo_id
ORDER BY to_name, to_url, s.edge_type, s.evidence_path;
```

JSON: `repos/<slug>.json` → `references[]`, already sorted by `to_slug`/`to_url`,
then `type`, then `path`. Each entry adds `first_seen_ts`, `first_seen`,
`last_seen_ts`, `last_seen`, and `occurrences`. Targets outside the current
catalog have `to_in_catalog: false` and `to_slug: null`.

## 8. Incoming references for a repo

```sql
SELECT sr.name          AS from_name,
       sr.url           AS from_url,
       s.edge_type      AS type,
       s.evidence_path  AS path,
       s.first_seen_ts, s.last_seen_ts, s.occurrences
FROM edge_span s
JOIN repo sr ON sr.id = s.src_repo_id
WHERE s.dst_repo_id = :repo_id
ORDER BY sr.name, s.edge_type, s.evidence_path;
```

JSON: `repos/<slug>.json` → `referenced_by[]`, sorted by `from_slug`, then
`type`, then `path`, with the same span fields.

## 9. Graph degrees, components, and orphans

An edge span is **active at `:at`** when
`first_seen_ts <= :at <= last_seen_ts`. The default `:at` is the horizon.

```sql
-- Degrees restricted to repos in the catalog, using spans active at :at.
WITH catalog AS (
  SELECT id FROM repo
), active AS (
  SELECT s.* FROM edge_span s
  WHERE s.first_seen_ts <= :at AND s.last_seen_ts >= :at
), out_deg AS (
  SELECT a.src_repo_id AS repo_id, COUNT(*) AS n
  FROM active a JOIN catalog c ON c.id = a.dst_repo_id
  GROUP BY a.src_repo_id
), in_deg AS (
  SELECT a.dst_repo_id AS repo_id, COUNT(*) AS n
  FROM active a JOIN catalog c ON c.id = a.dst_repo_id
  GROUP BY a.dst_repo_id
)
SELECT r.id,
       COALESCE(out_deg.n, 0) AS out_degree,
       COALESCE(in_deg.n, 0)  AS in_degree,
       COALESCE(out_deg.n, 0) + COALESCE(in_deg.n, 0) = 0 AS orphan
FROM repo r
LEFT JOIN out_deg ON out_deg.repo_id = r.id
LEFT JOIN in_deg  ON in_deg.repo_id  = r.id
ORDER BY r.created_ts, r.name;
```

JSON: `graph.json` → `nodes[]` with `out_degree`, `in_degree`, `component`,
and `orphan`; the export emits every span so the client can recompute the active
set for any `:at` from `first_seen_ts <= :at <= last_seen_ts`. Each `edges[]`
entry carries `first_seen_ts`, `first_seen`, `last_seen_ts`, `last_seen`, and
`occurrences`. `window` (`first_ts`/`first`/`last_ts`/`last`) covers every span
in the database. `edges[]` is sorted by `from_slug`, `to_slug`, `type`, `path`;
`component` ids are assigned over the undirected graph restricted to catalog
nodes, in `nodes[]` order. `manifest.graph.sha256` is the SHA-256 of the exact
`graph.json` bytes.

Own-repo references resolve case-insensitively by exact name, then through
`cohorts/aliases.txt` (`alias target`), then by a unique `<name>-livive-net`
match. Unresolved names stay as external own-repo edges (`to_slug: null`).
