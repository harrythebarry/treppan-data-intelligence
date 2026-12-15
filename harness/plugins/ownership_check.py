"""Did the agents of a wave write only inside the paths they own?

    ownership_check.py <wave>

Looks at every file changed or added since the last commit (the orchestrator commits at each gate, so that is one
wave's work). A file is fine when an agent of that wave owns it or it is a shared path. Anything else is listed with
the agent that does own it, if any. Exit 1 when something is outside.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _lib as lib  # noqa: E402


def changed() -> list[str]:
    out = subprocess.run(["git", "status", "--porcelain", "-uall"], cwd=lib.ROOT, capture_output=True, text=True,
                         check=True).stdout
    return sorted({line[3:].split(" -> ")[-1].strip('"') for line in out.splitlines() if line.strip()})


def main() -> None:
    wave = int(sys.argv[1])
    everyone = lib.agents()
    mine = [a for a in everyone if a["wave"] == wave]
    by_agent: dict[str, int] = {a["id"]: 0 for a in mine}
    outside = []
    for path in changed():
        owner = next((a for a in mine if lib.owned_by(path, a)), None)
        if owner:
            by_agent[owner["id"]] += 1
        elif not lib.shared(path):
            other = next((a["id"] for a in everyone if lib.owned_by(path, a)), "nobody")
            outside.append((path, other))
    for agent_id, count in by_agent.items():
        print(f"{agent_id:16} {count} files")
    if outside:
        print(f"\n{len(outside)} files outside wave {wave}'s paths:")
        for path, other in outside:
            print(f"  {path}   (owned by {other})")
    sys.exit(1 if outside else 0)


if __name__ == "__main__":
    main()
