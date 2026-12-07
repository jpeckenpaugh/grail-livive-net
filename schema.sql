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
