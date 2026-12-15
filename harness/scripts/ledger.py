"""Record what an agent run used, show spend against the cap, and check a wave fits before it starts.

    ledger.py start  <id>                       mark an agent as running
    ledger.py record <id> --transcript FILE --status done|partial|blocked|failed [--note ..]
                                                reads the run's real token use from its transcript (measured cost)
    ledger.py record <id> --tool-uses N --tokens N --duration-ms N --status ...
                                                when there is no transcript (cost estimated from tool calls)
    ledger.py show                              every run, totals, the cap
    ledger.py check <wave>                      exit 1 if the wave's budget would cross the cap
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

import _lib as lib


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def start(args) -> None:
    a, data = lib.agent(args.id), lib.ledger()
    data["runs"].append({"agent": a["id"], "model": args.model or a["model"], "wave": a["wave"], "status": "running",
                         "started": now(), "tool_uses": 0, "tokens": 0, "duration_ms": 0, "est_usd": 0.0})
    lib.save_ledger(data)


def record(args) -> None:
    a, data = lib.agent(args.id), lib.ledger()
    model = args.model or a["model"]
    run = next((r for r in reversed(data["runs"]) if r["agent"] == a["id"] and r["status"] == "running"), None)
    if run is None:
        run = {"agent": a["id"], "wave": a["wave"], "started": None}
        data["runs"].append(run)
    if args.transcript:
        seen = lib.usage_from_transcript(args.transcript)
        # A resumed agent appends to the same transcript: count only what is new since its last recorded run.
        earlier = [r for r in data["runs"] if r.get("transcript") == args.transcript and r is not run]
        for r in earlier:
            for kind in seen["usage"]:
                seen["usage"][kind] -= r.get("usage", {}).get(kind, 0)
            seen["tool_uses"] -= r.get("tool_uses", 0)
        run["transcript"] = args.transcript
        run.update({"tool_uses": seen["tool_uses"], "tokens": sum(seen["usage"].values()), "usage": seen["usage"],
                    "duration_ms": args.duration_ms or seen["duration_ms"], "measured": True,
                    "est_usd": lib.measured_usd(model, seen["usage"])})
        args.tool_uses = seen["tool_uses"]
    else:
        if args.tool_uses is None:
            raise SystemExit("Give --transcript, or --tool-uses.")
        run.update({"tool_uses": args.tool_uses, "tokens": args.tokens, "duration_ms": args.duration_ms,
                    "measured": False, "est_usd": lib.estimate_usd(model, args.tool_uses)})
    run.update({"model": model, "status": args.status, "finished": now(), "note": args.note or ""})
    lib.save_ledger(data)
    over = args.tool_uses - a["budget"]["tool_calls"]
    print(f"{a['id']}: {args.status}, {args.tool_uses} tool calls ({'+' if over > 0 else ''}{over} against budget), "
          f"{'measured' if run['measured'] else 'about'} ${run['est_usd']:.2f}")
    show(args)


def show(_args) -> None:
    b, data = lib.budget(), lib.ledger()
    spent, cap = lib.spent_usd(data), b["cap_usd"]
    planned = sum(lib.estimate_usd(a["model"], a["budget"]["tool_calls"], b) for a in lib.agents())
    print(f"{'agent':16}{'model':8}{'status':10}{'calls':>7}{'budget':>8}{'tokens':>11}{'min':>6}{'est $':>9}")
    for r in data["runs"]:
        a = lib.agent(r["agent"])
        print(f"{r['agent']:16}{r['model']:8}{r['status']:10}{r['tool_uses']:>7}{a['budget']['tool_calls']:>8}"
              f"{r['tokens']:>11,}{r['duration_ms'] / 60000:>6.0f}{r['est_usd']:>9.2f}")
    print(f"\nSpent about ${spent:.2f} of a ${cap} cap ({spent / cap:.0%}). The whole plan is budgeted at ${planned:.2f}.")
    if spent >= cap * b["warn_at"]:
        print(f"WARNING: past {b['warn_at']:.0%} of the cap.")


def check(args) -> None:
    b, data = lib.budget(), lib.ledger()
    wave = [a for a in lib.agents() if a["wave"] == args.wave and lib.status_of(a["id"], data) != "done"]
    need = sum(lib.estimate_usd(a["model"], a["budget"]["tool_calls"], b) for a in wave)
    spent, cap = lib.spent_usd(data), b["cap_usd"]
    ok = spent + need <= cap
    print(f"Wave {args.wave}: {len(wave)} agents budgeted at ${need:.2f}; spent ${spent:.2f}; cap ${cap}. "
          f"{'Fits.' if ok else 'DOES NOT FIT: ask before starting.'}")
    sys.exit(0 if ok else 1)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start"); s.add_argument("id"); s.add_argument("--model"); s.set_defaults(fn=start)
    r = sub.add_parser("record"); r.add_argument("id"); r.add_argument("--model")
    r.add_argument("--tool-uses", type=int); r.add_argument("--transcript"); r.add_argument("--tokens", type=int, default=0)
    r.add_argument("--duration-ms", type=int, default=0)
    r.add_argument("--status", choices=["done", "partial", "blocked", "failed"], required=True)
    r.add_argument("--note"); r.set_defaults(fn=record)
    sub.add_parser("show").set_defaults(fn=show)
    c = sub.add_parser("check"); c.add_argument("wave", type=int); c.set_defaults(fn=check)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
