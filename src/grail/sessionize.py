from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Burst:
    started_ts: int
    ended_ts: int
    commit_count: int
    additions: int
    deletions: int
    first_sha: str
    last_sha: str


@dataclass(frozen=True)
class AnchorSpec:
    sha: str
    tree_sha: str
    state_ts: int
    period_start_ts: int
    period_end_ts: int
    is_genesis: int
    burst_index: int


def build_bursts(commits: list[dict], resolution_s: int) -> list[Burst]:
    """Group commits into bursts. A new burst starts when the quiet gap is >= resolution_s."""
    if not commits:
        return []
    ordered = sorted(commits, key=lambda c: (c["committer_ts"], c["sha"]))
    bursts: list[Burst] = []
    group = [ordered[0]]

    def close(g: list[dict]) -> Burst:
        return Burst(
            started_ts=g[0]["committer_ts"],
            ended_ts=g[-1]["committer_ts"],
            commit_count=len(g),
            additions=sum(int(c.get("additions") or 0) for c in g),
            deletions=sum(int(c.get("deletions") or 0) for c in g),
            first_sha=g[0]["sha"],
            last_sha=g[-1]["sha"],
        )

    for prev, cur in zip(ordered, ordered[1:]):
        if cur["committer_ts"] - prev["committer_ts"] >= resolution_s:
            bursts.append(close(group))
            group = [cur]
        else:
            group.append(cur)
    bursts.append(close(group))
    return bursts


def build_anchors(
    bursts: list[Burst], commits: list[dict], horizon_ts: int
) -> list[AnchorSpec]:
    """One anchor per burst. The state is the last commit of the burst; periods tile time."""
    if not bursts:
        return []
    by_sha = {c["sha"]: c for c in commits}
    first_commit_ts = min(c["committer_ts"] for c in commits)
    anchors: list[AnchorSpec] = []
    for i, burst in enumerate(bursts):
        state_ts = burst.ended_ts
        # Anchor 0 also covers the opening burst; later anchors take effect at their own settle.
        period_start = first_commit_ts if i == 0 else state_ts
        if i + 1 < len(bursts):
            period_end = bursts[i + 1].ended_ts
        else:
            period_end = horizon_ts if horizon_ts > state_ts else state_ts + 1
        anchors.append(
            AnchorSpec(
                sha=burst.last_sha,
                tree_sha=by_sha[burst.last_sha]["tree_sha"],
                state_ts=state_ts,
                period_start_ts=period_start,
                period_end_ts=period_end,
                is_genesis=1 if i == 0 else 0,
                burst_index=i,
            )
        )
    return anchors


def resolution_curve(commits: list[dict], resolutions: list[int]) -> list[tuple[int, int]]:
    return [(r, len(build_bursts(commits, r))) for r in resolutions]
