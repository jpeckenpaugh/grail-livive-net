from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


class EmptyRepoError(RuntimeError):
    """Raised when a repository has no commits/HEAD."""


@dataclass(frozen=True)
class RepoRef:
    host: str
    owner: str
    name: str

    @property
    def url(self) -> str:
        return f"{self.host}/{self.owner}/{self.name}"

    @property
    def clone_url(self) -> str:
        return f"https://{self.host}/{self.owner}/{self.name}.git"


def parse_repo_url(raw: str) -> RepoRef:
    s = raw.strip()
    s = re.sub(r"^git@([^:]+):", r"https://\1/", s)
    s = re.sub(r"^ssh://git@", "https://", s)
    s = re.sub(r"^https?://", "", s)
    s = s.removesuffix(".git").strip("/")
    parts = s.split("/")
    if len(parts) < 3 or not all(parts[:3]):
        raise ValueError(f"expected host/owner/name, got {raw!r}")
    return RepoRef(parts[0].lower(), parts[1], parts[2])


def _git(repo_dir: Path | None, *args: str, text: bool = True) -> subprocess.CompletedProcess:
    cmd = ["git"]
    if repo_dir is not None:
        cmd += ["-C", str(repo_dir)]
    cmd += list(args)
    return subprocess.run(cmd, check=True, capture_output=True, text=text)


def ensure_clone(ref: RepoRef, cache_dir: Path, refresh: bool = False, partial: bool = False) -> Path:
    """Return a local bare clone. Network is touched only on first use or refresh.

    The first 10-repo experiment uses full clones: commit stats (--numstat) need
    blob content, so a filtered clone would lazily fetch the same bytes anyway.
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    dest = cache_dir / f"{ref.owner}__{ref.name}.git"
    if dest.exists():
        if refresh:
            _git(dest, "fetch", "--quiet", "--prune", "origin")
        return dest
    cmd = ["clone", "--quiet", "--bare"]
    if partial:
        cmd.append("--filter=blob:none")
    cmd += [ref.clone_url, str(dest)]
    _git(None, *cmd)
    return dest


def head_sha(repo_dir: Path) -> str:
    return _git(repo_dir, "rev-parse", "HEAD").stdout.strip()


def list_commits(repo_dir: Path, horizon_ts: int) -> list[dict]:
    fmt = "%H%x1f%ct%x1f%at%x1f%P%x1f%an%x1f%cn%x1f%s%x1f%T"
    try:
        out = _git(repo_dir, "log", "--reverse", f"--format={fmt}", "HEAD").stdout
    except subprocess.CalledProcessError as exc:
        raise EmptyRepoError(f"no HEAD/commits in {repo_dir}") from exc
    commits: list[dict] = []
    for line in out.splitlines():
        if not line.strip():
            continue
        sha, ct, at, parents, an, cn, subject, tree = line.split("\x1f")
        ct_i = int(ct)
        if ct_i > horizon_ts:
            continue
        parent_list = parents.split() if parents else []
        name_blob = f"{an} {cn}".lower()
        commits.append(
            {
                "sha": sha,
                "committer_ts": ct_i,
                "author_ts": int(at),
                "parent_count": len(parent_list),
                "is_merge": 1 if len(parent_list) > 1 else 0,
                "is_bot": 1 if ("bot" in name_blob or subject.lower().startswith("chore(deps)")) else 0,
                "message": subject,
                "tree_sha": tree,
            }
        )
    commits.sort(key=lambda c: (c["committer_ts"], c["sha"]))
    return commits


def commit_stats(repo_dir: Path, sha: str, is_merge: int) -> tuple[int, int, int]:
    if is_merge:
        return 0, 0, 0
    try:
        out = _git(repo_dir, "show", "--numstat", "--format=", "--no-renames", sha).stdout
    except subprocess.CalledProcessError:
        return 0, 0, 0
    additions = deletions = files = 0
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        a, d, _path = parts[0], parts[1], parts[2]
        files += 1
        if a.isdigit():
            additions += int(a)
        if d.isdigit():
            deletions += int(d)
    return additions, deletions, files


_TREE_RE = re.compile(r"^(\d+) (\w+) ([0-9a-f]+) +(\d+|-)\t(.*)$")


def tree_entries(repo_dir: Path, sha: str) -> list[dict]:
    out = _git(repo_dir, "ls-tree", "-r", "-l", sha).stdout
    entries: list[dict] = []
    for line in out.splitlines():
        m = _TREE_RE.match(line)
        if not m:
            continue
        mode, typ, blob_sha, size, path = m.groups()
        if typ != "blob":
            continue
        entries.append(
            {
                "mode": mode,
                "blob_sha": blob_sha,
                "size": int(size) if size.isdigit() else 0,
                "path": path,
            }
        )
    entries.sort(key=lambda e: e["path"])
    return entries


def blob(repo_dir: Path, blob_sha: str) -> bytes:
    return _git(repo_dir, "cat-file", "blob", blob_sha, text=False).stdout


def show_file(repo_dir: Path, commit: str, path: str) -> bytes | None:
    try:
        return _git(repo_dir, "show", f"{commit}:{path}", text=False).stdout
    except subprocess.CalledProcessError:
        return None
