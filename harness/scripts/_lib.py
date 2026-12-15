"""Shared by the harness scripts: read agent definitions, the budget and the ledger; estimate cost.

Run the scripts with the engine's Python, which has PyYAML: `engine/.venv/bin/python harness/scripts/<name>.py`.
"""
from __future__ import annotations

import json
from fnmatch import fnmatch
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
HARNESS = ROOT / "harness"
LEDGER = HARNESS / "runs" / "ledger.json"

# Paths any agent may write besides its own.
SHARED = ["harness/memory/lessons.md", "harness/runs/**"]


def agents() -> list[dict]:
    out = []
    for path in sorted((HARNESS / "subagents").glob("*.md")):
        text = path.read_text()
        _, header, body = text.split("---", 2)
        meta = yaml.safe_load(header)
        meta["brief"] = body.strip()
        meta["file"] = str(path.relative_to(ROOT))
        out.append(meta)
    return sorted(out, key=lambda a: (a["wave"], a["id"]))


def agent(agent_id: str) -> dict:
    for a in agents():
        if a["id"] == agent_id:
            return a
    raise SystemExit(f"No agent called {agent_id!r} in harness/subagents/")


def budget() -> dict:
    return yaml.safe_load((HARNESS / "budget.yaml").read_text())


def ledger() -> dict:
    return json.loads(LEDGER.read_text()) if LEDGER.exists() else {"runs": []}


def save_ledger(data: dict) -> None:
    LEDGER.write_text(json.dumps(data, indent=2) + "\n")


def per_call_usd(model: str, b: dict | None = None) -> float:
    b = b or budget()
    p, t = b["prices"][model], b["turn_model"]
    usd = (t["context_tokens"] * p["cache_read"] + t["new_input_tokens"] * p["cache_write"]
           + t["output_tokens"] * p["output"]) / 1_000_000
    return usd * b.get("calibration", 1.0)


def estimate_usd(model: str, tool_calls: int, b: dict | None = None) -> float:
    return round(per_call_usd(model, b) * tool_calls, 2)


def runs_for(agent_id: str, data: dict | None = None) -> list[dict]:
    return [r for r in (data or ledger())["runs"] if r["agent"] == agent_id]


def status_of(agent_id: str, data: dict | None = None) -> str:
    runs = runs_for(agent_id, data)
    return runs[-1]["status"] if runs else "planned"


def spent_usd(data: dict | None = None) -> float:
    return round(sum(r["est_usd"] for r in (data or ledger())["runs"]), 2)


def owned_by(path: str, a: dict) -> bool:
    return any(fnmatch(path, pattern) for pattern in a["owns"])


def shared(path: str) -> bool:
    return any(fnmatch(path, pattern) for pattern in SHARED)
