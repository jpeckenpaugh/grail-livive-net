"""Rule package.

Import order is irrelevant: registration is by id and the ruleset hash and
application order are both sorted by id.
"""

from __future__ import annotations

from . import config, html, javascript, paths, python  # noqa: F401
from .base import RULES, RuleMeta, matching_rules, rule_fn, ruleset_hash

RULESET_HASH = ruleset_hash()

__all__ = [
    "RULES",
    "RULESET_HASH",
    "RuleMeta",
    "matching_rules",
    "rule_fn",
    "ruleset_hash",
]
