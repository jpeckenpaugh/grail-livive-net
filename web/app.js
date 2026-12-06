"use strict";

/*
 * GRAIL static client.
 *
 * Contract: docs/EXPORT_CONTRACT.md. The repository JSON is not parsed until
 * its bytes have been SHA-256 verified against the manifest.
 */

const DEFAULT_DATA_BASE = "data/";
const EXPECTED_SCHEMA = 1;
const DATE_ONLY = /^\d{4}-\d{2}-\d{2}$/;

const state = {
  dataBase: DEFAULT_DATA_BASE,
  manifest: null,
  repoMeta: null,
  repo: null,
  repoSlug: null,
  resSeconds: null,
  asofTs: null,
  compareIndex: null,
  loadSeq: 0,
};

const els = {};

document.addEventListener("DOMContentLoaded", init);

function init() {
  cacheElements();
  bindEvents();
  state.dataBase = normalizeDataBase(new URLSearchParams(window.location.search).get("data"));
  loadManifest();
}

function cacheElements() {
  const ids = [
    "brand-version", "footer-version",
    "meta-repo", "meta-horizon", "meta-tool", "meta-fingerprint",
    "repo-select", "res-select", "asof-input", "first-btn", "latest-btn",
    "status", "error-panel", "error-title", "error-detail", "workspace",
    "timeline", "timeline-axis", "timeline-meta",
    "anchor-detail", "anchor-subtitle",
    "compare-select", "delta-body",
    "commits-panel", "commits-count", "commit-filter", "commits-shown", "commit-list",
  ];
  for (const id of ids) {
    els[id.replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = document.getElementById(id);
  }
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
    renderHeader();
    populateRepoSelect();

    const params = new URLSearchParams(window.location.search);
    const wanted = params.get("repo");
    const meta = findRepoMeta(wanted) || manifest.repos[0];

    if (!meta) {
      showError("No repositories in this export", "The manifest loaded successfully but its repos array is empty.");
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
  els.repoSelect.value = meta.slug;
  renderHeader();
  clearError();

  try {
    const repoUrl = state.dataBase + meta.path;
    setStatus(`Fetching ${meta.path}…`);

    const response = await fetch(repoUrl, { cache: "no-store" });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status} ${response.statusText || ""} while fetching ${repoUrl}.`.trim());
    }

    const bytes = await response.arrayBuffer();
    if (seq !== state.loadSeq) return;

    setStatus("Verifying SHA-256…");
    const computed = await sha256Hex(bytes);
    if (seq !== state.loadSeq) return;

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
    els.workspace.hidden = false;
    renderWorkspace();
    renderCommits();
    syncUrl();

    const anchorCount = resolution ? currentAnchors().length : 0;
    setStatus(
      `Verified sha256 of ${meta.path}. ` +
      (resolution
        ? `${anchorCount} anchor${anchorCount === 1 ? "" : "s"} at ${resolutionLabel(resolution)}.`
        : "This repository has no resolutions.")
    );
  } catch (error) {
    if (seq === state.loadSeq) {
      showError("Unable to load repository", errorMessage(error));
    }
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
 * Validation
 * ---------------------------------------------------------------------- */

function validateManifest(manifest, source) {
  if (!manifest || typeof manifest !== "object" || Array.isArray(manifest)) {
    throw new Error(`${source} is not a JSON object.`);
  }
  if (manifest.export_schema !== EXPECTED_SCHEMA) {
    throw new Error(`Unsupported export_schema in ${source}: ${manifest.export_schema}. Expected ${EXPECTED_SCHEMA}.`);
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
  if (repo.export_schema !== EXPECTED_SCHEMA) {
    throw new Error(
      `Unsupported export_schema in ${meta.path}: ${repo.export_schema}. Expected ${EXPECTED_SCHEMA}.`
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
  const repos = state.manifest && Array.isArray(state.manifest.repos) ? state.manifest.repos : [];
  if (repos.length === 0) {
    els.repoSelect.innerHTML = '<option value="">No repositories</option>';
    els.repoSelect.disabled = true;
    return;
  }

  els.repoSelect.innerHTML = repos.map((repo) => {
    const label = repo.name || repo.slug;
    const owner = repo.owner ? ` — ${repo.owner}` : "";
    return `<option value="${escapeHtml(repo.slug)}">${escapeHtml(label + owner)}</option>`;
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

  els.workspace.hidden = false;
  const selected = selection();

  renderTimeline(selected);
  renderAnchorDetail(selected);
  renderDelta(selected);
  updateControlState(selected);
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
