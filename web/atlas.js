/*
 * GRAIL Atlas — Three.js renderer for the deterministic atlas-1 layout.
 *
 * Contract: docs/ATLAS_CONTRACT.md.
 *
 * This module is imported lazily by app.js only when the Atlas tab is opened.
 * It shares no state with app.js: the caller passes the already-filtered graph
 * (the same one the 2D Graph view uses) and receives click/hover callbacks.
 */

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

const STRONG_EDGE_TYPES = new Set(["submodule", "catalog"]);
const NODE_COLOR_FALLBACK = "#a8b6c5";
const EDGE_COLOR = "#7f8e9d";
const EDGE_STRONG_COLOR = "#b5ddff";
const EDGE_ADDED_COLOR = "#7ee0a6";
const EDGE_REMOVED_COLOR = "#ff9b9b";

export function createAtlas(options) {
  const container = options.container;
  const tooltip = options.tooltip || null;
  const onSelect = typeof options.onSelect === "function" ? options.onSelect : () => {};
  const onHover = typeof options.onHover === "function" ? options.onHover : () => {};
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
  controls.maxDistance = 40;

  const categoryGroup = new THREE.Group();
  const edgeGroup = new THREE.Group();
  const nodeGroup = new THREE.Group();
  const labelGroup = new THREE.Group();
  scene.add(categoryGroup, edgeGroup, nodeGroup, labelGroup);

  const glowTexture = makeGlowTexture();
  let data = null;
  let nodeMeshes = [];
  let meshByKey = new Map();
  let boundsCenter = new THREE.Vector3(0, 0, 0);
  let framed = false;
  let hovered = null;
  let pointerDown = null;
  let cameraTween = null;
  let disposed = false;
  let lastWidth = 0;
  let lastHeight = 0;
  let reduced = reduceMotion || prefersReducedMotion();

  function prefersReducedMotion() {
    return Boolean(
      window.matchMedia &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    );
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
    nodeMeshes = [];
    meshByKey = new Map();
    hovered = null;
    hideTooltip();
  }

  function colorForNode(node, categoryColors) {
    if (node.external) return NODE_COLOR_FALLBACK;
    if (node.primaryCategory && categoryColors.has(node.primaryCategory)) {
      return categoryColors.get(node.primaryCategory);
    }
    return NODE_COLOR_FALLBACK;
  }

  function addCategorySphere(category, color) {
    const center = new THREE.Vector3().fromArray(category.center || [0, 0, 0]);
    const radius = Math.max(0.05, Number(category.radius) || 0.5);
    const geometry = new THREE.SphereGeometry(radius, 32, 24);

    const fill = new THREE.MeshBasicMaterial({
      color,
      transparent: true,
      opacity: 0.07,
      depthWrite: false,
      side: THREE.DoubleSide,
    });
    const mesh = new THREE.Mesh(geometry, fill);
    mesh.position.copy(center);
    mesh.renderOrder = 1;
    categoryGroup.add(mesh);

    const wire = new THREE.Mesh(
      geometry.clone(),
      new THREE.MeshBasicMaterial({
        color,
        transparent: true,
        opacity: 0.13,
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
  }

  function addRepoNode(node, color, showLabel) {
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
        new THREE.MeshBasicMaterial({ color })
      );
    }
    mesh.position.copy(position);
    mesh.userData.node = node;
    mesh.renderOrder = 5;
    nodeGroup.add(mesh);
    nodeMeshes.push(mesh);
    meshByKey.set(node.key, mesh);

    const multi = Array.isArray(node.categories) && node.categories.length > 1;
    const glow = Boolean(!node.external && (multi || node.live || node.deployed));
    if (glow && glowTexture) {
      const sprite = new THREE.Sprite(
        new THREE.SpriteMaterial({
          map: glowTexture,
          color,
          transparent: true,
          opacity: multi ? 0.5 : 0.34,
          blending: THREE.AdditiveBlending,
          depthWrite: false,
        })
      );
      sprite.position.copy(position);
      const scale = radius * (multi ? 7.5 : 5.5);
      sprite.scale.set(scale, scale, 1);
      sprite.renderOrder = 4;
      nodeGroup.add(sprite);
    }

    if (showLabel && !node.external) {
      const label = makeLabelSprite(node.label || node.slug, "#e8eef5", 0.115);
      if (label) {
        label.position.copy(position).add(new THREE.Vector3(0, radius + 0.09, 0));
        labelGroup.add(label);
      }
    }
  }

  function addEdge(edge, nodeByKey) {
    const fromNode = nodeByKey.get(edge.fromKey);
    const toNode = nodeByKey.get(edge.toKey);
    if (!fromNode || !toNode) return;

    const from = new THREE.Vector3().fromArray(fromNode.position || [0, 0, 0]);
    const to = new THREE.Vector3().fromArray(toNode.position || [0, 0, 0]);
    const type = String(edge.type || "link");
    const strong = STRONG_EDGE_TYPES.has(type);
    const external = toNode.external || fromNode.external;

    let color = strong ? EDGE_STRONG_COLOR : EDGE_COLOR;
    let opacity = strong ? 0.8 : type === "mention" ? 0.24 : 0.4;
    if (edge.status === "added") {
      color = EDGE_ADDED_COLOR;
      opacity = 0.95;
    } else if (edge.status === "removed") {
      color = EDGE_REMOVED_COLOR;
      opacity = 0.8;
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
  }

  function setData(next) {
    if (disposed) return;
    const previousCamera = {
      position: camera.position.clone(),
      target: controls.target.clone(),
    };
    clearScene();
    data = next || { categories: [], nodes: [], edges: [] };

    const categoryColors = new Map();
    const categories = Array.isArray(data.categories) ? data.categories : [];
    for (const category of categories) {
      const color = category.color || NODE_COLOR_FALLBACK;
      categoryColors.set(category.slug, color);
      addCategorySphere(category, color);
    }

    if (data.uncategorized && data.uncategorized.center) {
      addCategorySphere(
        {
          slug: "uncategorized",
          label: data.uncategorized.label || "Uncategorized",
          center: data.uncategorized.center,
          radius: data.uncategorized.radius,
        },
        NODE_COLOR_FALLBACK
      );
    }

    const nodes = Array.isArray(data.nodes) ? data.nodes : [];
    const nodeByKey = new Map(nodes.map((node) => [node.key, node]));
    const catalogCount = nodes.filter((node) => !node.external).length;
    const showLabels = catalogCount <= 80;

    for (const node of nodes) {
      addRepoNode(node, colorForNode(node, categoryColors), showLabels);
    }
    for (const edge of Array.isArray(data.edges) ? data.edges : []) {
      addEdge(edge, nodeByKey);
    }

    const bounds = data.bounds || null;
    if (bounds && Array.isArray(bounds.min) && Array.isArray(bounds.max)) {
      const min = new THREE.Vector3().fromArray(bounds.min);
      const max = new THREE.Vector3().fromArray(bounds.max);
      boundsCenter = min.clone().add(max).multiplyScalar(0.5);
    } else {
      const box = new THREE.Box3();
      for (const node of nodes) {
        if (Array.isArray(node.position)) box.expandByPoint(new THREE.Vector3().fromArray(node.position));
      }
      boundsCenter = box.isEmpty() ? new THREE.Vector3() : box.getCenter(new THREE.Vector3());
    }

    if (!framed) {
      frameAll();
      framed = true;
    } else {
      // Keep the current camera and orbit target. Filtering must not move the view.
      if (data.preserveCamera === false) {
        camera.position.copy(previousCamera.position);
        controls.target.copy(previousCamera.target);
        controls.update();
      }
    }
    updateCanvasLabel();
  }

  function updateCanvasLabel() {
    const catalog = data ? data.nodes.filter((node) => !node.external).length : 0;
    const edges = data ? data.edges.length : 0;
    renderer.domElement.setAttribute(
      "aria-label",
      `Interactive 3D atlas with ${catalog} repositories and ${edges} visible references`
    );
  }

  function frameAll() {
    const distance = 8.6;
    const direction = new THREE.Vector3(0.58, 0.42, 0.7).normalize();
    camera.position.copy(boundsCenter).addScaledVector(direction, distance);
    controls.target.copy(boundsCenter);
    controls.update();
  }

  function animateCamera(toPosition, toTarget) {
    if (reduced || !toPosition || !toTarget) {
      camera.position.copy(toPosition || camera.position);
      controls.target.copy(toTarget || controls.target);
      controls.update();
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
    const mesh = meshByKey.get(`c:${slug}`);
    if (!mesh) return false;
    const node = mesh.userData.node;
    if (!node || !Array.isArray(node.position)) return false;
    const target = new THREE.Vector3().fromArray(node.position);
    const direction = camera.position.clone().sub(controls.target);
    if (direction.lengthSq() < 0.0001) direction.set(0.6, 0.4, 0.7);
    const distance = THREE.MathUtils.clamp(direction.length(), 2.2, 6.5);
    direction.normalize();
    const toPosition = target.clone().addScaledVector(direction, distance);
    animateCamera(toPosition, target);
    return true;
  }

  function resetView() {
    animateCamera(
      boundsCenter.clone().addScaledVector(new THREE.Vector3(0.58, 0.42, 0.7).normalize(), 8.6),
      boundsCenter.clone()
    );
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

  function pick(event) {
    const ndc = pointerToNdc(event);
    if (!ndc) return null;
    raycaster.setFromCamera(ndc, camera);
    const hits = raycaster.intersectObjects(nodeMeshes, false);
    return hits.length ? hits[0].object.userData.node : null;
  }

  function showTooltip(node, event) {
    if (!tooltip) return;
    tooltip.innerHTML = tooltipMarkup(node);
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

  function setHovered(node, event) {
    if (hovered === node) {
      if (node && event) positionTooltip(event);
      return;
    }
    if (hovered && meshByKey.get(hovered.key)) {
      const mesh = meshByKey.get(hovered.key);
      mesh.scale.setScalar(1);
    }
    hovered = node;
    if (hovered && meshByKey.get(hovered.key)) {
      meshByKey.get(hovered.key).scale.setScalar(1.35);
    }
    canvas.style.cursor = hovered && hovered.slug ? "pointer" : "default";
    if (hovered && event) showTooltip(hovered, event);
    else hideTooltip();
    onHover(hovered);
  }

  function onPointerMove(event) {
    if (event.pointerType === "touch") return;
    setHovered(pick(event), event);
  }

  function onPointerLeave() {
    setHovered(null);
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
    const node = pick(event);
    if (node && node.slug) onSelect(node.slug);
  }

  function onKeyDown(event) {
    if (event.key === "Escape") {
      setHovered(null);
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
    resetView,
    resize,
    dispose,
    getCameraState() {
      return {
        position: camera.position.toArray(),
        target: controls.target.toArray(),
      };
    },
    projectSlug(slug) {
      const mesh = meshByKey.get(`c:${slug}`);
      if (!mesh) return null;
      const point = mesh.position.clone().project(camera);
      const rect = canvas.getBoundingClientRect();
      return {
        x: rect.left + ((point.x + 1) / 2) * rect.width,
        y: rect.top + ((1 - point.y) / 2) * rect.height,
        visible: point.z >= -1 && point.z <= 1,
      };
    },
    get nodeCount() {
      return data ? data.nodes.filter((node) => !node.external).length : 0;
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
