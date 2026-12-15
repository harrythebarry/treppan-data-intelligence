"""Run the acceptance commands of every agent in a wave and say which pass.

    gate.py <wave> [--only <id>]

Commands run from the repo root, one after another (they share one database server). The result is written to
harness/runs/gate-wave<N>.json. Exit 1 if any command fails.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time

import _lib as lib


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("wave", type=int); p.add_argument("--only"); p.add_argument("--timeout", type=int, default=1800)
    args = p.parse_args()
    results, failed = [], 0
    for a in lib.agents():
        if a["wave"] != args.wave or (args.only and a["id"] != args.only):
            continue
        for command in a["acceptance"]:
            began = time.time()
            try:
                done = subprocess.run(command, shell=True, cwd=lib.ROOT, capture_output=True, text=True,
                                      timeout=args.timeout, executable="/bin/bash")
                code, tail = done.returncode, (done.stdout + done.stderr).strip().splitlines()[-6:]
            except subprocess.TimeoutExpired:
                code, tail = 124, [f"timed out after {args.timeout}s"]
            failed += code != 0
            results.append({"agent": a["id"], "command": command, "exit": code,
                            "seconds": round(time.time() - began), "tail": tail})
            print(f"{'PASS' if code == 0 else 'FAIL'}  {a['id']:15} {command}")
            if code != 0:
                print("      " + "\n      ".join(tail))
    out = lib.HARNESS / "runs" / f"gate-wave{args.wave}.json"
    if not args.only:
        out.write_text(json.dumps({"wave": args.wave, "passed": failed == 0, "results": results}, indent=2) + "\n")
    print(f"\nWave {args.wave}: {len(results) - failed} of {len(results)} checks pass.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
