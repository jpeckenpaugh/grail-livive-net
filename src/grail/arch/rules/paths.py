"""Base component facts derived from path ownership."""

from __future__ import annotations

from ..model import Fact, NodeSpec
from .base import rule

SOURCE_GLOBS = [
    "**/*.py",
    "**/*.js",
    "**/*.mjs",
    "**/*.cjs",
    "**/*.jsx",
    "**/*.ts",
    "**/*.tsx",
    "**/*.html",
    "**/*.htm",
]


@rule(id="path.component", globs=SOURCE_GLOBS, emits=["component"], phase="runtime", confidence=0.90)
def path_component(ctx, path: str, text: str | None) -> list[Fact]:
    phase = "runtime"
    phase_fn = getattr(ctx, "component_phase", None)
    if callable(phase_fn):
        phase = phase_fn(path)
    component = ctx.component(path)
    slug = component.split("/", 1)[1]
    return [
        Fact(
            line=1,
            phase=phase,
            node=NodeSpec("component", slug, slug, party="first", phase=phase),
        )
    ]
