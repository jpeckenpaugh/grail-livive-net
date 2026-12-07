"""Rule registry and tiny helpers shared by rule modules."""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass
from typing import Callable

from ..model import canonical_json

RuleFn = Callable[[object, str, str | None], list]


@dataclass(frozen=True)
class RuleMeta:
    id: str
    globs: tuple[str, ...]
    emits: tuple[str, ...]
    phase: str
    confidence: float


RULES: dict[str, RuleMeta] = {}
_RULE_FNS: dict[str, RuleFn] = {}
_REGEX_CACHE: dict[str, re.Pattern[str]] = {}


def rule(*, id: str, globs: list[str], emits: list[str], phase: str, confidence: float):
    def decorate(fn: RuleFn) -> RuleFn:
        if id in RULES:
            raise ValueError(f"duplicate rule {id}")
        meta = RuleMeta(id=id, globs=tuple(globs), emits=tuple(emits), phase=phase, confidence=confidence)
        RULES[id] = meta
        _RULE_FNS[id] = fn
        fn.meta = meta  # type: ignore[attr-defined]
        return fn

    return decorate


def rule_fn(rule_id: str) -> RuleFn:
    return _RULE_FNS[rule_id]


def _glob_regex(pattern: str) -> re.Pattern[str]:
    cached = _REGEX_CACHE.get(pattern)
    if cached is not None:
        return cached
    i = 0
    out = ["^"]
    while i < len(pattern):
        ch = pattern[i]
        if ch == "*":
            if pattern[i : i + 3] == "**/":
                out.append("(?:.*/)?")
                i += 3
                continue
            if pattern[i : i + 2] == "**":
                out.append(".*")
                i += 2
                continue
            out.append("[^/]*")
        elif ch == "?":
            out.append("[^/]")
        else:
            out.append(re.escape(ch))
        i += 1
    out.append("$")
    compiled = re.compile("".join(out))
    _REGEX_CACHE[pattern] = compiled
    return compiled


def match_glob(path: str, pattern: str) -> bool:
    if _glob_regex(pattern).match(path):
        return True
    if "/" not in pattern and _glob_regex(pattern).match(path.rsplit("/", 1)[-1]):
        return True
    return False


def matching_rules(path: str, *, vendor_only: bool = False) -> list[str]:
    result: list[str] = []
    for rule_id in sorted(RULES):
        if vendor_only and not rule_id.startswith("vendor."):
            continue
        meta = RULES[rule_id]
        if any(match_glob(path, glob) for glob in meta.globs):
            result.append(rule_id)
    return result


def ruleset_hash() -> str:
    body = [asdict(RULES[rule_id]) for rule_id in sorted(RULES)]
    digest = hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()
    return "sha256:" + digest


def nkey(kind: str, slug: str) -> str:
    return f"{kind}/{slug}"


def line_of(text: str, position: int) -> int:
    return text.count("\n", 0, position) + 1
