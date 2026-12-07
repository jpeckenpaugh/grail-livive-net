"""Deterministic, time-aware architecture extraction.

The package intentionally has no dependency on the repo-graph or taxonomy
pipelines.  It reads a bare clone at an explicit commit and emits a canonical
snapshot; no rule executes repository code and no rule uses the network.
"""

from . import model, render, repo, scan

__all__ = ["model", "render", "repo", "scan"]
