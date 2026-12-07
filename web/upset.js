/*
 * GRAIL UpSet helpers — exact category intersections.
 *
 * The Atlas spheres are an approximate 3D projection of co-membership. This
 * module computes the exact set intersections from graph.nodes[].categories so
 * the client can show the real counts beside the approximate layout.
 *
 * No DOM access and no dependencies: app.js owns rendering and interaction.
 */

(function (global) {
  "use strict";

  function compareSlugs(a, b) {
    return String(a).localeCompare(String(b));
  }

  // Element-wise tuple comparison, with a shorter prefix sorting first.
  function compareSlugTuples(a, b) {
    const left = Array.isArray(a) ? a : [];
    const right = Array.isArray(b) ? b : [];
    const shared = Math.min(left.length, right.length);
    for (let index = 0; index < shared; index += 1) {
      const diff = compareSlugs(left[index], right[index]);
      if (diff) return diff;
    }
    return left.length - right.length;
  }

  function normalizeSlugs(value) {
    const input = Array.isArray(value) ? value : [];
    const seen = new Set();
    const slugs = [];
    for (const raw of input) {
      const slug = String(raw === null || raw === undefined ? "" : raw).trim();
      if (!slug || seen.has(slug)) continue;
      seen.add(slug);
      slugs.push(slug);
    }
    slugs.sort(compareSlugs);
    return slugs;
  }

  function comboKey(slugs) {
    return normalizeSlugs(slugs).join("\u0000");
  }

  /**
   * Group nodes by their full category set. Empty category sets are ignored
   * here: Uncategorized stays a separate Browse bucket, not an intersection.
   *
   * Returns combinations sorted by count desc, then slug tuple asc.
   */
  function computeIntersections(nodes) {
    const map = new Map();
    const list = Array.isArray(nodes) ? nodes : [];
    for (const node of list) {
      if (!node || typeof node.slug !== "string") continue;
      const slugs = normalizeSlugs(node.categories);
      if (!slugs.length) continue;
      const key = comboKey(slugs);
      if (!map.has(key)) {
        map.set(key, { slugs: slugs, count: 0, repos: [] });
      }
      const record = map.get(key);
      record.count += 1;
      record.repos.push(node.slug);
    }

    const combos = Array.from(map.values());
    for (const combo of combos) combo.repos.sort(compareSlugs);
    combos.sort((a, b) => {
      if (a.count !== b.count) return b.count - a.count;
      return compareSlugTuples(a.slugs, b.slugs);
    });
    return combos;
  }

  /**
   * Keep the top `limit` combinations and aggregate the rest into an
   * informational Other row.
   */
  function buildUpsetModel(nodes, limit) {
    const maxRows = Number.isFinite(Number(limit)) ? Math.max(0, Math.trunc(Number(limit))) : 12;
    const all = computeIntersections(nodes);
    const combos = all.slice(0, maxRows);
    const rest = all.slice(maxRows);
    let other = null;
    if (rest.length) {
      other = {
        count: rest.reduce((total, combo) => total + combo.count, 0),
        combos: rest,
      };
    }
    const maxCount = all.reduce((max, combo) => Math.max(max, combo.count), 0);
    return {
      all: all,
      combos: combos,
      other: other,
      maxCount: Math.max(1, maxCount),
      totalCombos: all.length,
      totalRepositories: all.reduce((total, combo) => total + combo.count, 0),
    };
  }

  function parseComboParam(raw) {
    if (raw === null || raw === undefined) return [];
    return normalizeSlugs(String(raw).split("+"));
  }

  function serializeComboParam(slugs) {
    return normalizeSlugs(slugs).join("+");
  }

  global.GrailUpset = {
    buildUpsetModel: buildUpsetModel,
    comboKey: comboKey,
    compareSlugTuples: compareSlugTuples,
    computeIntersections: computeIntersections,
    normalizeSlugs: normalizeSlugs,
    parseComboParam: parseComboParam,
    serializeComboParam: serializeComboParam,
  };
})(typeof window !== "undefined" ? window : globalThis);
