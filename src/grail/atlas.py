"""Deterministic 3D atlas layout (``atlas-1``).

The layout is a pure function of its inputs: no randomness, no wall-clock, no
dependence on worker order.  Coordinates are rounded to six decimals and every
collection is sorted so two builds produce byte-identical output.

See ``docs/ATLAS_CONTRACT.md`` for the authoritative description.
"""

from __future__ import annotations

import math

ATLAS_SCHEMA = 1
LAYOUT_VERSION = "atlas-1"

# Layout constants.  These are fixed on purpose: tuning belongs in the contract,
# never at render time.
GOLDEN_ANGLE = math.pi * (3.0 - math.sqrt(5.0))
CATEGORY_SCALE = 1.6
FORCE_ITERATIONS = 80
ATTRACTION = 0.08
REPULSION = 0.02
MAX_STEP = 0.08
CATEGORY_RADIUS_BASE = 0.55
CATEGORY_RADIUS_PER_SQRT = 0.14
PRIMARY_WEIGHT = 1.4
SECONDARY_WEIGHT = 1.0
MULTI_OFFSET_FACTOR = 0.18
SINGLE_OFFSET_FACTOR = 0.45
UNCATEGORIZED_LABEL = "Uncategorized"
UNCATEGORIZED_CENTER = (0.0, -2.2, 0.0)
UNCATEGORIZED_RADIUS = 0.65
UNCATEGORIZED_OFFSET_FACTOR = 0.45
COLLISION_ITERATIONS = 12
MIN_SEPARATION = 0.06
ROUND_DIGITS = 6


def _round(value: float) -> float:
    """Round to six decimals without producing ``-0.0``."""
    result = round(float(value), ROUND_DIGITS)
    return 0.0 if result == 0 else result


def _round_point(point) -> list[float]:
    return [_round(value) for value in point]


def _norm(vector) -> float:
    return math.sqrt(sum(component * component for component in vector))


def _unit(vector):
    length = _norm(vector)
    if length <= 1e-12:
        return (1.0, 0.0, 0.0)
    return tuple(component / length for component in vector)


def _fibonacci_unit(index: int, count: int) -> tuple[float, float, float]:
    """Deterministic point on the unit sphere for ``index`` of ``count``."""
    if count <= 0:
        return (0.0, 0.0, 0.0)
    z = 1.0 - 2.0 * (index + 0.5) / count
    radius = math.sqrt(max(0.0, 1.0 - z * z))
    theta = GOLDEN_ANGLE * index
    return (radius * math.cos(theta), radius * math.sin(theta), z)


def _category_radius(count: int) -> float:
    return CATEGORY_RADIUS_BASE + CATEGORY_RADIUS_PER_SQRT * math.sqrt(max(0, count))


def _normalize(centers, scale: float):
    max_abs = max((max(abs(component) for component in point) for point in centers), default=0.0)
    if max_abs <= 1e-12:
        return [tuple(point) for point in centers]
    factor = scale / max_abs
    return [tuple(component * factor for component in point) for point in centers]


def _category_centers(members: dict[str, list[str]], cat_order: list[str]):
    """Fibonacci initialization plus fixed co-membership force iterations."""
    count = len(cat_order)
    if count == 0:
        return {}

    if count == 1:
        centers = [(0.0, 0.0, 0.0)]
    else:
        centers = [_fibonacci_unit(index, count) for index in range(count)]

    index_of = {slug: index for index, slug in enumerate(cat_order)}
    member_sets = {slug: set(members[slug]) for slug in cat_order}
    weights: dict[tuple[int, int], float] = {}
    for a in range(count):
        for b in range(a + 1, count):
            left = member_sets[cat_order[a]]
            right = member_sets[cat_order[b]]
            union = len(left | right)
            weight = (len(left & right) / union) if union else 0.0
            weights[(a, b)] = weight

    for _ in range(FORCE_ITERATIONS):
        forces = [[0.0, 0.0, 0.0] for _ in range(count)]
        for a in range(count):
            for b in range(a + 1, count):
                delta = tuple(centers[b][k] - centers[a][k] for k in range(3))
                distance = _norm(delta)
                if distance <= 1e-12:
                    delta = (1.0, 0.0, 0.0)
                    distance = 1.0
                direction = tuple(component / distance for component in delta)
                weight = weights[(a, b)]
                magnitude = (
                    ATTRACTION * weight * distance
                    - REPULSION / (distance * distance + 1e-12)
                )
                magnitude = max(-MAX_STEP, min(MAX_STEP, magnitude))
                for k in range(3):
                    force = magnitude * direction[k]
                    forces[a][k] += force
                    forces[b][k] -= force

        for index in range(count):
            step = forces[index]
            length = _norm(step)
            if length > MAX_STEP:
                step = tuple(component * (MAX_STEP / length) for component in step)
            centers[index] = tuple(
                centers[index][k] + step[k] for k in range(3)
            )

        # Keep the layout centered and at a common scale every iteration.
        centroid = tuple(
            sum(point[k] for point in centers) / count for k in range(3)
        )
        centers = [
            tuple(point[k] - centroid[k] for k in range(3)) for point in centers
        ]
        centers = _normalize(centers, CATEGORY_SCALE)

    result = {}
    for slug in cat_order:
        result[slug] = centers[index_of[slug]]
    return result


def _repo_categories(node, known: set[str]) -> list[str]:
    """Known category slugs in the node's declared order (primary first)."""
    result: list[str] = []
    for slug in node.get("categories") or []:
        slug = str(slug)
        if slug in known and slug not in result:
            result.append(slug)
    return result


def _primary_category(node, repo_categories: list[str]) -> str | None:
    declared = node.get("primary_category")
    if declared is not None and str(declared) in repo_categories:
        return str(declared)
    return repo_categories[0] if repo_categories else None


def _collision_relax(positions: list[list[float]]) -> None:
    """Fixed-iteration deterministic separation pass, in slug order."""
    count = len(positions)
    for _ in range(COLLISION_ITERATIONS):
        for a in range(count):
            for b in range(a + 1, count):
                delta = tuple(positions[b][k] - positions[a][k] for k in range(3))
                distance = _norm(delta)
                if distance >= MIN_SEPARATION:
                    continue
                if distance <= 1e-12:
                    direction = (1.0, 0.0, 0.0)
                else:
                    direction = tuple(component / distance for component in delta)
                push = (MIN_SEPARATION - distance) / 2.0
                for k in range(3):
                    positions[a][k] -= direction[k] * push
                    positions[b][k] += direction[k] * push


def build_atlas(nodes, categories) -> dict:
    """Build the deterministic ``atlas-1`` layout.

    ``nodes`` are mappings with ``slug``, ``categories`` (primary first),
    optional ``tags``/``in_degree``, and ``categories`` may alternatively be
    absent for an uncategorized repo.  ``categories`` are mappings with ``slug``
    and ``label`` (``count`` is derived from node membership).

    Returns ``{"atlas": <block or None>, "positions": {...},
    "primary_category": {...}}``.  When no category definitions exist the atlas
    block is ``None`` and no positions are emitted.
    """
    category_by_slug: dict[str, dict] = {}
    for category in categories or []:
        slug = str(category.get("slug") or "")
        if not slug or slug in category_by_slug:
            continue
        category_by_slug[slug] = category

    if not category_by_slug:
        return {"atlas": None, "positions": {}, "primary_category": {}}

    ordered_nodes = sorted(
        (node for node in nodes or [] if str(node.get("slug") or "")),
        key=lambda node: str(node["slug"]),
    )
    known = set(category_by_slug)

    members: dict[str, list[str]] = {slug: [] for slug in category_by_slug}
    repo_categories: dict[str, list[str]] = {}
    primaries: dict[str, str | None] = {}
    for node in ordered_nodes:
        slug = str(node["slug"])
        assigned = _repo_categories(node, known)
        repo_categories[slug] = assigned
        primaries[slug] = _primary_category(node, assigned)
        for category_slug in assigned:
            members[category_slug].append(slug)

    cat_order = sorted(category_by_slug)
    centers = _category_centers(members, cat_order)
    radii = {slug: _category_radius(len(members[slug])) for slug in cat_order}

    # Ranks inside deterministic groups, used for the Fibonacci repo offsets.
    single_rank: dict[str, int] = {}
    single_total: dict[str, int] = {}
    multi_rank: dict[str, int] = {}
    uncategorized_rank: dict[str, int] = {}
    multi_nodes = 0
    uncategorized_nodes = 0
    for node in ordered_nodes:
        slug = str(node["slug"])
        assigned = repo_categories[slug]
        if len(assigned) == 1:
            category_slug = assigned[0]
            single_rank[slug] = single_total.get(category_slug, 0)
            single_total[category_slug] = single_rank[slug] + 1
        elif len(assigned) > 1:
            multi_rank[slug] = multi_nodes
            multi_nodes += 1
        else:
            uncategorized_rank[slug] = uncategorized_nodes
            uncategorized_nodes += 1

    raw_positions: dict[str, list[float]] = {}
    for node in ordered_nodes:
        slug = str(node["slug"])
        assigned = repo_categories[slug]
        if len(assigned) == 1:
            category_slug = assigned[0]
            offset = _fibonacci_unit(
                single_rank[slug], single_total[category_slug]
            )
            scale = SINGLE_OFFSET_FACTOR * radii[category_slug]
            base = centers[category_slug]
        elif len(assigned) > 1:
            weights = [
                PRIMARY_WEIGHT if assigned[0] == category_slug else SECONDARY_WEIGHT
                for category_slug in assigned
            ]
            total_weight = sum(weights)
            base = tuple(
                sum(
                    centers[category_slug][k] * weight
                    for category_slug, weight in zip(assigned, weights)
                )
                / total_weight
                for k in range(3)
            )
            average_radius = sum(radii[slug] for slug in assigned) / len(assigned)
            offset = _fibonacci_unit(multi_rank[slug], max(1, multi_nodes))
            scale = MULTI_OFFSET_FACTOR * average_radius
        else:
            base = UNCATEGORIZED_CENTER
            offset = _fibonacci_unit(
                uncategorized_rank[slug], max(1, uncategorized_nodes)
            )
            scale = UNCATEGORIZED_OFFSET_FACTOR * UNCATEGORIZED_RADIUS

        raw_positions[slug] = [
            base[k] + offset[k] * scale for k in range(3)
        ]

    position_order = [str(node["slug"]) for node in ordered_nodes]
    collision_points = [raw_positions[slug] for slug in position_order]
    _collision_relax(collision_points)

    positions = {
        slug: _round_point(raw_positions[slug]) for slug in position_order
    }

    # Bounds: category sphere extents, uncategorized extent when populated, and
    # every repo point.
    minima = [math.inf, math.inf, math.inf]
    maxima = [-math.inf, -math.inf, -math.inf]

    def include(point, radius: float = 0.0) -> None:
        for k in range(3):
            minima[k] = min(minima[k], point[k] - radius)
            maxima[k] = max(maxima[k], point[k] + radius)

    for slug in cat_order:
        include(centers[slug], radii[slug])
    if uncategorized_nodes:
        include(UNCATEGORIZED_CENTER, UNCATEGORIZED_RADIUS)
    for point in positions.values():
        include(point, 0.0)

    atlas_categories = [
        {
            "slug": slug,
            "label": str(category_by_slug[slug].get("label") or slug),
            "center": _round_point(centers[slug]),
            "radius": _round(radii[slug]),
            "count": len(members[slug]),
        }
        for slug in cat_order
    ]

    atlas: dict = {
        "schema": ATLAS_SCHEMA,
        "layout_version": LAYOUT_VERSION,
        "bounds": {
            "min": _round_point(minima),
            "max": _round_point(maxima),
        },
        "categories": atlas_categories,
    }
    if uncategorized_nodes:
        atlas["uncategorized"] = {
            "label": UNCATEGORIZED_LABEL,
            "center": _round_point(UNCATEGORIZED_CENTER),
            "radius": _round(UNCATEGORIZED_RADIUS),
            "count": uncategorized_nodes,
        }

    return {
        "atlas": atlas,
        "positions": positions,
        "primary_category": {
            slug: primaries[slug] for slug in position_order
        },
    }
