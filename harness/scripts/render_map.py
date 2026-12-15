"""Draw harness/map.html: the agents by wave, who needs whose output, the model each runs on, and cost so far.

    render_map.py

Reads harness/subagents/*.md, harness/budget.yaml and harness/runs/ledger.json. The page is one file with no data
loaded from elsewhere, so it opens from disk and can be published as it is.
"""
from __future__ import annotations

import json
from datetime import datetime
from html import escape as e

import _lib as lib

WAVES = {1: "Foundations", 2: "Figures and finance screens", 3: "The four modules", 4: "Proof and handover"}
STATUS = {"planned": ("○", "Planned", "st-idle"), "running": ("◐", "Running", "st-run"), "done": ("✓", "Done", "st-good"),
          "partial": ("◑", "Partial", "st-warn"), "blocked": ("✕", "Blocked", "st-crit"),
          "failed": ("✕", "Failed", "st-crit")}
COL_W, COL_GAP, BOX_H, BOX_GAP, LEFT, TOP = 232, 64, 78, 16, 24, 58
PARTS = [("System prompt", "system-prompt.md"), ("Guardrails", "guardrails.md"), ("Memory", "memory/"),
         ("Tool guidance", "tool-guidance.md"), ("Subagent", "subagents/<id>.md"), ("Skills", "skills/"),
         ("Scripts", "scripts/"), ("Plugins", "plugins/")]


def money(x: float) -> str:
    return f"${x:,.2f}"


def build() -> str:
    b, data, agents = lib.budget(), lib.ledger(), lib.agents()
    rows = []
    for a in agents:
        runs = lib.runs_for(a["id"], data)
        rows.append({**a, "status": lib.status_of(a["id"], data),
                     "plan_usd": lib.estimate_usd(a["model"], a["budget"]["tool_calls"], b),
                     "calls": sum(r["tool_uses"] for r in runs), "tokens": sum(r["tokens"] for r in runs),
                     "minutes": round(sum(r["duration_ms"] for r in runs) / 60000),
                     "spent": round(sum(r["est_usd"] for r in runs), 2), "runs": len(runs)})
    by_id = {r["id"]: r for r in rows}
    waves = sorted({r["wave"] for r in rows})
    cols = {w: [r for r in rows if r["wave"] == w] for w in waves}
    tallest = max(len(c) for c in cols.values())
    inner_h = tallest * BOX_H + (tallest - 1) * BOX_GAP
    width = LEFT * 2 + len(waves) * COL_W + (len(waves) - 1) * COL_GAP
    height = TOP + inner_h + 46

    pos = {}
    for i, w in enumerate(waves):
        col_h = len(cols[w]) * BOX_H + (len(cols[w]) - 1) * BOX_GAP
        y0 = TOP + (inner_h - col_h) / 2
        for j, r in enumerate(cols[w]):
            pos[r["id"]] = (LEFT + i * (COL_W + COL_GAP), y0 + j * (BOX_H + BOX_GAP))

    svg = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="Fifteen build agents in four waves. '
           f'Arrows show which agent needs another agent\'s output before it starts.">',
           '<defs><marker id="arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" '
           'orient="auto-start-reverse"><path d="M0 0 L8 4 L0 8 z" class="arrowhead"/></marker></defs>']
    for i, w in enumerate(waves):
        x = LEFT + i * (COL_W + COL_GAP)
        plan = sum(r["plan_usd"] for r in cols[w])
        svg.append(f'<text x="{x}" y="22" class="wave-no">WAVE {w}</text>'
                   f'<text x="{x}" y="40" class="wave-name">{e(WAVES.get(w, ""))}</text>'
                   f'<text x="{x + COL_W}" y="40" class="wave-cost" text-anchor="end">{money(plan)}</text>')
        if i:
            gx = x - COL_GAP / 2
            svg.append(f'<text x="{gx}" y="{height - 10}" class="gate" text-anchor="middle">gate {w - 1}</text>')
    # Edges first, so boxes sit on top.
    for r in rows:
        if not r["depends_on"]:
            continue
        x2, y2 = pos[r["id"]]
        prev = [p["id"] for p in cols.get(r["wave"] - 1, [])]
        if len(prev) > 2 and set(prev) <= set(r["depends_on"]):
            bus = x2 - COL_GAP / 2
            ys = [pos[p][1] + BOX_H / 2 for p in prev]
            svg.append(f'<path class="edge" d="M{bus} {min(ys)} V{max(ys)}"/>')
            for p in prev:
                px, py = pos[p]
                svg.append(f'<path class="edge" d="M{px + COL_W} {py + BOX_H / 2} H{bus}"/>')
            svg.append(f'<path class="edge" marker-end="url(#arrow)" d="M{bus} {y2 + BOX_H / 2} H{x2 - 2}"/>')
            continue
        for k, d in enumerate(r["depends_on"]):
            x1, y1 = pos[d]
            sx, sy = x1 + COL_W, y1 + BOX_H / 2
            ty = y2 + BOX_H / 2 + (k - (len(r["depends_on"]) - 1) / 2) * 9
            mid = (sx + x2) / 2
            svg.append(f'<path class="edge" marker-end="url(#arrow)" '
                       f'd="M{sx} {sy} C{mid} {sy} {mid} {ty} {x2 - 2} {ty}"/>')
    for r in rows:
        x, y = pos[r["id"]]
        icon, label, cls = STATUS[r["status"]]
        share = min(r["calls"] / r["budget"]["tool_calls"], 1) if r["calls"] else 0
        track = COL_W - 28
        over = r["calls"] > r["budget"]["tool_calls"]
        used = f'{r["calls"]} of {r["budget"]["tool_calls"]} calls' if r["calls"] else f'{r["budget"]["tool_calls"]} calls'
        cost = money(r["spent"]) if r["calls"] else money(r["plan_usd"])
        svg.append(
            f'<g class="agent {r["model"]}" data-id="{e(r["id"])}" tabindex="0" role="button" '
            f'aria-label="{e(r["title"])}, {r["model"]}, {label}">'
            f'<title>{e(r["title"])}: {r["model"].title()}, {label.lower()}, {used}, {cost}</title>'
            f'<rect class="box" x="{x}" y="{y}" width="{COL_W}" height="{BOX_H}" rx="6"/>'
            f'<rect class="model-bar" x="{x}" y="{y}" width="5" height="{BOX_H}" rx="2"/>'
            f'<text x="{x + 16}" y="{y + 21}" class="a-title">{e(r["title"] if len(r["title"]) <= 30 else r["title"][:29] + "…")}</text>'
            f'<text x="{x + 16}" y="{y + 38}" class="a-id">{e(r["id"])}</text>'
            f'<text x="{x + COL_W - 12}" y="{y + 38}" class="a-status {cls}" text-anchor="end">{icon} {label}</text>'
            f'<rect class="track" x="{x + 16}" y="{y + 48}" width="{track}" height="4" rx="2"/>'
            + (f'<rect class="fill {"over" if over else ""}" x="{x + 16}" y="{y + 48}" width="{max(track * share, 3):.1f}" height="4" rx="2"/>' if share else "")
            + f'<text x="{x + 16}" y="{y + 68}" class="a-meta">{r["model"].title()} · {used}</text>'
            f'<text x="{x + COL_W - 12}" y="{y + 68}" class="a-meta" text-anchor="end">{cost}{"" if r["calls"] else " budget"}</text>'
            '</g>')
    svg.append("</svg>")

    # How one agent run works.
    loop = ['<svg viewBox="0 0 1160 262" role="img" aria-label="An agent reads the eight harness parts, works inside '
            'its own paths and reports. The orchestrator records cost, runs the gate and writes lessons back into '
            'the harness.">',
            '<defs><marker id="arrow2" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" '
            'orient="auto-start-reverse"><path d="M0 0 L8 4 L0 8 z" class="arrowhead"/></marker></defs>',
            '<text x="20" y="20" class="wave-no">THE HARNESS: EIGHT PARTS, ALL FILES</text>',
            '<rect class="group" x="12" y="26" width="350" height="184" rx="8"/>']
    for i, (name, path) in enumerate(PARTS):
        x, y = 20 + (i % 2) * 172, 32 + (i // 2) * 44
        loop.append(f'<rect class="box" x="{x}" y="{y}" width="162" height="36" rx="5"/>'
                    f'<text x="{x + 10}" y="{y + 15}" class="a-title small">{e(name)}</text>'
                    f'<text x="{x + 10}" y="{y + 29}" class="a-id">{e(path)}</text>')
    loop += [
        '<path class="edge" marker-end="url(#arrow2)" d="M362 116 H452"/>',
        '<text x="407" y="108" class="edge-label" text-anchor="middle">read at start</text>',
        '<rect class="box strong" x="454" y="76" width="176" height="80" rx="6"/>',
        '<text x="542" y="104" class="a-title" text-anchor="middle">Agent</text>',
        '<text x="542" y="122" class="a-id" text-anchor="middle">Opus or Sonnet</text>',
        '<text x="542" y="140" class="a-id" text-anchor="middle">inside its own paths</text>',
        '<path class="edge" marker-end="url(#arrow2)" d="M630 116 H726"/>',
        '<text x="678" y="108" class="edge-label" text-anchor="middle">report</text>',
        '<rect class="box strong" x="728" y="76" width="176" height="80" rx="6"/>',
        '<text x="816" y="104" class="a-title" text-anchor="middle">Orchestrator</text>',
        '<text x="816" y="122" class="a-id" text-anchor="middle">records, checks,</text>',
        '<text x="816" y="140" class="a-id" text-anchor="middle">commits the wave</text>']
    for i, (name, sub) in enumerate([("Ledger", "calls, tokens, cost"), ("Gate", "acceptance commands"),
                                     ("Ownership check", "who wrote where")]):
        y = 32 + i * 60
        loop.append(f'<path class="edge" marker-end="url(#arrow2)" d="M904 116 C940 116 940 {y + 22} 976 {y + 22}"/>'
                    f'<rect class="box" x="978" y="{y}" width="162" height="44" rx="5"/>'
                    f'<text x="988" y="{y + 18}" class="a-title small">{name}</text>'
                    f'<text x="988" y="{y + 33}" class="a-id">{sub}</text>')
    loop += ['<path class="edge feedback" marker-end="url(#arrow2)" d="M816 156 V238 H187 V212"/>',
             '<text x="500" y="230" class="edge-label" text-anchor="middle">lessons and new rules go back into '
             'memory, guardrails and skills before the next wave</text>', "</svg>"]

    spent, cap = lib.spent_usd(data), b["cap_usd"]
    planned = round(sum(r["plan_usd"] for r in rows), 2)
    done = sum(r["status"] == "done" for r in rows)
    by_model = {m: (sum(r["model"] == m for r in rows), round(sum(r["plan_usd"] for r in rows if r["model"] == m), 2),
                    round(sum(r["spent"] for r in rows if r["model"] == m), 2)) for m in ("opus", "sonnet")}
    wave_rows = []
    biggest = max(sum(r["plan_usd"] for r in cols[w]) for w in waves)
    for w in waves:
        plan = sum(r["plan_usd"] for r in cols[w]); used = sum(r["spent"] for r in cols[w])
        wave_rows.append(
            f'<div class="wrow" title="Wave {w}: {money(used)} spent of {money(plan)} budgeted">'
            f'<span class="wlabel">Wave {w} <em>{e(WAVES.get(w, ""))}</em></span>'
            f'<span class="wbar"><span class="wtrack" style="width:{plan / biggest * 100:.1f}%">'
            f'<span class="wfill" style="width:{min(used / plan, 1) * 100:.1f}%"></span></span></span>'
            f'<span class="wnum">{money(used)} <em>of {money(plan)}</em></span></div>')
    table = []
    for r in rows:
        icon, label, cls = STATUS[r["status"]]
        table.append(
            f'<tr><td><button class="pick" data-id="{e(r["id"])}">{e(r["title"])}</button><span class="mono">{e(r["id"])}</span></td>'
            f'<td>{r["wave"]}</td><td><span class="chip {r["model"]}"></span>{r["model"].title()}</td>'
            f'<td class="{cls}">{icon} {label}</td><td class="n">{r["budget"]["tool_calls"]}</td>'
            f'<td class="n">{money(r["plan_usd"])}</td><td class="n">{r["calls"] or "–"}</td>'
            f'<td class="n">{format(r["tokens"], ",") if r["tokens"] else "–"}</td>'
            f'<td class="n">{r["minutes"] or "–"}</td><td class="n">{money(r["spent"]) if r["calls"] else "–"}</td></tr>')
    detail = {r["id"]: {"title": r["title"], "model": r["model"].title(), "wave": r["wave"], "file": r["file"],
                        "needs": [by_id[d]["title"] for d in r["depends_on"]], "owns": r["owns"],
                        "acceptance": r["acceptance"], "status": STATUS[r["status"]][1],
                        "budget": f'{r["budget"]["tool_calls"]} tool calls, {money(r["plan_usd"])}',
                        "used": (f'{r["calls"]} tool calls, {r["tokens"]:,} tokens, {r["minutes"]} min, about '
                                 f'{money(r["spent"])}') if r["calls"] else "Not run yet",
                        "notes": [x.get("note", "") for x in lib.runs_for(r["id"], data) if x.get("note")]}
              for r in rows}
    t, p = b["turn_model"], b["prices"]
    pct = spent / cap if cap else 0
    meter_cls = "crit" if pct >= 1 else "warn" if pct >= b["warn_at"] else "ok"
    return PAGE.format(
        svg="".join(svg), loop="".join(loop), planned=money(planned), spent=money(spent), cap=money(cap),
        pct=f"{pct:.0%}", pct_w=f"{min(pct, 1) * 100:.1f}", meter_cls=meter_cls, done=done, total=len(rows),
        opus_n=by_model["opus"][0], opus_plan=money(by_model["opus"][1]), opus_spent=money(by_model["opus"][2]),
        sonnet_n=by_model["sonnet"][0], sonnet_plan=money(by_model["sonnet"][1]),
        sonnet_spent=money(by_model["sonnet"][2]),
        opus_w=f'{by_model["opus"][1] / planned * 100:.1f}', sonnet_w=f'{by_model["sonnet"][1] / planned * 100:.1f}',
        waves="".join(wave_rows), table="".join(table), detail=json.dumps(detail).replace("</", "<\\/"),
        first=rows[0]["id"], when=datetime.now().strftime("%d %b %Y, %H:%M"),
        opus_call=f'{lib.per_call_usd("opus", b):.4f}', sonnet_call=f'{lib.per_call_usd("sonnet", b):.4f}',
        ctx=f'{t["context_tokens"]:,}', new=f'{t["new_input_tokens"]:,}', out=f'{t["output_tokens"]:,}',
        prices_as_of=e(str(b["prices_as_of"])), calibration=b.get("calibration", 1.0),
        o_in=p["opus"]["input"], o_out=p["opus"]["output"], s_in=p["sonnet"]["input"], s_out=p["sonnet"]["output"])


PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Treppan Data Intelligence build map</title>
<meta name="claude:search" content="A map of the fifteen AI agents that build the Treppan Data Intelligence repository, drawn in four waves with arrows for which agent needs another's output. It shows the model each agent runs on, its budget, what it has used and an estimated cost against a spending cap. Select an agent to see the files it owns and the checks it must pass. Also called an agent harness map or build cost dashboard.">
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500;600&display=swap" rel="stylesheet">
<style>
/* Layout: summary first (cost), then the wave map, then one agent's detail, then the table. */
:root {{
  --page:#f5f6f8; --surface:#ffffff; --ink:#171a1f; --muted:#5d6470; --line:#dde1e7; --track:#e9ecf0;
  --opus:#257de0; --sonnet:#f47230; --good:#006c10; --warn:#8a5a00; --crit:#b3262a; --warn-fill:#fbb315; --crit-fill:#dc3c3d;
  --sans:"IBM Plex Sans",system-ui,-apple-system,"Segoe UI",sans-serif; --mono:"IBM Plex Mono",ui-monospace,Menlo,monospace;
}}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
  --page:#0e1013; --surface:#181b20; --ink:#eceef1; --muted:#9aa1ab; --line:#2d323a; --track:#2a2f36;
  --opus:#338ced; --sonnet:#e76624; --good:#53c556; --warn:#fbb315; --crit:#eb6263; color-scheme:dark; }} }}
:root[data-theme="dark"] {{
  --page:#0e1013; --surface:#181b20; --ink:#eceef1; --muted:#9aa1ab; --line:#2d323a; --track:#2a2f36;
  --opus:#338ced; --sonnet:#e76624; --good:#53c556; --warn:#fbb315; --crit:#eb6263; color-scheme:dark; }}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--page); color:var(--ink); font:15px/1.5 var(--sans); }}
main {{ max-width:1240px; margin:0 auto; padding:28px 20px 56px; display:flex; flex-direction:column; gap:28px; }}
h1 {{ font-size:26px; font-weight:600; margin:0; text-wrap:balance; letter-spacing:-0.01em; }}
h2 {{ font-size:17px; font-weight:600; margin:0 0 4px; }}
p {{ margin:0; max-width:70ch; color:var(--muted); }}
em {{ font-style:normal; color:var(--muted); }}
.mono, code {{ font-family:var(--mono); font-size:12.5px; }}
section, figure {{ margin:0; background:var(--surface); border:1px solid var(--line); border-radius:8px; padding:20px; }}
.scroll {{ overflow-x:auto; }}
figcaption {{ color:var(--muted); font-size:13.5px; margin-top:10px; max-width:90ch; }}
.tiles {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:16px; margin-top:14px; }}
.tile {{ border:1px solid var(--line); border-radius:6px; padding:14px 16px; }}
.tile b {{ display:block; font-size:24px; font-weight:600; font-variant-numeric:tabular-nums; }}
.tile span {{ color:var(--muted); font-size:13px; }}
.meter {{ height:8px; border-radius:4px; background:var(--track); margin-top:8px; overflow:hidden; }}
.meter i {{ display:block; height:100%; border-radius:4px; background:var(--ink); min-width:2px; }}
.meter.warn i {{ background:var(--warn-fill); }} .meter.crit i {{ background:var(--crit-fill); }}
.split {{ display:flex; gap:2px; height:8px; margin-top:8px; }}
.split i {{ display:block; border-radius:4px; }} .split .opus, .chip.opus {{ background:var(--opus); }} .split .sonnet, .chip.sonnet {{ background:var(--sonnet); }}
.chip {{ display:inline-block; width:10px; height:10px; border-radius:2px; margin-right:6px; }}
.legend {{ display:flex; flex-wrap:wrap; gap:6px 18px; font-size:13px; color:var(--muted); margin-top:8px; }}
.wrow {{ display:grid; grid-template-columns:minmax(150px,260px) 1fr minmax(140px,auto); gap:14px; align-items:center; padding:7px 0; border-top:1px solid var(--line); font-size:14px; }}
.wrow:first-child {{ border-top:0; }}
.wtrack {{ display:block; height:10px; background:var(--track); border-radius:4px; overflow:hidden; }}
.wfill {{ display:block; height:100%; background:var(--ink); border-radius:4px; }}
.wnum {{ text-align:right; font-variant-numeric:tabular-nums; }}
svg {{ display:block; width:100%; height:auto; min-width:900px; font-family:var(--sans); }}
.wave-no {{ font:500 11px var(--mono); fill:var(--muted); letter-spacing:0.08em; }}
.wave-name {{ font-size:14px; font-weight:600; fill:var(--ink); }}
.wave-cost, .gate, .a-meta, .a-id {{ font:11.5px var(--mono); fill:var(--muted); }}
.box {{ fill:var(--surface); stroke:var(--line); stroke-width:1.2; }}
.box.strong {{ stroke:var(--ink); }} .group {{ fill:none; stroke:var(--line); stroke-dasharray:3 4; }}
.agent {{ cursor:pointer; outline:none; }}
.agent:hover .box, .agent:focus-visible .box, .agent.on .box {{ stroke:var(--ink); stroke-width:1.8; }}
.agent.opus .model-bar {{ fill:var(--opus); }} .agent.sonnet .model-bar {{ fill:var(--sonnet); }}
.a-title {{ font-size:13px; font-weight:600; fill:var(--ink); }} .a-title.small {{ font-size:12.5px; }}
.a-status {{ font-size:11.5px; font-weight:500; }}
.st-idle {{ fill:var(--muted); color:var(--muted); }} .st-run {{ fill:var(--ink); color:var(--ink); }}
.st-good {{ fill:var(--good); color:var(--good); }} .st-warn {{ fill:var(--warn); color:var(--warn); }} .st-crit {{ fill:var(--crit); color:var(--crit); }}
.track {{ fill:var(--track); }} .fill {{ fill:var(--ink); }} .fill.over {{ fill:var(--crit-fill); }}
.edge {{ fill:none; stroke:var(--muted); stroke-width:1.1; opacity:0.75; }} .edge.feedback {{ stroke-dasharray:5 4; }}
.arrowhead {{ fill:var(--muted); }} .edge-label {{ font-size:12px; fill:var(--muted); }}
#detail {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:18px 28px; }}
#detail h3 {{ font-size:12px; font-weight:500; margin:0 0 4px; color:var(--muted); text-transform:uppercase; letter-spacing:0.06em; font-family:var(--mono); }}
#detail ul {{ margin:0; padding-left:18px; }} #detail li {{ overflow-wrap:anywhere; }}
#detail .head {{ grid-column:1/-1; }}
table {{ border-collapse:collapse; width:100%; font-size:14px; min-width:860px; }}
th, td {{ text-align:left; padding:8px 10px; border-top:1px solid var(--line); vertical-align:top; }}
th {{ font-weight:500; color:var(--muted); font-size:12.5px; border-top:0; }}
td.n, th.n {{ text-align:right; font-variant-numeric:tabular-nums; }}
td .mono {{ display:block; color:var(--muted); }}
.pick {{ font:inherit; font-weight:500; color:var(--ink); background:none; border:0; padding:0; cursor:pointer; text-align:left; text-decoration:underline; text-decoration-color:var(--line); text-underline-offset:3px; }}
.pick:hover {{ text-decoration-color:var(--ink); }}
:focus-visible {{ outline:2px solid var(--opus); outline-offset:2px; }}
.note {{ font-size:13.5px; }}
@media (max-width:560px) {{ .wrow {{ grid-template-columns:1fr; gap:4px; }} .wnum {{ text-align:left; }} }}
</style>
</head>
<body>
<main>
<header>
  <h1>Treppan Data Intelligence build map</h1>
  <p>Fifteen agents build the repository in four waves. Each is defined by files in <code>harness/</code>. Drawn {when} from the definitions and the run ledger.</p>
</header>

<section aria-labelledby="cost-h">
  <h2 id="cost-h">Cost</h2>
  <p>Spend is measured from each finished agent's transcript: the tokens it read, wrote and cached, at list prices. Budgets are estimates made before the run. Neither is a bill.</p>
  <div class="tiles">
    <div class="tile"><span>Spent so far, of a {cap} cap</span><b>{spent}</b><div class="meter {meter_cls}"><i style="width:{pct_w}%"></i></div><span>{pct} of the cap</span></div>
    <div class="tile"><span>Budget for the whole plan</span><b>{planned}</b>
      <div class="split" title="Opus {opus_plan}, Sonnet {sonnet_plan}"><i class="opus" style="width:{opus_w}%"></i><i class="sonnet" style="width:{sonnet_w}%"></i></div>
      <div class="legend"><span><span class="chip opus"></span>Opus, {opus_n} agents, {opus_plan}</span><span><span class="chip sonnet"></span>Sonnet, {sonnet_n} agents, {sonnet_plan}</span></div></div>
    <div class="tile"><span>Agents finished</span><b>{done} of {total}</b><span>Opus spent {opus_spent} · Sonnet spent {sonnet_spent}</span></div>
  </div>
  <div style="margin-top:18px">{waves}</div>
</section>

<figure>
  <h2>Agents by wave</h2>
  <div class="scroll">{svg}</div>
  <figcaption>An arrow means the agent on the right starts only after the one on the left has passed its gate. Where every agent of a wave feeds the next, the lines join into one. The coloured edge is the model: blue for Opus, orange for Sonnet. The thin bar is tool calls used against budget. Select an agent for its details.</figcaption>
</figure>

<section aria-live="polite" aria-labelledby="d-title"><div id="detail"></div></section>

<figure>
  <h2>How one agent runs</h2>
  <div class="scroll">{loop}</div>
  <figcaption>The eight parts follow Google Research's Harness². The model is not changed between waves; the files it reads are.</figcaption>
</figure>

<section>
  <h2>Every agent</h2>
  <div class="scroll"><table>
    <thead><tr><th>Agent</th><th>Wave</th><th>Model</th><th>Status</th><th class="n">Budget, calls</th><th class="n">Budget</th><th class="n">Calls used</th><th class="n">Tokens used</th><th class="n">Minutes</th><th class="n">Cost</th></tr></thead>
    <tbody>{table}</tbody>
  </table></div>
</section>

<section>
  <h2>How cost is worked out</h2>
  <p class="note">Spent: every reply in an agent's transcript carries its token use (input, output, read from cache, written to cache); those are summed and priced. Budget: one tool call is taken to read {ctx} tokens from the cache, write {new} new tokens to it and produce {out} tokens of output. At list prices of {prices_as_of} (Opus ${o_in} in and ${o_out} out per million tokens; Sonnet ${s_in} and ${s_out}) that is ${opus_call} a call on Opus and ${sonnet_call} on Sonnet. Calibration factor: {calibration}. The orchestrating session is not counted. A wave does not start if its budget would take spend past the cap.</p>
</section>
</main>
<script>
const AGENTS = {detail};
const esc = s => String(s).replace(/[&<>"]/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}}[c]));
const list = xs => xs.length ? "<ul>" + xs.map(x => "<li>" + esc(x) + "</li>").join("") + "</ul>" : "<p>Nothing</p>";
const code = xs => "<ul>" + xs.map(x => "<li><code>" + esc(x) + "</code></li>").join("") + "</ul>";
function show(id) {{
  const a = AGENTS[id]; if (!a) return;
  document.querySelectorAll(".agent").forEach(g => g.classList.toggle("on", g.dataset.id === id));
  document.getElementById("detail").innerHTML =
    '<div class="head"><h2 id="d-title">' + esc(a.title) + '</h2><p>Wave ' + a.wave + ' · ' + esc(a.model) + ' · ' + esc(a.status) +
    ' · defined in <code>' + esc(a.file) + '</code></p></div>' +
    '<div><h3>Budget</h3><p>' + esc(a.budget) + '</p><h3 style="margin-top:12px">Used</h3><p>' + esc(a.used) + '</p>' +
    (a.notes.length ? '<h3 style="margin-top:12px">Notes</h3>' + list(a.notes) : '') + '</div>' +
    '<div><h3>Needs first</h3>' + list(a.needs) + '</div>' +
    '<div><h3>Paths it may write</h3>' + code(a.owns) + '</div>' +
    '<div><h3>Must pass</h3>' + code(a.acceptance) + '</div>';
}}
document.querySelectorAll(".agent, .pick").forEach(el => {{
  el.addEventListener("click", () => show(el.dataset.id));
  el.addEventListener("keydown", ev => {{ if (ev.key === "Enter" || ev.key === " ") {{ ev.preventDefault(); show(el.dataset.id); }} }});
}});
show("{first}");
</script>
</body>
</html>
"""

if __name__ == "__main__":
    out = lib.HARNESS / "map.html"
    out.write_text(build())
    print(f"Wrote {out.relative_to(lib.ROOT)}")
