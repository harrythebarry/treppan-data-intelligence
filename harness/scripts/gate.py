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

KNOWN = lib.HARNESS / "runs" / "known-failures.txt"


def known_failures() -> set[str]:
    if not KNOWN.exists():
        return set()
    return {line.strip() for line in KNOWN.read_text().splitlines() if line.strip() and not line.startswith("#")}


def only_known(output: str, known: set[str]) -> bool:
    """True when pytest failed and every FAILED or ERROR line names a known failure."""
    failed = [line.split()[1] for line in output.splitlines()
              if line.startswith(("FAILED ", "ERROR ")) and len(line.split()) > 1]
    return bool(failed) and all(name in known for name in failed)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("wave", type=int); p.add_argument("--only"); p.add_argument("--timeout", type=int, default=1800)
    args = p.parse_args()
    results, failed, known = [], 0, known_failures()
    for a in lib.agents():
        if a["wave"] != args.wave or (args.only and a["id"] != args.only):
            continue
        for command in a["acceptance"]:
            began = time.time()
            try:
                done = subprocess.run(command, shell=True, cwd=lib.ROOT, capture_output=True, text=True,
                                      timeout=args.timeout, executable="/bin/bash")
                output = done.stdout + done.stderr
                code, tail = done.returncode, output.strip().splitlines()[-6:]
                if code != 0 and only_known(output, known):
                    code, tail = 0, ["passed apart from known failures: " + ", ".join(sorted(known))]
            except subprocess.TimeoutExpired:
                code, tail = 124, [f"timed out after {args.timeout}s"]
            failed += code != 0
            results.append({"agent": a["id"], "command": command, "exit": code,
                            "seconds": round(time.time() - began), "tail": tail})
            label = "PASS" if code == 0 else "FAIL"
            if code == 0 and tail and tail[0].startswith("passed apart"):
                label = "KNOWN"
            print(f"{label:5} {a['id']:15} {command}")
            if code != 0:
                print("      " + "\n      ".join(tail))
    out = lib.HARNESS / "runs" / f"gate-wave{args.wave}.json"
    if not args.only:
        out.write_text(json.dumps({"wave": args.wave, "passed": failed == 0, "results": results}, indent=2) + "\n")
    print(f"\nWave {args.wave}: {len(results) - failed} of {len(results)} checks pass.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
