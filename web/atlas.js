/*
 * GRAIL Atlas — Three.js renderer for the deterministic atlas-1 layout.
 *
 * Contract: docs/ATLAS_CONTRACT.md.
 *
 * This module is imported lazily by app.js only when the Atlas tab is opened.
 * It shares no state with app.js: the caller passes the already-filtered graph
 * (the same one the 2D Graph view uses) and receives click/hover callbacks.
 *
 * Explode is a view-only transform. Base positions from graph.json are stored
 * separately and never mutated; every rebuild recomputes screen positions from
 * the immutable source payload.
 */

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

const STRONG_EDGE_TYPES = new Set(["submodule", "catalog"]);
const NODE_COLOR_FALLBACK = "#a8b6c5";
const EDGE_COLOR = "#7f8e9d";
const EDGE_STRONG_COLOR = "#b5ddff";
const EDGE_ADDED_COLOR = "#7ee0a6";
const EDGE_REMOVED_COLOR = "#ff9b9b";
const INTERNAL_EDGE_FACTOR = 0.34;
const CROSS_EDGE_LIFT = 1.18;
const EXPLODE_DISTANCE = 3.6;
const LABEL_DISTANCE = 7.6;
const CATEGORY_FILL_OPACITY = 0.07;
const CATEGORY_WIRE_OPACITY = 0.13;
const CATEGORY_FILL_HOVER = 0.18;
const CATEGORY_WIRE_HOVER = 0.34;
const CATEGORY_FILL_DIM = 0.022;
const CATEGORY_WIRE_DIM = 0.045;
const CATEGORY_FILL_FOCUS = 0.15;
const CATEGORY_WIRE_FOCUS = 0.26;

export function createAtlas(options) {
  const container = options.container;
  const tooltip = options.tooltip || null;
  const onSelect = typeof options.onSelect === "function" ? options.onSelect : () => {};
  const onHover = typeof options.onHover === "function" ? options.onHover : () => {};
  const onCategorySelect = typeof options.onCategorySelect === "function"
    ? options.onCategorySelect
    : () => {};
  const onHoverCategory = typeof options.onHoverCategory === "function"
    ? options.onHoverCategory
    : () => {};
  const reduceMotion = Boolean(options.reduceMotion);

  if (!container) throw new Error("Atlas container is missing.");

  const renderer = new THREE.WebGLRenderer({
    antialias: true,
    alpha: true,
    powerPreference: "high-performance",
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.domElement.className = "atlas-canvas";
  renderer.domElement.setAttribute("aria-label", "Interactive 3D atlas of repositories and categories");
  renderer.domElement.setAttribute("role", "img");
  renderer.domElement.tabIndex = 0;
  container.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, 1, 0.05, 200);
  camera.position.set(5.6, 4.4, 7.2);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.075;
  controls.rotateSpeed = 0.75;
  controls.zoomSpeed = 0.85;
  controls.panSpeed = 0.6;
  controls.minDistance = 1.2;
  controls.maxDistance = 60;

  const categoryGroup = new THREE.Group();
  const edgeGroup = new THREE.Group();
  const nodeGroup = new THREE.Group();
  const labelGroup = new THREE.Group();
  scene.add(categoryGroup, edgeGroup, nodeGroup, labelGroup);

  const glowTexture = makeGlowTexture();
  let data = null;
  let framed = false;
  let disposed = false;
  let lastWidth = 0;
  let lastHeight = 0;
  const reduced = reduceMotion || prefersReducedMotion();

  let explodeValue = clamp01(options.explode);
  let showRepoLabels = options.showRepoLabels !== false;
  let crossCategoryOnly = Boolean(options.crossCategoryOnly);
  let edgeOpacityValue = clamp01(options.edgeOpacity === undefined ? 1 : options.edgeOpacity);
  let showEdges = options.showEdges !== false;

  let hoveredNode = null;
  let hoveredCategory = null;
  let selectedKey = null;
  let pointerDown = null;
  let cameraTween = null;
  let lastLabelUpdate = 0;
  let boundsCenter = new THREE.Vector3(0, 0, 0);

  const categoriesBySlug = new Map();
  const categoryMeshes = [];
  const nodeEntries = [];
  const nodeEntriesByKey = new Map();
  const edgeEntries = [];

  function prefersReducedMotion() {
    return Boolean(
      window.matchMedia &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    );
  }

  function clamp01(value) {
    const number = Number(value);
    if (!Number.isFinite(number)) return 0;
    return Math.min(1, Math.max(0, number));
  }

  function makeGlowTexture() {
    const size = 128;
    const canvas = document.createElement("canvas");
    canvas.width = size;
    canvas.height = size;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    const gradient = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
    gradient.addColorStop(0, "rgba(255,255,255,0.9)");
    gradient.addColorStop(0.35, "rgba(255,255,255,0.32)");
    gradient.addColorStop(1, "rgba(255,255,255,0)");
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, size, size);
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    return texture;
  }

  function makeLabelSprite(text, color, height) {
    const label = String(text || "").trim();
    if (!label) return null;
    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;

    const font = "600 44px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace";
    ctx.font = font;
    const measured = Math.ceil(ctx.measureText(label).width);
    const padding = 24;
    canvas.width = Math.min(1024, Math.max(64, measured + padding * 2));
    canvas.height = 96;

    ctx.font = font;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillStyle = "rgba(8, 13, 19, 0.78)";
    roundRect(ctx, 2, 2, canvas.width - 4, canvas.height - 4, 16);
    ctx.fill();
    ctx.fillStyle = color || "#e8eef5";
    ctx.fillText(label, canvas.width / 2, canvas.height / 2 + 2);

    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.minFilter = THREE.LinearFilter;
    const material = new THREE.SpriteMaterial({
      map: texture,
      transparent: true,
      depthWrite: false,
      depthTest: false,
    });
    const sprite = new THREE.Sprite(material);
    const aspect = canvas.width / canvas.height;
    sprite.scale.set(height * aspect, height, 1);
    sprite.renderOrder = 20;
    return sprite;
  }

  function roundRect(ctx, x, y, width, height, radius) {
    const r = Math.min(radius, width / 2, height / 2);
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + width, y, x + width, y + height, r);
    ctx.arcTo(x + width, y + height, x, y + height, r);
    ctx.arcTo(x, y + height, x, y, r);
    ctx.arcTo(x, y, x + width, y, r);
    ctx.closePath();
  }

  function disposeObject(root) {
    const geometries = new Set();
    const materials = new Set();
    const textures = new Set();
    root.traverse((object) => {
      if (object.geometry) geometries.add(object.geometry);
      const objectMaterials = Array.isArray(object.material)
        ? object.material
        : object.material
          ? [object.material]
          : [];
      for (const material of objectMaterials) {
        materials.add(material);
        if (material.map && material.map !== glowTexture) textures.add(material.map);
      }
    });
    for (const texture of textures) texture.dispose();
    for (const material of materials) material.dispose();
    for (const geometry of geometries) geometry.dispose();
    root.clear();
  }

  function clearScene() {
    disposeObject(categoryGroup);
    disposeObject(edgeGroup);
    disposeObject(nodeGroup);
    disposeObject(labelGroup);
    nodeEntries.length = 0;
    nodeEntriesByKey.clear();
    edgeEntries.length = 0;
    categoriesBySlug.clear();
    categoryMeshes.length = 0;
    hoveredNode = null;
    hoveredCategory = null;
    hideTooltip();
  }

  function colorForNode(node, categoryColors) {
    if (node.external) return NODE_COLOR_FALLBACK;
    if (node.primaryCategory && categoryColors.has(node.primaryCategory)) {
      return categoryColors.get(node.primaryCategory);
    }
    return NODE_COLOR_FALLBACK;
  }

  function fallbackDirection(index, total) {
    // Deterministic Fibonacci-sphere direction for categories centred at the origin.
    const count = Math.max(1, total);
    const offset = 2 / count;
    const increment = Math.PI * (3 - Math.sqrt(5));
    const y = 1 - (index + 0.5) * offset;
    const radius = Math.sqrt(Math.max(0, 1 - y * y));
    const angle = index * increment;
    return new THREE.Vector3(Math.cos(angle) * radius, y, Math.sin(angle) * radius);
  }

  function addCategorySphere(category, color, index, total) {
    const center = new THREE.Vector3().fromArray(category.center || [0, 0, 0]);
    const radius = Math.max(0.05, Number(category.radius) || 0.5);
    const geometry = new THREE.SphereGeometry(radius, 32, 24);

    const fill = new THREE.Mesh(
      geometry,
      new THREE.MeshBasicMaterial({
        color,
        transparent: true,
        opacity: CATEGORY_FILL_OPACITY,
        depthWrite: false,
        side: THREE.DoubleSide,
      })
    );
    fill.position.copy(center);
    fill.renderOrder = 1;
    fill.userData.categorySlug = category.slug;
    categoryGroup.add(fill);

    const wire = new THREE.Mesh(
      geometry.clone(),
      new THREE.MeshBasicMaterial({
        color,
        transparent: true,
        opacity: CATEGORY_WIRE_OPACITY,
        wireframe: true,
        depthWrite: false,
      })
    );
    wire.position.copy(center);
    wire.renderOrder = 2;
    categoryGroup.add(wire);

    const label = makeLabelSprite(category.label || category.slug, color, 0.17);
    if (label) {
      label.position.copy(center).add(new THREE.Vector3(0, radius + 0.13, 0));
      labelGroup.add(label);
    }

    const isOrigin = center.lengthSq() < 1e-6;
    const direction = isOrigin
      ? fallbackDirection(index, total)
      : center.clone().normalize();

    const entry = {
      slug: category.slug,
      label: category.label || category.slug,
      count: Math.max(0, Number(category.count) || 0),
      color,
      radius,
      fill,
      wire,
      labelSprite: label,
      baseCenter: center,
      direction,
      currentCenter: center.clone(),
    };
    categoriesBySlug.set(category.slug, entry);
    categoryMeshes.push(fill);
    return entry;
  }

  function addRepoNode(node, color) {
    const position = new THREE.Vector3().fromArray(node.position || [0, 0, 0]);
    const inDegree = Math.max(0, Number(node.inDegree) || 0);
    const radius = node.external
      ? 0.052
      : Math.min(0.2, 0.07 + Math.sqrt(inDegree) * 0.032);

    let mesh;
    if (node.external) {
      mesh = new THREE.Mesh(
        new THREE.IcosahedronGeometry(radius, 0),
        new THREE.MeshBasicMaterial({
          color: NODE_COLOR_FALLBACK,
          wireframe: true,
          transparent: true,
          opacity: 0.65,
        })
      );
    } else {
      mesh = new THREE.Mesh(
        new THREE.SphereGeometry(radius, 18, 14),
        new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 1 })
      );
    }
    mesh.position.copy(position);
    mesh.userData.node = node;
    mesh.renderOrder = 5;
    nodeGroup.add(mesh);

    const multi = Array.isArray(node.categories) && node.categories.length > 1;
    const glow = Boolean(!node.external && (multi || node.live || node.deployed));
    let glowSprite = null;
    if (glow && glowTexture) {
      glowSprite = new THREE.Sprite(
        new THREE.SpriteMaterial({
          map: glowTexture,
          color,
          transparent: true,
          opacity: multi ? 0.5 : 0.34,
          blending: THREE.AdditiveBlending,
          depthWrite: false,
        })
      );
      glowSprite.position.copy(position);
      const scale = radius * (multi ? 7.5 : 5.5);
      glowSprite.scale.set(scale, scale, 1);
      glowSprite.renderOrder = 4;
      nodeGroup.add(glowSprite);
    }

    let labelSprite = null;
    if (!node.external) {
      labelSprite = makeLabelSprite(node.label || node.slug, "#e8eef5", 0.115);
      if (labelSprite) {
        labelSprite.position.copy(position).add(new THREE.Vector3(0, radius + 0.09, 0));
        labelSprite.visible = false;
        labelGroup.add(labelSprite);
      }
    }

    const entry = {
      node,
      mesh,
      radius,
      glowSprite,
      labelSprite,
      baseOpacity: node.external ? 0.65 : 1,
      basePosition: position.clone(),
      currentPosition: position.clone(),
      displacement: new THREE.Vector3(),
    };
    nodeEntries.push(entry);
    nodeEntriesByKey.set(node.key, entry);
    return entry;
  }

  function sharedCategory(fromNode, toNode) {
    const a = Array.isArray(fromNode.categories) ? fromNode.categories : [];
    const b = Array.isArray(toNode.categories) ? toNode.categories : [];
    if (!a.length && !b.length) return true;
    const set = new Set(a);
    return b.some((slug) => set.has(slug));
  }

  function addEdge(edge, entryByKey) {
    const fromEntry = entryByKey.get(edge.fromKey);
    const toEntry = entryByKey.get(edge.toKey);
    if (!fromEntry || !toEntry) return;

    const from = fromEntry.currentPosition.clone();
    const to = toEntry.currentPosition.clone();
    const type = String(edge.type || "link");
    const strong = STRONG_EDGE_TYPES.has(type);
    const external = toEntry.node.external || fromEntry.node.external;
    const internal = sharedCategory(fromEntry.node, toEntry.node);

    let color = strong ? EDGE_STRONG_COLOR : EDGE_COLOR;
    let opacity = strong ? 0.8 : type === "mention" ? 0.24 : 0.4;
    if (edge.status === "added") {
      color = EDGE_ADDED_COLOR;
      opacity = 0.95;
    } else if (edge.status === "removed") {
      color = EDGE_REMOVED_COLOR;
      opacity = 0.8;
    }
    if (internal) {
      opacity *= INTERNAL_EDGE_FACTOR;
    } else if (edge.status === "active" || !edge.status) {
      opacity = Math.min(1, opacity * CROSS_EDGE_LIFT + 0.04);
    }

    const geometry = new THREE.BufferGeometry().setFromPoints([from, to]);
    const material = external
      ? new THREE.LineDashedMaterial({
        color,
        transparent: true,
        opacity,
        dashSize: 0.055,
        gapSize: 0.045,
      })
      : new THREE.LineBasicMaterial({ color, transparent: true, opacity });

    const line = new THREE.Line(geometry, material);
    line.renderOrder = 3;
    if (external) line.computeLineDistances();
    edgeGroup.add(line);

    edgeEntries.push({
      edge,
      line,
      fromKey: edge.fromKey,
      toKey: edge.toKey,
      internal,
      baseOpacity: opacity,
    });
  }

  function categoryDisplacement(entry) {
    if (!entry || explodeValue === 0) return new THREE.Vector3();
    return entry.direction.clone().multiplyScalar(EXPLODE_DISTANCE * explodeValue);
  }

  function nodeDisplacement(entry, seen) {
    if (!entry || explodeValue === 0) return new THREE.Vector3();
    const node = entry.node;
    const categories = Array.isArray(node.categories) ? node.categories : [];
    const total = new THREE.Vector3();
    let weightTotal = 0;
    for (const slug of categories) {
      const category = categoriesBySlug.get(slug);
      if (!category) continue;
      const weight = slug === node.primaryCategory ? 1.4 : 1;
      total.addScaledVector(categoryDisplacement(category), weight);
      weightTotal += weight;
    }
    if (weightTotal > 0) return total.multiplyScalar(1 / weightTotal);

    if (node.external && node.anchorKey) {
      const visited = seen || new Set();
      if (!visited.has(node.key)) {
        visited.add(node.key);
        const anchor = nodeEntriesByKey.get(node.anchorKey);
        if (anchor && !anchor.node.external) {
          return nodeDisplacement(anchor, visited);
        }
      }
    }

    const uncategorized = categoriesBySlug.get("uncategorized");
    return uncategorized ? categoryDisplacement(uncategorized) : new THREE.Vector3();
  }

  function applyExplode() {
    for (const entry of categoriesBySlug.values()) {
      const displacement = categoryDisplacement(entry);
      entry.currentCenter.copy(entry.baseCenter).add(displacement);
      entry.fill.position.copy(entry.currentCenter);
      entry.wire.position.copy(entry.currentCenter);
      if (entry.labelSprite) {
        entry.labelSprite.position
          .copy(entry.currentCenter)
          .add(new THREE.Vector3(0, entry.radius + 0.13, 0));
      }
    }

    for (const entry of nodeEntries) {
      entry.displacement = nodeDisplacement(entry);
      entry.currentPosition.copy(entry.basePosition).add(entry.displacement);
      entry.mesh.position.copy(entry.currentPosition);
      if (entry.glowSprite) entry.glowSprite.position.copy(entry.currentPosition);
      if (entry.labelSprite) {
        entry.labelSprite.position
          .copy(entry.currentPosition)
          .add(new THREE.Vector3(0, entry.radius + 0.09, 0));
      }
    }

    for (const entry of edgeEntries) {
      const from = nodeEntriesByKey.get(entry.fromKey);
      const to = nodeEntriesByKey.get(entry.toKey);
      if (!from || !to) continue;
      entry.line.geometry.setFromPoints([
        from.currentPosition.clone(),
        to.currentPosition.clone(),
      ]);
      entry.line.geometry.computeBoundingSphere();
      if (entry.line.material && entry.line.material.isLineDashedMaterial) {
        entry.line.computeLineDistances();
      }
    }

    updateRepoLabelVisibility(true);
  }

  function applyEdgeAppearance() {
    for (const entry of edgeEntries) {
      const opacity = clamp01(entry.baseOpacity * edgeOpacityValue);
      const hidden = crossCategoryOnly && entry.internal;
      entry.line.visible = showEdges && !hidden && opacity > 0.002;
      entry.line.material.opacity = opacity;
    }
  }

  function setData(next) {
    if (disposed) return;
    clearScene();
    data = next || { categories: [], nodes: [], edges: [] };

    const categoryColors = new Map();
    const categories = Array.isArray(data.categories) ? data.categories : [];
    const sphereCount = categories.length + (data.uncategorized && data.uncategorized.center ? 1 : 0);

    for (const category of categories) {
      const color = category.color || NODE_COLOR_FALLBACK;
      categoryColors.set(category.slug, color);
      addCategorySphere(category, color, categoriesBySlug.size, sphereCount);
    }

    if (data.uncategorized && data.uncategorized.center) {
      addCategorySphere(
        {
          slug: "uncategorized",
          label: data.uncategorized.label || "Uncategorized",
          center: data.uncategorized.center,
          radius: data.uncategorized.radius,
          count: data.uncategorized.count,
        },
        NODE_COLOR_FALLBACK,
        categoriesBySlug.size,
        sphereCount
      );
    }

    const nodes = Array.isArray(data.nodes) ? data.nodes : [];
    for (const node of nodes) {
      addRepoNode(node, colorForNode(node, categoryColors));
    }
    for (const edge of Array.isArray(data.edges) ? data.edges : []) {
      addEdge(edge, nodeEntriesByKey);
    }

    const bounds = data.bounds || null;
    if (bounds && Array.isArray(bounds.min) && Array.isArray(bounds.max)) {
      const min = new THREE.Vector3().fromArray(bounds.min);
      const max = new THREE.Vector3().fromArray(bounds.max);
      boundsCenter = min.clone().add(max).multiplyScalar(0.5);
    } else {
      const box = new THREE.Box3();
      for (const node of nodes) {
        if (Array.isArray(node.position)) {
          box.expandByPoint(new THREE.Vector3().fromArray(node.position));
        }
      }
      boundsCenter = box.isEmpty() ? new THREE.Vector3() : box.getCenter(new THREE.Vector3());
    }

    applyExplode();
    applyEdgeAppearance();
    applyHoverCategory(hoveredCategory);
    updateRepoLabelVisibility(true);

    if (!framed) {
      frameAll(true);
      framed = true;
    }
    // Filtering and scope changes keep the current camera and orbit target.
    updateCanvasLabel();
  }

  function updateCanvasLabel() {
    const catalog = nodeEntries.filter((entry) => !entry.node.external).length;
    const edges = edgeEntries.filter((entry) => entry.line.visible).length;
    renderer.domElement.setAttribute(
      "aria-label",
      `Interactive 3D atlas with ${catalog} repositories and ${edges} visible references`
    );
  }

  function currentBounds() {
    const box = new THREE.Box3();
    for (const entry of nodeEntries) box.expandByPoint(entry.currentPosition);
    for (const entry of categoriesBySlug.values()) {
      box.expandByPoint(
        entry.currentCenter.clone().add(new THREE.Vector3(entry.radius, entry.radius, entry.radius))
      );
      box.expandByPoint(
        entry.currentCenter.clone().add(new THREE.Vector3(-entry.radius, -entry.radius, -entry.radius))
      );
    }
    if (box.isEmpty()) {
      return { center: boundsCenter.clone(), radius: 3 };
    }
    const sphere = box.getBoundingSphere(new THREE.Sphere());
    return { center: sphere.center, radius: Math.max(1.5, sphere.radius) };
  }

  function frameAll(immediate) {
    const { center, radius } = currentBounds();
    const direction = new THREE.Vector3(0.58, 0.42, 0.7).normalize();
    const distance = Math.max(6.2, radius * 2.25);
    const toPosition = center.clone().addScaledVector(direction, distance);
    if (immediate || reduced) {
      camera.position.copy(toPosition);
      controls.target.copy(center);
      controls.update();
      cameraTween = null;
      return;
    }
    animateCamera(toPosition, center);
  }

  function animateCamera(toPosition, toTarget) {
    if (reduced || !toPosition || !toTarget) {
      camera.position.copy(toPosition || camera.position);
      controls.target.copy(toTarget || controls.target);
      controls.update();
      cameraTween = null;
      return;
    }
    cameraTween = {
      start: performance.now(),
      duration: 620,
      fromPosition: camera.position.clone(),
      fromTarget: controls.target.clone(),
      toPosition: toPosition.clone(),
      toTarget: toTarget.clone(),
    };
  }

  function stepCameraTween(now) {
    if (!cameraTween) return;
    const t = Math.min(1, Math.max(0, (now - cameraTween.start) / cameraTween.duration));
    const eased = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
    camera.position.lerpVectors(cameraTween.fromPosition, cameraTween.toPosition, eased);
    controls.target.lerpVectors(cameraTween.fromTarget, cameraTween.toTarget, eased);
    if (t >= 1) cameraTween = null;
  }

  function focusSlug(slug) {
    const entry = nodeEntriesByKey.get(`c:${slug}`);
    if (!entry) return false;
    const target = entry.currentPosition.clone();
    selectedKey = entry.node.key;
    updateRepoLabelVisibility(true);
    const direction = camera.position.clone().sub(controls.target);
    if (direction.lengthSq() < 0.0001) direction.set(0.6, 0.4, 0.7);
    const distance = THREE.MathUtils.clamp(direction.length(), 2.2, 9);
    direction.normalize();
    animateCamera(target.clone().addScaledVector(direction, distance), target);
    return true;
  }

  function focusCategory(slug) {
    const entry = categoriesBySlug.get(slug);
    if (!entry) return false;
    const target = entry.currentCenter.clone();
    const direction = camera.position.clone().sub(controls.target);
    if (direction.lengthSq() < 0.0001) direction.set(0.58, 0.42, 0.7);
    const distance = THREE.MathUtils.clamp(entry.radius * 4.4, 2.6, 14);
    direction.normalize();
    animateCamera(target.clone().addScaledVector(direction, distance), target);
    return true;
  }

  function resetView() {
    setHoveredCategory(null);
    setHoveredNode(null);
    frameAll(false);
  }

  function setExplode(value) {
    explodeValue = clamp01(value);
    applyExplode();
    updateCanvasLabel();
  }

  function setShowRepoLabels(value) {
    showRepoLabels = Boolean(value);
    updateRepoLabelVisibility(true);
  }

  function setCrossCategoryOnly(value) {
    crossCategoryOnly = Boolean(value);
    applyEdgeAppearance();
    updateCanvasLabel();
  }

  function setEdgeOpacity(value) {
    edgeOpacityValue = clamp01(value);
    applyEdgeAppearance();
    updateCanvasLabel();
  }

  function setShowEdges(value) {
    showEdges = Boolean(value);
    applyEdgeAppearance();
    updateCanvasLabel();
  }

  function updateRepoLabelVisibility(force) {
    const now = performance.now();
    if (!force && now - lastLabelUpdate < 90) return;
    lastLabelUpdate = now;

    const cameraPosition = camera.position;
    const forward = new THREE.Vector3();
    camera.getWorldDirection(forward);

    for (const entry of nodeEntries) {
      const label = entry.labelSprite;
      if (!label) continue;
      const hovered = hoveredNode === entry.node;
      const selected = selectedKey === entry.node.key;
      let visible = hovered || selected;
      if (!visible && showRepoLabels) {
        const toPoint = entry.currentPosition.clone().sub(cameraPosition);
        const distance = toPoint.length();
        const behind = toPoint.dot(forward) <= 0;
        visible = !behind && distance <= LABEL_DISTANCE;
      }
      label.visible = visible;
    }
  }

  function applyHoverCategory(slug) {
    for (const entry of categoriesBySlug.values()) {
      const isHovered = Boolean(slug) && entry.slug === slug;
      const dimmed = Boolean(slug) && !isHovered;
      entry.fill.material.opacity = isHovered
        ? CATEGORY_FILL_HOVER
        : dimmed
          ? CATEGORY_FILL_DIM
          : CATEGORY_FILL_OPACITY;
      entry.wire.material.opacity = isHovered
        ? CATEGORY_WIRE_HOVER
        : dimmed
          ? CATEGORY_WIRE_DIM
          : CATEGORY_WIRE_OPACITY;
      if (entry.labelSprite) {
        entry.labelSprite.material.opacity = dimmed ? 0.4 : 1;
      }
      entry.fill.material.needsUpdate = true;
      entry.wire.material.needsUpdate = true;
    }

    for (const entry of nodeEntries) {
      if (!slug) {
        entry.mesh.material.opacity = entry.baseOpacity;
        continue;
      }
      const categories = Array.isArray(entry.node.categories) ? entry.node.categories : [];
      const related = slug === "uncategorized"
        ? categories.length === 0
        : categories.includes(slug);
      entry.mesh.material.opacity = related ? 1 : 0.14;
      entry.mesh.material.needsUpdate = true;
    }
  }

  function setHoveredCategory(slug) {
    if (hoveredCategory === slug) return;
    hoveredCategory = slug;
    applyHoverCategory(slug);
    onHoverCategory(slug ? categoriesBySlug.get(slug) || null : null);
  }

  function resize() {
    const width = Math.max(0, Math.floor(container.clientWidth));
    const height = Math.max(0, Math.floor(container.clientHeight));
    if (!width || !height) return;
    if (width === lastWidth && height === lastHeight) return;
    lastWidth = width;
    lastHeight = height;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  }

  const resizeObserver = typeof ResizeObserver === "function"
    ? new ResizeObserver(resize)
    : null;
  if (resizeObserver) resizeObserver.observe(container);
  window.addEventListener("resize", resize);

  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  const canvas = renderer.domElement;

  function pointerToNdc(event) {
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return null;
    pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
    pointer.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
    return pointer;
  }

  function pickNode(event) {
    const ndc = pointerToNdc(event);
    if (!ndc) return null;
    raycaster.setFromCamera(ndc, camera);
    const hits = raycaster.intersectObjects(
      nodeEntries.map((entry) => entry.mesh),
      false
    );
    return hits.length ? hits[0].object.userData.node : null;
  }

  function pickCategory(event) {
    const ndc = pointerToNdc(event);
    if (!ndc) return null;
    raycaster.setFromCamera(ndc, camera);
    const hits = raycaster.intersectObjects(categoryMeshes, false);
    return hits.length ? categoriesBySlug.get(hits[0].object.userData.categorySlug) || null : null;
  }

  function showTooltip(node, event) {
    if (!tooltip) return;
    tooltip.innerHTML = tooltipMarkup(node);
    tooltip.hidden = false;
    positionTooltip(event);
  }

  function showCategoryTooltip(entry, event) {
    if (!tooltip || !entry) return;
    tooltip.innerHTML =
      `<p class="atlas-tip-title">${escapeHtml(entry.label)}</p>` +
      `<p class="atlas-tip-row"><span>Repos</span>${escapeHtml(String(entry.count))}</p>` +
      '<p class="atlas-tip-note">Select the sphere to filter by this category and focus it.</p>';
    tooltip.hidden = false;
    positionTooltip(event);
  }

  function positionTooltip(event) {
    if (!tooltip || tooltip.hidden) return;
    const rect = container.getBoundingClientRect();
    const width = tooltip.offsetWidth || 220;
    const height = tooltip.offsetHeight || 80;
    let x = event.clientX - rect.left + 16;
    let y = event.clientY - rect.top + 16;
    if (x + width > rect.width - 8) x = Math.max(8, event.clientX - rect.left - width - 16);
    if (y + height > rect.height - 8) y = Math.max(8, event.clientY - rect.top - height - 16);
    tooltip.style.left = `${Math.round(x)}px`;
    tooltip.style.top = `${Math.round(y)}px`;
  }

  function hideTooltip() {
    if (!tooltip) return;
    tooltip.hidden = true;
    tooltip.innerHTML = "";
  }

  function tooltipMarkup(node) {
    const categoryLabels = (data && data.labels && data.labels.categories) || {};
    const tagLabels = (data && data.labels && data.labels.tags) || {};
    const categories = Array.isArray(node.categories) ? node.categories : [];
    const tags = Array.isArray(node.tags) ? node.tags : [];
    const categoryText = categories.length
      ? categories.map((slug) => categoryLabels[slug] || slug).join(", ")
      : "Uncategorized";
    const tagText = tags.length
      ? tags.map((slug) => tagLabels[slug] || slug).join(", ")
      : "No tags";
    const bits = [];
    if (node.external) {
      bits.push("Unresolved target · not in catalog");
    } else {
      bits.push(`${node.inDegree || 0} in / ${node.outDegree || 0} out`);
      if (node.live) bits.push("live");
      if (node.deployed) bits.push("deployed");
      if (categories.length > 1) bits.push("multi-category");
    }
    return (
      `<p class="atlas-tip-title">${escapeHtml(node.label || node.slug || "Repository")}</p>` +
      `<p class="atlas-tip-row"><span>Category</span>${escapeHtml(categoryText)}</p>` +
      `<p class="atlas-tip-row"><span>Tags</span>${escapeHtml(tagText)}</p>` +
      `<p class="atlas-tip-note">${escapeHtml(bits.join(" · "))}</p>` +
      (node.slug ? '<p class="atlas-tip-note">Select to open Timeline</p>' : "")
    );
  }

  function setHoveredNode(node, event) {
    if (hoveredNode === node) {
      if (node && event) positionTooltip(event);
      return;
    }
    if (hoveredNode) {
      const previous = nodeEntriesByKey.get(hoveredNode.key);
      if (previous) previous.mesh.scale.setScalar(1);
    }
    hoveredNode = node;
    if (hoveredNode) {
      const entry = nodeEntriesByKey.get(hoveredNode.key);
      if (entry) entry.mesh.scale.setScalar(1.35);
    }
    if (hoveredNode) setHoveredCategory(null);
    canvas.style.cursor = hoveredNode && hoveredNode.slug ? "pointer" : "default";
    if (hoveredNode && event) showTooltip(hoveredNode, event);
    else hideTooltip();
    updateRepoLabelVisibility(true);
    onHover(hoveredNode);
  }

  function onPointerMove(event) {
    if (event.pointerType === "touch") return;
    const node = pickNode(event);
    if (node) {
      setHoveredNode(node, event);
      return;
    }
    setHoveredNode(null);
    const category = pickCategory(event);
    if (category) {
      setHoveredCategory(category.slug);
      canvas.style.cursor = "pointer";
      showCategoryTooltip(category, event);
      return;
    }
    setHoveredCategory(null);
    canvas.style.cursor = "default";
    hideTooltip();
  }

  function onPointerLeave() {
    setHoveredNode(null);
    setHoveredCategory(null);
    hideTooltip();
    canvas.style.cursor = "default";
  }

  function onPointerDown(event) {
    pointerDown = { x: event.clientX, y: event.clientY };
    cameraTween = null;
  }

  function onPointerUp(event) {
    if (!pointerDown) return;
    const dx = event.clientX - pointerDown.x;
    const dy = event.clientY - pointerDown.y;
    pointerDown = null;
    if (Math.hypot(dx, dy) > 6) return;

    const node = pickNode(event);
    if (node && node.slug) {
      selectedKey = node.key;
      updateRepoLabelVisibility(true);
      onSelect(node.slug);
      return;
    }

    const category = pickCategory(event);
    if (category) {
      selectedKey = null;
      focusCategory(category.slug);
      onCategorySelect(category.slug);
    }
  }

  function onKeyDown(event) {
    if (event.key === "Escape") {
      setHoveredNode(null);
      setHoveredCategory(null);
      hideTooltip();
    }
  }

  canvas.addEventListener("pointermove", onPointerMove);
  canvas.addEventListener("pointerleave", onPointerLeave);
  canvas.addEventListener("pointerdown", onPointerDown);
  canvas.addEventListener("pointerup", onPointerUp);
  canvas.addEventListener("keydown", onKeyDown);

  let frameHandle = 0;
  function renderFrame(now) {
    if (disposed) return;
    frameHandle = requestAnimationFrame(renderFrame);
    stepCameraTween(now);
    controls.update();
    resize();
    updateRepoLabelVisibility(false);
    if (!lastWidth || !lastHeight) return;
    renderer.render(scene, camera);
  }
  resize();
  frameHandle = requestAnimationFrame(renderFrame);

  function dispose() {
    if (disposed) return;
    disposed = true;
    cancelAnimationFrame(frameHandle);
    if (resizeObserver) resizeObserver.disconnect();
    window.removeEventListener("resize", resize);
    canvas.removeEventListener("pointermove", onPointerMove);
    canvas.removeEventListener("pointerleave", onPointerLeave);
    canvas.removeEventListener("pointerdown", onPointerDown);
    canvas.removeEventListener("pointerup", onPointerUp);
    canvas.removeEventListener("keydown", onKeyDown);
    clearScene();
    if (glowTexture) glowTexture.dispose();
    controls.dispose();
    renderer.dispose();
    if (canvas.parentNode) canvas.parentNode.removeChild(canvas);
  }

  return {
    setData,
    focusSlug,
    focusCategory,
    resetView,
    resize,
    dispose,
    setExplode,
    setShowRepoLabels,
    setCrossCategoryOnly,
    setEdgeOpacity,
    setShowEdges,
    getCameraState() {
      return {
        position: camera.position.toArray(),
        target: controls.target.toArray(),
      };
    },
    projectSlug(slug) {
      const entry = nodeEntriesByKey.get(`c:${slug}`);
      if (!entry) return null;
      const point = entry.currentPosition.clone().project(camera);
      const rect = canvas.getBoundingClientRect();
      return {
        x: rect.left + ((point.x + 1) / 2) * rect.width,
        y: rect.top + ((1 - point.y) / 2) * rect.height,
        visible: point.z >= -1 && point.z <= 1,
      };
    },
    projectCategory(slug) {
      const entry = categoriesBySlug.get(slug);
      if (!entry) return null;
      const center = entry.currentCenter.clone().project(camera);
      const scale = entry.radius;
      const right = new THREE.Vector3(1, 0, 0).applyQuaternion(camera.quaternion);
      const edge = entry.currentCenter.clone().addScaledVector(right, scale).project(camera);
      const rect = canvas.getBoundingClientRect();
      return {
        x: rect.left + ((center.x + 1) / 2) * rect.width,
        y: rect.top + ((1 - center.y) / 2) * rect.height,
        radiusPx: Math.abs(edge.x - center.x) * rect.width * 0.5,
        visible: center.z >= -1 && center.z <= 1,
      };
    },
    getState() {
      const visibleLabels = nodeEntries.filter(
        (entry) => entry.labelSprite && entry.labelSprite.visible
      ).length;
      const visibleEdges = edgeEntries.filter((entry) => entry.line.visible).length;
      return {
        explode: explodeValue,
        showRepoLabels,
        crossCategoryOnly,
        edgeOpacity: edgeOpacityValue,
        showEdges,
        hoveredCategory,
        camera: {
          position: camera.position.toArray(),
          target: controls.target.toArray(),
        },
        categories: Array.from(categoriesBySlug.values()).map((entry) => ({
          slug: entry.slug,
          center: entry.currentCenter.toArray(),
          radius: entry.radius,
        })),
        nodes: nodeEntries.map((entry) => ({
          key: entry.node.key,
          slug: entry.node.slug,
          external: Boolean(entry.node.external),
          position: entry.currentPosition.toArray(),
        })),
        edges: {
          total: edgeEntries.length,
          visible: visibleEdges,
          internal: edgeEntries.filter((entry) => entry.internal).length,
          cross: edgeEntries.filter((entry) => !entry.internal).length,
        },
        visibleRepoLabels: visibleLabels,
      };
    },
    get nodeCount() {
      return nodeEntries.filter((entry) => !entry.node.external).length;
    },
  };
}

function escapeHtml(value) {
  return String(value === null || value === undefined ? "" : value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}
