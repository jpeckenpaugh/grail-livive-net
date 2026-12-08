/*
 * Livive project enrichment for GRAIL.
 *
 * www.livive.net publishes static JSON (projects.json, previews.json) and media
 * under the same registrable domain. It already sends
 * `access-control-allow-origin: *`, so a plain cross-origin fetch works.
 *
 * This module is intentionally standalone and fails closed: if the fetch or the
 * match fails, the "About this project" panel simply stays hidden. It never
 * blocks the GRAIL timeline from rendering.
 */
(function () {
  "use strict";

  var ORIGIN = "https://www.livive.net/";
  var PROJECTS_URL = ORIGIN + "projects.json";
  var PREVIEWS_URL = ORIGIN + "previews.json";
  var STORAGE_KEY = "grail:livive-index:v1";
  var STORAGE_TTL_MS = 30 * 60 * 1000;

  var indexPromise = null;
  var renderSeq = 0;

  function normalizeRepoUrl(value) {
    return String(value || "")
      .trim()
      .toLowerCase()
      .replace(/^https?:\/\//, "")
      .replace(/^www\./, "")
      .replace(/\/+$/, "");
  }

  function getStorage() {
    try {
      return window.sessionStorage;
    } catch (_err) {
      return null;
    }
  }

  function readStoredIndex() {
    var storage = getStorage();
    if (!storage) return null;
    try {
      var raw = storage.getItem(STORAGE_KEY);
      if (!raw) return null;
      var parsed = JSON.parse(raw);
      if (!parsed || typeof parsed.t !== "number" || Date.now() - parsed.t > STORAGE_TTL_MS) {
        storage.removeItem(STORAGE_KEY);
        return null;
      }
      return buildIndex(parsed.projects || [], parsed.previews || {});
    } catch (_err) {
      return null;
    }
  }

  function storeIndex(projects, previews) {
    var storage = getStorage();
    if (!storage) return;
    try {
      storage.setItem(STORAGE_KEY, JSON.stringify({
        t: Date.now(),
        projects: projects,
        previews: previews
      }));
    } catch (_err) {
      /* Quota or private mode: in-memory caching still applies. */
    }
  }

  function addAlias(map, value, project) {
    if (value === undefined || value === null || value === "") return;
    if (Array.isArray(value)) {
      for (var i = 0; i < value.length; i += 1) {
        if (value[i]) map.set(String(value[i]), project);
      }
      return;
    }
    map.set(String(value), project);
  }

  function buildIndex(projects, previews) {
    var byKey = new Map();
    var byUrl = new Map();
    for (var i = 0; i < projects.length; i += 1) {
      var project = projects[i];
      if (!project) continue;
      addAlias(byKey, project.key, project);
      addAlias(byKey, project.repo, project);
      addAlias(byUrl, normalizeRepoUrl(project.repo_url), project);
    }
    return { byKey: byKey, byUrl: byUrl, previews: previews || {} };
  }

  function loadIndex() {
    if (indexPromise) return indexPromise;

    var stored = readStoredIndex();
    if (stored) {
      indexPromise = Promise.resolve(stored);
      return indexPromise;
    }

    indexPromise = (async function () {
      var responses = await Promise.all([
        fetch(PROJECTS_URL, { mode: "cors", credentials: "omit" }),
        fetch(PREVIEWS_URL, { mode: "cors", credentials: "omit" }).catch(function () {
          return null;
        })
      ]);

      var projectsResponse = responses[0];
      var previewsResponse = responses[1];
      if (!projectsResponse || !projectsResponse.ok) {
        throw new Error("Livive projects unavailable");
      }

      var projectsDoc = await projectsResponse.json();
      var previewsDoc = { previews: {} };
      if (previewsResponse && previewsResponse.ok) {
        try {
          previewsDoc = await previewsResponse.json();
        } catch (_err) {
          /* Previews are optional. */
        }
      }

      var projects = Array.isArray(projectsDoc.projects) ? projectsDoc.projects : [];
      var previews = previewsDoc && typeof previewsDoc.previews === "object" && previewsDoc.previews
        ? previewsDoc.previews
        : {};

      storeIndex(projects, previews);
      return buildIndex(projects, previews);
    })().catch(function (err) {
      indexPromise = null; /* Allow a retry on the next repo selection. */
      throw err;
    });

    return indexPromise;
  }

  function findProject(index, meta) {
    if (!index || !meta) return null;

    var repoUrl = meta.url;
    if (!repoUrl && meta.owner && meta.name) {
      repoUrl = "github.com/" + meta.owner + "/" + meta.name;
    }
    if (repoUrl) {
      var byUrl = index.byUrl.get(normalizeRepoUrl(repoUrl));
      if (byUrl) return byUrl;
    }

    var candidates = [meta.slug, meta.name];
    for (var i = 0; i < candidates.length; i += 1) {
      var key = candidates[i];
      if (key && index.byKey.has(String(key))) return index.byKey.get(String(key));
    }
    return null;
  }

  function resolveMediaUrl(path) {
    if (!path) return "";
    try {
      var url = new URL(String(path), ORIGIN);
      /* Media is display-only (<img>/<video>); any https host is fine. */
      return url.protocol === "https:" ? url.href : "";
    } catch (_err) {
      return "";
    }
  }

  function safeHttpsUrl(value) {
    try {
      var url = new URL(String(value), ORIGIN);
      return url.protocol === "https:" ? url.href : "";
    } catch (_err) {
      return "";
    }
  }

  function element(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function formatDate(value) {
    if (!value) return "";
    var date = new Date(value);
    if (Number.isNaN(date.getTime())) return "";
    try {
      return date.toLocaleDateString(undefined, {
        year: "numeric",
        month: "short",
        day: "numeric"
      });
    } catch (_err) {
      return "";
    }
  }

  function prefersReducedMotion() {
    try {
      return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
    } catch (_err) {
      return false;
    }
  }

  function mediaBlock(project, preview) {
    var videoUrl = resolveMediaUrl(preview && preview.video);
    var gallery = Array.isArray(preview && preview.gallery)
      ? preview.gallery.filter(function (item) {
        return item && resolveMediaUrl(item.src);
      })
      : [];
    var posterUrl = resolveMediaUrl(preview && preview.poster) || resolveMediaUrl(project.thumb);
    if (!posterUrl && gallery.length) posterUrl = resolveMediaUrl(gallery[0].src);
    if (!videoUrl && !posterUrl && gallery.length === 0) return null;

    var column = element("div", "livive-media-col");
    var figure = element("figure", "livive-media");
    var stage = element("div", "livive-media-stage");

    if (videoUrl) {
      var autoplay = !prefersReducedMotion();
      var video = document.createElement("video");
      video.src = videoUrl;
      video.controls = true;
      video.muted = true;
      video.setAttribute("muted", "");
      video.playsInline = true;
      /* Play once automatically, then stop on the final frame. */
      video.autoplay = autoplay;
      video.loop = false;
      video.preload = autoplay ? "auto" : "none";
      if (posterUrl) video.poster = posterUrl;
      video.setAttribute("aria-label", (project.display_title || project.key || "Project") + " preview");
      if (autoplay) {
        video.addEventListener("canplay", function () {
          var started = video.play();
          if (started && typeof started.catch === "function") started.catch(function () {});
        }, { once: true });
      }
      stage.appendChild(video);
    } else if (posterUrl) {
      var image = document.createElement("img");
      image.src = posterUrl;
      image.alt = (project.display_title || project.key || "Project") + " preview";
      image.loading = "lazy";
      image.decoding = "async";
      stage.appendChild(image);
    }

    figure.appendChild(stage);

    var badge = element("span", "livive-media-badge");
    badge.textContent = videoUrl ? "Preview" : (gallery.length ? "Gallery" : "Thumbnail");
    figure.appendChild(badge);
    column.appendChild(figure);

    if (gallery.length) {
      var strip = element("div", "livive-gallery");
      strip.setAttribute("role", "group");
      strip.setAttribute("aria-label", "Project screenshots");

      gallery.forEach(function (item) {
        var src = resolveMediaUrl(item.src);
        var button = element("button", "livive-gallery-thumb");
        button.type = "button";
        button.title = item.label || "Screenshot";
        button.setAttribute("aria-label", item.label || "Screenshot");
        var thumb = document.createElement("img");
        thumb.src = src;
        thumb.alt = "";
        thumb.loading = "lazy";
        thumb.decoding = "async";
        button.appendChild(thumb);
        button.addEventListener("click", function () {
          stage.replaceChildren();
          var big = document.createElement("img");
          big.src = src;
          big.alt = item.label || "Screenshot";
          stage.appendChild(big);
          badge.textContent = "Screenshot";
          var active = strip.querySelector(".is-active");
          if (active) active.classList.remove("is-active");
          button.classList.add("is-active");
        });
        strip.appendChild(button);
      });

      column.appendChild(strip);
    }

    return column;
  }

  function chipGroup(label, values) {
    if (!Array.isArray(values) || values.length === 0) return null;
    var group = element("div", "livive-chip-group");
    group.appendChild(element("span", "livive-chip-label", label));
    var row = element("div", "chip-row chip-row-wrap");
    for (var i = 0; i < values.length; i += 1) {
      var value = values[i];
      if (!value) continue;
      row.appendChild(element("span", "livive-chip", String(value)));
    }
    if (row.childNodes.length === 0) return null;
    group.appendChild(row);
    return group;
  }

  function actionLink(href, label, primary) {
    var safe = safeHttpsUrl(href);
    if (!safe) return null;
    var link = element("a", "livive-action" + (primary ? " is-primary" : ""), label);
    link.href = safe;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    return link;
  }

  function detailBlock(project) {
    var details = element("details", "livive-more");
    details.appendChild(element("summary", "", "Read more"));
    details.appendChild(element("p", "", project.long_description));
    return details;
  }

  function buildContent(project, preview) {
    var wrapper = element("div", "livive-enrichment");
    var media = mediaBlock(project, preview);
    if (media) wrapper.appendChild(media);

    var info = element("div", "livive-info");

    if (project.display_title) {
      info.appendChild(element("h3", "livive-title", project.display_title));
    }
    if (project.tagline) {
      info.appendChild(element("p", "livive-tagline", project.tagline));
    }
    if (project.short_description) {
      info.appendChild(element("p", "livive-desc", project.short_description));
    }
    if (project.long_description && project.long_description !== project.short_description) {
      info.appendChild(detailBlock(project));
    }

    var metaParts = [];
    if (project.category) metaParts.push(project.category);
    if (project.status) metaParts.push(project.status);
    var updated = formatDate(project.updated_at);
    if (updated) metaParts.push("updated " + updated);
    if (metaParts.length) {
      info.appendChild(element("p", "livive-meta", metaParts.join(" \u00b7 ")));
    }

    var tags = chipGroup("Tags", project.tags);
    if (tags) info.appendChild(tags);
    var tech = chipGroup("Tech", project.tech);
    if (tech) info.appendChild(tech);

    var actions = element("div", "livive-actions");
    var onLivive = actionLink(
      "https://www.livive.net/#project=" + encodeURIComponent(project.key || ""),
      "View on Livive",
      true
    );
    if (onLivive) actions.appendChild(onLivive);

    var demos = Array.isArray(project.demos) ? project.demos : [];
    for (var i = 0; i < demos.length; i += 1) {
      var demo = demos[i];
      if (!demo || !demo.url) continue;
      var demoLink = actionLink(demo.url, demo.label || "Open demo", false);
      if (demoLink) actions.appendChild(demoLink);
    }

    if (project.repo_url) {
      var repoLink = actionLink(project.repo_url, "GitHub", false);
      if (repoLink) actions.appendChild(repoLink);
    }
    if (actions.childNodes.length) info.appendChild(actions);

    wrapper.appendChild(info);
    return wrapper;
  }

  function clearLiviveEnrichment() {
    renderSeq += 1;
    var section = document.getElementById("repo-enrichment");
    var body = document.getElementById("repo-enrichment-body");
    if (section) section.hidden = true;
    if (body) body.replaceChildren();
  }

  async function renderLiviveEnrichment(meta) {
    var section = document.getElementById("repo-enrichment");
    var body = document.getElementById("repo-enrichment-body");
    if (!section || !body) return;

    var seq = ++renderSeq;
    section.hidden = true;
    body.replaceChildren();
    if (!meta) return;

    var index;
    try {
      index = await loadIndex();
    } catch (_err) {
      return; /* Offline, CORS, or a transient Livive failure: fail closed. */
    }
    if (seq !== renderSeq) return; /* A newer repo was selected while loading. */

    var project = findProject(index, meta);
    if (!project) return;

    var preview = index.previews[project.key] || null;
    body.appendChild(buildContent(project, preview));
    section.hidden = false;
  }

  /* Called from app.js. Exposed on window because both scripts are classic. */
  window.clearLiviveEnrichment = clearLiviveEnrichment;
  window.renderLiviveEnrichment = renderLiviveEnrichment;
})();
