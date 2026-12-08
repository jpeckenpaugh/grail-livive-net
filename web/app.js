"use strict";

/*
 * GRAIL static client.
 *
 * Contract: docs/EXPORT_CONTRACT.md. The repository JSON is not parsed until
 * its bytes have been SHA-256 verified against the manifest.
 */

const DEFAULT_DATA_BASE = "data/";
const SUPPORTED_SCHEMAS = [1, 2, 3, 4];
const DATE_ONLY = /^\d{4}-\d{2}-\d{2}$/;
const VIEWS = ["browse", "timeline", "architecture", "constellation", "graph", "atlas"];
const ARCH_LAYERS = ["code", "runtime", "data", "provider", "deployment"];
const ARCH_LAYER_LABELS = {
  code: "Code",
  runtime: "Runtime",
  data: "Data",
  provider: "Provider",
  deployment: "Deployment",
};
const COMPONENT_COLORS = [
  "#82c7ff", "#ffcf7a", "#9be3a0", "#f4a7c6", "#c7a8ff", "#ff9f80",
  "#7fe0d4", "#d8df79", "#f0b3ff", "#8eb6ff",
];
const ATLAS_COLORS = [
  "#82c7ff", "#ffcf7a", "#9be3a0", "#f4a7c6", "#c7a8ff", "#ff9f80",
  "#7fe0d4", "#d8df79", "#f0b3ff", "#8eb6ff",
];

const state = {
  dataBase: DEFAULT_DATA_BASE,
  manifest: null,
  repoMeta: null,
  repo: null,
  repoSlug: null,
  resSeconds: null,
  asofTs: null,
  compareIndex: null,
  view: null,
  cat: null,
  tag: null,
  combo: [],
  loadSeq: 0,
  repoCache: new Map(),
  repoPromises: new Map(),
  browse: {
    loaded: false,
    loading: false,
    error: null,
    entries: [],
    failures: [],
    source: null,
  },
  constellation: {
    loaded: false,
    loading: false,
    repositories: [],
    failures: [],
  },
  graph: null,
  graphPromise: null,
  graphLoading: false,
  graphError: null,
  graphAsOfTs: null,
  graphCompareTs: null,
  graphFilters: {
    showUnresolved: false,
    hideMentions: true,
  },
  atlas: {
    instance: null,
    modulePromise: null,
    loading: false,
    error: null,
    pendingFocus: null,
    webgl: undefined,
    unavailableNotice: null,
    ui: {
      explode: 0,
      showRepoLabels: true,
      crossCategoryOnly: false,
      edgeOpacity: 1,
      showEdges: true,
      cameraPreset: "",
    },
  },
  search: {
    available: false,
    loading: false,
    loaded: false,
    entries: [],
    query: "",
    open: false,
    activeIndex: -1,
  },
  arch: {
    index: null,
    slug: null,
    error: null,
    selectedShort: null,
    urlShort: null,
    snapshot: null,
    snapshotError: null,
    snapshotLoading: false,
    diff: null,
    diffError: null,
    diffLoading: false,
    hiddenLayers: new Set(),
    snapshotCache: new Map(),
    diffCache: new Map(),
    indexCache: new Map(),
    snapshotSeq: 0,
    diffSeq: 0,
  },
};

const els = {};

document.addEventListener("DOMContentLoaded", init);

function init() {
  cacheElements();
  state.graphFilters.showUnresolved = els.graphShowUnresolved.checked;
  state.graphFilters.hideMentions = els.graphHideMentions.checked;
  bindEvents();
  const params = new URLSearchParams(window.location.search);
  state.dataBase = normalizeDataBase(params.get("data"));
  state.view = params.has("view") ? normalizeView(params.get("view")) : null;
  state.cat = params.get("cat");
  state.tag = params.get("tag");
  state.combo = window.GrailUpset
    ? window.GrailUpset.parseComboParam(params.get("combo"))
    : [];
  state.graphAsOfTs = parseAsof(params.get("gasof"));
  state.graphCompareTs = parseAsof(params.get("gcompare"));
  state.arch.urlShort = params.get("archsha");
  state.search.query = params.get("q") || "";
  if (els.searchInput) els.searchInput.value = state.search.query;
  setTabs();
  loadManifest();
}

function cacheElements() {
  const ids = [
    "brand-version", "footer-version",
    "meta-repo", "meta-horizon", "meta-tool", "meta-fingerprint",
    "tab-browse", "tab-timeline", "tab-architecture", "tab-constellation", "tab-graph", "tab-atlas",
    "global-search", "search-input", "search-status", "search-results",
    "browse-panel", "browse-stats", "browse-status", "browse-scope",
    "browse-categories", "browse-tags", "browse-list", "browse-list-stats",
    "controls-panel", "repo-select", "res-select", "asof-input", "first-btn", "latest-btn",
    "status", "error-panel", "error-title", "error-detail", "workspace",
    "repo-taxonomy", "repo-taxonomy-note", "repo-taxonomy-body",
    "timeline", "timeline-axis", "timeline-meta",
    "anchor-detail", "anchor-subtitle",
    "references-count", "references-list", "referenced-by-count", "referenced-by-list",
    "compare-select", "delta-body",
    "commits-panel", "commits-count", "commit-filter", "commits-shown", "commit-list",
    "architecture-panel", "arch-stats", "arch-status", "arch-empty", "arch-body",
    "arch-anchors", "arch-anchor-note", "arch-layers", "arch-graph",
    "arch-snapshot-note", "arch-node-detail", "arch-diff", "arch-diff-note",
    "constellation-panel", "constellation-res", "constellation-stats",
    "constellation-status", "constellation-chart",
    "graph-panel", "graph-stats", "graph-status", "graph-chart",
    "graph-asof", "graph-compare", "graph-compare-summary",
    "graph-cat-filter", "graph-tag-filter",
    "graph-show-unresolved", "graph-hide-mentions",
    "atlas-panel", "atlas-stats", "atlas-status", "atlas-stage", "atlas-chart",
    "atlas-tooltip", "atlas-empty", "atlas-asof", "atlas-cat-filter",
    "atlas-tag-filter", "atlas-show-unresolved", "atlas-hide-mentions",
    "atlas-reset", "atlas-hover-status",
    "atlas-camera-preset", "atlas-explode", "atlas-explode-value",
    "atlas-show-labels", "atlas-cross-category-only", "atlas-show-edges",
    "atlas-edge-opacity", "atlas-edge-opacity-value",
    "upset-panel", "upset-heading", "upset-active", "upset-status", "upset-chart",
  ];
  for (const id of ids) {
    els[id.replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = document.getElementById(id);
  }
  // "graph-asof" would camel-case to graphAsof; keep the explicit AsOf spelling.
  els.graphAsOf = document.getElementById("graph-asof");
  els.atlasAsOf = document.getElementById("atlas-asof");
}

function bindEvents() {
  els.repoSelect.addEventListener("change", handleRepoChange);
  els.resSelect.addEventListener("change", handleResolutionChange);
  els.asofInput.addEventListener("change", handleAsOfChange);
  els.firstBtn.addEventListener("click", () => jumpToAnchor("first"));
  els.latestBtn.addEventListener("click", () => jumpToAnchor("latest"));
  els.timeline.addEventListener("click", handleTimelineClick);
  els.compareSelect.addEventListener("change", handleCompareChange);
  els.commitFilter.addEventListener("input", renderCommitList);

  for (const tab of tabButtons()) {
    tab.addEventListener("click", () => activateView(tab.dataset.view));
    tab.addEventListener("keydown", handleTabKeydown);
  }

  els.constellationRes.addEventListener("change", handleConstellationResolutionChange);

  const references = document.getElementById("references-list");
  const referencedBy = document.getElementById("referenced-by-list");
  for (const list of [references, referencedBy]) {
    if (!list) continue;
    list.addEventListener("click", handleReferenceClick);
  }

  els.constellationChart.addEventListener("click", handleConstellationClick);
  els.constellationChart.addEventListener("keydown", handleConstellationKeydown);
  els.browsePanel.addEventListener("click", handleBrowseClick);
  els.repoTaxonomy.addEventListener("click", handleScopeLinkClick);
  els.graphChart.addEventListener("pointerover", handleGraphPointer);
  els.graphChart.addEventListener("pointerout", handleGraphPointer);
  els.graphChart.addEventListener("focusin", handleGraphFocus);
  els.graphChart.addEventListener("focusout", handleGraphFocus);
  els.graphChart.addEventListener("click", handleGraphClick);
  els.graphChart.addEventListener("keydown", handleGraphKeydown);
  els.graphShowUnresolved.addEventListener("change", handleGraphFilterChange);
  els.graphHideMentions.addEventListener("change", handleGraphFilterChange);
  els.graphCatFilter.addEventListener("change", () => setScope(els.graphCatFilter.value || null, state.tag));
  els.graphTagFilter.addEventListener("change", () => setScope(state.cat, els.graphTagFilter.value || null));
  els.graphAsOf.addEventListener("change", handleGraphAsOfChange);
  els.graphCompare.addEventListener("change", handleGraphCompareChange);

  if (els.atlasAsOf) els.atlasAsOf.addEventListener("change", handleAtlasAsOfChange);
  if (els.atlasCatFilter) {
    els.atlasCatFilter.addEventListener("change", () => setScope(els.atlasCatFilter.value || null, state.tag));
  }
  if (els.atlasTagFilter) {
    els.atlasTagFilter.addEventListener("change", () => setScope(state.cat, els.atlasTagFilter.value || null));
  }
  if (els.atlasShowUnresolved) els.atlasShowUnresolved.addEventListener("change", handleAtlasFilterChange);
  if (els.atlasHideMentions) els.atlasHideMentions.addEventListener("change", handleAtlasFilterChange);
  if (els.atlasCameraPreset) {
    els.atlasCameraPreset.addEventListener("change", handleAtlasCameraPresetChange);
  }
  if (els.atlasExplode) els.atlasExplode.addEventListener("input", handleAtlasExplodeInput);
  if (els.atlasShowLabels) {
    els.atlasShowLabels.addEventListener("change", handleAtlasViewToggleChange);
  }
  if (els.atlasCrossCategoryOnly) {
    els.atlasCrossCategoryOnly.addEventListener("change", handleAtlasViewToggleChange);
  }
  if (els.atlasShowEdges) {
    els.atlasShowEdges.addEventListener("change", handleAtlasViewToggleChange);
  }
  if (els.atlasEdgeOpacity) {
    els.atlasEdgeOpacity.addEventListener("input", handleAtlasEdgeOpacityInput);
  }
  if (els.atlasReset) {
    els.atlasReset.addEventListener("click", () => {
      state.atlas.ui.cameraPreset = "";
      if (els.atlasCameraPreset) els.atlasCameraPreset.value = "";
      if (state.cat || state.tag) setScope(null, null);
      if (state.combo.length) setCombo([]);
      if (state.atlas.instance) state.atlas.instance.resetView();
    });
  }
  if (els.atlasEmpty) {
    els.atlasEmpty.addEventListener("click", (event) => {
      if (event.target.closest("[data-atlas-graph]")) activateView("graph");
    });
  }
  if (els.upsetPanel) els.upsetPanel.addEventListener("click", handleUpsetClick);
  if (els.upsetPanel) els.upsetPanel.addEventListener("keydown", handleUpsetKeydown);

  if (els.searchInput) {
    els.searchInput.addEventListener("focus", handleSearchFocus);
    els.searchInput.addEventListener("input", handleSearchInput);
    els.searchInput.addEventListener("keydown", handleSearchKeydown);
  }
  if (els.searchResults) {
    els.searchResults.addEventListener("mousedown", (event) => event.preventDefault());
    els.searchResults.addEventListener("click", handleSearchResultClick);
  }
  document.addEventListener("keydown", handleGlobalSearchKeydown);
  document.addEventListener("click", handleDocumentClickForSearch);

  els.archAnchors.addEventListener("click", handleArchAnchorClick);
  els.archLayers.addEventListener("click", handleArchLayerClick);
  els.archGraph.addEventListener("pointerover", handleArchNodePointer);
  els.archGraph.addEventListener("pointerout", handleArchNodePointer);
  els.archGraph.addEventListener("focusin", handleArchNodeFocus);
  els.archGraph.addEventListener("focus", handleArchNodeFocus, true);
  els.archGraph.addEventListener("focusout", handleArchNodeFocus);
}

function handleGraphFilterChange() {
  state.graphFilters.showUnresolved = els.graphShowUnresolved.checked;
  state.graphFilters.hideMentions = els.graphHideMentions.checked;
  syncAtlasFilterControls();
  if (state.graph) renderGraph();
  if (state.atlas.instance) renderAtlas();
}

function syncAtlasFilterControls() {
  if (els.atlasShowUnresolved) els.atlasShowUnresolved.checked = state.graphFilters.showUnresolved;
  if (els.atlasHideMentions) els.atlasHideMentions.checked = state.graphFilters.hideMentions;
}

function handleAtlasFilterChange() {
  state.graphFilters.showUnresolved = els.atlasShowUnresolved.checked;
  state.graphFilters.hideMentions = els.atlasHideMentions.checked;
  els.graphShowUnresolved.checked = state.graphFilters.showUnresolved;
  els.graphHideMentions.checked = state.graphFilters.hideMentions;
  if (state.graph) renderGraph();
  if (state.atlas.instance) renderAtlas();
}

function handleAtlasAsOfChange() {
  const parsed = inputToTs(els.atlasAsOf.value);
  state.graphAsOfTs = parsed === null ? graphHorizonTs() : parsed;
  if (state.graphAsOfTs !== null) els.atlasAsOf.value = tsToInput(state.graphAsOfTs);
  if (state.graph) {
    renderGraph();
    if (state.atlas.instance) renderAtlas();
  }
  syncUrl();
}

function handleAtlasCameraPresetChange() {
  const slug = els.atlasCameraPreset ? els.atlasCameraPreset.value : "";
  state.atlas.ui.cameraPreset = slug;
  if (!state.atlas.instance) return;
  if (slug) state.atlas.instance.focusCategory(slug);
  else state.atlas.instance.resetView();
}

function handleAtlasExplodeInput() {
  const value = Number(els.atlasExplode.value);
  state.atlas.ui.explode = Number.isFinite(value) ? Math.min(1, Math.max(0, value)) : 0;
  if (els.atlasExplodeValue) {
    els.atlasExplodeValue.textContent = `${Math.round(state.atlas.ui.explode * 100)}%`;
  }
  if (state.atlas.instance) state.atlas.instance.setExplode(state.atlas.ui.explode);
}

function handleAtlasEdgeOpacityInput() {
  const value = Number(els.atlasEdgeOpacity.value);
  state.atlas.ui.edgeOpacity = Number.isFinite(value) ? Math.min(1, Math.max(0, value)) : 1;
  if (els.atlasEdgeOpacityValue) {
    els.atlasEdgeOpacityValue.textContent = `${Math.round(state.atlas.ui.edgeOpacity * 100)}%`;
  }
  if (state.atlas.instance) state.atlas.instance.setEdgeOpacity(state.atlas.ui.edgeOpacity);
}

function handleAtlasViewToggleChange() {
  state.atlas.ui.showRepoLabels = Boolean(els.atlasShowLabels && els.atlasShowLabels.checked);
  state.atlas.ui.crossCategoryOnly = Boolean(
    els.atlasCrossCategoryOnly && els.atlasCrossCategoryOnly.checked
  );
  state.atlas.ui.showEdges = Boolean(els.atlasShowEdges && els.atlasShowEdges.checked);
  const instance = state.atlas.instance;
  if (!instance) return;
  instance.setShowRepoLabels(state.atlas.ui.showRepoLabels);
  instance.setCrossCategoryOnly(state.atlas.ui.crossCategoryOnly);
  instance.setShowEdges(state.atlas.ui.showEdges);
}

function syncAtlasViewControls() {
  const ui = state.atlas.ui;
  if (els.atlasExplode) els.atlasExplode.value = String(ui.explode);
  if (els.atlasExplodeValue) {
    els.atlasExplodeValue.textContent = `${Math.round(ui.explode * 100)}%`;
  }
  if (els.atlasEdgeOpacity) els.atlasEdgeOpacity.value = String(ui.edgeOpacity);
  if (els.atlasEdgeOpacityValue) {
    els.atlasEdgeOpacityValue.textContent = `${Math.round(ui.edgeOpacity * 100)}%`;
  }
  if (els.atlasShowLabels) els.atlasShowLabels.checked = ui.showRepoLabels;
  if (els.atlasCrossCategoryOnly) els.atlasCrossCategoryOnly.checked = ui.crossCategoryOnly;
  if (els.atlasShowEdges) els.atlasShowEdges.checked = ui.showEdges;
  if (els.atlasCameraPreset) els.atlasCameraPreset.disabled = !state.atlas.instance;
}

function handleGraphAsOfChange() {
  const parsed = inputToTs(els.graphAsOf.value);
  state.graphAsOfTs = parsed === null ? graphHorizonTs() : parsed;
  if (state.graphAsOfTs !== null) els.graphAsOf.value = tsToInput(state.graphAsOfTs);
  if (state.graph) renderGraph();
  if (state.atlas.instance) renderAtlas();
  syncUrl();
}

function handleGraphCompareChange() {
  state.graphCompareTs = inputToTs(els.graphCompare.value);
  if (state.graph) renderGraph();
  if (state.atlas.instance) renderAtlas();
  syncUrl();
}

/* -------------------------------------------------------------------------
 * Loading and verification
 * ---------------------------------------------------------------------- */

async function loadManifest() {
  clearError();
  setStatus("Loading manifest…");

  try {
    const manifestUrl = state.dataBase + "manifest.json";
    const manifest = await fetchJson(manifestUrl);
    validateManifest(manifest, manifestUrl);

    state.manifest = manifest;
    applyUrlScope();
    if (state.view === null) state.view = taxonomyAvailable() ? "browse" : "timeline";
    if (!taxonomyAvailable() && state.view === "browse") state.view = "timeline";
    if (!graphAvailable() && state.view === "graph") state.view = "timeline";
    renderHeader();
    populateRepoSelect();
    renderConstellationResolutionOptions();
    renderGraphTaxonomyOptions();
    updateTabAvailability();
    if (taxonomyAvailable()) loadBrowseIndex();
    loadSearchIndex();
    if (!taxonomyAvailable() && graphAvailable() && !state.graph) {
      // Without taxonomy there is no Browse-index fetch to discover atlas data.
      // Load graph.json in the background (not Three.js) so the Atlas tab can be
      // shown or hidden according to the verified graph.
      fetchGraphData()
        .then(() => refreshAtlasTabVisibility())
        .catch(() => {});
    }

    const params = new URLSearchParams(window.location.search);
    const wanted = params.get("repo");
    const meta = findRepoMeta(wanted) || manifest.repos[0];

    if (!meta) {
      if (state.view === "timeline" || state.view === "graph" || state.view === "constellation") {
        showError("No repositories in this export", "The manifest loaded successfully but its repos array is empty.");
        return;
      }
      applyView();
      return;
    }

    await loadRepo(meta, { fromUrl: true });
  } catch (error) {
    showError("Unable to load the index", errorMessage(error));
  }
}

async function loadRepo(meta, options) {
  const opts = options || {};
  const seq = ++state.loadSeq;

  state.repoMeta = meta;
  state.repo = null;
  state.repoSlug = meta.slug;
  state.compareIndex = null;
  resetArchitectureForRepo(meta, opts.fromUrl === true);
  els.repoSelect.value = meta.slug;
  renderHeader();
  clearError();
  clearLiviveEnrichment();

  try {
    setStatus(`Fetching ${meta.path}…`);
    const repo = await fetchVerifiedRepo(meta);
    if (seq !== state.loadSeq) return;

    state.repo = repo;
    const resolutions = repoResolutions();
    const requestedRes = opts.fromUrl
      ? new URLSearchParams(window.location.search).get("res")
      : (opts.resValue !== undefined ? opts.resValue : state.resSeconds);
    const resolution = resolveResolution(resolutions, requestedRes);

    state.resSeconds = resolution ? resolution.seconds : null;

    let requestedAsof;
    if (opts.fromUrl) {
      requestedAsof = parseAsof(new URLSearchParams(window.location.search).get("asof"));
    } else if (opts.asofTs !== undefined) {
      requestedAsof = opts.asofTs;
    } else {
      requestedAsof = state.asofTs;
    }

    if (requestedAsof === null || !Number.isFinite(requestedAsof)) {
      requestedAsof = latestAnchorTs(resolution);
    }
    state.asofTs = requestedAsof;
    els.asofInput.value = state.asofTs === null ? "" : tsToInput(state.asofTs);

    renderResolutionOptions();
    renderWorkspace();
    renderCommits();
    await ensureArchitecture(meta, seq);
    if (seq !== state.loadSeq) return;
    updateTabAvailability();
    applyView();

    renderLiviveEnrichment(meta);

    const anchorCount = resolution ? currentAnchors().length : 0;
    setStatus(
      `Verified sha256 of ${meta.path}. ` +
      (resolution
        ? `${anchorCount} anchor${anchorCount === 1 ? "" : "s"} at ${resolutionLabel(resolution)}.`
        : "This repository has no resolutions.")
    );
  } catch (error) {
    if (seq === state.loadSeq) {
      if (state.view === "timeline") {
        showError("Unable to load repository", errorMessage(error));
      } else {
        setStatus(`Unable to load repository ${meta.path}: ${errorMessage(error)}`);
        applyView();
      }
    }
  }
}

function repoCacheKey(meta) {
  return `${meta.slug}:${String(meta.sha256 || "").toLowerCase()}`;
}

async function fetchVerifiedRepo(meta) {
  const key = repoCacheKey(meta);
  if (state.repoCache.has(key)) {
    setStatus(`Using cached ${meta.path}.`);
    return state.repoCache.get(key);
  }
  if (state.repoPromises.has(key)) return state.repoPromises.get(key);

  const promise = (async () => {
    const repoUrl = state.dataBase + meta.path;
    const response = await fetch(repoUrl, { cache: "no-store" });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status} ${response.statusText || ""} while fetching ${repoUrl}.`.trim());
    }

    const bytes = await response.arrayBuffer();
    setStatus("Verifying SHA-256…");
    const computed = await sha256Hex(bytes);
    const expected = String(meta.sha256 || "").toLowerCase();
    if (!/^[0-9a-f]{64}$/.test(expected) || computed !== expected) {
      throw new Error(
        `Integrity check failed for ${meta.path}. ` +
        `Expected sha256 ${expected || "(missing from manifest)"} but computed ${computed}. ` +
        "The file was not parsed or displayed."
      );
    }

    let text;
    try {
      text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    } catch {
      throw new Error(`${meta.path} passed the hash check but is not valid UTF-8.`);
    }

    let repo;
    try {
      repo = JSON.parse(text);
    } catch (error) {
      throw new Error(`${meta.path} passed the hash check but is not valid JSON: ${errorMessage(error)}`);
    }

    validateRepo(repo, meta);
    return repo;
  })();

  state.repoPromises.set(key, promise);
  try {
    const repo = await promise;
    state.repoCache.set(key, repo);
    return repo;
  } finally {
    state.repoPromises.delete(key);
  }
}

async function fetchJson(url) {
  const response = await fetch(url, { cache: "no-store" });
  if (!response.ok) {
    throw new Error(`HTTP ${response.status} ${response.statusText || ""} while fetching ${url}.`.trim());
  }
  try {
    return await response.json();
  } catch (error) {
    throw new Error(`Invalid JSON in ${url}: ${errorMessage(error)}`);
  }
}

async function sha256Hex(bytes) {
  if (!globalThis.crypto || !globalThis.crypto.subtle) {
    throw new Error(
      "Web Crypto (crypto.subtle) is unavailable. Serve this page from http://localhost or HTTPS so the export can be verified."
    );
  }
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/* -------------------------------------------------------------------------
 * Global search
 * ---------------------------------------------------------------------- */

async function loadSearchIndex() {
  if (state.search.loading || state.search.loaded) return;
  state.search.loading = true;
  try {
    const data = await fetchJson(state.dataBase + "search.json");
    if (!data || !Array.isArray(data.entries)) {
      throw new Error("search.json is missing an entries array.");
    }
    state.search.entries = data.entries
      .filter((entry) => entry && typeof entry.slug === "string")
      .sort((a, b) => {
        const nameDiff = String(a.name || "").localeCompare(String(b.name || ""));
        if (nameDiff) return nameDiff;
        return String(a.slug).localeCompare(String(b.slug));
      });
    state.search.available = true;
    state.search.loaded = true;
    if (els.globalSearch) els.globalSearch.hidden = false;
    if (state.search.query) state.search.open = true;
    renderSearchResults();
  } catch {
    // Older exports have no search index. Search is an optional enhancement.
    state.search.available = false;
    state.search.loaded = true;
    state.search.entries = [];
    if (els.globalSearch) els.globalSearch.hidden = true;
  } finally {
    state.search.loading = false;
  }
}

function searchHaystack(entry) {
  const parts = [entry.name, entry.slug, entry.url];
  for (const category of Array.isArray(entry.categories) ? entry.categories : []) {
    parts.push(category, categoryLabel(category));
  }
  for (const tag of Array.isArray(entry.tags) ? entry.tags : []) {
    parts.push(tag, tagLabel(tag));
  }
  return parts.filter(Boolean).join(" ").toLowerCase();
}

function searchMatches(query) {
  const needle = String(query || "").trim().toLowerCase();
  if (!needle) return [];
  return state.search.entries.filter((entry) => searchHaystack(entry).includes(needle));
}

function searchPrimaryCategory(entry) {
  if (entry.primary_category) return entry.primary_category;
  const categories = Array.isArray(entry.categories) ? entry.categories : [];
  return categories[0] || "uncategorized";
}

function renderSearchResults() {
  if (!els.searchInput || !els.searchResults || !state.search.available) return;

  const query = state.search.query.trim();
  const matches = searchMatches(query);
  const listOpen = state.search.open && Boolean(query);
  const active = state.search.activeIndex;

  if (!query) {
    els.searchStatus.textContent = state.search.open
      ? `Type to search ${state.search.entries.length} repositor${state.search.entries.length === 1 ? "y" : "ies"}.`
      : "";
    els.searchResults.hidden = true;
    els.searchResults.innerHTML = "";
    els.searchInput.setAttribute("aria-expanded", "false");
    els.searchInput.removeAttribute("aria-activedescendant");
    return;
  }

  if (matches.length === 0) {
    els.searchStatus.textContent = `No repositories match “${query}”.`;
    els.searchResults.hidden = true;
    els.searchResults.innerHTML = "";
    els.searchInput.setAttribute("aria-expanded", "false");
    els.searchInput.removeAttribute("aria-activedescendant");
    return;
  }

  state.search.activeIndex = active >= 0 && active < matches.length ? active : -1;
  els.searchStatus.textContent = `${matches.length} match${matches.length === 1 ? "" : "es"} for “${query}”. Use ↑/↓ then Enter.`;
  els.searchResults.hidden = !listOpen;
  els.searchResults.innerHTML = matches.map((entry, index) => {
    const primary = searchPrimaryCategory(entry);
    const tags = (Array.isArray(entry.tags) ? entry.tags : []).slice(0, 3);
    const tagMarkup = tags.map((tag) => `<span class="search-tag">${escapeHtml(tagLabel(tag))}</span>`).join("");
    const archMarkup = entry.has_arch
      ? '<span class="search-badge search-badge-arch">Architecture</span>'
      : "";
    const isActive = index === state.search.activeIndex;
    return `
      <li id="search-option-${index}" class="search-result${isActive ? " is-active" : ""}"
        role="option" aria-selected="${isActive ? "true" : "false"}" data-search-slug="${escapeHtml(entry.slug)}">
        <span class="search-result-main">
          <span class="search-result-name">${escapeHtml(entry.name || entry.slug)}</span>
          <span class="search-result-meta">${escapeHtml(categoryLabel(primary))}</span>
        </span>
        <span class="search-result-side">
          <span class="search-result-tags">${tagMarkup}</span>
          ${archMarkup}
        </span>
      </li>`;
  }).join("");
  els.searchInput.setAttribute("aria-expanded", listOpen ? "true" : "false");
  if (listOpen && state.search.activeIndex >= 0) {
    els.searchInput.setAttribute("aria-activedescendant", `search-option-${state.search.activeIndex}`);
  } else {
    els.searchInput.removeAttribute("aria-activedescendant");
  }
}

function setSearchOpen(open) {
  state.search.open = Boolean(open);
  if (!state.search.open) state.search.activeIndex = -1;
  renderSearchResults();
}

function focusSearch() {
  if (!els.searchInput || !state.search.available) return;
  els.searchInput.focus();
  els.searchInput.select();
}

function handleSearchFocus() {
  if (!state.search.available) return;
  state.search.open = true;
  renderSearchResults();
}

function handleSearchInput() {
  state.search.query = els.searchInput.value;
  state.search.activeIndex = -1;
  state.search.open = true;
  renderSearchResults();
  syncUrl();
}

function handleSearchKeydown(event) {
  if (!state.search.available) return;
  const matches = searchMatches(state.search.query);
  if (event.key === "ArrowDown") {
    event.preventDefault();
    if (!state.search.open) state.search.open = true;
    if (matches.length > 0) {
      state.search.activeIndex = (state.search.activeIndex + 1) % matches.length;
      renderSearchResults();
    }
    return;
  }
  if (event.key === "ArrowUp") {
    event.preventDefault();
    if (!state.search.open) state.search.open = true;
    if (matches.length > 0) {
      state.search.activeIndex = state.search.activeIndex <= 0
        ? matches.length - 1
        : state.search.activeIndex - 1;
      renderSearchResults();
    }
    return;
  }
  if (event.key === "Enter") {
    if (!state.search.query.trim()) return;
    event.preventDefault();
    const chosen = state.search.activeIndex >= 0 ? matches[state.search.activeIndex] : matches[0];
    if (chosen) openSearchResult(chosen.slug);
    return;
  }
  if (event.key === "Escape") {
    if (state.search.open) {
      event.preventDefault();
      setSearchOpen(false);
      els.searchInput.blur();
    }
  }
}

function handleGlobalSearchKeydown(event) {
  if (!state.search.available || !els.searchInput) return;
  const key = String(event.key || "").toLowerCase();
  if (key === "escape" && state.search.open) {
    setSearchOpen(false);
    return;
  }
  const commandK = (event.metaKey || event.ctrlKey) && key === "k";
  const slash = event.key === "/" && !event.metaKey && !event.ctrlKey && !event.altKey;
  if (commandK || (slash && !isEditableTarget(event.target))) {
    event.preventDefault();
    focusSearch();
  }
}

function handleDocumentClickForSearch(event) {
  if (!state.search.open || !els.globalSearch) return;
  if (!els.globalSearch.contains(event.target)) setSearchOpen(false);
}

function handleSearchResultClick(event) {
  const row = event.target.closest("[data-search-slug]");
  if (!row) return;
  event.preventDefault();
  openSearchResult(row.getAttribute("data-search-slug"));
}

function openSearchResult(slug) {
  const meta = findRepoMeta(String(slug || ""));
  if (!meta) return;
  setSearchOpen(false);
  if (els.searchInput) els.searchInput.blur();
  if (state.view === "atlas" && atlasAvailable()) {
    focusAtlasSlug(meta.slug);
    return;
  }
  state.view = "timeline";
  loadRepo(meta, { resValue: state.resSeconds, asofTs: state.asofTs });
}

function focusAtlasSlug(slug) {
  if (!state.atlas.instance) {
    state.atlas.pendingFocus = slug;
    loadAtlas();
    return;
  }
  if (state.atlas.instance.focusSlug(slug)) return;
  if (state.cat || state.tag) {
    setScope(null, null);
    if (state.atlas.instance && state.atlas.instance.focusSlug(slug)) return;
  }
  state.atlas.pendingFocus = slug;
}

function isEditableTarget(target) {
  if (!target || target.nodeType !== 1) return false;
  const tag = target.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target.isContentEditable;
}

/* -------------------------------------------------------------------------
 * Validation
 * ---------------------------------------------------------------------- */

function validateManifest(manifest, source) {
  if (!manifest || typeof manifest !== "object" || Array.isArray(manifest)) {
    throw new Error(`${source} is not a JSON object.`);
  }
  if (!SUPPORTED_SCHEMAS.includes(Number(manifest.export_schema))) {
    throw new Error(
      `Unsupported export_schema in ${source}: ${manifest.export_schema}. ` +
      `Expected one of ${SUPPORTED_SCHEMAS.join(", ")}.`
    );
  }
  if (!Array.isArray(manifest.repos)) {
    throw new Error(`${source} is missing a repos array.`);
  }
  if (!Number.isFinite(Number(manifest.horizon_ts))) {
    throw new Error(`${source} is missing a numeric horizon_ts.`);
  }
  for (const repo of manifest.repos) {
    if (!repo || typeof repo !== "object" || typeof repo.slug !== "string" || typeof repo.path !== "string") {
      throw new Error(`${source} contains a repository entry without slug and path.`);
    }
  }
}

function validateRepo(repo, meta) {
  if (!repo || typeof repo !== "object" || Array.isArray(repo)) {
    throw new Error(`${meta.path} is not a JSON object.`);
  }
  if (!SUPPORTED_SCHEMAS.includes(Number(repo.export_schema))) {
    throw new Error(
      `Unsupported export_schema in ${meta.path}: ${repo.export_schema}. ` +
      `Expected one of ${SUPPORTED_SCHEMAS.join(", ")}.`
    );
  }
  if (!repo.repo || typeof repo.repo !== "object") {
    throw new Error(`${meta.path} is missing the repo object.`);
  }

  repo.resolutions = Array.isArray(repo.resolutions)
    ? repo.resolutions.filter((res) => res && Number.isFinite(Number(res.seconds)))
    : [];
  for (const res of repo.resolutions) {
    res.seconds = Number(res.seconds);
    res.anchors = Array.isArray(res.anchors) ? res.anchors : [];
  }
  repo.commits = Array.isArray(repo.commits) ? repo.commits : [];
  repo.references = Array.isArray(repo.references) ? repo.references : [];
  repo.referenced_by = Array.isArray(repo.referenced_by) ? repo.referenced_by : [];
  repo.categories = normalizeCategories(repo.categories);
  repo.tags = normalizeTags(repo.tags);
}

/* -------------------------------------------------------------------------
 * Taxonomy and browse
 * ---------------------------------------------------------------------- */

function taxonomyAvailable() {
  const taxonomy = state.manifest && state.manifest.taxonomy;
  return Boolean(taxonomy && Array.isArray(taxonomy.categories) && taxonomy.categories.length > 0);
}

function taxonomyCategories() {
  const taxonomy = state.manifest && state.manifest.taxonomy;
  const categories = taxonomy && Array.isArray(taxonomy.categories) ? taxonomy.categories.slice() : [];
  return categories
    .filter((category) => category && typeof category.slug === "string")
    .sort((a, b) => {
      const orderDiff = Number(a.order || 0) - Number(b.order || 0);
      if (orderDiff) return orderDiff;
      return String(a.slug).localeCompare(String(b.slug));
    });
}

function taxonomyTags() {
  const taxonomy = state.manifest && state.manifest.taxonomy;
  const tags = taxonomy && Array.isArray(taxonomy.tags) ? taxonomy.tags.slice() : [];
  return tags
    .filter((tag) => tag && typeof tag.slug === "string")
    .sort((a, b) => {
      const facetDiff = String(a.facet || "").localeCompare(String(b.facet || ""));
      if (facetDiff) return facetDiff;
      return String(a.slug).localeCompare(String(b.slug));
    });
}

function categoryDef(slug) {
  if (slug === "uncategorized") {
    return {
      slug: "uncategorized",
      label: "Uncategorized",
      description: "Repositories with no defensible primary category. Visible, never silently dropped.",
    };
  }
  return taxonomyCategories().find((category) => category.slug === slug) || null;
}

function tagDef(slug) {
  return taxonomyTags().find((tag) => tag.slug === slug) || null;
}

function categoryLabel(slug) {
  const definition = categoryDef(slug);
  return definition ? definition.label : String(slug || "Uncategorized");
}

function tagLabel(slug) {
  const definition = tagDef(slug);
  return definition ? definition.label : String(slug || "");
}

function validCategorySlug(slug) {
  if (!slug) return null;
  return categoryDef(String(slug)) ? String(slug) : null;
}

function validTagSlug(slug) {
  if (!slug) return null;
  return tagDef(String(slug)) ? String(slug) : null;
}

function validComboSlugs(slugs) {
  const normalized = window.GrailUpset
    ? window.GrailUpset.normalizeSlugs(slugs)
    : [];
  if (!normalized.length) return [];
  const known = new Set(taxonomyCategories().map((category) => category.slug));
  const atlas = state.graph && state.graph.atlas;
  if (atlas && Array.isArray(atlas.categories)) {
    for (const category of atlas.categories) {
      if (category && typeof category.slug === "string") known.add(category.slug);
    }
  }
  // With no taxonomy or graph loaded yet there is nothing to validate against.
  if (!known.size) return normalized;
  return normalized.filter((slug) => known.has(slug));
}

function comboMatchesCategories(categories) {
  if (!state.combo.length) return true;
  const present = new Set(Array.isArray(categories) ? categories : []);
  return state.combo.every((slug) => present.has(slug));
}

function comboKey(slugs) {
  return window.GrailUpset
    ? window.GrailUpset.serializeComboParam(slugs)
    : (Array.isArray(slugs) ? slugs.slice().sort().join("+") : "");
}

function comboLabels(slugs) {
  return (Array.isArray(slugs) ? slugs : []).map((slug) => categoryLabel(slug));
}

function comboTitle(slugs) {
  return comboLabels(slugs).join(" + ");
}

function sameCombo(a, b) {
  return comboKey(a) === comboKey(b);
}

function setCombo(slugs, options) {
  const next = validComboSlugs(slugs);
  if (sameCombo(state.combo, next)) return false;
  state.combo = next;

  populateRepoSelect();
  renderBrowse();
  if (state.constellation.loaded) renderConstellation();
  if (state.graph) renderGraph();
  if (state.atlas.instance) renderAtlas();
  renderUpset();
  syncUrl();

  if (options && options.status) setStatus(options.status);
  return true;
}

function normalizeCategories(value) {
  if (!Array.isArray(value)) return [];
  return value
    .map((category, index) => {
      if (typeof category === "string") {
        return { slug: category, label: categoryLabel(category), primary: index === 0 };
      }
      if (!category || typeof category.slug !== "string") return null;
      return {
        slug: category.slug,
        label: category.label || categoryLabel(category.slug),
        primary: category.primary === true,
      };
    })
    .filter(Boolean)
    .sort((a, b) => {
      if (a.primary !== b.primary) return a.primary ? -1 : 1;
      return String(a.label).localeCompare(String(b.label));
    });
}

function normalizeTags(value) {
  if (!Array.isArray(value)) return [];
  return value
    .map((tag) => {
      if (typeof tag === "string") {
        const definition = tagDef(tag);
        return {
          slug: tag,
          label: definition ? definition.label : tag,
          facet: definition ? definition.facet : "",
          first_seen_ts: null,
          last_seen_ts: null,
          occurrences: null,
          open: false,
        };
      }
      if (!tag || typeof tag.slug !== "string") return null;
      return {
        slug: tag.slug,
        label: tag.label || tagLabel(tag.slug),
        facet: tag.facet || (tagDef(tag.slug) || {}).facet || "",
        first_seen_ts: toFiniteNumber(tag.first_seen_ts) !== null
          ? toFiniteNumber(tag.first_seen_ts)
          : parseAsof(tag.first_seen),
        last_seen_ts: toFiniteNumber(tag.last_seen_ts) !== null
          ? toFiniteNumber(tag.last_seen_ts)
          : parseAsof(tag.last_seen),
        occurrences: toFiniteNumber(tag.occurrences),
        open: tag.open === true,
      };
    })
    .filter(Boolean)
    .sort((a, b) => {
      const facetDiff = String(a.facet || "").localeCompare(String(b.facet || ""));
      if (facetDiff) return facetDiff;
      return String(a.label).localeCompare(String(b.label));
    });
}

function repoCategorySlugs(repo) {
  return normalizeCategories(repo && repo.categories).map((category) => category.slug);
}

function repoTagSlugs(repo) {
  return normalizeTags(repo && repo.tags).map((tag) => tag.slug);
}

function applyUrlScope() {
  const params = new URLSearchParams(window.location.search);
  state.cat = validCategorySlug(params.get("cat"));
  state.tag = validTagSlug(params.get("tag"));
  const combo = window.GrailUpset
    ? window.GrailUpset.parseComboParam(params.get("combo"))
    : [];
  state.combo = validComboSlugs(combo);
}

function browseEntryForSlug(slug) {
  if (!slug) return null;
  return state.browse.entries.find((entry) => entry.slug === slug) || null;
}

function entryMatchesScope(entry, cat, tag) {
  if (!entry) return false;
  const categories = Array.isArray(entry.categories) ? entry.categories : [];
  const tags = Array.isArray(entry.tags) ? entry.tags : [];
  if (cat === "uncategorized") {
    if (categories.length > 0) return false;
  } else if (cat && !categories.includes(cat)) {
    return false;
  }
  if (tag && !tags.includes(tag)) return false;
  if (!comboMatchesCategories(categories)) return false;
  return true;
}

function repoMatchesScope(repo, meta) {
  if (!state.cat && !state.tag && !state.combo.length) return true;
  const entry = browseEntryForSlug(meta && meta.slug);
  if (entry) return entryMatchesScope(entry, state.cat, state.tag);
  return entryMatchesScope(
    {
      categories: repoCategorySlugs(repo),
      tags: repoTagSlugs(repo),
    },
    state.cat,
    state.tag
  );
}

function setScope(cat, tag, options) {
  const nextCat = validCategorySlug(cat);
  const nextTag = validTagSlug(tag);
  if (state.cat === nextCat && state.tag === nextTag) return;
  state.cat = nextCat;
  state.tag = nextTag;

  if (els.graphCatFilter) els.graphCatFilter.value = state.cat || "";
  if (els.graphTagFilter) els.graphTagFilter.value = state.tag || "";
  if (els.atlasCatFilter) els.atlasCatFilter.value = state.cat || "";
  if (els.atlasTagFilter) els.atlasTagFilter.value = state.tag || "";

  populateRepoSelect();
  renderBrowse();
  if (state.constellation.loaded) renderConstellation();
  if (state.graph) renderGraph();
  if (state.atlas.instance) renderAtlas();
  syncUrl();

  if (options && options.status) setStatus(options.status);
}

function handleBrowseClick(event) {
  const categoryButton = event.target.closest("[data-cat]");
  if (categoryButton) {
    const slug = categoryButton.getAttribute("data-cat");
    setScope(state.cat === slug ? null : slug, state.tag);
    return;
  }

  const tagButton = event.target.closest("[data-tag]");
  if (tagButton) {
    const slug = tagButton.getAttribute("data-tag");
    setScope(state.cat, state.tag === slug ? null : slug);
    return;
  }

  if (event.target.closest("[data-clear-cat]")) {
    setScope(null, state.tag);
    return;
  }
  if (event.target.closest("[data-clear-tag]")) {
    setScope(state.cat, null);
    return;
  }
  if (event.target.closest("[data-clear-scope]")) {
    if (state.combo.length) setCombo([]);
    setScope(null, null);
    return;
  }
  if (event.target.closest("[data-clear-combo]")) {
    setCombo([]);
    return;
  }

  const repoButton = event.target.closest("[data-repo-open]");
  if (repoButton) {
    openCatalogRepo(repoButton.getAttribute("data-repo-open"));
  }
}

function handleScopeLinkClick(event) {
  const catLink = event.target.closest("[data-scope-cat]");
  const tagLink = event.target.closest("[data-scope-tag]");
  if (!catLink && !tagLink) return;
  event.preventDefault();
  if (catLink) {
    setScope(catLink.getAttribute("data-scope-cat"), null);
  } else {
    setScope(null, tagLink.getAttribute("data-scope-tag"));
  }
  activateView("browse");
}

async function loadBrowseIndex() {
  if (!taxonomyAvailable() || state.browse.loading || state.browse.loaded) return;
  const browse = state.browse;
  browse.loading = true;
  browse.error = null;
  browse.failures = [];
  if (state.view === "browse") renderBrowse();

  try {
    let entries = [];
    if (graphAvailable()) {
      const graph = await fetchGraphData();
      const metaBySlug = new Map(
        (state.manifest.repos || []).map((meta) => [meta.slug, meta])
      );
      entries = (graph.nodes || []).map((node) => {
        const meta = metaBySlug.get(node.slug) || {};
        return {
          slug: node.slug,
          name: node.name || meta.name || node.slug,
          url: node.url || meta.url || "",
          categories: Array.isArray(node.categories) ? node.categories.slice() : [],
          tags: Array.isArray(node.tags) ? node.tags.slice() : [],
          indexed: Boolean(node.anchor_sha || node.anchor_state_ts),
          live: node.live === true || node.is_live === true,
        };
      });
      browse.source = "graph";
    } else {
      const metas = Array.isArray(state.manifest.repos) ? state.manifest.repos : [];
      const loaded = [];
      const failures = [];
      await mapLimit(metas, 4, async (meta) => {
        try {
          const repo = await fetchVerifiedRepo(meta);
          loaded.push({
            slug: meta.slug,
            name: (repo.repo && repo.repo.name) || meta.name || meta.slug,
            url: (repo.repo && repo.repo.url) || meta.url || "",
            categories: repoCategorySlugs(repo),
            tags: repoTagSlugs(repo),
            indexed: Array.isArray(repo.resolutions) && repo.resolutions.some((res) => res.anchors.length > 0),
            live: repo.repo && (repo.repo.live === true || repo.repo.is_live === true),
          });
        } catch (error) {
          failures.push({ meta, error });
        }
      });
      entries = loaded;
      browse.failures = failures;
      browse.source = "repos";
    }

    entries.sort((a, b) => String(a.name || a.slug).localeCompare(String(b.name || b.slug)));
    state.browse.entries = entries;
    state.browse.loaded = true;
    populateRepoSelect();
    renderBrowse();
    if (state.constellation.loaded) renderConstellation();
    if (state.graph && state.view === "graph") renderGraph();
    if (state.atlas.instance) renderAtlas();
  } catch (error) {
    browse.error = error;
    renderBrowse();
  } finally {
    browse.loading = false;
    renderBrowse();
  }
}

function renderBrowse() {
  if (!els.browsePanel) return;
  if (!taxonomyAvailable()) {
    els.browsePanel.hidden = true;
    return;
  }

  const browse = state.browse;
  if (browse.error) {
    els.browseStats.textContent = "";
    els.browseStatus.textContent = `Unable to load the browse index: ${errorMessage(browse.error)}`;
    els.browseCategories.innerHTML = "";
    els.browseTags.innerHTML = emptyHtml("No taxonomy data", "The browse index could not be verified.");
    els.browseList.innerHTML = "";
    renderScopeBar();
    return;
  }

  if (!browse.loaded) {
    els.browseStats.textContent = "";
    els.browseStatus.textContent = browse.loading
      ? "Loading and verifying repository taxonomy…"
      : "Taxonomy is available, but the browse index has not loaded yet.";
    els.browseCategories.innerHTML = "";
    els.browseTags.innerHTML = "";
    els.browseList.innerHTML = "";
    renderScopeBar();
    return;
  }

  const entries = browse.entries;
  const assignments = entries.reduce((total, entry) => total + entry.categories.length, 0);
  const uncategorized = entries.filter((entry) => entry.categories.length === 0).length;
  const multi = entries.filter((entry) => entry.categories.length > 1).length;
  els.browseStats.textContent =
    `${pluralCount(entries.length, "repository", "repositories")} · ` +
    `${pluralCount(assignments, "category assignment")} · ` +
    `${pluralCount(uncategorized, "uncategorized repository", "uncategorized repositories")} · ` +
    `${fmtInt(multi)} multi-category`;
  els.browseStatus.textContent = browse.failures.length
    ? `${browse.failures.length} repository file${browse.failures.length === 1 ? "" : "s"} could not be verified and are omitted from Browse.`
    : "";

  renderScopeBar();
  renderCategoryTiles(entries);
  renderTagFacets(entries);
  renderBrowseList(entries);
}

function renderScopeBar() {
  if (!els.browseScope) return;
  const parts = [];
  if (state.cat) {
    parts.push(
      `<span class="scope-pill">Category: <strong>${escapeHtml(categoryLabel(state.cat))}</strong>` +
      `<button type="button" class="scope-clear" data-clear-cat aria-label="Clear category filter">×</button></span>`
    );
  }
  if (state.tag) {
    parts.push(
      `<span class="scope-pill">Tag: <strong>${escapeHtml(tagLabel(state.tag))}</strong>` +
      `<button type="button" class="scope-clear" data-clear-tag aria-label="Clear tag filter">×</button></span>`
    );
  }
  if (state.combo.length) {
    const count = state.browse.entries.filter(
      (entry) => comboMatchesCategories(entry.categories)
    ).length;
    parts.push(
      `<span class="scope-pill">Exact: <strong>${escapeHtml(comboTitle(state.combo))}</strong>` +
      `<span class="scope-count">${escapeHtml(`${fmtInt(count)} ${count === 1 ? "repo" : "repos"}`)}</span>` +
      `<button type="button" class="scope-clear" data-clear-combo aria-label="Clear exact-intersection filter">×</button></span>`
    );
  }
  if (!parts.length) {
    els.browseScope.innerHTML =
      '<p class="scope-note">Showing the whole corpus. Select a category tile or tag chip to narrow every view.</p>';
    return;
  }
  els.browseScope.innerHTML =
    `<div class="scope-pills">${parts.join("")}` +
    `<button type="button" class="scope-clear scope-clear-all" data-clear-scope>Clear all</button></div>`;
}

function renderCategoryTiles(entries) {
  const categories = taxonomyCategories().slice();
  categories.push({
    slug: "uncategorized",
    label: "Uncategorized",
    description: "Repositories with no defensible primary category. Visible, never silently dropped.",
  });

  els.browseCategories.innerHTML = categories.map((category) => {
    const matching = entries.filter((entry) => entryMatchesScope(entry, category.slug, state.tag));
    const active = state.cat === category.slug;
    const countLabel = `${fmtInt(matching.length)} ${matching.length === 1 ? "repo" : "repos"}`;
    return (
      `<button type="button" class="category-tile${active ? " is-active" : ""}` +
        `${category.slug === "uncategorized" ? " is-uncategorized" : ""}" ` +
        `data-cat="${escapeHtml(category.slug)}" aria-pressed="${active ? "true" : "false"}">` +
        `<span class="category-tile-label">${escapeHtml(category.label)}</span>` +
        `<span class="category-tile-count">${escapeHtml(countLabel)}</span>` +
        (category.description
          ? `<span class="category-tile-desc">${escapeHtml(category.description)}</span>`
          : "") +
      "</button>"
    );
  }).join("");
}

function renderTagFacets(entries) {
  const tags = taxonomyTags();
  if (!tags.length) {
    els.browseTags.innerHTML = emptyHtml("No tags", "The taxonomy defines no tags.");
    return;
  }

  const groups = new Map();
  for (const tag of tags) {
    const facet = String(tag.facet || "other");
    if (!groups.has(facet)) groups.set(facet, []);
    groups.get(facet).push(tag);
  }

  els.browseTags.innerHTML = Array.from(groups.entries()).map(([facet, facetTags]) => {
    const chips = facetTags.map((tag) => {
      const count = entries.filter((entry) => entryMatchesScope(entry, state.cat, tag.slug)).length;
      const active = state.tag === tag.slug;
      return (
        `<button type="button" class="chip${active ? " is-active" : ""}" ` +
          `data-tag="${escapeHtml(tag.slug)}" aria-pressed="${active ? "true" : "false"}">` +
          `${escapeHtml(tag.label || tag.slug)} <span class="chip-count">${fmtInt(count)}</span>` +
        "</button>"
      );
    }).join("");
    return (
      `<div class="tag-facet">` +
        `<h4 class="tag-facet-title">${escapeHtml(facetLabel(facet))}</h4>` +
        `<div class="chip-row">${chips}</div>` +
      "</div>"
    );
  }).join("");
}

function facetLabel(facet) {
  const labels = { artifact: "Artifact", platform: "Platform", technique: "Technique" };
  const key = String(facet || "").toLowerCase();
  if (labels[key]) return labels[key];
  return key ? key.charAt(0).toUpperCase() + key.slice(1) : "Other";
}

function renderBrowseList(entries) {
  const visible = entries.filter((entry) => entryMatchesScope(entry, state.cat, state.tag));
  const scopeBits = [];
  if (state.cat) scopeBits.push(categoryLabel(state.cat));
  if (state.tag) scopeBits.push(tagLabel(state.tag));
  if (state.combo.length) scopeBits.push(comboTitle(state.combo));
  els.browseListStats.textContent =
    `${pluralCount(visible.length, "repository", "repositories")}` +
    (visible.length !== entries.length ? ` of ${fmtInt(entries.length)}` : "") +
    (scopeBits.length ? ` · ${scopeBits.join(" + ")}` : "") +
    ` · ${pluralCount(visible.reduce((total, entry) => total + entry.categories.length, 0), "category assignment")}`;

  if (!visible.length) {
    els.browseList.innerHTML = emptyHtml(
      "No repositories match this scope",
      "Clear the category or tag filter to see the full corpus."
    );
    return;
  }

  els.browseList.innerHTML = visible.map((entry) => {
    const primary = entry.categories.length ? entry.categories[0] : "uncategorized";
    const categoryText = categoryLabel(primary);
    const tags = entry.tags.slice(0, 6);
    const badges = [
      entry.live ? '<span class="badge badge-live">live</span>' : "",
      entry.indexed ? '<span class="badge badge-indexed">indexed</span>' : "",
    ].join("");
    const tagMarkup = tags.length
      ? tags.map((slug) => `<span class="browse-tag">${escapeHtml(tagLabel(slug))}</span>`).join("")
      : '<span class="browse-tag browse-tag-empty">no tags</span>';
    return (
      `<button type="button" class="browse-repo" data-repo-open="${escapeHtml(entry.slug)}" ` +
        `aria-label="Open ${escapeHtml(entry.name)} in Timeline">` +
        `<span class="browse-repo-main">` +
          `<span class="browse-repo-name">${escapeHtml(entry.name)}</span>` +
          `<span class="browse-repo-meta">` +
            `<span class="browse-category">${escapeHtml(categoryText)}</span>` +
            badges +
          "</span>" +
        "</span>" +
        `<span class="browse-repo-tags">${tagMarkup}</span>` +
      "</button>"
    );
  }).join("");
}

function renderRepoPanel() {
  if (!els.repoTaxonomy) return;
  if (!taxonomyAvailable() || !state.repo) {
    els.repoTaxonomy.hidden = true;
    els.repoTaxonomyBody.innerHTML = "";
    return;
  }

  els.repoTaxonomy.hidden = false;
  const repo = state.repo;
  const name = (repo.repo && (repo.repo.name || repo.repo.slug)) || state.repoSlug || "Repository";
  const url = repo.repo && repo.repo.url;
  const categories = normalizeCategories(repo.categories);
  const tags = normalizeTags(repo.tags);
  const primary = categories.find((category) => category.primary) || categories[0] || null;

  els.repoTaxonomyNote.textContent = primary
    ? `Primary category: ${primary.label}`
    : "No primary category; this repository is in the Uncategorized bucket.";

  const categoryChips = categories.length
    ? categories.map((category) => (
      `<a class="taxonomy-chip category-chip${category.primary ? " is-primary" : ""}" ` +
        `href="?view=browse&amp;cat=${encodeURIComponent(category.slug)}" ` +
        `data-scope-cat="${escapeHtml(category.slug)}">` +
        `${escapeHtml(category.label)}` +
        `<span class="chip-role">${category.primary ? "primary" : "secondary"}</span>` +
      "</a>"
    )).join("")
    : (
      `<a class="taxonomy-chip category-chip is-uncategorized" href="?view=browse&amp;cat=uncategorized" ` +
        `data-scope-cat="uncategorized">Uncategorized<span class="chip-role">bucket</span></a>`
    );

  const tagChips = tags.length
    ? tags.map((tag) => (
      `<a class="taxonomy-chip tag-chip" href="?view=browse&amp;tag=${encodeURIComponent(tag.slug)}" ` +
        `data-scope-tag="${escapeHtml(tag.slug)}" ` +
        `title="${escapeHtml(tagSpanLabel(tag) || tag.label)}">` +
        `${escapeHtml(tag.label)}` +
        (tag.facet ? `<span class="chip-role">${escapeHtml(tag.facet)}</span>` : "") +
        (tagSpanLabel(tag) ? `<span class="chip-span">${escapeHtml(tagSpanLabel(tag))}</span>` : "") +
      "</a>"
    )).join("")
    : '<span class="muted taxonomy-empty">No tags observed in this export.</span>';

  els.repoTaxonomyBody.innerHTML =
    `<p class="repo-taxonomy-name">${escapeHtml(name)}` +
      (url ? ` <span class="muted">· ${escapeHtml(url)}</span>` : "") +
    "</p>" +
    '<div class="taxonomy-group"><h3>Categories</h3><div class="chip-row">' + categoryChips + "</div></div>" +
    '<div class="taxonomy-group"><h3>Tags</h3><div class="chip-row chip-row-wrap">' + tagChips + "</div></div>";
}

function tagSpanLabel(tag) {
  const first = toFiniteNumber(tag && tag.first_seen_ts);
  const last = toFiniteNumber(tag && tag.last_seen_ts);
  const occurrences = toFiniteNumber(tag && tag.occurrences);
  if (first === null && last === null && occurrences === null) return "";

  const parts = [];
  if (first !== null) {
    parts.push(`seen ${formatDate(first)}` + (last !== null && last !== first ? ` → ${formatDate(last)}` : ""));
  } else if (last !== null) {
    parts.push(`last seen ${formatDate(last)}`);
  }
  if (occurrences !== null) parts.push(pluralCount(occurrences, "occurrence"));
  if (tag && tag.open === true) parts.push("open");
  return parts.join(" · ");
}


/* -------------------------------------------------------------------------
 * State helpers
 * ---------------------------------------------------------------------- */

function normalizeDataBase(value) {
  let base = value === null || value === undefined || value === "" ? DEFAULT_DATA_BASE : String(value);
  if (!base.endsWith("/")) base += "/";
  return base;
}

function findRepoMeta(slug) {
  if (!state.manifest || !Array.isArray(state.manifest.repos)) return null;
  if (!slug) return null;
  return state.manifest.repos.find((repo) => repo.slug === slug) || null;
}

function repoResolutions() {
  return state.repo && Array.isArray(state.repo.resolutions) ? state.repo.resolutions : [];
}

function currentResolution() {
  return repoResolutions().find((res) => Number(res.seconds) === Number(state.resSeconds)) || null;
}

function currentAnchors() {
  const res = currentResolution();
  if (!res || !Array.isArray(res.anchors)) return [];
  return res.anchors.slice().sort((a, b) => {
    const startDiff = Number(a.period_start_ts || 0) - Number(b.period_start_ts || 0);
    if (startDiff) return startDiff;
    const aSha = String(a.sha || "");
    const bSha = String(b.sha || "");
    return aSha < bSha ? -1 : aSha > bSha ? 1 : 0;
  });
}

function resolveResolution(resolutions, raw) {
  if (!Array.isArray(resolutions) || resolutions.length === 0) return null;

  if (raw !== null && raw !== undefined && String(raw).trim() !== "") {
    const wanted = String(raw).trim().toLowerCase();
    const bySeconds = resolutions.find((res) => String(res.seconds) === wanted);
    if (bySeconds) return bySeconds;
    const byLabel = resolutions.find((res) => String(res.label || "").toLowerCase() === wanted);
    if (byLabel) return byLabel;
  }

  return resolutions.find((res) => res.label === "7d") || resolutions[0];
}

function latestAnchorTs(resolution) {
  if (!resolution || !Array.isArray(resolution.anchors) || resolution.anchors.length === 0) return null;
  const anchors = resolution.anchors.slice().sort((a, b) => {
    return Number(a.period_start_ts || 0) - Number(b.period_start_ts || 0);
  });
  return toFiniteNumber(anchors[anchors.length - 1].state_ts);
}

function selection() {
  if (!state.repo) return { kind: "no-repo" };
  const res = currentResolution();
  if (!res) return { kind: "no-resolution" };
  const anchors = currentAnchors();
  if (anchors.length === 0) return { kind: "no-anchors" };

  const ts = toFiniteNumber(state.asofTs);
  if (ts === null) return { kind: "invalid" };

  const firstStart = toFiniteNumber(anchors[0].period_start_ts);
  if (firstStart !== null && ts < firstStart) {
    return { kind: "before", firstStart };
  }

  const horizon = repoHorizonTs();
  if (horizon !== null && ts >= horizon) {
    return { kind: "after", horizon };
  }

  for (let index = 0; index < anchors.length; index += 1) {
    const anchor = anchors[index];
    const start = toFiniteNumber(anchor.period_start_ts);
    let end = toFiniteNumber(anchor.period_end_ts);
    if (end === null) {
      const next = anchors[index + 1];
      end = next ? toFiniteNumber(next.period_start_ts) : horizon;
    }
    if (start !== null && end !== null && ts >= start && ts < end) {
      return { kind: "ok", index, anchor, end };
    }
  }

  return { kind: "gap" };
}

function repoHorizonTs() {
  const repoValue = toFiniteNumber(state.repo && state.repo.horizon_ts);
  if (repoValue !== null) return repoValue;
  const manifestValue = toFiniteNumber(state.manifest && state.manifest.horizon_ts);
  return manifestValue;
}

/* -------------------------------------------------------------------------
 * Rendering
 * ---------------------------------------------------------------------- */

function renderHeader() {
  const manifest = state.manifest;
  const meta = state.repoMeta;
  const repo = state.repo;

  if (manifest) {
    els.brandVersion.textContent = manifest.tool_version || "—";
    els.footerVersion.textContent = manifest.tool_version || "—";
    els.metaHorizon.textContent = manifest.horizon || "—";
    els.metaHorizon.title = manifest.horizon_ts !== undefined ? String(manifest.horizon_ts) : "";
    els.metaTool.textContent = manifest.tool_version ? `GRAIL ${manifest.tool_version}` : "—";
  } else {
    els.metaHorizon.textContent = "—";
    els.metaTool.textContent = "—";
  }

  if (meta) {
    els.metaRepo.textContent = meta.url || meta.name || meta.slug || "—";
  } else {
    els.metaRepo.textContent = "—";
  }

  const fingerprint =
    (meta && meta.fingerprint) ||
    (repo && repo.fingerprint) ||
    "—";
  els.metaFingerprint.textContent = fingerprint;
  els.metaFingerprint.title = fingerprint === "—" ? "" : fingerprint;
}

function populateRepoSelect() {
  const allRepos = state.manifest && Array.isArray(state.manifest.repos) ? state.manifest.repos : [];
  if (allRepos.length === 0) {
    els.repoSelect.innerHTML = '<option value="">No repositories</option>';
    els.repoSelect.disabled = true;
    return;
  }

  let repos = allRepos;
  if (taxonomyAvailable() && state.browse.loaded && (state.cat || state.tag)) {
    const scoped = allRepos.filter((meta) => {
      const entry = browseEntryForSlug(meta.slug);
      return entry ? entryMatchesScope(entry, state.cat, state.tag) : true;
    });
    const current = allRepos.find((meta) => meta.slug === state.repoSlug);
    if (current && !scoped.some((meta) => meta.slug === current.slug)) {
      repos = [current].concat(scoped);
    } else {
      repos = scoped;
    }
  }

  if (repos.length === 0) {
    els.repoSelect.innerHTML = '<option value="">No repositories match this scope</option>';
    els.repoSelect.disabled = true;
    return;
  }

  els.repoSelect.innerHTML = repos.map((repo) => {
    const label = repo.name || repo.slug;
    const owner = repo.owner ? ` — ${repo.owner}` : "";
    const entry = browseEntryForSlug(repo.slug);
    const outOfScope = taxonomyAvailable() &&
      state.browse.loaded &&
      (state.cat || state.tag) &&
      entry &&
      !entryMatchesScope(entry, state.cat, state.tag);
    const note = outOfScope ? " (outside current filter)" : "";
    return `<option value="${escapeHtml(repo.slug)}">${escapeHtml(label + owner + note)}</option>`;
  }).join("");
  els.repoSelect.disabled = false;
  if (state.repoSlug) els.repoSelect.value = state.repoSlug;
}

function renderResolutionOptions() {
  const resolutions = repoResolutions();
  if (resolutions.length === 0) {
    els.resSelect.innerHTML = '<option value="">No resolutions</option>';
    els.resSelect.disabled = true;
    return;
  }

  els.resSelect.innerHTML = resolutions.map((res) => {
    return `<option value="${escapeHtml(String(res.seconds))}">${escapeHtml(resolutionLabel(res))}</option>`;
  }).join("");
  els.resSelect.disabled = false;
  if (state.resSeconds !== null) els.resSelect.value = String(state.resSeconds);
}

function renderWorkspace() {
  if (!state.repo) {
    els.workspace.hidden = true;
    return;
  }

  const selected = selection();

  renderTimeline(selected);
  renderAnchorDetail(selected);
  renderDelta(selected);
  renderReferences();
  renderRepoPanel();
  updateControlState(selected);
  els.workspace.hidden = state.view !== "timeline";
}

function updateControlState(selected) {
  const anchors = currentAnchors();
  const hasAnchors = anchors.length > 0;
  const hasResolution = Boolean(currentResolution());

  els.asofInput.disabled = !hasResolution || !hasAnchors;
  els.firstBtn.disabled = !hasAnchors;
  els.latestBtn.disabled = !hasAnchors;
  els.compareSelect.disabled = selected.kind !== "ok" || anchors.length < 2;
  els.commitFilter.disabled = !(state.repo && Array.isArray(state.repo.commits) && state.repo.commits.length > 0);
}

function renderTimeline(selected) {
  const resolution = currentResolution();
  const anchors = currentAnchors();

  if (!resolution || anchors.length === 0) {
    els.timelineMeta.textContent = resolution ? "No anchors at this resolution." : "";
    els.timeline.innerHTML = emptyHtml(
      "No timeline available",
      resolution
        ? "This resolution has no anchors in the export."
        : "This repository has no resolutions in the export."
    );
    els.timelineAxis.innerHTML = "";
    return;
  }

  const start = toFiniteNumber(anchors[0].period_start_ts);
  let end = repoHorizonTs();
  if (end === null) {
    end = Math.max(
      Number(start || 0) + 1,
      ...anchors.map((anchor) => Number(anchor.period_end_ts || 0) || 0)
    );
  }
  if (start === null) return;
  const span = Math.max(1, end - start);

  const positions = anchors.map((anchor) => {
    const ts = toFiniteNumber(anchor.state_ts);
    return ts === null ? 0 : clamp(((ts - start) / span) * 100, 0, 100);
  });
  const lanes = assignPinLanes(positions);
  const selectedIndex = selected.kind === "ok" ? selected.index : -1;

  const bands = anchors.map((anchor, index) => {
    const periodStart = toFiniteNumber(anchor.period_start_ts);
    let periodEnd = toFiniteNumber(anchor.period_end_ts);
    if (periodEnd === null && anchors[index + 1]) {
      periodEnd = toFiniteNumber(anchors[index + 1].period_start_ts);
    }
    if (periodEnd === null) periodEnd = end;
    const left = periodStart === null ? 0 : clamp(((periodStart - start) / span) * 100, 0, 100);
    const right = periodEnd === null ? 100 : clamp(((periodEnd - start) / span) * 100, 0, 100);
    const width = Math.max(0, right - left);
    const className = `timeline-band${index % 2 === 1 ? " band-alt" : ""}${index === selectedIndex ? " is-selected" : ""}`;
    const title = `Anchor ${index + 1} period: ${formatDateTime(periodStart)} to ${formatDateTime(periodEnd)} (end exclusive)`;
    return `<span class="${className}" style="left:${left.toFixed(4)}%;width:${width.toFixed(4)}%" title="${escapeHtml(title)}"></span>`;
  }).join("");

  const pins = anchors.map((anchor, index) => {
    const isSelected = index === selectedIndex;
    const laneY = [-22, 0, 22][lanes[index]] || 0;
    const label = pinLabel(anchor, index, anchors.length);
    const title = `Anchor ${index + 1} — ${formatDateTime(anchor.state_ts)} (${shortSha(anchor)})`;
    return (
      `<button type="button" class="timeline-pin${isSelected ? " is-selected" : ""}" ` +
      `data-index="${index}" style="left:${positions[index].toFixed(4)}%;--lane-y:${laneY}px" ` +
      `aria-pressed="${isSelected ? "true" : "false"}" aria-label="${escapeHtml(label)}" ` +
      `title="${escapeHtml(title)}">${index + 1}</button>`
    );
  }).join("");

  els.timeline.innerHTML =
    `<span class="timeline-line"></span>${bands}${pins}`;
  els.timeline.setAttribute("aria-label", `Timeline of ${anchors.length} anchors at ${resolutionLabel(resolution)}`);

  els.timelineAxis.innerHTML = [start, start + span / 2, end].map((ts) => {
    return `<span title="${escapeHtml(formatDateTime(ts))}">${escapeHtml(formatDate(ts))}</span>`;
  }).join("");

  const anchorWord = anchors.length === 1 ? "anchor" : "anchors";
  els.timelineMeta.textContent =
    `${anchors.length} ${anchorWord} at ${resolutionLabel(resolution)} · ` +
    `${formatDate(start)} → ${formatDate(end)}`;
}

function assignPinLanes(positions) {
  const lastByLane = [-Infinity, -Infinity, -Infinity];
  return positions.map((position) => {
    for (let lane = 0; lane < lastByLane.length; lane += 1) {
      if (position - lastByLane[lane] > 3.5) {
        lastByLane[lane] = position;
        return lane;
      }
    }
    lastByLane[2] = position;
    return 2;
  });
}

function renderAnchorDetail(selected) {
  const resolution = currentResolution();
  const subtitle = resolution
    ? `${resolutionLabel(resolution)} · ${currentAnchors().length} anchors`
    : "";
  els.anchorSubtitle.textContent = subtitle;

  if (selected.kind !== "ok") {
    els.anchorDetail.innerHTML = selectionEmptyState(selected);
    return;
  }

  const anchors = currentAnchors();
  const anchor = selected.anchor;
  const index = selected.index;
  const metrics = anchor.metrics && typeof anchor.metrics === "object" ? anchor.metrics : {};
  const tests = metrics.tests && typeof metrics.tests === "object" ? metrics.tests : {};
  const submodules = metrics.submodules && typeof metrics.submodules === "object" ? metrics.submodules : {};
  const fullSha = String(anchor.sha || "");
  const short = shortSha(anchor);
  const settleTs = toFiniteNumber(anchor.state_ts);
  const periodStart = toFiniteNumber(anchor.period_start_ts);
  let periodEnd = toFiniteNumber(anchor.period_end_ts);
  if (periodEnd === null) periodEnd = toFiniteNumber(selected.end);

  const testLoc = toFiniteNumber(tests.loc);
  const metricCards = [
    ["Files", fmtInt(metrics.files), ""],
    ["Bytes", fmtInt(metrics.bytes), humanBytes(metrics.bytes)],
    ["LOC", fmtInt(metrics.loc), ""],
    ["Tests", fmtInt(tests.files), testLoc === null ? "" : `${fmtInt(testLoc)} LOC`],
    ["Docs", fmtInt(metrics.docs_bytes), humanBytes(metrics.docs_bytes)],
    ["CI workflows", fmtInt(metrics.ci_workflows), ""],
    ["Direct deps", fmtInt(metrics.direct_deps), ""],
    ["Artifacts", fmtInt(metrics.artifacts_bytes), humanBytes(metrics.artifacts_bytes)],
  ].map(([label, value, sub]) => {
    return (
      '<div class="metric">' +
      `<span class="metric-label">${escapeHtml(label)}</span>` +
      `<span class="metric-value">${escapeHtml(value)}</span>` +
      (sub ? `<span class="metric-sub">${escapeHtml(sub)}</span>` : "") +
      "</div>"
    );
  }).join("");

  const languages = Array.isArray(anchor.languages) ? anchor.languages.slice() : [];
  languages.sort((a, b) => {
    const locDiff = Number(b.loc || 0) - Number(a.loc || 0);
    if (locDiff) return locDiff;
    return String(a.name || "") < String(b.name || "") ? -1 : String(a.name || "") > String(b.name || "") ? 1 : 0;
  });

  const languageTable = languages.length
    ? (
      '<div class="table-wrap"><table>' +
      "<caption>Files, LOC, and bytes by language</caption>" +
      "<thead><tr><th scope=\"col\">Language</th><th scope=\"col\" class=\"num\">Files</th>" +
      "<th scope=\"col\" class=\"num\">LOC</th><th scope=\"col\" class=\"num\">Bytes</th></tr></thead><tbody>" +
      languages.map((language) => {
        return (
          "<tr>" +
          `<td>${escapeHtml(language.name || "Unknown")}</td>` +
          `<td class="num">${escapeHtml(fmtInt(language.files))}</td>` +
          `<td class="num">${escapeHtml(fmtInt(language.loc))}</td>` +
          `<td class="num">${escapeHtml(fmtInt(language.bytes))}</td>` +
          "</tr>"
        );
      }).join("") +
      "</tbody></table></div>"
    )
    : emptyHtml("No language breakdown", "This anchor has no languages array, or it is empty.");

  els.anchorDetail.innerHTML =
    '<div class="anchor-top">' +
      "<div>" +
        `<p class="eyebrow">Anchor ${index + 1} of ${anchors.length} · ${escapeHtml(resolutionLabel(resolution))}` +
          `${anchor.is_genesis ? " · genesis" : ""}</p>` +
        `<h3 class="anchor-title">Settled ${escapeHtml(formatDate(settleTs))}</h3>` +
      "</div>" +
      `<code class="sha-pill" title="${escapeHtml(fullSha)}">${escapeHtml(short)}</code>` +
    "</div>" +
    '<dl class="facts">' +
      `<div><dt>Settled (UTC)</dt><dd>${escapeHtml(formatDateTime(settleTs))}</dd></div>` +
      `<div><dt>Period</dt><dd>${escapeHtml(formatDateTime(periodStart))} → ${escapeHtml(formatDateTime(periodEnd))} <span class="muted">(end exclusive)</span></dd></div>` +
      `<div><dt>Burst commits</dt><dd>${escapeHtml(fmtInt(anchor.commits))}</dd></div>` +
      `<div><dt>Tree SHA</dt><dd class="mono">${escapeHtml(shortShaValue(anchor.tree_sha))}</dd></div>` +
    "</dl>" +
    `<div class="metric-grid">${metricCards}</div>` +
    '<details class="more-metrics">' +
      "<summary>Additional metrics</summary>" +
      '<dl class="extra-grid">' +
        `<div><dt>Binary files</dt><dd>${escapeHtml(fmtInt(metrics.binary_files))}</dd></div>` +
        `<div><dt>Vendored files</dt><dd>${escapeHtml(fmtInt(metrics.vendored_files))}</dd></div>` +
        `<div><dt>Generated files</dt><dd>${escapeHtml(fmtInt(metrics.generated_files))}</dd></div>` +
        `<div><dt>Max dir depth</dt><dd>${escapeHtml(fmtInt(metrics.dir_depth_max))}</dd></div>` +
        `<div><dt>Largest file</dt><dd>${escapeHtml(fmtInt(metrics.largest_file_bytes))} B</dd></div>` +
        `<div><dt>README</dt><dd>${escapeHtml(fmtInt(metrics.readme_bytes))} B</dd></div>` +
        `<div><dt>AGENTS.md</dt><dd>${metrics.has_agents_md === true ? "Yes" : metrics.has_agents_md === false ? "No" : "—"}</dd></div>` +
        `<div><dt>Submodules (own)</dt><dd>${escapeHtml(fmtInt(submodules.own))}</dd></div>` +
        `<div><dt>Submodules (external)</dt><dd>${escapeHtml(fmtInt(submodules.external))}</dd></div>` +
      "</dl>" +
    "</details>" +
    '<h4 class="subsection-title">Languages</h4>' +
    languageTable;
}

function renderReferences() {
  const references = state.repo && Array.isArray(state.repo.references) ? state.repo.references : [];
  const referencedBy = state.repo && Array.isArray(state.repo.referenced_by) ? state.repo.referenced_by : [];

  els.referencesCount.textContent = pluralCount(references.length, "reference");
  els.referencedByCount.textContent = pluralCount(referencedBy.length, "reference");
  els.referencesList.innerHTML = renderReferenceList(references, "outgoing");
  els.referencedByList.innerHTML = renderReferenceList(referencedBy, "incoming");
}

function renderReferenceList(entries, direction) {
  if (!entries.length) {
    return emptyHtml(
      direction === "outgoing" ? "No outgoing references" : "No incoming references",
      "This repository file contains an empty list, or the export predates reference edges."
    );
  }

  const items = entries.map((entry) => {
    const type = String(entry.type || "link");
    const path = entry.path ? `<code class="ref-path" title="${escapeHtml(entry.path)}">${escapeHtml(entry.path)}</code>` : "";
    const slug = direction === "outgoing" ? entry.to_slug : entry.from_slug;
    const url = direction === "outgoing" ? entry.to_url : entry.from_url;
    const inCatalog = direction === "outgoing" ? entry.to_in_catalog !== false : Boolean(slug);
    const label = slug || url || "(unresolved target)";

    let target;
    if (slug && inCatalog && findRepoMeta(slug)) {
      target =
        `<a class="ref-link" href="?view=timeline&amp;repo=${encodeURIComponent(slug)}" ` +
        `data-repo-link="${escapeHtml(slug)}">${escapeHtml(label)}</a>`;
    } else {
      target = `<span class="ref-target">${escapeHtml(label)}</span>`;
    }

    const span = referenceSpan(entry);

    return (
      '<li class="ref-item">' +
        '<div class="ref-main">' +
          target +
          `<span class="badge ref-badge ref-${escapeHtml(type)}">${escapeHtml(type)}</span>` +
        "</div>" +
        (path ? `<div class="ref-evidence">Evidence: ${path}</div>` : "") +
        (span ? `<div class="ref-span">${span}</div>` : "") +
      "</li>"
    );
  }).join("");

  return `<ul class="ref-list">${items}</ul>`;
}

function referenceSpan(entry) {
  const first = toFiniteNumber(entry.first_seen_ts);
  const last = toFiniteNumber(entry.last_seen_ts);
  const occurrences = toFiniteNumber(entry.occurrences);

  if (first === null && last === null && occurrences === null) return "";

  const range = first === null && last === null
    ? ""
    : `Seen ${escapeHtml(formatDateTime(first))} → ${escapeHtml(formatDateTime(last))}`;
  const count = occurrences === null
    ? ""
    : `${escapeHtml(pluralCount(occurrences, "occurrence"))}`;

  if (range && count) return `${range} · ${count}`;
  return range || count;
}

function pluralCount(count, noun, plural) {
  const word = count === 1 ? noun : (plural || `${noun}s`);
  return `${fmtInt(count)} ${word}`;
}

function renderDelta(selected) {
  const anchors = currentAnchors();

  if (selected.kind !== "ok") {
    els.compareSelect.innerHTML = '<option value="prev">Previous anchor</option>';
    els.compareSelect.disabled = true;
    els.deltaBody.innerHTML = emptyHtml("No comparison", deltaEmptyReason(selected));
    return;
  }

  const index = selected.index;
  let compare = state.compareIndex;
  if (!Number.isInteger(compare) || compare < 0 || compare >= anchors.length || compare === index) {
    compare = null;
  }

  const previousIndex = index - 1;
  const options = [
    `<option value="prev"${compare === null ? " selected" : ""}>` +
      `Previous anchor${previousIndex >= 0 ? ` — ${escapeHtml(formatDate(anchors[previousIndex].state_ts))}` : " (none)"}` +
    "</option>",
  ];
  anchors.forEach((anchor, anchorIndex) => {
    if (anchorIndex === index) return;
    options.push(
      `<option value="${anchorIndex}"${compare === anchorIndex ? " selected" : ""}>` +
      `Anchor ${anchorIndex + 1} — ${escapeHtml(formatDate(anchor.state_ts))} (${escapeHtml(shortSha(anchor))})` +
      "</option>"
    );
  });
  els.compareSelect.innerHTML = options.join("");
  els.compareSelect.disabled = anchors.length < 2;

  const baselineIndex = compare === null ? previousIndex : compare;
  if (baselineIndex < 0 || baselineIndex >= anchors.length || baselineIndex === index) {
    els.deltaBody.innerHTML = emptyHtml(
      "No baseline",
      "This is the first anchor at this resolution, so there is no previous anchor to subtract."
    );
    return;
  }

  const current = anchors[index];
  const baseline = anchors[baselineIndex];
  const currentMetrics = current.metrics && typeof current.metrics === "object" ? current.metrics : {};
  const baselineMetrics = baseline.metrics && typeof baseline.metrics === "object" ? baseline.metrics : {};
  const currentTests = currentMetrics.tests && typeof currentMetrics.tests === "object" ? currentMetrics.tests : {};
  const baselineTests = baselineMetrics.tests && typeof baselineMetrics.tests === "object" ? baselineMetrics.tests : {};

  const rows = [
    ["Files", currentMetrics.files, baselineMetrics.files],
    ["Bytes", currentMetrics.bytes, baselineMetrics.bytes],
    ["LOC", currentMetrics.loc, baselineMetrics.loc],
    ["Tests (files)", currentTests.files, baselineTests.files],
    ["Docs (bytes)", currentMetrics.docs_bytes, baselineMetrics.docs_bytes],
  ];

  const cards = rows.map(([label, currentValue, baselineValue]) => {
    const currentNumber = toFiniteNumber(currentValue);
    const baselineNumber = toFiniteNumber(baselineValue);
    const difference =
      currentNumber === null || baselineNumber === null ? null : currentNumber - baselineNumber;
    const display = difference === null ? "—" : fmtSigned(difference);
    const className = difference === 0 ? "delta-value delta-zero" : "delta-value";
    const title =
      currentNumber === null || baselineNumber === null
        ? "One or both values are missing"
        : `${fmtInt(currentNumber)} − ${fmtInt(baselineNumber)}`;
    return (
      '<div class="delta-item">' +
      `<span class="delta-label">${escapeHtml(label)}</span>` +
      `<span class="${className}" title="${escapeHtml(title)}">${escapeHtml(display)}</span>` +
      "</div>"
    );
  }).join("");

  const baselineLabel = compare === null ? "Previous anchor" : `Anchor ${baselineIndex + 1}`;
  els.deltaBody.innerHTML =
    `<p class="delta-baseline">${escapeHtml(baselineLabel)} · ${escapeHtml(shortSha(baseline))} · ` +
      `settled ${escapeHtml(formatDateTime(baseline.state_ts))}</p>` +
    `<div class="delta-grid">${cards}</div>` +
    '<p class="delta-note">Difference is the selected anchor minus the baseline. Positive values are shown with a plus sign; zeros are shown plainly.</p>';
}

function renderCommits() {
  const commits = state.repo && Array.isArray(state.repo.commits) ? state.repo.commits : [];
  els.commitsCount.textContent = String(commits.length);
  els.commitFilter.disabled = commits.length === 0;
  els.commitFilter.value = "";
  renderCommitList();
}

function renderCommitList() {
  const commits = state.repo && Array.isArray(state.repo.commits) ? state.repo.commits : [];
  const query = els.commitFilter.value.trim().toLowerCase();

  const filtered = commits.filter((commit) => {
    if (!query) return true;
    const haystack = [
      commit.message,
      commit.sha,
      commit.short,
      commit.iso,
    ].join(" ").toLowerCase();
    return haystack.includes(query);
  });

  filtered.sort((a, b) => {
    const tsDiff = Number(b.ts || 0) - Number(a.ts || 0);
    if (tsDiff) return tsDiff;
    const aSha = String(a.sha || "");
    const bSha = String(b.sha || "");
    return aSha < bSha ? -1 : aSha > bSha ? 1 : 0;
  });

  if (commits.length === 0) {
    els.commitsShown.textContent = "";
    els.commitList.innerHTML = `<li class="empty-state"><p>No commits in this export.</p></li>`;
    return;
  }

  els.commitsShown.textContent = query
    ? `${filtered.length} of ${commits.length} commits match “${els.commitFilter.value.trim()}”.`
    : `${commits.length} commits, newest first.`;

  if (filtered.length === 0) {
    els.commitList.innerHTML = `<li class="empty-state"><p>No commits match that filter.</p></li>`;
    return;
  }

  els.commitList.innerHTML = filtered.map((commit) => {
    const fullSha = String(commit.sha || "");
    const short = String(commit.short || fullSha.slice(0, 8));
    const message = commit.message || "(no commit message)";
    const date = formatDateTime(commit.ts);
    const datetime = formatIso(commit.ts);
    const badges = [
      commit.is_merge ? '<span class="badge">merge</span>' : "",
      commit.is_bot ? '<span class="badge">bot</span>' : "",
    ].join("");
    return (
      '<li class="commit">' +
        `<time class="commit-date" datetime="${escapeHtml(datetime)}">${escapeHtml(date)}</time>` +
        '<div class="commit-main">' +
          `<span class="commit-message">${escapeHtml(message)}</span>` +
          '<span class="commit-meta">' +
            `<code class="commit-sha" title="${escapeHtml(fullSha)}">${escapeHtml(short)}</code>` +
            badges +
          "</span>" +
        "</div>" +
        '<span class="commit-stats">' +
          `<span class="stat-add" title="Additions">+${escapeHtml(fmtInt(commit.additions))}</span>` +
          `<span class="stat-del" title="Deletions">−${escapeHtml(fmtInt(commit.deletions))}</span>` +
        "</span>" +
      "</li>"
    );
  }).join("");
}

/* -------------------------------------------------------------------------
 * Views, constellation, and graph
 * ---------------------------------------------------------------------- */

function normalizeView(value) {
  const view = String(value || "");
  return VIEWS.includes(view) ? view : null;
}

function tabButtons() {
  return [els.tabBrowse, els.tabTimeline, els.tabArchitecture, els.tabConstellation, els.tabGraph, els.tabAtlas].filter(Boolean);
}

function graphAvailable() {
  const manifest = state.manifest;
  return Boolean(
    manifest &&
    Number(manifest.export_schema) >= 2 &&
    manifest.graph &&
    typeof manifest.graph === "object" &&
    typeof manifest.graph.path === "string" &&
    /^[0-9a-f]{64}$/i.test(String(manifest.graph.sha256 || ""))
  );
}

function updateTabAvailability() {
  const graphOk = graphAvailable();
  const browseOk = taxonomyAvailable();
  const archOk = archAvailable();
  const atlasOk = atlasAvailable();
  els.tabGraph.hidden = !graphOk;
  els.tabBrowse.hidden = !browseOk;
  els.tabArchitecture.hidden = !archOk;
  if (els.tabAtlas) els.tabAtlas.hidden = !atlasOk;
  if (!graphOk && state.view === "graph") state.view = browseOk ? "browse" : "timeline";
  if (!browseOk && state.view === "browse") state.view = "timeline";
  setTabs();
}

function refreshAtlasTabVisibility() {
  if (!els.tabAtlas) return;
  els.tabAtlas.hidden = !atlasAvailable();
}

function setTabs() {
  for (const tab of tabButtons()) {
    const active = tab.dataset.view === state.view;
    tab.classList.toggle("is-active", active);
    tab.setAttribute("aria-selected", active ? "true" : "false");
    tab.tabIndex = active ? 0 : -1;
  }
}

function applyView() {
  if (state.view === "graph" && !graphAvailable()) state.view = taxonomyAvailable() ? "browse" : "timeline";
  if (state.view === "atlas" && !graphAvailable()) state.view = taxonomyAvailable() ? "browse" : "timeline";
  if (state.view === "browse" && !taxonomyAvailable()) state.view = "timeline";
  if (state.view === null) state.view = taxonomyAvailable() ? "browse" : "timeline";
  const view = state.view;
  setTabs();

  els.browsePanel.hidden = view !== "browse";
  els.controlsPanel.hidden = view !== "timeline";
  els.workspace.hidden = view !== "timeline" || !state.repo;
  els.architecturePanel.hidden = view !== "architecture";
  els.constellationPanel.hidden = view !== "constellation";
  els.graphPanel.hidden = view !== "graph";
  if (els.atlasPanel) els.atlasPanel.hidden = view !== "atlas";

  if (view === "browse") {
    if (taxonomyAvailable() && !state.browse.loaded && !state.browse.loading) loadBrowseIndex();
    renderBrowse();
  }
  if (view === "architecture") renderArchitecture();
  if (view === "constellation") loadConstellation();
  if (view === "graph") loadGraph();
  if (view === "atlas") loadAtlas();
  syncUrl();
}

function activateView(view) {
  if (!VIEWS.includes(view)) return;
  if (view === "graph" && !graphAvailable()) return;
  if (view === "atlas" && !graphAvailable()) return;
  if (view === "browse" && !taxonomyAvailable()) return;
  if (view === "architecture" && !archAvailable()) return;
  state.view = view;
  if (view === "timeline") ensureTimelineResolution();
  applyView();
}

function handleTabKeydown(event) {
  const keys = ["ArrowLeft", "ArrowRight", "Home", "End"];
  if (!keys.includes(event.key)) return;
  event.preventDefault();
  const tabs = tabButtons().filter((tab) => !tab.hidden);
  const current = tabs.indexOf(event.currentTarget);
  if (current < 0) return;
  let next = current;
  if (event.key === "ArrowLeft") next = (current - 1 + tabs.length) % tabs.length;
  if (event.key === "ArrowRight") next = (current + 1) % tabs.length;
  if (event.key === "Home") next = 0;
  if (event.key === "End") next = tabs.length - 1;
  const target = tabs[next];
  target.focus();
  activateView(target.dataset.view);
}

function ensureTimelineResolution() {
  if (!state.repo) return;
  const resolution = resolveResolution(repoResolutions(), state.resSeconds);
  if (resolution && Number(resolution.seconds) !== Number(state.resSeconds)) {
    state.resSeconds = Number(resolution.seconds);
    state.compareIndex = null;
    state.asofTs = latestAnchorTs(resolution);
    els.asofInput.value = state.asofTs === null ? "" : tsToInput(state.asofTs);
  }
  renderResolutionOptions();
  renderWorkspace();
}

async function openCatalogRepo(slug) {
  const meta = findRepoMeta(String(slug || ""));
  if (!meta) return;
  state.view = "timeline";
  applyView();
  await loadRepo(meta, { resValue: state.resSeconds, asofTs: null });
}

function handleReferenceClick(event) {
  const link = event.target.closest("a[data-repo-link]");
  if (!link) return;
  event.preventDefault();
  openCatalogRepo(link.getAttribute("data-repo-link"));
}

function availableResolutions() {
  const metas = state.manifest && Array.isArray(state.manifest.repos) ? state.manifest.repos : [];
  const seconds = new Set();
  for (const meta of metas) {
    if (!Array.isArray(meta.resolutions)) continue;
    for (const value of meta.resolutions) {
      const number = toFiniteNumber(value);
      if (number !== null && number > 0) seconds.add(number);
    }
  }
  return Array.from(seconds).sort((a, b) => a - b).map((value) => ({
    seconds: value,
    label: secondsLabel(value),
  }));
}

function constellationResolution() {
  const resolutions = availableResolutions();
  if (!resolutions.length) return null;
  return resolveResolution(resolutions, state.resSeconds) || resolutions[0];
}

function renderConstellationResolutionOptions() {
  const resolutions = availableResolutions();
  if (!resolutions.length) {
    els.constellationRes.innerHTML = '<option value="">No resolutions</option>';
    els.constellationRes.disabled = true;
    return;
  }
  const selected = constellationResolution();
  els.constellationRes.innerHTML = resolutions.map((res) => (
    `<option value="${escapeHtml(String(res.seconds))}">${escapeHtml(res.label)}</option>`
  )).join("");
  els.constellationRes.disabled = false;
  if (selected) els.constellationRes.value = String(selected.seconds);
}

function handleConstellationResolutionChange() {
  const seconds = Number(els.constellationRes.value);
  if (!Number.isFinite(seconds)) return;
  state.resSeconds = seconds;
  state.compareIndex = null;
  renderConstellation();
  syncUrl();
}

async function loadConstellation() {
  const data = state.constellation;
  if (!state.manifest || data.loading || data.loaded) return;

  data.loading = true;
  data.failures = [];
  els.constellationStatus.textContent = "Loading and verifying repository files…";

  try {
    const metas = Array.isArray(state.manifest.repos) ? state.manifest.repos : [];
    const loaded = [];
    const failures = [];
    let done = 0;

    await mapLimit(metas, 4, async (meta) => {
      try {
        const repo = await fetchVerifiedRepo(meta);
        loaded.push({ meta, repo });
      } catch (error) {
        failures.push({ meta, error });
      }
      done += 1;
      els.constellationStatus.textContent =
        `Verified ${done} of ${metas.length} repository files…`;
    });

    loaded.sort((a, b) => {
      const createdDiff = repositoryCreatedTs(a.repo) - repositoryCreatedTs(b.repo);
      if (createdDiff) return createdDiff;
      return String(a.meta.slug).localeCompare(String(b.meta.slug));
    });

    data.repositories = loaded;
    data.failures = failures;
    data.loaded = true;
    renderConstellation();
  } catch (error) {
    els.constellationStatus.textContent = `Unable to load the constellation: ${errorMessage(error)}`;
    els.constellationChart.innerHTML = emptyHtml("Unable to load repositories", errorMessage(error));
  } finally {
    data.loading = false;
  }
}

function repositoryCreatedTs(repo) {
  const value = toFiniteNumber(repo && repo.repo && repo.repo.created_ts);
  return value === null ? Number.MAX_SAFE_INTEGER : value;
}

async function mapLimit(items, limit, worker) {
  let cursor = 0;
  async function run() {
    while (cursor < items.length) {
      const index = cursor;
      cursor += 1;
      await worker(items[index], index);
    }
  }
  const workers = [];
  for (let index = 0; index < Math.min(limit, items.length); index += 1) {
    workers.push(run());
  }
  await Promise.all(workers);
}

function renderConstellation() {
  const data = state.constellation;
  if (!data.loaded) return;

  const resolution = constellationResolution();
  const repositories = data.repositories.filter((item) => repoMatchesScope(item.repo, item.meta));
  const failures = data.failures;

  if (!repositories.length) {
    els.constellationStats.textContent = state.cat || state.tag
      ? `${pluralCount(data.repositories.length, "repository", "repositories")} loaded; none match the current category/tag filter.`
      : "";
    els.constellationStatus.textContent = failures.length
      ? `${failures.length} repository file${failures.length === 1 ? "" : "s"} could not be loaded.`
      : "No repositories were loaded.";
    els.constellationChart.innerHTML = emptyHtml(
      state.cat || state.tag ? "No repositories match" : "Nothing to plot",
      state.cat || state.tag
        ? "Clear the Browse category or tag filter to restore the constellation."
        : "The manifest has no verified repository files that can be placed on the shared time axis."
    );
    return;
  }

  renderConstellationResolutionOptions();
  const plotResolution = resolution || constellationResolution();

  let start = Number.MAX_SAFE_INTEGER;
  let end = toFiniteNumber(state.manifest && state.manifest.horizon_ts);
  let anchorCount = 0;
  for (const item of repositories) {
    const created = toFiniteNumber(item.repo && item.repo.repo && item.repo.repo.created_ts);
    if (created !== null) start = Math.min(start, created);
    if (end === null) {
      const repoHorizon = toFiniteNumber(item.repo && item.repo.horizon_ts);
      if (repoHorizon !== null) end = repoHorizon;
    }
  }
  if (start === Number.MAX_SAFE_INTEGER) start = 0;
  if (end === null || end <= start) end = start + 1;

  const laneHeight = 30;
  const top = 72;
  const left = 208;
  const right = 30;
  const width = 1080;
  const plotWidth = width - left - right;
  const height = top + repositories.length * laneHeight + 20;
  const span = Math.max(1, end - start);
  const xFor = (ts) => left + clamp(((Number(ts) - start) / span) * plotWidth, 0, plotWidth);

  const ticks = monthTicks(start, end);
  const tickMarkup = ticks.map((tick) => {
    const x = xFor(tick.ts);
    const klass = tick.year ? "const-tick const-tick-year" : "const-tick";
    const label = tick.label
      ? `<text class="const-tick-label${tick.year ? " is-year" : ""}" x="${x.toFixed(2)}" y="${top - 34}" ` +
        `transform="rotate(-45 ${x.toFixed(2)} ${top - 34})">${escapeHtml(tick.label)}</text>`
      : "";
    return `<line class="${klass}" x1="${x.toFixed(2)}" y1="${top - 10}" x2="${x.toFixed(2)}" y2="${height - 10}"></line>${label}`;
  }).join("");

  const lanes = repositories.map((item, index) => {
    const repo = item.repo;
    const meta = item.meta;
    const slug = String((repo.repo && repo.repo.slug) || meta.slug || "");
    const name = String((repo.repo && repo.repo.name) || meta.name || slug);
    const laneY = top + index * laneHeight + laneHeight / 2;
    const created = toFiniteNumber(repo.repo && repo.repo.created_ts);
    const laneStart = created === null ? start : created;
    const resolutionEntry = plotResolution
      ? (repo.resolutions || []).find((res) => Number(res.seconds) === Number(plotResolution.seconds))
      : null;
    const anchors = resolutionEntry && Array.isArray(resolutionEntry.anchors)
      ? resolutionEntry.anchors.slice().sort((a, b) => Number(a.state_ts || 0) - Number(b.state_ts || 0))
      : [];

    const marks = anchors.map((anchor) => {
      const ts = toFiniteNumber(anchor.state_ts);
      if (ts === null) return "";
      anchorCount += 1;
      const x = xFor(ts);
      const title = `${name} · ${formatDateTime(ts)} · ${shortSha(anchor)} · ${fmtInt(anchor.commits)} commits`;
      return (
        `<circle class="const-mark" cx="${x.toFixed(2)}" cy="${laneY.toFixed(1)}" r="3.3">` +
        `<title>${escapeHtml(title)}</title></circle>`
      );
    }).join("");

    return (
      `<g class="const-lane" role="button" tabindex="0" data-slug="${escapeHtml(slug)}" ` +
        `aria-label="Open ${escapeHtml(name)} in Timeline, created ${escapeHtml(formatDate(created))}">` +
        `<rect class="const-lane-hit" x="0" y="${(laneY - laneHeight / 2).toFixed(1)}" width="${width}" height="${laneHeight}"></rect>` +
        `<text class="const-lane-label" x="8" y="${(laneY + 4).toFixed(1)}">${escapeHtml(truncate(name, 26))}</text>` +
        `<line class="const-lane-line" x1="${xFor(laneStart).toFixed(2)}" y1="${laneY.toFixed(1)}" ` +
          `x2="${xFor(end).toFixed(2)}" y2="${laneY.toFixed(1)}"></line>` +
        marks +
      `</g>`
    );
  }).join("");

  const horizonX = xFor(end);
  const svg =
    `<svg class="constellation-svg" viewBox="0 0 ${width} ${height}" role="img" ` +
      `aria-label="Shared anchor timeline for ${repositories.length} repositories">` +
      tickMarkup +
      `<line class="const-horizon" x1="${horizonX.toFixed(2)}" y1="${top - 10}" x2="${horizonX.toFixed(2)}" y2="${height - 10}"></line>` +
      `<text class="const-horizon-label" x="${(horizonX - 6).toFixed(2)}" y="${top - 46}" text-anchor="end">horizon</text>` +
      lanes +
    "</svg>";

  els.constellationChart.innerHTML = `<div class="constellation-scroll">${svg}</div>`;
  els.constellationStats.textContent =
    `${pluralCount(repositories.length, "repository", "repositories")}` +
    (state.cat || state.tag ? ` of ${fmtInt(data.repositories.length)}` : "") +
    ` · ${pluralCount(anchorCount, "anchor")} · ` +
    `${plotResolution ? plotResolution.label : "no resolution"}` +
    (state.cat ? ` · ${categoryLabel(state.cat)}` : "") +
    (state.tag ? ` · ${tagLabel(state.tag)}` : "");
  els.constellationStatus.textContent = failures.length
    ? `${failures.length} repository file${failures.length === 1 ? "" : "s"} could not be verified and are omitted.`
    : "";
}

function monthTicks(start, end) {
  const ticks = [];
  const date = new Date(start * 1000);
  date.setUTCDate(1);
  date.setUTCHours(0, 0, 0, 0);
  if (date.getTime() / 1000 <= start) date.setUTCMonth(date.getUTCMonth() + 1);

  let guard = 0;
  while (date.getTime() / 1000 <= end && guard < 1200) {
    const month = date.getUTCMonth();
    const year = date.getUTCFullYear();
    ticks.push({
      ts: Math.floor(date.getTime() / 1000),
      year: month === 0,
      label: month === 0 ? String(year) : (month % 3 === 0 ? date.toLocaleString("en-US", { month: "short", timeZone: "UTC" }) : ""),
    });
    date.setUTCMonth(date.getUTCMonth() + 1);
    guard += 1;
  }
  return ticks;
}

function handleConstellationClick(event) {
  const lane = event.target.closest("[data-slug]");
  if (!lane) return;
  openCatalogRepo(lane.getAttribute("data-slug"));
}

function handleConstellationKeydown(event) {
  if (event.key !== "Enter" && event.key !== " ") return;
  const lane = event.target.closest("[data-slug]");
  if (!lane) return;
  event.preventDefault();
  openCatalogRepo(lane.getAttribute("data-slug"));
}

function truncate(value, length) {
  const text = String(value || "");
  return text.length > length ? `${text.slice(0, Math.max(1, length - 1))}…` : text;
}

async function fetchGraphData() {
  if (state.graph) return state.graph;
  if (state.graphPromise) return state.graphPromise;

  const graphMeta = state.manifest.graph;
  const promise = (async () => {
    const url = state.dataBase + graphMeta.path;
    const response = await fetch(url, { cache: "no-store" });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status} ${response.statusText || ""} while fetching ${url}.`.trim());
    }
    const bytes = await response.arrayBuffer();
    const computed = await sha256Hex(bytes);
    const expected = String(graphMeta.sha256 || "").toLowerCase();
    if (!/^[0-9a-f]{64}$/.test(expected) || computed !== expected) {
      throw new Error(
        `Integrity check failed for ${graphMeta.path}. ` +
        `Expected sha256 ${expected || "(missing from manifest)"} but computed ${computed}. ` +
        "The graph was not parsed or displayed."
      );
    }

    let text;
    try {
      text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    } catch {
      throw new Error(`${graphMeta.path} passed the hash check but is not valid UTF-8.`);
    }

    let graph;
    try {
      graph = JSON.parse(text);
    } catch (error) {
      throw new Error(`${graphMeta.path} passed the hash check but is not valid JSON: ${errorMessage(error)}`);
    }

    validateGraph(graph, graphMeta.path);
    state.graph = graph;
    refreshAtlasTabVisibility();
    return graph;
  })();

  state.graphPromise = promise;
  try {
    return await promise;
  } finally {
    if (state.graphPromise === promise) state.graphPromise = null;
  }
}

function prepareGraphTime() {
  const params = new URLSearchParams(window.location.search);
  if (state.graphAsOfTs === null) state.graphAsOfTs = parseAsof(params.get("gasof"));
  if (state.graphCompareTs === null) state.graphCompareTs = parseAsof(params.get("gcompare"));
  if (state.graphAsOfTs === null) state.graphAsOfTs = graphHorizonTs();
}

async function loadGraph() {
  if (state.graphLoading) return;
  if (!graphAvailable()) {
    els.graphStatus.textContent = "This export does not include a graph.";
    return;
  }

  if (state.graph) {
    prepareGraphTime();
    renderGraphTimeControls();
    els.graphStatus.textContent = state.atlas.unavailableNotice || "";
    renderGraph();
    renderUpset();
    if (state.atlas.instance) renderAtlas();
    syncUrl();
    return;
  }

  state.graphLoading = true;
  state.graphError = null;
  els.graphStatus.textContent = "Loading and verifying graph.json…";
  els.graphChart.innerHTML = "";

  try {
    await fetchGraphData();
    prepareGraphTime();
    renderGraphTimeControls();
    els.graphStatus.textContent = state.atlas.unavailableNotice || "";
    renderGraph();
    renderUpset();
    if (state.atlas.instance) renderAtlas();
    syncUrl();
  } catch (error) {
    state.graphError = error;
    els.graphStatus.textContent = "";
    els.graphStats.textContent = "";
    els.graphCompareSummary.textContent = "";
    els.graphAsOf.disabled = true;
    els.graphCompare.disabled = true;
    els.graphChart.innerHTML = emptyHtml("Unable to load the graph", errorMessage(error));
  } finally {
    state.graphLoading = false;
  }
}

function validateGraph(graph, source) {
  if (!graph || typeof graph !== "object" || Array.isArray(graph)) {
    throw new Error(`${source} is not a JSON object.`);
  }
  if (!SUPPORTED_SCHEMAS.includes(Number(graph.export_schema))) {
    throw new Error(`Unsupported export_schema in ${source}: ${graph.export_schema}.`);
  }
  if (!Array.isArray(graph.nodes) || !Array.isArray(graph.edges)) {
    throw new Error(`${source} is missing nodes or edges arrays.`);
  }
  graph.nodes = graph.nodes.filter((node) => node && typeof node.slug === "string");
  for (const node of graph.nodes) {
    node.categories = Array.isArray(node.categories)
      ? node.categories.filter((slug) => typeof slug === "string")
      : [];
    node.tags = Array.isArray(node.tags)
      ? node.tags.filter((slug) => typeof slug === "string")
      : [];
  }
  graph.edges = graph.edges.filter((edge) => (
    edge && typeof edge.from_slug === "string" &&
    (typeof edge.to_slug === "string" || typeof edge.to_url === "string")
  ));
}

function graphHorizonTs() {
  const graphValue = toFiniteNumber(state.graph && state.graph.horizon_ts);
  if (graphValue !== null) return graphValue;
  return repoHorizonTs();
}

function graphWindow() {
  const graph = state.graph;
  const win = graph && graph.window && typeof graph.window === "object" ? graph.window : null;
  let firstTs = win ? toFiniteNumber(win.first_ts) : null;
  let lastTs = win ? toFiniteNumber(win.last_ts) : null;

  if (firstTs === null && graph && Array.isArray(graph.nodes)) {
    const created = graph.nodes
      .map((node) => toFiniteNumber(node.created_ts))
      .filter((value) => value !== null);
    if (created.length) firstTs = Math.min(...created);
  }
  if (lastTs === null) lastTs = graphHorizonTs();

  return { firstTs, lastTs };
}

function renderGraphTaxonomyOptions() {
  const available = taxonomyAvailable();
  const catSelects = [els.graphCatFilter, els.atlasCatFilter].filter(Boolean);
  const tagSelects = [els.graphTagFilter, els.atlasTagFilter].filter(Boolean);
  const catOptions = available
    ? '<option value="">All categories</option>' +
      taxonomyCategories().map((category) => (
        `<option value="${escapeHtml(category.slug)}">${escapeHtml(category.label)}</option>`
      )).join("") +
      '<option value="uncategorized">Uncategorized</option>'
    : '<option value="">All categories</option>';
  const tagOptions = available
    ? '<option value="">All tags</option>' +
      taxonomyTags().map((tag) => (
        `<option value="${escapeHtml(tag.slug)}">${escapeHtml(tag.label)} (${escapeHtml(facetLabel(tag.facet))})</option>`
      )).join("")
    : '<option value="">All tags</option>';

  for (const select of catSelects) {
    select.innerHTML = catOptions;
    select.disabled = !available;
    select.value = state.cat || "";
  }
  for (const select of tagSelects) {
    select.innerHTML = tagOptions;
    select.disabled = !available;
    select.value = state.tag || "";
  }
}

function renderGraphTimeControls() {
  const win = graphWindow();
  if (state.graphAsOfTs === null) state.graphAsOfTs = graphHorizonTs();

  els.graphAsOf.value = state.graphAsOfTs === null ? "" : tsToInput(state.graphAsOfTs);
  els.graphCompare.value = state.graphCompareTs === null ? "" : tsToInput(state.graphCompareTs);
  els.graphAsOf.disabled = !state.graph;
  els.graphCompare.disabled = !state.graph;

  if (win.firstTs !== null) {
    els.graphAsOf.min = tsToInput(win.firstTs);
    els.graphCompare.min = tsToInput(win.firstTs);
  } else {
    els.graphAsOf.removeAttribute("min");
    els.graphCompare.removeAttribute("min");
  }
  els.graphAsOf.removeAttribute("max");
  els.graphCompare.removeAttribute("max");

  if (els.atlasAsOf) {
    els.atlasAsOf.value = state.graphAsOfTs === null ? "" : tsToInput(state.graphAsOfTs);
    els.atlasAsOf.disabled = !state.graph;
    if (win.firstTs !== null) els.atlasAsOf.min = tsToInput(win.firstTs);
    else els.atlasAsOf.removeAttribute("min");
    els.atlasAsOf.removeAttribute("max");
  }
}

function edgeActiveAt(edge, ts) {
  const value = toFiniteNumber(ts);
  if (value === null) return true;

  const first = toFiniteNumber(edge.first_seen_ts);
  const last = toFiniteNumber(edge.last_seen_ts);
  if (first !== null && value < first) return false;
  if (edge.open === true) return true;
  if (last !== null && value > last) return false;
  return true;
}

function edgeSpanLabel(edge) {
  const first = toFiniteNumber(edge.first_seen_ts);
  const last = toFiniteNumber(edge.last_seen_ts);
  const occurrences = toFiniteNumber(edge.occurrences);

  let span;
  if (first === null && last === null) {
    span = "active at all times (v2 edge)";
  } else if (edge.open === true) {
    span = `seen since ${formatDateTime(first)} · open at horizon`;
  } else {
    span = `seen ${formatDateTime(first)} → ${formatDateTime(last)}`;
  }
  if (occurrences !== null) {
    span += ` · ${pluralCount(occurrences, "occurrence")}`;
  }
  return span;
}

function componentColor(component) {
  const number = toFiniteNumber(component);
  if (number === null) return "var(--muted)";
  const index = Math.abs(Math.trunc(number)) % COMPONENT_COLORS.length;
  return COMPONENT_COLORS[index];
}

function graphNodeMatchesScope(node) {
  return entryMatchesScope(
    { categories: node.categories, tags: node.tags },
    state.cat,
    state.tag
  );
}

function buildFilteredGraph(graph) {
  const filters = state.graphFilters;
  const asOfTs = state.graphAsOfTs;
  const compareTs = state.graphCompareTs;
  const hasCompare = compareTs !== null;

  const allCatalogNodes = graph.nodes.slice().sort((a, b) => {
    const createdDiff = Number(a.created_ts || 0) - Number(b.created_ts || 0);
    if (createdDiff) return createdDiff;
    return String(a.slug).localeCompare(String(b.slug));
  });
  const catalogNodes = allCatalogNodes.filter((node) => graphNodeMatchesScope(node));
  const catalogBySlug = new Map(allCatalogNodes.map((node) => [node.slug, node]));
  const visibleBySlug = new Map(catalogNodes.map((node) => [node.slug, node]));

  const nodes = catalogNodes.map((node) => ({
    key: `c:${node.slug}`,
    slug: node.slug,
    label: node.name || node.slug,
    created: toFiniteNumber(node.created_ts),
    categories: Array.isArray(node.categories) ? node.categories : [],
    tags: Array.isArray(node.tags) ? node.tags : [],
    inDegree: 0,
    outDegree: 0,
    degree: 0,
    component: null,
    external: false,
  }));
  const nodeByKey = new Map(nodes.map((node) => [node.key, node]));
  const externalByKey = new Map();
  const edges = [];

  let activeAtAsOf = 0;
  let activeAtCompare = 0;
  let addedCount = 0;
  let removedCount = 0;

  function targetIsKnownCatalog(edge) {
    return (
      edge.to_in_catalog !== false &&
      typeof edge.to_slug === "string" &&
      catalogBySlug.has(edge.to_slug)
    );
  }

  function targetInCatalog(edge) {
    return (
      edge.to_in_catalog !== false &&
      typeof edge.to_slug === "string" &&
      visibleBySlug.has(edge.to_slug)
    );
  }

  function passesVisibility(edge) {
    const type = String(edge.type || "link");
    if (filters.hideMentions && type === "mention") return false;
    if (!visibleBySlug.has(edge.from_slug)) return false;
    if (targetIsKnownCatalog(edge) && !targetInCatalog(edge)) return false;
    if (!targetInCatalog(edge) && !filters.showUnresolved) return false;
    return true;
  }

  function addEdge(edge, status) {
    const type = String(edge.type || "link");
    let toKey;
    if (targetInCatalog(edge)) {
      toKey = `c:${edge.to_slug}`;
    } else {
      const target = String(edge.to_slug || edge.to_url || "(unknown target)");
      toKey = `x:${target}`;
      if (!externalByKey.has(toKey)) {
        const externalNode = {
          key: toKey,
          slug: null,
          label: target,
          created: null,
          inDegree: 0,
          outDegree: 0,
          degree: 0,
          component: null,
          external: true,
        };
        externalByKey.set(toKey, externalNode);
        nodeByKey.set(toKey, externalNode);
      }
    }

    const fromNode = nodeByKey.get(`c:${edge.from_slug}`);
    const toNode = nodeByKey.get(toKey);
    if (!fromNode || !toNode) return;

    // Removed edges are shown for comparison but never contribute to the
    // current as-of degrees, components, or orphan status.
    if (status !== "removed") {
      fromNode.outDegree += 1;
      fromNode.degree += 1;
      toNode.inDegree += 1;
      toNode.degree += 1;
    }
    edges.push({ edge, fromKey: fromNode.key, toKey, type, status });
  }

  for (const edge of graph.edges) {
    if (!passesVisibility(edge)) continue;

    const activeNow = edgeActiveAt(edge, asOfTs);
    const activeBaseline = hasCompare ? edgeActiveAt(edge, compareTs) : activeNow;
    if (activeNow) activeAtAsOf += 1;
    if (hasCompare && activeBaseline) activeAtCompare += 1;

    if (!hasCompare) {
      if (activeNow) addEdge(edge, "active");
      continue;
    }

    let status = "active";
    if (activeNow && !activeBaseline) {
      status = "added";
      addedCount += 1;
    } else if (!activeNow && activeBaseline) {
      status = "removed";
      removedCount += 1;
    } else if (!activeNow) {
      continue;
    }
    addEdge(edge, status);
  }

  const allNodes = nodes.concat(
    Array.from(externalByKey.values()).sort((a, b) => String(a.label).localeCompare(String(b.label)))
  );

  // Components are recomputed over the as-of edge set so colouring reflects
  // what is actually on screen now. Removed comparison ghosts are excluded.
  const parent = new Map(allNodes.map((node) => [node.key, node.key]));
  function find(key) {
    let root = key;
    while (parent.get(root) !== root) root = parent.get(root);
    while (parent.get(key) !== key) {
      const next = parent.get(key);
      parent.set(key, root);
      key = next;
    }
    return root;
  }
  function union(a, b) {
    const rootA = find(a);
    const rootB = find(b);
    if (rootA !== rootB) parent.set(rootB, rootA);
  }
  for (const { fromKey, toKey, status } of edges) {
    if (status !== "removed") union(fromKey, toKey);
  }

  const componentIds = new Map();
  let nextComponent = 0;
  for (const node of allNodes) {
    const root = find(node.key);
    if (!componentIds.has(root)) componentIds.set(root, nextComponent);
    node.component = componentIds.get(root);
    nextComponent = Math.max(nextComponent, node.component + 1);
  }

  return {
    nodes: allNodes,
    edges,
    externalCount: externalByKey.size,
    totalCatalog: allCatalogNodes.length,
    visibleCatalog: catalogNodes.length,
    activeAtAsOf,
    activeAtCompare,
    addedCount,
    removedCount,
    hasCompare,
  };
}

function renderGraph() {
  const graph = state.graph;
  if (!graph) return;

  const filtered = buildFilteredGraph(graph);
  const allNodes = filtered.nodes;
  const edges = filtered.edges;
  const nodeByKey = new Map(allNodes.map((node) => [node.key, node]));

  if (!allNodes.length) {
    els.graphStats.textContent =
      `${fmtInt(filtered.visibleCatalog)} of ${fmtInt(filtered.totalCatalog)} repositories match the current category/tag filters.`;
    els.graphCompareSummary.textContent = "";
    els.graphChart.innerHTML = emptyHtml(
      "No graph nodes match",
      "Clear the category, tag, or exact-intersection filter to see the reference graph."
    );
    return;
  }

  const width = 760;
  const height = 760;
  const centerX = width / 2;
  const centerY = height / 2;
  const radius = 272;
  const position = new Map();
  allNodes.forEach((node, index) => {
    const angle = -Math.PI / 2 + (index / allNodes.length) * Math.PI * 2;
    position.set(node.key, {
      x: centerX + Math.cos(angle) * radius,
      y: centerY + Math.sin(angle) * radius,
    });
  });

  const edgeMarkup = edges.map(({ edge, fromKey, toKey, type, status }) => {
    const from = position.get(fromKey);
    const to = position.get(toKey);
    if (!from || !to) return "";
    const controlX = centerX + (from.x + to.x - centerX * 2) * 0.10;
    const controlY = centerY + (from.y + to.y - centerY * 2) * 0.10;
    const fromNode = nodeByKey.get(fromKey);
    const color = fromNode && fromNode.component !== null
      ? componentColor(fromNode.component)
      : "var(--muted)";
    const compareClass = status === "added" ? " is-added" : status === "removed" ? " is-removed" : "";
    const compareTitle = status === "added" ? " · added" : status === "removed" ? " · removed" : "";
    const style = compareClass ? "" : ` style="stroke:${color}"`;
    const title = `${edge.from_slug} → ${edge.to_slug || edge.to_url || "unresolved"} · ${type}` +
      (edge.path ? ` · ${edge.path}` : "") + compareTitle + ` · ${edgeSpanLabel(edge)}`;
    return (
      `<path class="graph-edge edge-${escapeHtml(safeClass(type))}${compareClass}" ` +
        `data-from="${escapeHtml(fromKey)}" data-to="${escapeHtml(toKey)}" ` +
        `data-edge-from="${escapeHtml(fromKey)}" ` +
        `d="M ${from.x.toFixed(2)} ${from.y.toFixed(2)} Q ${controlX.toFixed(2)} ${controlY.toFixed(2)} ${to.x.toFixed(2)} ${to.y.toFixed(2)}"` +
        `${style}><title>${escapeHtml(title)}</title></path>`
    );
  }).join("");

  const nodeMarkup = allNodes.map((node) => {
    const point = position.get(node.key);
    const nodeRadius = node.external
      ? 5
      : Math.max(4, 4 + Math.sqrt(Math.max(0, node.inDegree)) * 3);
    const fill = node.external ? "var(--muted)" : componentColor(node.component);
    const classes = `graph-node${node.external ? " is-external" : ""}` +
      (node.degree === 0 ? " is-orphan" : "");
    const title = node.external
      ? `${node.label} · unresolved target (not in catalog)`
      : `${node.label} · ${node.inDegree} in / ${node.outDegree} out · component ${node.component}` +
        (node.degree === 0 ? " · orphan" : "") +
        (node.categories && node.categories.length
          ? ` · categories: ${node.categories.map(categoryLabel).join(", ")}`
          : " · uncategorized") +
        (node.tags && node.tags.length
          ? ` · tags: ${node.tags.map(tagLabel).join(", ")}`
          : "");
    const label = node.external || allNodes.length <= 18
      ? `<text class="graph-node-label" x="${point.x.toFixed(2)}" y="${(point.y + nodeRadius + 13).toFixed(2)}" text-anchor="middle">${escapeHtml(truncate(node.label, 16))}</text>`
      : "";
    const attrs = node.external
      ? `tabindex="0" role="img" aria-label="${escapeHtml(title)}"`
      : `tabindex="0" role="button" data-slug="${escapeHtml(node.slug)}" aria-label="Open ${escapeHtml(node.label)} in Timeline"`;
    return (
      `<g class="${classes}" data-node-key="${escapeHtml(node.key)}" ${attrs}>` +
        `<circle class="graph-node-dot" cx="${point.x.toFixed(2)}" cy="${point.y.toFixed(2)}" ` +
          `r="${nodeRadius.toFixed(2)}" style="fill:${fill}"></circle>` +
        `<title>${escapeHtml(title)}</title>${label}` +
      `</g>`
    );
  }).join("");

  const componentCount = new Set(allNodes.map((node) => node.component)).size;
  const orphanCount = allNodes.filter((node) => node.degree === 0).length;
  const externalCount = filtered.externalCount;
  const asOfLabel = state.graphAsOfTs !== null ? ` as of ${formatDateTime(state.graphAsOfTs)}` : "";

  const repoCountText = filtered.visibleCatalog === filtered.totalCatalog
    ? pluralCount(filtered.totalCatalog, "repository", "repositories")
    : `${fmtInt(filtered.visibleCatalog)} of ${fmtInt(filtered.totalCatalog)} repositories`;
  const scopeBits = [];
  if (state.cat) scopeBits.push(categoryLabel(state.cat));
  if (state.tag) scopeBits.push(tagLabel(state.tag));
  if (state.combo.length) scopeBits.push(comboTitle(state.combo));
  els.graphStats.textContent =
    `${repoCountText}` +
    (scopeBits.length ? ` (${scopeBits.join(" + ")})` : "") + " · " +
    `${pluralCount(filtered.activeAtAsOf, "active edge")}${asOfLabel} · ` +
    `${pluralCount(orphanCount, "orphan")} · ${pluralCount(componentCount, "component")}` +
    (externalCount ? ` · ${pluralCount(externalCount, "unresolved target", "unresolved targets")}` : "");

  if (filtered.hasCompare && state.graphCompareTs !== null) {
    els.graphCompareSummary.textContent =
      `Compare (A) ${formatDateTime(state.graphCompareTs)}: ${pluralCount(filtered.activeAtCompare, "active edge")} · ` +
      `As of (B) ${formatDateTime(state.graphAsOfTs)}: ${pluralCount(filtered.activeAtAsOf, "active edge")} · ` +
      `Added (B−A): ${fmtSigned(filtered.addedCount)} · Removed (A−B): ${fmtSigned(-filtered.removedCount)}`;
  } else {
    els.graphCompareSummary.textContent = state.graphAsOfTs === null
      ? ""
      : `As of ${formatDateTime(state.graphAsOfTs)}: ${pluralCount(filtered.activeAtAsOf, "active edge")}. ` +
        "Set a comparison date to highlight additions and removals.";
  }

  els.graphChart.innerHTML =
    `<svg class="graph-svg" viewBox="0 0 ${width} ${height}" role="img" ` +
      `aria-label="Cross-repository reference graph with ${filtered.visibleCatalog} of ${graph.nodes.length} repositories visible, ` +
      `${filtered.activeAtAsOf} active edges${asOfLabel}">` +
      edgeMarkup + nodeMarkup +
    "</svg>";
}

function safeClass(value) {
  return String(value || "link").replace(/[^a-z0-9_-]/gi, "") || "link";
}

function highlightGraph(key) {
  const svg = els.graphChart.querySelector("svg");
  if (!svg) return;

  const nodeElements = svg.querySelectorAll("[data-node-key]");
  const edgeElements = svg.querySelectorAll("[data-from][data-to]");

  if (!key) {
    for (const element of nodeElements) element.classList.remove("is-active", "is-dimmed");
    for (const element of edgeElements) element.classList.remove("is-active", "is-dimmed");
    return;
  }

  const neighbors = new Set();
  for (const edge of edgeElements) {
    if (edge.getAttribute("data-from") === key) neighbors.add(edge.getAttribute("data-to"));
    if (edge.getAttribute("data-to") === key) neighbors.add(edge.getAttribute("data-from"));
  }

  for (const node of nodeElements) {
    const nodeKey = node.getAttribute("data-node-key");
    const active = nodeKey === key;
    const incident = neighbors.has(nodeKey);
    node.classList.toggle("is-active", active);
    node.classList.toggle("is-dimmed", !active && !incident);
  }

  for (const edge of edgeElements) {
    const active = edge.getAttribute("data-from") === key || edge.getAttribute("data-to") === key;
    edge.classList.toggle("is-active", active);
    edge.classList.toggle("is-dimmed", !active);
  }
}

function handleGraphPointer(event) {
  const node = event.target.closest("[data-node-key]");
  if (event.type === "pointerout") {
    const related = event.relatedTarget;
    if (node && related && node.contains(related)) return;
    if (!node) return;
    highlightGraph(null);
    return;
  }
  highlightGraph(node ? node.getAttribute("data-node-key") : null);
}

function handleGraphFocus(event) {
  const node = event.target.closest("[data-node-key]");
  if (event.type === "focusout") {
    if (event.relatedTarget && els.graphChart.contains(event.relatedTarget)) return;
    highlightGraph(null);
    return;
  }
  highlightGraph(node ? node.getAttribute("data-node-key") : null);
}

function handleGraphClick(event) {
  const node = event.target.closest("[data-node-key]");
  if (node) {
    const slug = node.getAttribute("data-slug");
    if (slug) openCatalogRepo(slug);
    return;
  }
  const edge = event.target.closest("[data-edge-from]");
  if (edge) {
    const fromKey = edge.getAttribute("data-edge-from");
    if (fromKey && fromKey.startsWith("c:")) openCatalogRepo(fromKey.slice(2));
  }
}

function handleGraphKeydown(event) {
  if (event.key !== "Enter" && event.key !== " ") return;
  const node = event.target.closest("[data-node-key]");
  if (!node) return;
  const slug = node.getAttribute("data-slug");
  if (!slug) return;
  event.preventDefault();
  openCatalogRepo(slug);
}

/* -------------------------------------------------------------------------
 * Atlas (Three.js, lazy)
 * ---------------------------------------------------------------------- */

function atlasAvailable() {
  const atlas = state.graph && state.graph.atlas;
  if (!graphAvailable() || !atlas || typeof atlas !== "object") return false;
  if (!Array.isArray(atlas.categories) || !atlas.categories.length) return false;
  return atlas.categories.every((category) => (
    category &&
    typeof category.slug === "string" &&
    Array.isArray(category.center) &&
    category.center.length >= 3 &&
    category.center.slice(0, 3).every((value) => Number.isFinite(Number(value))) &&
    Number.isFinite(Number(category.radius))
  ));
}

function atlasWebGLAvailable() {
  if (state.atlas.webgl !== undefined) return state.atlas.webgl;
  try {
    const canvas = document.createElement("canvas");
    state.atlas.webgl = Boolean(
      canvas.getContext("webgl2") ||
      canvas.getContext("webgl") ||
      canvas.getContext("experimental-webgl")
    );
  } catch {
    state.atlas.webgl = false;
  }
  return state.atlas.webgl;
}

function renderAtlasFallback(title, body, offerGraph) {
  if (!els.atlasEmpty || !els.atlasStage) return;
  els.atlasEmpty.innerHTML =
    `<p class="empty-title">${escapeHtml(title)}</p>` +
    `<p>${escapeHtml(body)}</p>` +
    (offerGraph
      ? '<p><button type="button" class="button button-quiet" data-atlas-graph>Open Graph view</button></p>'
      : "");
  els.atlasEmpty.hidden = false;
  els.atlasStage.hidden = true;
  els.atlasStats.textContent = "";
  if (els.atlasHoverStatus) els.atlasHoverStatus.textContent = "";
}

async function loadAtlas() {
  const atlasState = state.atlas;
  if (!graphAvailable()) {
    renderAtlasFallback(
      "Atlas unavailable",
      "This export does not include a reference graph, so there is no atlas layout to render.",
      false
    );
    return;
  }
  if (atlasState.loading) return;

  atlasState.loading = true;
  atlasState.error = null;
  if (els.atlasStatus) els.atlasStatus.textContent = "Loading and verifying graph.json…";

  try {
    if (!state.graph) {
      await fetchGraphData();
    }
    if (!atlasAvailable()) {
      atlasState.error = new Error("This export has no atlas layout.");
      atlasState.unavailableNotice = "Atlas data is unavailable; showing the reference graph instead.";
      renderAtlasFallback(
        "Atlas data is not available",
        "This export has no atlas block, so the repository positions cannot be placed in 3D. The 2D Graph view shows the same data.",
        true
      );
      state.view = graphAvailable() ? "graph" : taxonomyAvailable() ? "browse" : "timeline";
      applyView();
      return;
    }
    if (state.view !== "atlas") {
      applyView();
      return;
    }

    atlasState.unavailableNotice = null;
    prepareGraphTime();
    renderGraphTimeControls();
    syncAtlasFilterControls();
    updateTabAvailability();
    renderUpset();

    if (!atlasWebGLAvailable()) {
      renderAtlasFallback(
        "WebGL is unavailable",
        "The 3D atlas needs WebGL. The 2D Graph view remains available and shows the same filtered repositories and references.",
        true
      );
      return;
    }

    els.atlasEmpty.hidden = true;
    els.atlasStage.hidden = false;

    if (!atlasState.modulePromise) {
      els.atlasStatus.textContent = "Loading the Three.js atlas renderer…";
      atlasState.modulePromise = import("./atlas.js");
    }
    const module = await atlasState.modulePromise;
    if (state.view !== "atlas") {
      applyView();
      return;
    }

    if (!atlasState.instance) {
      atlasState.instance = module.createAtlas({
        container: els.atlasChart,
        tooltip: els.atlasTooltip,
        explode: atlasState.ui.explode,
        showRepoLabels: atlasState.ui.showRepoLabels,
        crossCategoryOnly: atlasState.ui.crossCategoryOnly,
        edgeOpacity: atlasState.ui.edgeOpacity,
        showEdges: atlasState.ui.showEdges,
        onSelect: (slug) => openCatalogRepo(slug),
        onHover: (node) => {
          if (!els.atlasHoverStatus) return;
          if (!node) {
            els.atlasHoverStatus.textContent = "";
            return;
          }
          const category = node.primaryCategory && node.primaryCategory !== "uncategorized"
            ? categoryLabel(node.primaryCategory)
            : "Uncategorized";
          const tags = (Array.isArray(node.tags) ? node.tags : []).map(tagLabel).join(", ");
          els.atlasHoverStatus.textContent =
            `${node.label || node.slug} · ${category}` + (tags ? ` · ${tags}` : "");
        },
        onHoverCategory: (category) => {
          if (!els.atlasHoverStatus) return;
          if (!category) {
            els.atlasHoverStatus.textContent = "";
            return;
          }
          els.atlasHoverStatus.textContent =
            `${category.label} · ${pluralCount(category.count, "repository", "repositories")}` +
            " · select the sphere to filter";
        },
        onCategorySelect: (slug) => {
          state.atlas.ui.cameraPreset = slug;
          if (els.atlasCameraPreset) {
            els.atlasCameraPreset.value = slug;
            els.atlasCameraPreset.disabled = false;
          }
          setScope(slug === "uncategorized" ? "uncategorized" : slug, state.tag);
          if (state.atlas.instance) state.atlas.instance.focusCategory(slug);
        },
        reduceMotion: window.matchMedia
          ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
          : false,
      });
    }

    syncAtlasViewControls();
    els.atlasStatus.textContent = "";
    renderAtlas();
  } catch (error) {
    atlasState.error = error;
    atlasState.modulePromise = null;
    renderAtlasFallback(
      "Unable to start the atlas",
      `The Three.js renderer could not be loaded: ${errorMessage(error)}. The 2D Graph view remains available.`,
      true
    );
  } finally {
    atlasState.loading = false;
  }
}

function atlasFallbackPosition(rawNode, filteredNode, atlas) {
  const primary = rawNode.primary_category || (filteredNode.categories && filteredNode.categories[0]);
  const category = primary && Array.isArray(atlas.categories)
    ? atlas.categories.find((item) => item.slug === primary)
    : null;
  if (category && Array.isArray(category.center)) {
    const center = category.center.slice(0, 3).map(Number);
    const radius = Math.max(0.05, Number(category.radius) || 0.5);
    return [center[0] + radius * 0.3, center[1] + radius * 0.2, center[2] - radius * 0.25];
  }
  const uncategorized = atlas.uncategorized;
  if (uncategorized && Array.isArray(uncategorized.center)) {
    const center = uncategorized.center.slice(0, 3).map(Number);
    return [center[0] + 0.15, center[1] + 0.1, center[2] - 0.12];
  }
  return [0, 0, 0];
}

function externalOffset(index) {
  const angle = (index + 1) * 2.399963229728653;
  const y = (((index * 0.618033988749895) % 1) * 1.2) - 0.6;
  const ring = Math.sqrt(Math.max(0, 1 - y * y));
  const scale = 0.28;
  return [Math.cos(angle) * ring * scale, y * scale, Math.sin(angle) * ring * scale];
}

function buildAtlasPayload(filtered) {
  const atlas = state.graph.atlas;
  const rawBySlug = new Map((state.graph.nodes || []).map((node) => [node.slug, node]));
  const categories = atlas.categories
    .filter((category) => category && typeof category.slug === "string")
    .map((category, index) => ({
      slug: category.slug,
      label: category.label || category.slug,
      center: category.center.slice(0, 3).map(Number),
      radius: Number(category.radius),
      count: Number(category.count) || 0,
      color: ATLAS_COLORS[index % ATLAS_COLORS.length],
    }));
  const categoryColors = new Map(categories.map((category) => [category.slug, category.color]));

  const positions = new Map();
  const nodes = filtered.nodes.map((node) => {
    const raw = rawBySlug.get(node.slug) || {};
    let position = null;
    if (!node.external) {
      position = Array.isArray(raw.position) && raw.position.length >= 3
        ? raw.position.slice(0, 3).map(Number)
        : null;
      if (!position || !position.every(Number.isFinite)) {
        position = atlasFallbackPosition(raw, node, atlas);
      }
      positions.set(node.key, position);
    }
    return {
      key: node.key,
      slug: node.slug,
      label: node.label,
      external: Boolean(node.external),
      inDegree: Number(node.inDegree) || 0,
      outDegree: Number(node.outDegree) || 0,
      degree: Number(node.degree) || 0,
      component: node.component,
      categories: Array.isArray(node.categories) ? node.categories : [],
      tags: Array.isArray(node.tags) ? node.tags : [],
      primaryCategory: raw.primary_category || (node.categories && node.categories[0]) || "uncategorized",
      live: raw.live === true || raw.is_live === true,
      deployed: raw.deployed === true || raw.is_deployed === true,
      color: categoryColors.get(raw.primary_category || (node.categories && node.categories[0])) || (node.external ? null : ATLAS_COLORS[0]),
      position,
      anchorKey: null,
    };
  });

  let externalIndex = 0;
  for (const node of nodes) {
    if (!node.external) continue;
    const incident = filtered.edges.find((edge) => edge.fromKey === node.key || edge.toKey === node.key);
    let anchorKey = null;
    if (incident) anchorKey = incident.fromKey === node.key ? incident.toKey : incident.fromKey;
    const anchor = positions.get(anchorKey) || [0, 0, 0];
    const offset = externalOffset(externalIndex++);
    node.anchorKey = anchorKey;
    node.position = [
      Number(anchor[0]) + offset[0],
      Number(anchor[1]) + offset[1],
      Number(anchor[2]) + offset[2],
    ];
    positions.set(node.key, node.position);
  }

  const categoryLabels = {};
  for (const category of categories) categoryLabels[category.slug] = category.label;
  for (const category of taxonomyCategories()) categoryLabels[category.slug] = category.label;
  const tagLabels = {};
  for (const tag of taxonomyTags()) tagLabels[tag.slug] = tag.label || tag.slug;

  const bounds = atlas.bounds && Array.isArray(atlas.bounds.min) && Array.isArray(atlas.bounds.max)
    ? { min: atlas.bounds.min.slice(0, 3).map(Number), max: atlas.bounds.max.slice(0, 3).map(Number) }
    : null;

  return {
    categories,
    uncategorized: atlas.uncategorized || null,
    nodes,
    edges: filtered.edges.map(({ fromKey, toKey, type, status }) => ({ fromKey, toKey, type, status })),
    labels: { categories: categoryLabels, tags: tagLabels },
    bounds,
  };
}

function renderAtlasCameraPreset() {
  const select = els.atlasCameraPreset;
  if (!select) return;
  const atlas = state.graph && state.graph.atlas;
  const options = ['<option value="">Overview</option>'];
  if (atlas && Array.isArray(atlas.categories)) {
    const categories = atlas.categories
      .filter((category) => category && typeof category.slug === "string")
      .slice()
      .sort((a, b) => String(a.label || a.slug).localeCompare(String(b.label || b.slug)));
    for (const category of categories) {
      options.push(
        `<option value="${escapeHtml(category.slug)}">${escapeHtml(category.label || category.slug)}</option>`
      );
    }
    if (atlas.uncategorized && Array.isArray(atlas.uncategorized.center)) {
      options.push(
        `<option value="uncategorized">${escapeHtml(atlas.uncategorized.label || "Uncategorized")}</option>`
      );
    }
  }
  select.innerHTML = options.join("");
  select.disabled = !state.atlas.instance;
  const wanted = state.atlas.ui.cameraPreset || "";
  const valid = Array.from(select.options).some((option) => option.value === wanted);
  select.value = valid ? wanted : "";
  if (!valid) state.atlas.ui.cameraPreset = "";
}

function renderAtlas() {
  const instance = state.atlas.instance;
  if (!instance || !state.graph) return;
  if (!atlasAvailable()) {
    renderAtlasFallback(
      "Atlas data is not available",
      "This export has no atlas block. The 2D Graph view remains available.",
      true
    );
    return;
  }

  const filtered = buildFilteredGraph(state.graph);
  const payload = buildAtlasPayload(filtered);
  instance.setData(payload);
  renderAtlasCameraPreset();
  syncAtlasViewControls();
  els.atlasEmpty.hidden = true;
  els.atlasStage.hidden = false;

  const scopeBits = [];
  if (state.cat) scopeBits.push(categoryLabel(state.cat));
  if (state.tag) scopeBits.push(tagLabel(state.tag));
  if (state.combo.length) scopeBits.push(comboTitle(state.combo));
  const externalCount = payload.nodes.filter((node) => node.external).length;
  const multiCount = payload.nodes.filter((node) => !node.external && node.categories.length > 1).length;
  els.atlasStats.textContent =
    `${pluralCount(filtered.visibleCatalog, "repository", "repositories")}` +
    (filtered.visibleCatalog !== filtered.totalCatalog
      ? ` of ${fmtInt(filtered.totalCatalog)}`
      : "") +
    (scopeBits.length ? ` (${scopeBits.join(" + ")})` : "") +
    ` · ${pluralCount(payload.categories.length, "category sphere", "category spheres")}` +
    ` · ${pluralCount(filtered.activeAtAsOf, "active edge")}` +
    ` · ${fmtInt(multiCount)} multi-category` +
    (externalCount ? ` · ${pluralCount(externalCount, "unresolved target", "unresolved targets")}` : "");

  els.atlasStatus.textContent = state.graphAsOfTs === null
    ? ""
    : `As of ${formatDateTime(state.graphAsOfTs)}. Hover a point for details; select it to open Timeline.`;

  renderUpset();

  if (state.atlas.pendingFocus) {
    const slug = state.atlas.pendingFocus;
    state.atlas.pendingFocus = null;
    instance.focusSlug(slug);
  }
}

/* -------------------------------------------------------------------------
 * Exact intersections (UpSet)
 * ---------------------------------------------------------------------- */

function atlasCategoryColorMap() {
  const colors = new Map();
  const atlas = state.graph && state.graph.atlas;
  if (!atlas || !Array.isArray(atlas.categories)) return colors;
  atlas.categories.forEach((category, index) => {
    if (category && typeof category.slug === "string") {
      colors.set(category.slug, ATLAS_COLORS[index % ATLAS_COLORS.length]);
    }
  });
  return colors;
}

function atlasCategoryOrderMap() {
  const order = new Map();
  const atlas = state.graph && state.graph.atlas;
  if (!atlas || !Array.isArray(atlas.categories)) return order;
  atlas.categories.forEach((category, index) => {
    if (category && typeof category.slug === "string") order.set(category.slug, index);
  });
  return order;
}

function comboVisibleCount() {
  if (!state.graph) return 0;
  return state.graph.nodes.filter((node) => graphNodeMatchesScope(node)).length;
}

function upsetActiveMarkup(activeCombo, visibleCount) {
  if (!state.combo.length) {
    return '<p class="scope-note">Select a combination to filter Atlas, Graph, and Browse to repositories that contain every listed category.</p>';
  }
  const total = activeCombo ? activeCombo.count : 0;
  return (
    '<div class="scope-pills">' +
      '<span class="scope-pill">Exact: ' +
        `<strong>${escapeHtml(comboTitle(state.combo))}</strong>` +
        `<span class="scope-count">${escapeHtml(`${fmtInt(total)} ${total === 1 ? "repo" : "repos"}`)}</span>` +
        `<span class="scope-count">${escapeHtml(`${fmtInt(visibleCount)} visible`)}</span>` +
        '<button type="button" class="scope-clear" data-clear-combo aria-label="Clear exact-intersection filter">×</button>' +
      "</span>" +
      '<button type="button" class="scope-clear scope-clear-all" data-clear-combo>Clear combo</button>' +
    "</div>"
  );
}

function upsetDotsMarkup(slugs, categories, colors) {
  const members = new Set(Array.isArray(slugs) ? slugs : []);
  return categories.map((slug) => {
    const included = members.has(slug);
    const label = categoryLabel(slug);
    const color = colors.get(slug) || "var(--accent)";
    return (
      `<span class="upset-cell${included ? " is-on" : ""}" role="img" ` +
        `aria-label="${escapeHtml(`${label}: ${included ? "included" : "not included"}`)}">` +
        `<span class="upset-dot"${included ? ` style="--upset-dot-color:${escapeHtml(color)}"` : ""}>` +
          (included ? '<span class="sr-only">included</span>' : "") +
        "</span>" +
      "</span>"
    );
  }).join("");
}

function upsetRowMarkup(combo, options) {
  const settings = options || {};
  const categories = settings.categories || [];
  const colors = settings.colors || new Map();
  const maxCount = Math.max(1, Number(settings.maxCount) || 1);
  const slugKey = comboKey(combo.slugs);
  const active = settings.activeKey === slugKey;
  const label = settings.label || comboTitle(combo.slugs);
  const title = settings.title || comboTitle(combo.slugs);
  const count = combo.count;
  const percent = Math.max(2, Math.min(100, Math.round((count / maxCount) * 100)));
  const includedLabels = combo.slugs.map((slug) => categoryLabel(slug)).join(", ");
  const aria = `${title}, exact intersection: ${count} ${count === 1 ? "repository" : "repositories"}. ` +
    `Included categories: ${includedLabels}. ` +
    (active ? "Activate to clear this exact-intersection filter." : "Activate to filter Atlas, Graph, and Browse.");
  const dots = upsetDotsMarkup(combo.slugs, categories, colors);
  return (
    `<button type="button" class="upset-row${active ? " is-active" : ""}" data-combo="${escapeHtml(slugKey)}" ` +
      `aria-pressed="${active ? "true" : "false"}" aria-label="${escapeHtml(aria)}">` +
      `<span class="upset-row-label">${escapeHtml(label)}</span>` +
      '<span class="upset-bar-track" aria-hidden="true">' +
        `<span class="upset-bar" style="width:${percent}%"></span>` +
      "</span>" +
      `<span class="upset-row-count">${escapeHtml(fmtInt(count))}</span>` +
      `<span class="upset-dots" style="grid-template-columns:repeat(${categories.length}, 26px)">${dots}</span>` +
    "</button>"
  );
}

function renderUpset() {
  if (!els.upsetPanel || !els.upsetChart) return;
  if (!state.graph || !atlasAvailable()) {
    els.upsetPanel.hidden = true;
    els.upsetChart.innerHTML = "";
    if (els.upsetActive) els.upsetActive.innerHTML = "";
    if (els.upsetStatus) els.upsetStatus.textContent = "";
    return;
  }
  if (!window.GrailUpset) {
    els.upsetPanel.hidden = true;
    return;
  }

  els.upsetPanel.hidden = false;
  const model = window.GrailUpset.buildUpsetModel(state.graph.nodes, 12);
  const activeKey = state.combo.length ? comboKey(state.combo) : "";
  const activeCombo = state.combo.length
    ? model.all.find((combo) => comboKey(combo.slugs) === activeKey) || null
    : null;
  const visibleCount = state.combo.length ? comboVisibleCount() : 0;

  if (els.upsetActive) {
    els.upsetActive.innerHTML = upsetActiveMarkup(activeCombo, visibleCount);
  }

  if (!model.combos.length) {
    if (els.upsetStatus) {
      els.upsetStatus.textContent = "No repositories have categories, so there are no exact intersections to show.";
    }
    els.upsetChart.innerHTML = emptyHtml(
      "No categorized repositories",
      "Uncategorized repositories stay in the separate Browse bucket and do not form an intersection."
    );
    return;
  }

  if (state.combo.length && visibleCount === 0) {
    if (els.upsetStatus) {
      els.upsetStatus.textContent =
        "The active exact intersection matches no repositories after the category and tag filters.";
    }
    els.upsetChart.innerHTML = emptyHtml(
      "No repositories in this exact intersection",
      "The active category, tag, and exact-intersection filters have no overlap. Clear the combo or loosen the other filters."
    );
    return;
  }

  const otherCombo = model.other && model.other.combos.length === 1
    ? model.other.combos[0]
    : null;
  const columnSet = new Set();
  for (const combo of model.combos) {
    for (const slug of combo.slugs) columnSet.add(slug);
  }
  if (otherCombo) {
    for (const slug of otherCombo.slugs) columnSet.add(slug);
  }
  const order = atlasCategoryOrderMap();
  const categories = Array.from(columnSet).sort((a, b) => {
    const left = order.has(a) ? order.get(a) : Number.MAX_SAFE_INTEGER;
    const right = order.has(b) ? order.get(b) : Number.MAX_SAFE_INTEGER;
    if (left !== right) return left - right;
    return String(a).localeCompare(String(b));
  });
  const colors = atlasCategoryColorMap();
  const maxCount = model.maxCount;

  const headCells = categories.map((slug) => (
    `<span class="upset-cat-head" title="${escapeHtml(categoryLabel(slug))}">` +
      `<span>${escapeHtml(categoryLabel(slug))}</span>` +
    "</span>"
  )).join("");

  const rows = model.combos.map((combo) => upsetRowMarkup(combo, {
    categories,
    colors,
    maxCount,
    activeKey,
  })).join("");

  let otherRow = "";
  if (model.other) {
    if (otherCombo) {
      otherRow = upsetRowMarkup(otherCombo, {
        categories,
        colors,
        maxCount,
        activeKey,
        label: `Other: ${comboTitle(otherCombo.slugs)}`,
        title: `Other, ${comboTitle(otherCombo.slugs)}`,
      });
    } else {
      const count = model.other.count;
      const combos = model.other.combos.length;
      const percent = Math.max(2, Math.min(100, Math.round((count / maxCount) * 100)));
      otherRow =
        '<div class="upset-row is-other" role="note" ' +
          `aria-label="Other: ${count} repositories across ${combos} combinations. Not filterable."> ` +
          `<span class="upset-row-label">Other (${escapeHtml(fmtInt(combos))} combinations)</span>` +
          '<span class="upset-bar-track" aria-hidden="true">' +
            `<span class="upset-bar" style="width:${percent}%"></span>` +
          "</span>" +
          `<span class="upset-row-count">${escapeHtml(fmtInt(count))}</span>` +
          `<span class="upset-dots is-varies" style="grid-template-columns:repeat(${categories.length}, 26px)">` +
            '<span class="upset-varies" style="grid-column:1 / -1">varies</span>' +
          "</span>" +
        "</div>";
    }
  }

  if (els.upsetStatus) {
    const combosText = pluralCount(model.totalCombos, "combination");
    const reposText = pluralCount(model.totalRepositories, "categorized repository", "categorized repositories");
    els.upsetStatus.textContent = state.combo.length
      ? `${combosText} total · ${reposText}. Showing the top ${model.combos.length} by count.`
      : `${combosText} · ${reposText}. Showing the top ${model.combos.length} by count; select a row to filter every view.`;
  }

  els.upsetChart.innerHTML =
    '<div class="upset-scroll">' +
      '<div class="upset-grid">' +
        '<div class="upset-row upset-head" aria-hidden="true">' +
          '<span class="upset-row-label">Intersection</span>' +
          '<span class="upset-bar-head">Repositories</span>' +
          '<span class="upset-row-count">Count</span>' +
          `<span class="upset-dots" style="grid-template-columns:repeat(${categories.length}, 26px)">${headCells}</span>` +
        "</div>" +
        rows + otherRow +
      "</div>" +
    "</div>";
}

function handleUpsetClick(event) {
  const clear = event.target.closest("[data-clear-combo]");
  if (clear) {
    setCombo([]);
    return;
  }
  const row = event.target.closest("[data-combo]");
  if (!row) return;
  const slugs = window.GrailUpset
    ? window.GrailUpset.parseComboParam(row.getAttribute("data-combo"))
    : [];
  if (!slugs.length) return;
  if (sameCombo(state.combo, slugs)) {
    setCombo([]);
  } else {
    setCombo(slugs, {
      status: `Exact intersection: ${comboTitle(slugs)}.`,
    });
  }
}

function handleUpsetKeydown(event) {
  if (event.key !== "Enter" && event.key !== " " && event.key !== "Spacebar") return;
  const row = event.target.closest("[data-combo]");
  if (!row) return;
  event.preventDefault();
  row.click();
}

/* -------------------------------------------------------------------------
 * Architecture
 * ---------------------------------------------------------------------- */

function resetArchitectureForRepo(meta, keepUrlShort) {
  state.arch.index = null;
  state.arch.slug = meta ? meta.slug : null;
  state.arch.error = null;
  state.arch.selectedShort = null;
  if (!keepUrlShort) state.arch.urlShort = null;
  state.arch.snapshot = null;
  state.arch.snapshotError = null;
  state.arch.snapshotLoading = false;
  state.arch.diff = null;
  state.arch.diffError = null;
  state.arch.diffLoading = false;
  state.arch.hiddenLayers.clear();
  state.arch.snapshotSeq += 1;
  state.arch.diffSeq += 1;
}

function archRepoBase(slug) {
  return state.dataBase + "arch/" + encodeURIComponent(String(slug || "")) + "/";
}

function archIndexVerification(meta) {
  if (!meta) return null;
  const candidates = [meta.arch];
  const arch = state.manifest && state.manifest.arch;
  if (arch && typeof arch === "object") {
    candidates.push(arch[meta.slug]);
    if (arch.repos && typeof arch.repos === "object") candidates.push(arch.repos[meta.slug]);
    if (arch.indexes && typeof arch.indexes === "object") candidates.push(arch.indexes[meta.slug]);
  }
  for (const candidate of candidates) {
    if (!candidate || typeof candidate !== "object") continue;
    const sha256 = String(candidate.sha256 || "").toLowerCase();
    if (/^[0-9a-f]{64}$/.test(sha256)) {
      return { path: candidate.path || null, sha256 };
    }
  }
  return null;
}

async function fetchVerifiedJson(url, expectedSha256) {
  const response = await fetch(url, { cache: "no-store" });
  if (!response.ok) {
    throw new Error(`HTTP ${response.status} ${response.statusText || ""} while fetching ${url}.`.trim());
  }
  const bytes = await response.arrayBuffer();
  const computed = await sha256Hex(bytes);
  if (computed !== String(expectedSha256).toLowerCase()) {
    throw new Error(
      `Integrity check failed for ${url}. Expected sha256 ${expectedSha256} but computed ${computed}.`
    );
  }
  let text;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    throw new Error(`${url} passed the hash check but is not valid UTF-8.`);
  }
  try {
    return JSON.parse(text);
  } catch (error) {
    throw new Error(`${url} passed the hash check but is not valid JSON: ${errorMessage(error)}`);
  }
}

async function ensureArchitecture(meta, seq) {
  if (!meta) return;
  const cached = state.arch.indexCache.get(meta.slug);
  if (cached) {
    if (seq !== state.loadSeq || state.repoSlug !== meta.slug) return;
    state.arch.index = cached.index || null;
    state.arch.error = cached.error || null;
    state.arch.slug = meta.slug;
    return;
  }

  const verification = archIndexVerification(meta);
  const path = verification && verification.path ? verification.path : `arch/${meta.slug}/index.json`;
  const url = state.dataBase + path;
  try {
    const index = verification && verification.sha256
      ? await fetchVerifiedJson(url, verification.sha256)
      : await fetchJson(url);
    normalizeArchIndex(index, url);
    state.arch.indexCache.set(meta.slug, { index, error: null });
    if (seq !== state.loadSeq || state.repoSlug !== meta.slug) return;
    state.arch.index = index;
    state.arch.error = null;
    state.arch.slug = meta.slug;
  } catch (error) {
    // No index is a normal state for repositories without architecture data.
    state.arch.indexCache.set(meta.slug, { index: null, error: errorMessage(error) });
    if (seq !== state.loadSeq || state.repoSlug !== meta.slug) return;
    state.arch.index = null;
    state.arch.error = errorMessage(error);
    state.arch.slug = meta.slug;
  }
}

function normalizeArchIndex(index, source) {
  if (!index || typeof index !== "object" || Array.isArray(index)) {
    throw new Error(`${source} is not a JSON object.`);
  }
  if (!Array.isArray(index.anchors)) {
    throw new Error(`${source} is missing an anchors array.`);
  }
  index.anchors = index.anchors
    .filter((anchor) => anchor && typeof anchor.short === "string" && typeof anchor.graph === "string")
    .map((anchor) => ({
      ...anchor,
      reasons: Array.isArray(anchor.reasons) ? anchor.reasons : [],
      node_count: toFiniteNumber(anchor.node_count),
      edge_count: toFiniteNumber(anchor.edge_count),
    }))
    .sort((a, b) => {
      const tsDiff = (toFiniteNumber(a.ts) || 0) - (toFiniteNumber(b.ts) || 0);
      if (tsDiff) return tsDiff;
      return String(a.short).localeCompare(String(b.short));
    });
  return index;
}

function normalizeArchSnapshot(snapshot, source) {
  if (!snapshot || typeof snapshot !== "object" || Array.isArray(snapshot)) {
    throw new Error(`${source} is not a JSON object.`);
  }
  snapshot.nodes = Array.isArray(snapshot.nodes) ? snapshot.nodes : [];
  snapshot.edges = Array.isArray(snapshot.edges) ? snapshot.edges : [];
  return snapshot;
}

function archAvailable() {
  return Boolean(
    state.arch.index &&
    state.arch.slug &&
    state.arch.slug === state.repoSlug
  );
}

function archSelectedAnchor() {
  if (!state.arch.index) return null;
  const anchors = state.arch.index.anchors;
  return anchors.find((anchor) => anchor.short === state.arch.selectedShort) || null;
}

function archNodeFor(key) {
  if (!state.arch.snapshot || !Array.isArray(state.arch.snapshot.nodes)) return null;
  return state.arch.snapshot.nodes.find((node) => node.key === key || node.id === key) || null;
}

function archReasonMarkup(anchor) {
  if (!Array.isArray(anchor.reasons) || anchor.reasons.length === 0) return "";
  return anchor.reasons.map((reason) => {
    const trigger = reason && reason.trigger ? String(reason.trigger) : "reason";
    const evidence = reason && Array.isArray(reason.evidence) ? reason.evidence.join("\n") : "";
    return `<span class="arch-reason"${evidence ? ` title="${escapeHtml(evidence)}"` : ""}>${escapeHtml(trigger)}</span>`;
  }).join("");
}

function renderArchitecture() {
  if (!state.arch.index) {
    renderArchEmpty();
    return;
  }
  const anchors = state.arch.index.anchors;
  if (anchors.length === 0) {
    renderArchEmpty("No architecture anchors", "The index exists but contains no usable anchors.");
    return;
  }

  els.archBody.hidden = false;
  els.archEmpty.hidden = true;
  els.archStatus.textContent = "";
  els.archEmpty.innerHTML = "";

  const wanted = state.arch.selectedShort || state.arch.urlShort || state.arch.index.latest;
  const anchor =
    anchors.find((candidate) => candidate.short === wanted) ||
    anchors[anchors.length - 1];
  if (!anchor) {
    renderArchEmpty();
    return;
  }
  if (state.arch.selectedShort !== anchor.short) {
    selectArchAnchor(anchor.short, { sync: false });
  } else {
    renderArchAnchors();
    renderArchLayerFilters();
    renderArchGraph();
    renderArchDiff();
    renderArchitectureStats();
  }
}

function renderArchEmpty(title, body) {
  if (!els.archEmpty) return;
  els.archBody.hidden = true;
  els.archEmpty.hidden = false;
  const heading = title || "No architecture data";
  const slug = state.repoSlug || "this repository";
  const integrityFailure = state.arch.error && /Integrity check failed/i.test(state.arch.error);
  const detail = body ||
    (integrityFailure
      ? `The architecture index for ${slug} could not be verified: ${state.arch.error}`
      : `No data/arch/${slug}/index.json was found. This repository was exported without architecture snapshots.`);
  els.archEmpty.innerHTML = emptyHtml(heading, detail);
  els.archStats.textContent = "";
  els.archStatus.textContent = "";
  els.archAnchors.innerHTML = "";
  els.archGraph.innerHTML = "";
  els.archDiff.innerHTML = "";
  els.archLayers.innerHTML = "";
}

function renderArchitectureStats() {
  const index = state.arch.index;
  if (!index) {
    els.archStats.textContent = "";
    return;
  }
  const anchor = archSelectedAnchor();
  const name = (index.repo && (index.repo.name || index.repo.slug)) || state.repoSlug || "repository";
  const snapshot = state.arch.snapshot;
  const counts = snapshot && snapshot.stats
    ? ` · snapshot ${fmtInt((snapshot.nodes || []).length)} nodes / ${fmtInt((snapshot.edges || []).length)} edges`
    : "";
  els.archStats.textContent =
    `${name} · ${index.anchors.length} anchor${index.anchors.length === 1 ? "" : "s"}` +
    (anchor ? ` · selected ${anchor.short}` : "") +
    counts;
}

function renderArchAnchors() {
  const index = state.arch.index;
  if (!index) {
    els.archAnchors.innerHTML = "";
    return;
  }
  const selected = state.arch.selectedShort;
  els.archAnchorNote.textContent =
    "Anchors are chronological. Reused anchors share the graph of an earlier snapshot.";
  els.archAnchors.innerHTML = index.anchors.map((anchor) => {
    const isSelected = anchor.short === selected;
    const reused = anchor.kind === "reused";
    const reusedFrom = anchor.reused_from ? shortShaValue(anchor.reused_from) : "";
    return `
      <li class="arch-anchor${isSelected ? " is-selected" : ""}${reused ? " is-reused" : ""}">
        <button type="button" class="arch-anchor-button" data-arch-short="${escapeHtml(anchor.short)}"
          aria-current="${isSelected ? "true" : "false"}">
          <span class="arch-anchor-top">
            <span class="sha" title="${escapeHtml(anchor.commit || anchor.short)}">${escapeHtml(anchor.short)}</span>
            <span class="arch-kind arch-kind-${escapeHtml(anchor.kind || "hard")}">${escapeHtml(anchor.kind || "anchor")}</span>
            ${reused ? '<span class="arch-reused">reused</span>' : ""}
          </span>
          <span class="arch-anchor-subject">${escapeHtml(anchor.subject || "(no subject)")}</span>
          <span class="arch-anchor-meta">
            ${escapeHtml(formatDateTime(anchor.ts))} ·
            ${fmtInt(anchor.node_count)} nodes / ${fmtInt(anchor.edge_count)} edges
          </span>
          ${reusedFrom ? `<span class="arch-anchor-meta">graph reused from <span class="sha">${escapeHtml(reusedFrom)}</span></span>` : ""}
          <span class="arch-anchor-reasons">${archReasonMarkup(anchor)}</span>
        </button>
      </li>`;
  }).join("");
}

function renderArchLayerFilters() {
  if (!els.archLayers) return;
  const nodes = state.arch.snapshot && Array.isArray(state.arch.snapshot.nodes)
    ? state.arch.snapshot.nodes
    : [];
  els.archLayers.innerHTML = ARCH_LAYERS.map((layer) => {
    const count = nodes.filter((node) => node.layer === layer).length;
    const on = !state.arch.hiddenLayers.has(layer);
    return `<button type="button" class="arch-layer-toggle${on ? " is-on" : ""}"
      data-arch-layer="${escapeHtml(layer)}" aria-pressed="${on ? "true" : "false"}">
      ${escapeHtml(ARCH_LAYER_LABELS[layer])}<span class="count">${fmtInt(count)}</span>
    </button>`;
  }).join("");
}

function selectArchAnchor(short, options) {
  const opts = options || {};
  const index = state.arch.index;
  if (!index) return;
  const anchor = index.anchors.find((candidate) => candidate.short === short);
  if (!anchor) return;

  state.arch.selectedShort = anchor.short;
  state.arch.urlShort = null;
  state.arch.snapshot = null;
  state.arch.snapshotError = null;
  state.arch.snapshotLoading = true;
  state.arch.diff = null;
  state.arch.diffError = null;
  state.arch.diffLoading = Boolean(anchor.diff);

  renderArchAnchors();
  renderArchLayerFilters();
  renderArchGraph();
  renderArchDiff();
  renderArchitectureStats();
  if (opts.sync !== false) syncUrl();

  loadArchSnapshot(anchor);
  loadArchDiff(anchor);
}

async function loadArchSnapshot(anchor) {
  const seq = ++state.arch.snapshotSeq;
  const slug = state.arch.slug;
  const key = `${slug}:${anchor.graph}`;
  try {
    let snapshot;
    if (state.arch.snapshotCache.has(key)) {
      snapshot = state.arch.snapshotCache.get(key);
    } else {
      const url = archRepoBase(slug) + anchor.graph;
      snapshot = await fetchJson(url);
      normalizeArchSnapshot(snapshot, url);
      state.arch.snapshotCache.set(key, snapshot);
    }
    if (seq !== state.arch.snapshotSeq || state.arch.selectedShort !== anchor.short) return;
    state.arch.snapshot = snapshot;
    state.arch.snapshotError = null;
    state.arch.snapshotLoading = false;
  } catch (error) {
    if (seq !== state.arch.snapshotSeq || state.arch.selectedShort !== anchor.short) return;
    state.arch.snapshot = null;
    state.arch.snapshotError = errorMessage(error);
    state.arch.snapshotLoading = false;
  }
  renderArchLayerFilters();
  renderArchGraph();
  renderArchitectureStats();
}

async function loadArchDiff(anchor) {
  const seq = ++state.arch.diffSeq;
  if (!anchor.diff) {
    state.arch.diff = null;
    state.arch.diffError = null;
    state.arch.diffLoading = false;
    renderArchDiff();
    return;
  }
  const slug = state.arch.slug;
  const key = `${slug}:${anchor.diff}`;
  try {
    let diff;
    if (state.arch.diffCache.has(key)) {
      diff = state.arch.diffCache.get(key);
    } else {
      const url = archRepoBase(slug) + anchor.diff;
      diff = await fetchJson(url);
      if (!diff || typeof diff !== "object" || Array.isArray(diff)) {
        throw new Error(`${url} is not a JSON object.`);
      }
      state.arch.diffCache.set(key, diff);
    }
    if (seq !== state.arch.diffSeq || state.arch.selectedShort !== anchor.short) return;
    state.arch.diff = diff;
    state.arch.diffError = null;
    state.arch.diffLoading = false;
  } catch (error) {
    if (seq !== state.arch.diffSeq || state.arch.selectedShort !== anchor.short) return;
    state.arch.diff = null;
    state.arch.diffError = errorMessage(error);
    state.arch.diffLoading = false;
  }
  renderArchDiff();
}

function archEdgePath(from, to) {
  const x1 = from.x + from.w;
  const y1 = from.y + from.h / 2;
  const x2 = to.x;
  const y2 = to.y + to.h / 2;
  if (x2 >= x1 + 12) {
    const dx = Math.max(28, (x2 - x1) * 0.5);
    return `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
  }
  const right = Math.max(x1, to.x + to.w) + 34;
  return `M ${x1} ${y1} C ${right} ${y1}, ${right} ${y2}, ${x2} ${y2}`;
}

function archNodeLabel(node) {
  const label = String(node.label || node.key || node.id || "?");
  return label.length > 18 ? `${label.slice(0, 17)}…` : label;
}

function renderArchGraph() {
  if (!els.archGraph) return;
  const anchor = archSelectedAnchor();
  if (!anchor) {
    els.archGraph.innerHTML = emptyHtml("No snapshot selected", "Select an anchor to render its architecture.");
    els.archSnapshotNote.textContent = "";
    return;
  }
  if (state.arch.snapshotLoading && !state.arch.snapshot) {
    els.archSnapshotNote.textContent = `${anchor.short} · loading snapshot…`;
    els.archGraph.innerHTML = '<p class="section-note">Loading architecture snapshot…</p>';
    return;
  }
  if (state.arch.snapshotError) {
    els.archSnapshotNote.textContent = `${anchor.short} · snapshot unavailable`;
    els.archGraph.innerHTML = emptyHtml("Unable to load snapshot", state.arch.snapshotError);
    return;
  }
  const snapshot = state.arch.snapshot;
  if (!snapshot) {
    els.archGraph.innerHTML = emptyHtml("No snapshot", "This anchor has no snapshot data.");
    return;
  }

  const allNodes = Array.isArray(snapshot.nodes) ? snapshot.nodes : [];
  const allEdges = Array.isArray(snapshot.edges) ? snapshot.edges : [];
  const visibleNodes = allNodes.filter((node) => !state.arch.hiddenLayers.has(node.layer));
  els.archSnapshotNote.textContent =
    `${anchor.short} · ${formatDateTime(anchor.ts)} · ${anchor.kind || "anchor"} · ` +
    `${fmtInt(allNodes.length)} nodes / ${fmtInt(allEdges.length)} edges` +
    (visibleNodes.length !== allNodes.length ? ` (${fmtInt(visibleNodes.length)} shown)` : "");

  if (visibleNodes.length === 0) {
    els.archGraph.innerHTML = emptyHtml("No visible nodes", "All layers are hidden. Enable a layer filter to show nodes.");
    return;
  }

  const padding = 24;
  const nodeW = 172;
  const nodeH = 52;
  const gapX = 46;
  const gapY = 16;
  const heading = 34;
  const groups = new Map(ARCH_LAYERS.map((layer) => [layer, []]));
  for (const node of visibleNodes) {
    const layer = groups.has(node.layer) ? node.layer : "provider";
    groups.get(layer).push(node);
  }
  for (const list of groups.values()) {
    list.sort((a, b) => String(a.key || a.id).localeCompare(String(b.key || b.id)));
  }
  const maxRows = Math.max(1, ...Array.from(groups.values(), (list) => list.length));
  const width = padding * 2 + ARCH_LAYERS.length * nodeW + (ARCH_LAYERS.length - 1) * gapX;
  const height = padding * 2 + heading + maxRows * nodeH + (maxRows - 1) * gapY;

  const positions = new Map();
  const columnMarkup = ARCH_LAYERS.map((layer, layerIndex) => {
    const x = padding + layerIndex * (nodeW + gapX);
    const headingY = padding + 18;
    return `<rect class="arch-column" x="${x - 8}" y="${padding}" width="${nodeW + 16}" height="${height - padding * 2}" rx="10"></rect>` +
      `<text class="arch-column-label" x="${x + nodeW / 2}" y="${headingY}" text-anchor="middle">${escapeHtml(ARCH_LAYER_LABELS[layer])}</text>`;
  }).join("");

  const nodeMarkup = [];
  ARCH_LAYERS.forEach((layer, layerIndex) => {
    const x = padding + layerIndex * (nodeW + gapX);
    const list = groups.get(layer);
    list.forEach((node, rowIndex) => {
      const y = padding + heading + rowIndex * (nodeH + gapY);
      positions.set(node.key, { x, y, w: nodeW, h: nodeH });
      const party = node.party === "third" ? "third" : "first";
      const unresolved = node.status === "unresolved";
      const classes = [
        "arch-node",
        `arch-node-${party}`,
        `arch-node-layer-${layer}`,
        unresolved ? "is-unresolved" : "",
        node.reachable ? "is-reachable" : "",
        node.deployed ? "is-deployed" : "",
      ].filter(Boolean).join(" ");
      const label = archNodeLabel(node);
      const sub = [node.layer, node.runtime_role || node.status || ""].filter(Boolean).join(" · ");
      let badges = "";
      let badgeX = x + nodeW - 20;
      if (node.deployed) {
        badges += `<rect class="arch-badge arch-badge-deployed" x="${badgeX - 11}" y="${y + 7}" width="18" height="16" rx="4"></rect>` +
          `<text class="arch-badge-text" x="${badgeX - 2}" y="${y + 19}" text-anchor="middle">D</text>`;
        badgeX -= 21;
      }
      if (node.reachable) {
        badges += `<rect class="arch-badge arch-badge-reachable" x="${badgeX - 11}" y="${y + 7}" width="18" height="16" rx="4"></rect>` +
          `<text class="arch-badge-text" x="${badgeX - 2}" y="${y + 19}" text-anchor="middle">R</text>`;
      }
      const title = `${node.label || node.key} — ${node.layer || "layer"} · ${party}-party · ${node.status || "observed"}` +
        (node.reachable ? " · reachable" : "") + (node.deployed ? " · deployed" : "");
      nodeMarkup.push(`<g class="${classes}" data-arch-node="${escapeHtml(node.key || node.id)}" tabindex="0" role="button"
          aria-label="${escapeHtml(title)}">
        <title>${escapeHtml(title)}</title>
        <rect x="${x}" y="${y}" width="${nodeW}" height="${nodeH}" rx="8"></rect>
        <text class="arch-node-label" x="${x + 10}" y="${y + 21}">${escapeHtml(label)}</text>
        <text class="arch-node-sub" x="${x + 10}" y="${y + 38}">${escapeHtml(sub)}</text>
        ${badges}
      </g>`);
    });
  });

  const nodeById = new Map(allNodes.map((node) => [node.id, node]));
  const nodeByKey = new Map(allNodes.map((node) => [node.key, node]));
  const edgeMarkup = allEdges.map((edge) => {
    const fromNode = positions.has(edge.from) ? nodeByKey.get(edge.from) : nodeById.get(edge.from);
    const toNode = nodeByKey.get(edge.to) || nodeById.get(edge.to);
    if (!fromNode || !toNode || !positions.has(fromNode.key) || !positions.has(toNode.key)) return "";
    const fromPos = positions.get(fromNode.key);
    const toPos = positions.get(toNode.key);
    const party = fromNode.party === "third" ? "third" : "first";
    const unresolved = toNode.status === "unresolved" || edge.status === "unresolved";
    const title = `${fromNode.label || fromNode.key} ${edge.type || "→"} ${toNode.label || toNode.key}` +
      (unresolved ? " (unresolved target)" : "");
    return `<path class="arch-edge arch-edge-${party}${unresolved ? " is-unresolved" : ""}"
      d="${archEdgePath(fromPos, toPos)}" data-arch-edge="${escapeHtml(edge.key || edge.id || "")}">
      <title>${escapeHtml(title)}</title>
    </path>`;
  }).join("");

  els.archGraph.innerHTML =
    `<svg class="arch-svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}"
      role="img" aria-label="Architecture graph with ${visibleNodes.length} nodes and ${allEdges.length} edges">
      ${columnMarkup}
      <g class="arch-edges">${edgeMarkup}</g>
      <g class="arch-nodes">${nodeMarkup.join("")}</g>
    </svg>`;
}

function renderArchNodeDetail(node) {
  if (!els.archNodeDetail) return;
  if (!node) {
    els.archNodeDetail.innerHTML =
      '<p class="section-note">Hover or focus a node to see its details. Dashed nodes are unresolved references; dashed curves point at unresolved targets.</p>';
    return;
  }
  const badges = [
    node.reachable ? '<span class="arch-flag arch-flag-reachable">reachable</span>' : "",
    node.deployed ? '<span class="arch-flag arch-flag-deployed">deployed</span>' : "",
    node.status === "unresolved" ? '<span class="arch-flag arch-flag-unresolved">unresolved</span>' : "",
  ].filter(Boolean).join("");
  const reachableFrom = Array.isArray(node.reachable_from) && node.reachable_from.length
    ? `<p class="arch-detail-line"><span class="muted">reachable from</span> ${node.reachable_from.map((value) => `<span class="sha">${escapeHtml(value)}</span>`).join(", ")}</p>`
    : "";
  const attributes = node.attributes && typeof node.attributes === "object"
    ? Object.entries(node.attributes)
      .sort((a, b) => a[0].localeCompare(b[0]))
      .slice(0, 10)
      .map(([key, value]) => `<dt>${escapeHtml(key)}</dt><dd>${escapeHtml(String(value))}</dd>`)
      .join("")
    : "";
  els.archNodeDetail.innerHTML =
    `<div class="arch-detail-head">
      <p class="arch-detail-title">${escapeHtml(node.label || node.key)}</p>
      <p class="arch-detail-key sha">${escapeHtml(node.key || node.id || "")}</p>
    </div>
    <div class="arch-detail-flags">${badges}</div>
    <p class="arch-detail-line">${escapeHtml(node.layer || "—")} · ${escapeHtml(node.party || "—")}-party · ${escapeHtml(node.runtime_role || node.kind || "—")}</p>
    ${reachableFrom}
    ${attributes ? `<dl class="arch-detail-attrs">${attributes}</dl>` : ""}`;
}

function renderArchDiff() {
  if (!els.archDiff) return;
  const anchor = archSelectedAnchor();
  if (!anchor) {
    els.archDiff.innerHTML = "";
    els.archDiffNote.textContent = "";
    return;
  }
  if (!anchor.diff) {
    els.archDiffNote.textContent = "Root anchor";
    els.archDiff.innerHTML = emptyHtml("No previous anchor", "This anchor has no diff because it is the first architecture anchor.");
    return;
  }
  if (state.arch.diffLoading && !state.arch.diff) {
    els.archDiffNote.textContent = "Loading diff…";
    els.archDiff.innerHTML = '<p class="section-note">Loading architecture diff…</p>';
    return;
  }
  if (state.arch.diffError) {
    els.archDiffNote.textContent = "Diff unavailable";
    els.archDiff.innerHTML = emptyHtml("Unable to load diff", state.arch.diffError);
    return;
  }
  const diff = state.arch.diff;
  if (!diff) {
    els.archDiff.innerHTML = emptyHtml("No diff loaded", "The diff was not available.");
    return;
  }
  els.archDiffNote.textContent = `${diff.a || "?"} → ${diff.b || "?"}`;

  const nodesAdded = Array.isArray(diff.nodes_added) ? diff.nodes_added : [];
  const nodesRemoved = Array.isArray(diff.nodes_removed) ? diff.nodes_removed : [];
  const nodesChanged = Array.isArray(diff.nodes_changed) ? diff.nodes_changed : [];
  const edgesAdded = Array.isArray(diff.edges_added) ? diff.edges_added : [];
  const edgesRemoved = Array.isArray(diff.edges_removed) ? diff.edges_removed : [];
  const providersAdded = Array.isArray(diff.providers_added) ? diff.providers_added : [];
  const providersRemoved = Array.isArray(diff.providers_removed) ? diff.providers_removed : [];

  if ([nodesAdded, nodesRemoved, nodesChanged, edgesAdded, edgesRemoved, providersAdded, providersRemoved]
    .every((list) => list.length === 0)) {
    els.archDiff.innerHTML = emptyHtml("No structural change", "This anchor reuses the previous snapshot.");
    return;
  }

  const nodeItem = (node) => {
    const flags = [
      node.reachable ? "reachable" : "",
      node.deployed ? "deployed" : "",
      node.party ? `${node.party}-party` : "",
      node.layer || "",
    ].filter(Boolean).join(" · ");
    return `<li><span class="sha">${escapeHtml(node.key || node.id || "?")}</span>` +
      (node.label ? ` <span>${escapeHtml(node.label)}</span>` : "") +
      (flags ? ` <span class="muted">${escapeHtml(flags)}</span>` : "") + "</li>";
  };
  const edgeItem = (edge) => {
    return `<li><span class="sha">${escapeHtml(edge.from || "?")}</span> ` +
      `<span class="arch-diff-type">${escapeHtml(edge.type || "→")}</span> ` +
      `<span class="sha">${escapeHtml(edge.to || "?")}</span></li>`;
  };
  const listGroup = (title, items, render, className) => {
    if (items.length === 0) return "";
    return `<div class="arch-diff-group ${className || ""}">
      <h4>${escapeHtml(title)} <span class="count">${fmtInt(items.length)}</span></h4>
      <ul>${items.map(render).join("")}</ul>
    </div>`;
  };
  const changedItems = nodesChanged.map((node) => {
    const changes = node && node.changes && typeof node.changes === "object"
      ? Object.entries(node.changes).map(([field, change]) => `${field}: ${change}`).join("; ")
      : "changed";
    return `<li><span class="sha">${escapeHtml(node.key || node.id || "?")}</span> <span class="muted">${escapeHtml(changes)}</span></li>`;
  });
  const providerItems = providersAdded.map((key) => `<li><span class="sha">${escapeHtml(key)}</span></li>`);
  const providerRemovedItems = providersRemoved.map((key) => `<li><span class="sha">${escapeHtml(key)}</span></li>`);

  els.archDiff.innerHTML =
    '<div class="arch-diff-grid">' +
    listGroup("Nodes added", nodesAdded, nodeItem, "is-added") +
    listGroup("Nodes removed", nodesRemoved, nodeItem, "is-removed") +
    (changedItems.length
      ? `<div class="arch-diff-group"><h4>Nodes changed <span class="count">${fmtInt(changedItems.length)}</span></h4><ul>${changedItems.join("")}</ul></div>`
      : "") +
    listGroup("Edges added", edgesAdded, edgeItem, "is-added") +
    listGroup("Edges removed", edgesRemoved, edgeItem, "is-removed") +
    (providerItems.length
      ? `<div class="arch-diff-group is-added"><h4>Providers added <span class="count">${fmtInt(providerItems.length)}</span></h4><ul>${providerItems.join("")}</ul></div>`
      : "") +
    (providerRemovedItems.length
      ? `<div class="arch-diff-group is-removed"><h4>Providers removed <span class="count">${fmtInt(providerRemovedItems.length)}</span></h4><ul>${providerRemovedItems.join("")}</ul></div>`
      : "") +
    "</div>";
}

function handleArchAnchorClick(event) {
  const button = event.target.closest("[data-arch-short]");
  if (!button) return;
  event.preventDefault();
  selectArchAnchor(button.getAttribute("data-arch-short"));
}

function handleArchLayerClick(event) {
  const button = event.target.closest("[data-arch-layer]");
  if (!button) return;
  const layer = button.getAttribute("data-arch-layer");
  if (!ARCH_LAYERS.includes(layer)) return;
  if (state.arch.hiddenLayers.has(layer)) {
    state.arch.hiddenLayers.delete(layer);
  } else {
    state.arch.hiddenLayers.add(layer);
  }
  renderArchLayerFilters();
  renderArchGraph();
}

function handleArchNodePointer(event) {
  const nodeEl = event.target.closest("[data-arch-node]");
  if (event.type === "pointerover") {
    if (!nodeEl) return;
    renderArchNodeDetail(archNodeFor(nodeEl.getAttribute("data-arch-node")));
    return;
  }
  if (!nodeEl) return;
  const related = event.relatedTarget;
  if (related && nodeEl.contains(related)) return;
  renderArchNodeDetail(null);
}

function handleArchNodeFocus(event) {
  const nodeEl = event.target.closest("[data-arch-node]");
  if (event.type === "focusin" || event.type === "focus") {
    if (nodeEl) renderArchNodeDetail(archNodeFor(nodeEl.getAttribute("data-arch-node")));
    return;
  }
  const related = event.relatedTarget;
  if (nodeEl && related && nodeEl.contains(related)) return;
  renderArchNodeDetail(null);
}

/* -------------------------------------------------------------------------
 * Events
 * ---------------------------------------------------------------------- */

async function handleRepoChange(event) {
  const meta = findRepoMeta(event.target.value);
  if (!meta) return;
  await loadRepo(meta, { resValue: state.resSeconds, asofTs: state.asofTs });
}

function handleResolutionChange(event) {
  const seconds = Number(event.target.value);
  if (!Number.isFinite(seconds)) return;

  state.resSeconds = seconds;
  state.compareIndex = null;
  const resolution = currentResolution();

  if (!resolution || currentAnchors().length === 0) {
    state.asofTs = null;
    els.asofInput.value = "";
  } else if (!Number.isFinite(state.asofTs)) {
    state.asofTs = latestAnchorTs(resolution);
    els.asofInput.value = state.asofTs === null ? "" : tsToInput(state.asofTs);
  }

  renderWorkspace();
  syncUrl();
}

function handleAsOfChange() {
  state.asofTs = inputToTs(els.asofInput.value);
  state.compareIndex = null;
  renderWorkspace();
  syncUrl();
}

function handleTimelineClick(event) {
  const pin = event.target.closest("button[data-index]");
  if (!pin) return;
  const index = Number(pin.getAttribute("data-index"));
  if (!Number.isInteger(index)) return;
  jumpToIndex(index);
}

function handleCompareChange() {
  const value = els.compareSelect.value;
  state.compareIndex = value === "prev" ? null : Number(value);
  if (!Number.isInteger(state.compareIndex)) state.compareIndex = null;
  renderDelta(selection());
}

function jumpToAnchor(which) {
  const anchors = currentAnchors();
  if (anchors.length === 0) return;
  jumpToIndex(which === "first" ? 0 : anchors.length - 1);
}

function jumpToIndex(index) {
  const anchors = currentAnchors();
  const anchor = anchors[index];
  if (!anchor) return;

  const ts = toFiniteNumber(anchor.state_ts);
  if (ts === null) return;

  state.asofTs = ts;
  state.compareIndex = null;
  els.asofInput.value = tsToInput(ts);
  renderWorkspace();
  syncUrl();
  setStatus(`Selected anchor ${index + 1} of ${anchors.length} — ${formatDateTime(ts)} (${shortSha(anchor)}).`);
}

/* -------------------------------------------------------------------------
 * URL state
 * ---------------------------------------------------------------------- */

function syncUrl() {
  try {
    const url = new URL(window.location.href);
    if (state.repoSlug) {
      url.searchParams.set("repo", state.repoSlug);
    } else {
      url.searchParams.delete("repo");
    }

    if (state.resSeconds !== null) {
      url.searchParams.set("res", String(state.resSeconds));
    } else {
      url.searchParams.delete("res");
    }

    if (state.asofTs !== null && Number.isFinite(state.asofTs)) {
      url.searchParams.set("asof", tsToIso(state.asofTs));
    } else {
      url.searchParams.delete("asof");
    }

    if (state.graphAsOfTs !== null && Number.isFinite(state.graphAsOfTs)) {
      url.searchParams.set("gasof", tsToIso(state.graphAsOfTs));
    } else {
      url.searchParams.delete("gasof");
    }

    if (state.graphCompareTs !== null && Number.isFinite(state.graphCompareTs)) {
      url.searchParams.set("gcompare", tsToIso(state.graphCompareTs));
    } else {
      url.searchParams.delete("gcompare");
    }

    if (state.cat) {
      url.searchParams.set("cat", state.cat);
    } else {
      url.searchParams.delete("cat");
    }

    if (state.tag) {
      url.searchParams.set("tag", state.tag);
    } else {
      url.searchParams.delete("tag");
    }

    if (state.combo.length) {
      url.searchParams.set("combo", comboKey(state.combo));
    } else {
      url.searchParams.delete("combo");
    }

    const query = state.search.query.trim();
    if (query) {
      url.searchParams.set("q", query);
    } else {
      url.searchParams.delete("q");
    }

    if (state.view === "architecture" && state.arch.selectedShort) {
      url.searchParams.set("archsha", state.arch.selectedShort);
    } else {
      url.searchParams.delete("archsha");
    }

    url.searchParams.set("view", state.view);

    window.history.replaceState(null, "", url);
  } catch {
    /* URL state is a convenience; rendering still works without it. */
  }
}

function parseAsof(raw) {
  if (raw === null || raw === undefined || String(raw).trim() === "") return null;
  const value = String(raw).trim();

  if (/^-?\d+$/.test(value)) {
    const number = Number(value);
    return Number.isFinite(number) ? number : null;
  }

  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? Math.floor(parsed / 1000) : null;
}

function inputToTs(value) {
  if (!value) return null;
  let text = String(value);
  if (DATE_ONLY.test(text)) text += "T00:00";
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(text)) text += ":00";
  if (!/(Z|[+-]\d{2}:?\d{2})$/.test(text)) text += "Z";

  const parsed = Date.parse(text);
  return Number.isFinite(parsed) ? Math.floor(parsed / 1000) : null;
}

function tsToInput(ts) {
  const value = toFiniteNumber(ts);
  if (value === null) return "";
  return new Date(value * 1000).toISOString().slice(0, 19);
}

function tsToIso(ts) {
  const value = toFiniteNumber(ts);
  if (value === null) return "";
  return new Date(value * 1000).toISOString().replace(".000Z", "Z");
}

function formatIso(ts) {
  const value = toFiniteNumber(ts);
  if (value === null) return "";
  return new Date(value * 1000).toISOString().replace(".000Z", "Z");
}

/* -------------------------------------------------------------------------
 * Small helpers
 * ---------------------------------------------------------------------- */

function setStatus(message) {
  els.status.textContent = message || "";
}

function clearError() {
  els.errorPanel.hidden = true;
  els.errorTitle.textContent = "Unable to load the index";
  els.errorDetail.textContent = "";
}

function showError(title, detail) {
  els.errorTitle.textContent = title;
  els.errorDetail.textContent = detail;
  els.errorPanel.hidden = false;
  els.workspace.hidden = true;
  els.resSelect.disabled = true;
  els.asofInput.disabled = true;
  els.firstBtn.disabled = true;
  els.latestBtn.disabled = true;
  els.compareSelect.disabled = true;
  els.commitFilter.disabled = true;
  setStatus("");
}

function errorMessage(error) {
  if (error && typeof error.message === "string" && error.message) return error.message;
  return String(error || "Unknown error");
}

function selectionEmptyState(selected) {
  switch (selected.kind) {
    case "before":
      return emptyHtml(
        "Before the first period",
        `No anchor covers ${formatDateTime(state.asofTs)}. ` +
        `The indexed range begins ${formatDateTime(selected.firstStart)}. ` +
        "Use “First anchor” to jump into the index."
      );
    case "after":
      return emptyHtml(
        "At or after the horizon",
        `No anchor covers ${formatDateTime(state.asofTs)}. ` +
        `The last owned period is half-open and ends at the horizon, ${formatDateTime(selected.horizon)}.`
      );
    case "gap":
      return emptyHtml(
        "No anchor covers this time",
        "The as-of time falls between exported periods. Try another resolution or time."
      );
    case "invalid":
      return emptyHtml(
        "Enter a valid as-of time",
        "Choose a date and time, or use “Latest anchor”."
      );
    case "no-anchors":
      return emptyHtml(
        "No anchors at this resolution",
        "Choose another resolution, or check the export."
      );
    case "no-resolution":
      return emptyHtml(
        "No resolutions in this export",
        "The repository file contains no usable resolutions."
      );
    default:
      return emptyHtml("No anchor selected", "Choose a repository and resolution to begin.");
  }
}

function deltaEmptyReason(selected) {
  if (selected.kind === "ok") return "Select a baseline anchor.";
  if (selected.kind === "before") return "The as-of time is before the first period.";
  if (selected.kind === "after") return "The as-of time is at or after the horizon.";
  if (selected.kind === "invalid") return "Enter a valid as-of time to compare anchors.";
  if (selected.kind === "no-anchors") return "There are no anchors to compare at this resolution.";
  if (selected.kind === "no-resolution") return "There are no resolutions to compare.";
  return "Choose an anchor to compare.";
}

function emptyHtml(title, body) {
  return (
    '<div class="empty-state">' +
    `<p class="empty-title">${escapeHtml(title)}</p>` +
    (body ? `<p>${escapeHtml(body)}</p>` : "") +
    "</div>"
  );
}

function pinLabel(anchor, index, total) {
  const start = formatDateTime(anchor.period_start_ts);
  const end = formatDateTime(anchor.period_end_ts);
  return (
    `Anchor ${index + 1} of ${total}. ` +
    `${fmtInt(anchor.commits)} commits in burst. ` +
    `Settled ${formatDateTime(anchor.state_ts)}, SHA ${shortSha(anchor)}. ` +
    `Period ${start} to ${end}, end exclusive.`
  );
}

function resolutionLabel(resolution) {
  if (!resolution) return "—";
  if (resolution.label) return String(resolution.label);
  return secondsLabel(Number(resolution.seconds));
}

function secondsLabel(seconds) {
  if (!Number.isFinite(seconds)) return "—";
  if (seconds % 86400 === 0) return `${seconds / 86400}d`;
  if (seconds % 3600 === 0) return `${seconds / 3600}h`;
  if (seconds % 60 === 0) return `${seconds / 60}m`;
  return `${seconds}s`;
}

function shortSha(anchor) {
  if (!anchor) return "—";
  if (anchor.short) return String(anchor.short);
  return shortShaValue(anchor.sha);
}

function shortShaValue(value) {
  if (!value) return "—";
  return String(value).slice(0, 8);
}

function toFiniteNumber(value) {
  if (value === null || value === undefined || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function fmtInt(value) {
  const number = toFiniteNumber(value);
  if (number === null) return "—";
  return new Intl.NumberFormat("en-US").format(number);
}

function fmtSigned(value) {
  const number = toFiniteNumber(value);
  if (number === null) return "—";
  if (number > 0) return `+${fmtInt(number)}`;
  if (number < 0) return `−${fmtInt(Math.abs(number))}`;
  return "0";
}

function humanBytes(value) {
  const number = toFiniteNumber(value);
  if (number === null) return "";
  if (number === 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let amount = number;
  let unit = 0;
  while (Math.abs(amount) >= 1024 && unit < units.length - 1) {
    amount /= 1024;
    unit += 1;
  }
  const rendered = unit === 0 ? fmtInt(amount) : amount.toFixed(1);
  return `${rendered} ${units[unit]}`;
}

function formatDate(ts) {
  const value = toFiniteNumber(ts);
  if (value === null) return "—";
  return new Date(value * 1000).toISOString().slice(0, 10);
}

function formatDateTime(ts) {
  const value = toFiniteNumber(ts);
  if (value === null) return "—";
  return new Date(value * 1000).toISOString().replace(".000Z", "Z").replace("T", " ");
}

function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}

function escapeHtml(value) {
  return String(value === null || value === undefined ? "" : value).replace(/[&<>"']/g, (character) => {
    switch (character) {
      case "&": return "&amp;";
      case "<": return "&lt;";
      case ">": return "&gt;";
      case '"': return "&quot;";
      case "'": return "&#39;";
      default: return character;
    }
  });
}
