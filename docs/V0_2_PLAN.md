# GRAIL v0.2.0 — Categories, tags, and a Browse layer

Status: shipped 2026-12-06.

## Goal

Turn the flat 89-repo index into a browsable corpus without inheriting the
portfolio's taxonomy. Categories become the top-level navigation; tags become the
cross-cutting retrieval layer; tags are derived deterministically from repository
content at each 7d anchor, so subject matter can be viewed as-of a date.

## Principles

1. **Do not trust the livive taxonomy.** Treat its categories and tags as candidate
   evidence only. We evaluate our own scheme by coverage, balance, multi-assignment,
   and whether it exposes useful cross-links.
2. **Categories partition; tags cross-cut.** One primary category per repo, optional
   secondary categories; many tags per repo.
3. **Tags are temporal.** A tag is a span over the 7d anchors where it was observed,
   with `first_seen`, `last_seen`, `occurrences`, and `open`.
4. **Categories are editorial and current** in v0.2.0. Temporal category spans are a
   later refinement; do not fake them.
5. **Deterministic first.** Tag rules are explicit and reproducible. Embeddings or
   LLM classification are offline experiments, not runtime dependencies.
6. **Uncategorized is visible.** Repos with no category appear in a named bucket; no
   silent drops.

## Workstreams

### A. Taxonomy and evaluation (docs + data)

- `docs/TAXONOMY.md` — category definitions, tag vocabulary and facets, assignment
  rules, provenance.
- `docs/TAXONOMY_EVAL.md` — rubric, 20-repo sample, comparison against livive
  categories, coverage/multi-assignment findings.
- `cohorts/taxonomy.json` — machine-readable categories, tags, and repo assignments.

Exit: seven categories, ~20–30 tags, primary/secondary assignments for the 89-repo
corpus, explicit uncategorized bucket.

### B. Backend

- Schema: `category`, `tag`, `repo_category`, `repo_tag_span`.
- `src/grail/taxonomy.py`:
  - load `cohorts/taxonomy.json`;
  - assign categories;
  - derive tags at every 7d anchor from tree/README/manifests;
  - build tag spans with open semantics;
  - report coverage by category and tag.
- Builder CLI `taxonomy` command (`grail-xkv8 taxonomy`, legacy/current entrypoint: `python -m grail taxonomy`); crawler calls it after edges.
- Export v4: repo `categories` and `tags`, manifest `taxonomy`, graph node
  `categories`/`tags`.
- Tests: tag rule units, span shape, export v4, coverage.

### C. Client

- New **Browse** tab (default landing): category tiles with unique-repo counts,
  tag filter chips, repo list.
- Category scope filters the repo list and the existing views.
- Repo detail: category chips and tag chips with spans.
- Graph: category and tag filters; node metadata.
- URL state: `cat`, `tag`; preserve existing `view/repo/res/asof/gasof/gcompare`.
- Compatibility: v1/v2/v3 data still loads; missing taxonomy hides Browse.

## Acceptance

1. `make build` (full 89 repos) produces categories/tags and export v4.
2. `make review` passes; tag spans and hashes are deterministic.
3. Browse shows categories with unique counts and an uncategorized bucket.
4. Tag filter produces a non-empty, explainable subset.
5. A repo page shows primary/secondary categories and tag spans.
6. `?cat=games&tag=wasm` survives reload and is shareable.
7. Docs state the taxonomy's provenance and its limits.

## Non-goals

Project-level portfolio mapping, live-status history, temporal category spans,
embeddings, and automatic taxonomy learning. Those follow the project bridge.
