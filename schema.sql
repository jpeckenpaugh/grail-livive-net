-- GRAIL v0.0.1 schema
-- Timestamps are unix seconds, UTC. Identifiers are stable; derived tables are rebuildable.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS crawl_run (
  id           INTEGER PRIMARY KEY,
  horizon_ts   INTEGER NOT NULL,
  started_at   INTEGER NOT NULL,
  finished_at  INTEGER,
  tool_version TEXT NOT NULL,
  status       TEXT NOT NULL DEFAULT 'running'
);

CREATE TABLE IF NOT EXISTS repo (
  id              INTEGER PRIMARY KEY,
  host            TEXT NOT NULL,
  owner           TEXT NOT NULL,
  name            TEXT NOT NULL,
  url             TEXT NOT NULL UNIQUE,
  clone_url       TEXT NOT NULL,
  is_fork         INTEGER NOT NULL DEFAULT 0,
  fork_parent_url TEXT,
  created_ts      INTEGER,
  first_seen_ts   INTEGER NOT NULL,
  archived        INTEGER NOT NULL DEFAULT 0,
  deleted         INTEGER NOT NULL DEFAULT 0,
  UNIQUE (host, owner, name)
);

CREATE TABLE IF NOT EXISTS commit_event (
  repo_id       INTEGER NOT NULL REFERENCES repo(id) ON DELETE CASCADE,
  sha           TEXT    NOT NULL,
  author_ts     INTEGER,
  committer_ts  INTEGER NOT NULL,
  parent_count  INTEGER NOT NULL DEFAULT 0,
  is_merge      INTEGER NOT NULL DEFAULT 0,
  is_bot        INTEGER NOT NULL DEFAULT 0,
  message       TEXT,
  additions     INTEGER,
  deletions     INTEGER,
  files_changed INTEGER,
  tree_sha      TEXT,
  PRIMARY KEY (repo_id, sha)
);
CREATE INDEX IF NOT EXISTS idx_commit_event_repo_time ON commit_event(repo_id, committer_ts);

CREATE TABLE IF NOT EXISTS burst (
  id           INTEGER PRIMARY KEY,
  repo_id      INTEGER NOT NULL REFERENCES repo(id) ON DELETE CASCADE,
  resolution_s INTEGER NOT NULL,
  started_ts   INTEGER NOT NULL,
  ended_ts     INTEGER NOT NULL,
  commit_count INTEGER NOT NULL,
  additions    INTEGER,
  deletions    INTEGER,
  first_sha    TEXT NOT NULL,
  last_sha     TEXT NOT NULL,
  UNIQUE (repo_id, resolution_s, started_ts)
);

CREATE TABLE IF NOT EXISTS anchor (
  id              INTEGER PRIMARY KEY,
  repo_id         INTEGER NOT NULL REFERENCES repo(id) ON DELETE CASCADE,
  resolution_s    INTEGER NOT NULL,
  burst_id        INTEGER REFERENCES burst(id) ON DELETE SET NULL,
  sha             TEXT    NOT NULL,
  tree_sha        TEXT,
  state_ts        INTEGER NOT NULL,  -- settle point = last commit of the burst
  period_start_ts INTEGER NOT NULL,  -- first commit of the repo, then previous settle
  period_end_ts   INTEGER,           -- next settle, or horizon
  observed_at     INTEGER NOT NULL,
  is_genesis      INTEGER NOT NULL DEFAULT 0,
  UNIQUE (repo_id, resolution_s, sha)
);
CREATE INDEX IF NOT EXISTS idx_anchor_period
  ON anchor(repo_id, resolution_s, period_start_ts, period_end_ts);

CREATE TABLE IF NOT EXISTS anchor_metric (
  anchor_id            INTEGER PRIMARY KEY REFERENCES anchor(id) ON DELETE CASCADE,
  files                INTEGER,
  bytes                INTEGER,
  loc_total            INTEGER,
  binary_files         INTEGER,
  vendored_files       INTEGER,
  generated_files      INTEGER,
  dir_depth_max        INTEGER,
  largest_file_bytes   INTEGER,
  test_files           INTEGER,
  test_loc             INTEGER,
  docs_bytes           INTEGER,
  readme_bytes         INTEGER,
  has_agents_md        INTEGER,
  ci_workflows         INTEGER,
  submodules_own       INTEGER,
  submodules_external  INTEGER,
  direct_deps          INTEGER,
  artifact_bytes       INTEGER,
  extra_json           TEXT
);

CREATE TABLE IF NOT EXISTS anchor_language (
  anchor_id INTEGER NOT NULL REFERENCES anchor(id) ON DELETE CASCADE,
  language  TEXT NOT NULL,
  files     INTEGER,
  loc       INTEGER,
  bytes     INTEGER,
  PRIMARY KEY (anchor_id, language)
);

CREATE TABLE IF NOT EXISTS crawl_item (
  run_id     INTEGER NOT NULL REFERENCES crawl_run(id),
  repo_id    INTEGER NOT NULL REFERENCES repo(id),
  stage      TEXT NOT NULL,
  status     TEXT NOT NULL DEFAULT 'pending',
  attempts   INTEGER NOT NULL DEFAULT 0,
  error      TEXT,
  started_at INTEGER,
  finished_at INTEGER,
  PRIMARY KEY (run_id, repo_id, stage)
);

-- Edges are extracted at every anchor for the chosen resolution. Each row is one
-- observation; edge_span below groups observations into a presence interval.
CREATE TABLE IF NOT EXISTS edge (
  id            INTEGER PRIMARY KEY,
  src_repo_id   INTEGER NOT NULL REFERENCES repo(id) ON DELETE CASCADE,
  src_anchor_id INTEGER NOT NULL REFERENCES anchor(id) ON DELETE CASCADE,
  src_sha       TEXT    NOT NULL,
  dst_repo_id   INTEGER REFERENCES repo(id) ON DELETE SET NULL,
  dst_url       TEXT    NOT NULL,
  edge_type     TEXT    NOT NULL,
  evidence_path TEXT    NOT NULL,
  confidence    REAL    NOT NULL,
  observed_at   INTEGER NOT NULL,
  UNIQUE (src_repo_id, src_anchor_id, dst_url, edge_type, evidence_path)
);
CREATE INDEX IF NOT EXISTS idx_edge_src ON edge(src_repo_id, edge_type);
CREATE INDEX IF NOT EXISTS idx_edge_dst ON edge(dst_repo_id, edge_type);

-- One presence interval per (source, target, type, evidence path). A span is
-- min..max over the anchors where the edge was observed; it does not imply
-- contiguity. Rebuildable from edge + anchor.
CREATE TABLE IF NOT EXISTS edge_span (
  id             INTEGER PRIMARY KEY,
  src_repo_id    INTEGER NOT NULL REFERENCES repo(id) ON DELETE CASCADE,
  dst_repo_id    INTEGER REFERENCES repo(id) ON DELETE SET NULL,
  dst_url        TEXT    NOT NULL,
  edge_type      TEXT    NOT NULL,
  evidence_path  TEXT    NOT NULL,
  first_anchor_id INTEGER NOT NULL REFERENCES anchor(id) ON DELETE CASCADE,
  last_anchor_id  INTEGER NOT NULL REFERENCES anchor(id) ON DELETE CASCADE,
  first_seen_ts  INTEGER NOT NULL,
  last_seen_ts   INTEGER NOT NULL,
  occurrences    INTEGER NOT NULL,
  is_open        INTEGER NOT NULL DEFAULT 0,
  UNIQUE (src_repo_id, dst_url, edge_type, evidence_path)
);
CREATE INDEX IF NOT EXISTS idx_edge_span_src ON edge_span(src_repo_id, edge_type);
CREATE INDEX IF NOT EXISTS idx_edge_span_dst ON edge_span(dst_repo_id, edge_type);
CREATE INDEX IF NOT EXISTS idx_edge_span_active ON edge_span(first_seen_ts, last_seen_ts);

-- Taxonomy (v0.2.0). Categories partition the corpus; tags cross-cut it.
-- Category assignments are current/editorial. Tag spans are derived from the
-- repository content at every anchor and are rebuildable.
CREATE TABLE IF NOT EXISTS category (
  id          INTEGER PRIMARY KEY,
  slug        TEXT NOT NULL UNIQUE,
  label       TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  sort_order  INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_category_order ON category(sort_order, slug);

CREATE TABLE IF NOT EXISTS tag (
  id    INTEGER PRIMARY KEY,
  slug  TEXT NOT NULL UNIQUE,
  label TEXT NOT NULL,
  facet TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tag_facet ON tag(facet, slug);

CREATE TABLE IF NOT EXISTS repo_category (
  repo_id     INTEGER NOT NULL REFERENCES repo(id) ON DELETE CASCADE,
  category_id INTEGER NOT NULL REFERENCES category(id) ON DELETE CASCADE,
  is_primary  INTEGER NOT NULL DEFAULT 0,
  source      TEXT NOT NULL DEFAULT 'manual',
  confidence  REAL NOT NULL DEFAULT 1.0,
  PRIMARY KEY (repo_id, category_id)
);
CREATE INDEX IF NOT EXISTS idx_repo_category_category
  ON repo_category(category_id, is_primary);
CREATE INDEX IF NOT EXISTS idx_repo_category_primary
  ON repo_category(is_primary, repo_id);

-- Presence span per (repo, tag): min..max anchor state_ts where the tag rule
-- matched, the number of anchors, and open when the last match is the repo's
-- latest anchor at the chosen resolution.
CREATE TABLE IF NOT EXISTS repo_tag_span (
  id            INTEGER PRIMARY KEY,
  repo_id       INTEGER NOT NULL REFERENCES repo(id) ON DELETE CASCADE,
  tag_id        INTEGER NOT NULL REFERENCES tag(id) ON DELETE CASCADE,
  first_seen_ts INTEGER NOT NULL,
  last_seen_ts  INTEGER NOT NULL,
  occurrences   INTEGER NOT NULL,
  is_open       INTEGER NOT NULL DEFAULT 0,
  source        TEXT NOT NULL DEFAULT 'rule',
  confidence    REAL NOT NULL DEFAULT 1.0,
  UNIQUE (repo_id, tag_id)
);
CREATE INDEX IF NOT EXISTS idx_repo_tag_span_tag
  ON repo_tag_span(tag_id, is_open);
CREATE INDEX IF NOT EXISTS idx_repo_tag_span_active
  ON repo_tag_span(first_seen_ts, last_seen_ts);
