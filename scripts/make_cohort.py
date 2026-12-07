#!/usr/bin/env python3
"""Write an ordered cohort file from the public repo list."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from crawl_first_public import fetch_public_repos  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--account", default="jpeckenpaugh")
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-size-kb", type=int, default=0, help="0 = no cap")
    ap.add_argument("--include-forks", action="store_true")
    args = ap.parse_args()

    repos = [
        r for r in fetch_public_repos(args.account)
        if not r["private"] and (args.include_forks or not r["fork"])
    ]
    repos.sort(key=lambda r: (r["created_at"], r["name"]))
    if args.max_size_kb > 0:
        repos = [r for r in repos if int(r.get("size") or 0) <= args.max_size_kb]

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"# Public non-fork cohort for {args.account}, generated oldest-first.",
        f"# Repos: {len(repos)}; size cap: {args.max_size_kb or 'none'} KB.",
    ]
    lines += [f"https://github.com/{r['owner']['login']}/{r['name']}" for r in repos]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {out} ({len(repos)} repos)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
