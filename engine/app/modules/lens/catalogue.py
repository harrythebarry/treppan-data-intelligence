"""The shipped lenses as the app shows them. Their rules are code (context/lenses/*.yaml, evaluated by app.lenses);
this says which KPI each is drawn on, the goal, who hears of it, and how each finding reads without a figure."""

from __future__ import annotations

import json
from collections.abc import Mapping

from sqlalchemy import text

OWNER, LEADS, FOLLOWERS, CFO = "The KPI’s owner", "Project leads", "Board followers", "CFO as fallback"
GROUPS = (OWNER, LEADS, FOLLOWERS, CFO)
SOURCE_LENS = "source_changes"

SHIPPED: dict[str, dict] = {
    "collections_watch": {
        "name": "Collections against plan", "kind": "plan", "kpi": "COLLECTIONS_VS_PLAN", "goal": {"op": "min", "value": 90},
        "rule": {"kind": "plan", "text": "Each month collected against plan, by project", "threshold": 90},
        "kpis": ["COLLECTIONS_VS_PLAN", "AR_OVERDUE_90"], "slice": "project", "groups": [OWNER, LEADS, CFO],
        "days": 7, "owner": "Receivables", "objective": "Every project collects at least 90% of the instalments due each month"},
    "liquidity_runway": {
        "name": "Liquidity runway", "kind": "threshold", "kpi": "FREE_CASH", "goal": {"op": "none"},
        "rule": {"kind": "threshold", "text": "Free cash against the net outflows due in the next 13 weeks"},
        "kpis": ["FREE_CASH", "SCHEDULED_PAYMENTS", "SCHEDULED_RECEIPTS"], "slice": "company", "groups": [OWNER, CFO],
        "days": 3, "owner": "Treasury", "objective": "Free cash covers the next 13 weeks of committed outflows"},
    "cash_opportunities": {
        "name": "Cash to put to work", "kind": "opportunity", "kpi": "FREE_CASH", "goal": {"op": "none"},
        "rule": {"kind": "opportunity", "text": "Free cash above the coming need, and VAT refunds held up"},
        "kpis": ["FREE_CASH", "VAT_BLOCKED"], "slice": "company", "groups": [OWNER, CFO],
        "days": 30, "owner": "Treasury", "objective": "Find cash the group can put to work or release"},
    "restatements": {
        "name": "Restated closed months", "kind": "restatement", "kpi": "REVENUE", "goal": {"op": "none"},
        "rule": {"kind": "restatement", "text": "Closed months compared from load to load"},
        "kpis": ["REVENUE", "COST_OF_SALES", "OPERATING_COST", "CASH_RECEIPTS", "CASH_PAYMENTS"], "slice": "company",
        "groups": [OWNER, CFO], "days": 0, "owner": "Financial control",
        "objective": "A closed month’s figures do not change between loads"},
    SOURCE_LENS: {
        "name": "Source changes", "kind": "quality", "kpi": "AR_OPEN", "goal": {"op": "none"},
        "rule": {"kind": "quality", "text": "New values and columns in the extracts"},
        "kpis": ["AR_OPEN", "AP_OPEN"], "slice": "account", "groups": [OWNER, CFO], "days": 3, "owner": "Receivables",
        "objective": "Every new value or column in a source is explained"},
}

# How a shipped check reads, the KPI it is drawn on, and (unit word, line) when its value is not that KPI's own.
CHECKS: dict[str, dict] = {
    "monthly_collections_below_plan": {"kpi": "COLLECTIONS_VS_PLAN", "words": "{slice} collections below plan",
                                       "objective": 90},
    "severe_arrears_rising": {"kpi": "AR_OVERDUE_90", "words": "{slice} long-overdue arrears rising",
                              "measure": "% of overdue receivables"},
    "runway": {"kpi": "FREE_CASH", "words": "{slice} free cash short of the coming outflows",
               "measure": "times the net outflows due", "objective": 1.25},
    "runway_shrinking": {"kpi": "FREE_CASH", "words": "{slice} cash cover shrinking",
                         "measure": "times the net outflows due"},
    "idle_free_cash": {"kpi": "FREE_CASH", "words": "{slice} free cash above the coming need",
                       "measure": "AED above the need"},
    "blocked_vat_refunds": {"kpi": "VAT_BLOCKED", "words": "{slice} VAT refunds held up"},
    "closed_month_changed": {"kpi": None, "words": "{slice} {measure} changed for a closed month"},
}


def ensure_shipped(conn, model) -> None:
    """One row per shipped lens, made the first time anyone looks. What people changed since is kept."""
    known = {lens["id"] for lens in model.data.get("lenses", [])} | {SOURCE_LENS}
    missing = known - set(conn.execute(text("SELECT id FROM di.lens_lenses WHERE origin='shipped'")).scalars())
    for lens in model.data.get("lenses", []):
        SHIPPED.setdefault(lens["id"], described(model, lens))
    for lens_id in sorted(missing):
        s = SHIPPED[lens_id]
        conn.execute(text("""INSERT INTO di.lens_lenses(id,origin,name,objective,kind,kpi,goal,watches,rule,slice,audience,
                                escalate_after_days,owner,status,created_by)
                             VALUES(:id,'shipped',:name,:objective,:kind,:kpi,CAST(:goal AS jsonb),CAST(:watches AS jsonb),
                                CAST(:rule AS jsonb),:slice,CAST(:audience AS jsonb),:days,:owner,'active','system:lens')
                             ON CONFLICT(id) DO NOTHING"""),
                     {**{k: s[k] for k in ("name", "objective", "kind", "kpi", "slice", "days", "owner")}, "id": lens_id,
                      "goal": json.dumps(s["goal"]), "rule": json.dumps(s["rule"]),
                      "watches": json.dumps({"boards": [], "kpis": s["kpis"], "tables": []}),
                      "audience": json.dumps({"groups": s["groups"], "people": []})})


def described(model, lens: Mapping) -> dict:
    """A shipped lens added to the registry later, before anyone wrote how it reads."""
    from app.lenses import check_measures
    from app.modules.lens.words import plain

    kpis = list(dict.fromkeys(m for c in lens["checks"] for m in check_measures(model, lens, c)))
    return {"name": plain(lens["title"]), "kind": "opportunity" if lens["polarity"] == "opportunity" else "threshold",
            "kpi": kpis[0], "goal": {"op": "none"}, "rule": {"kind": "threshold", "text": lens["objective"]}, "kpis": kpis,
            "slice": "project" if "project" in (lens.get("layers") or []) else "company", "groups": [OWNER, CFO], "days": 7,
            "owner": lens["owner"], "objective": lens["objective"].rstrip(".")}
