#!/usr/bin/env python3
"""One-command build + verification handoff.

`make build` runs:
  1. the test suite            -> build/test.log
  2. the crawl/site build      -> build/run.log
  3. the read-only review      -> build/review.json (and stdout)

Stops at the first failure and prints the tail of the failing log.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"


def run(name: str, cmd: list[str], log: Path, extra_env: dict | None = None) -> int:
    started = time.time()
    print(f"[build] {name} ...", flush=True)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    if extra_env:
        env.update(extra_env)
    with log.open("w", encoding="utf-8") as fh:
        proc = subprocess.run(cmd, cwd=ROOT, env=env, stdout=fh, stderr=subprocess.STDOUT)
    elapsed = time.time() - started
    status = "ok" if proc.returncode == 0 else "FAILED"
    print(f"[build] {name}: {status} ({elapsed:.0f}s, log: {log.relative_to(ROOT)})")
    if proc.returncode != 0:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
        print("[build] last 30 log lines:", flush=True)
        for line in lines[-30:]:
            print("  " + line)
    return proc.returncode


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true",
                    help="index the full public non-fork cohort with --jobs 3")
    ap.add_argument("--cohort")
    ap.add_argument("--max-size-kb", type=int)
    ap.add_argument("--jobs", type=int)
    args = ap.parse_args()

    cohort = args.cohort
    max_size = args.max_size_kb
    jobs = args.jobs
    if args.all:
        cohort = cohort or "cohorts/all-public-2026-12-06.txt"
        max_size = 0 if max_size is None else max_size
        jobs = jobs or 3

    BUILD.mkdir(exist_ok=True)

    rc = run(
        "tests",
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        BUILD / "test.log",
    )
    if rc:
        return rc

    web_env = {}
    if cohort:
        web_env["COHORT"] = cohort
    if max_size is not None:
        web_env["MAX_SIZE_KB"] = str(max_size)
    if jobs is not None:
        web_env["JOBS"] = str(jobs)
    rc = run("crawl + export", ["make", "web"], BUILD / "run.log", web_env)
    if rc:
        return rc

    print("[build] review ...", flush=True)
    rc = subprocess.run(
        [sys.executable, "scripts/review.py",
         "--db", "build/grail.db", "--data", "web/data", "--json", "build/review.json"],
        cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
    ).returncode
    print(f"[build] review: {'ok' if rc == 0 else 'FAILED'}", flush=True)

    if rc == 0:
        print()
        print("HANDOFF READY")
        print("  build/review.json   one-file summary")
        print("  build/test.log      test evidence")
        print("  build/run.log       crawl output")
        print('  Tell the reviewer: "done"')
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
