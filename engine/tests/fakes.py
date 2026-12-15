"""Explicit test double for exercising control flow; never imported by application code."""

import hashlib
import re
from decimal import Decimal, InvalidOperation

from app.claims import ClaimPlan
from app.contracts import (
    AnalysisPlan,
    ChartChoice,
    DashboardDraft,
    Narrative,
    PlannedRequest,
    QueryCandidate,
    RouteDecision,
)
from app.dashboards import DashboardSpec

EXPLORATORY_SQL = (
    "SELECT unit, customer, SUM(open_aed) AS outstanding_aed FROM analytics.v_receivables "
    "WHERE project_name = :project AND days_overdue > 60 AND open_aed > 0 "
    "GROUP BY unit, customer ORDER BY outstanding_aed DESC LIMIT 50")
# Known questions and the KPI requests a good planner returns for them.
PLANS = [
    ("worry", [{"measures": ["CASH_EXPOSURE"], "group_by": ["project"], "sort": "value_desc"}]),
    ("losing money", [{"measures": ["NET_RESULT"], "group_by": ["business"],
                       "sort": "value_asc", "period": "this_quarter"}]),
    ("sales", [{"measures": ["SALES_VALUE", "UNITS_SOLD"], "group_by": ["month"],
                "period": "last_12_months", "chart": "table"}]),
    ("ageing", [{"measures": ["AR_OPEN"], "group_by": ["project", "ageing_bucket"]}]),
    ("collections", [{"measures": ["COLLECTIONS_PLAN", "COLLECTIONS_ACTUAL",
                                   "COLLECTIONS_VS_PLAN"], "group_by": ["month"],
                      "period": "last_12_months"}]),
    ("invalid", [{"measures": ["CASH_BALANCE"], "group_by": ["vendor"]}]),
    ("unmappable", [{"measures": ["NOT_A_MEASURE"]}]),
    ("receivables", [{"measures": ["AR_OPEN"]}]),
]
TT = [{"dimension": "project", "values": ["Treppan Tower"]}]
# Known claims and the assertions a good claim planner returns for them.
CLAIMS = [
    ("october instalments", [{"kind": "level", "measure": "COLLECTIONS_VS_PLAN", "filters": TT,
                              "period": "2026-10", "operator": "ge", "threshold": 90}]),
    ("only hospitality", [
        {"kind": "level", "measure": "NET_RESULT", "period": "2026-Q4", "operator": "lt",
         "threshold": 0, "filters": [{"dimension": "business", "values": ["Hospitality"]}]},
        {"kind": "rank", "measure": "NET_RESULT", "period": "2026-Q4", "dimension": "business",
         "member": "Hospitality", "position": "bottom"}]),
    ("because of treppan tower", [
        {"kind": "change", "measure": "COLLECTIONS_VS_PLAN", "period": "2026-10",
         "compare_to": "previous_period", "direction": "down"},
        {"kind": "cause", "measure": "COLLECTIONS_VS_PLAN", "period": "2026-10",
         "compare_to": "previous_period", "direction": "down", "dimension": "project",
         "member": "Treppan Tower"}]),
    ("payments", [{"kind": "cause", "measure": "NET_CASH_MOVEMENT", "period": "2026-10",
                   "compare_to": "previous_period", "other_measure": "CASH_PAYMENTS",
                   "driver_direction": "up"}]),
    ("why did revenue", [{"kind": "cause", "measure": "REVENUE", "period": "2026-10",
                          "compare_to": "previous_period"}]),
    ("vendor", [{"kind": "rank", "measure": "CASH_BALANCE", "dimension": "vendor",
                 "member": "Anyone"}]),
]


def first_token(evidence, numeric=True):
    for dataset in evidence:
        for row in dataset["rows"]:
            for cell in row.values():
                value = cell["value"]
                try:
                    Decimal(str(value))
                    is_number = not isinstance(value, bool) and value is not None
                except (InvalidOperation, ValueError):
                    is_number = False
                if is_number == numeric and value is not None:
                    return cell["reference"]
    return None


class FakeModels:
    embedding_model_id = "test-fixture:3072"
    embedding_dimensions = 3072
    embeddings_ready = True

    def __init__(self):
        self.calls = 0
        self.usage = {"input_tokens": 0, "output_tokens": 0, "embedding_calls": 0}
        self.payloads = []

    def require_chat(self):
        pass

    def embed_documents(self, texts):
        self.usage["embedding_calls"] += 1
        vectors = []
        for text in texts:
            vector = [0.0] * 3072
            vector[int(hashlib.sha256(text.encode()).hexdigest(), 16) % 3072] = 1.0
            vectors.append(vector)
        return vectors

    def embed_query(self, question):
        return self.embed_documents([question])[0]

    def structured(self, schema, system, payload):
        self.calls += 1
        self.payloads.append((schema, payload))
        if schema is RouteDecision:
            return self.route(payload)
        if schema is AnalysisPlan:
            return self.plan(payload)
        if schema is PlannedRequest:
            if "unmappable" in payload["question"].lower():
                return PlannedRequest(measures=["STILL_NOT_A_MEASURE"])
            return PlannedRequest(measures=["CASH_BALANCE"], group_by=["business"])
        if schema is QueryCandidate:
            return QueryCandidate.model_validate(payload["candidate"])
        if schema is DashboardDraft:
            return self.dashboard(payload)
        if schema is ClaimPlan:
            return self.claim(payload)
        if schema is Narrative:
            return self.narrative(payload)
        raise AssertionError(schema)

    def route(self, payload):
        question = payload["question"].lower()
        intent = "report" if payload.get("assistant_type") == "reports" else "analysis"
        if "mean" in question or "define" in question:
            intent = "glossary"
        if question.startswith("is it true") or "because" in question:
            return RouteDecision(intent="claim", resolved_question=payload["question"])
        if "which project" in question:
            return RouteDecision(intent="clarify", resolved_question=payload["question"],
                                 clarification="Which project should I use?")
        return RouteDecision(intent=intent, resolved_question=payload["question"])

    def plan(self, payload):
        question = payload["question"]
        lowered = question.lower()
        if "unsafe" in lowered:
            query = QueryCandidate(sql="SELECT * FROM analytics.dim_customer", purpose="Blocked")
            return AnalysisPlan(title="Blocked", route="exploratory", queries=[query])
        if "over 60 days by unit" in lowered:
            query = QueryCandidate(sql=EXPLORATORY_SQL, parameters={"project": "Treppan Tower"},
                                   purpose="Receivables over 60 days by unit")
            chart = ChartChoice(title="Receivables over 60 days", kind="bar", dataset_index=0,
                                x="unit", y=["outstanding_aed"])
            return AnalysisPlan(title="Receivables over 60 days by unit", route="exploratory",
                                queries=[query], charts=[chart])
        if payload.get("intent") == "report":
            requests = [
                {"measures": ["AR_OPEN"], "group_by": ["project", "ageing_bucket"]},
                {"measures": ["COLLECTIONS_PLAN", "COLLECTIONS_ACTUAL", "COLLECTIONS_VS_PLAN"],
                 "group_by": ["month"], "period": "last_12_months"},
                {"measures": ["CASH_BALANCE"]},
            ]
            return AnalysisPlan(title="Collections review", route="composed",
                                requests=[PlannedRequest(**r) for r in requests])
        requests = next((r for key, r in PLANS if key in lowered),
                        [{"measures": ["CASH_BALANCE"]}])
        requests = [dict(r) for r in requests]
        for project in payload["filter_values"]["projects"]:
            if project.lower() in lowered:
                requests[0]["filters"] = {"project": [project]}
        route = "certified" if len(requests[0]["measures"]) == 1 \
            and not requests[0].get("group_by") else "composed"
        return AnalysisPlan(title=question[:80], route=route,
                            requests=[PlannedRequest(**r) for r in requests])

    def claim(self, payload):
        lowered = payload["claim"].lower()
        if "mood" in lowered:
            return ClaimPlan(claim=payload["claim"], testable=False,
                             reason="The ledger does not record how buyers feel.")
        found = next((a for key, a in CLAIMS if key in lowered), CLAIMS[0][1])
        return ClaimPlan.model_validate({"claim": payload["claim"], "testable": True,
                                         "assertions": [dict(a, text=a["kind"] + " check")
                                                        for a in found]})

    def dashboard(self, payload):
        """Adapt the starting point; always one invalid element and one omitted note."""
        instruction = payload["instruction"].lower()
        if "nothing" in instruction or ("repairable" in instruction
                                        and "problems" not in payload):
            spec = {"title": "Headcount", "sections": [{"title": "People", "tiles": [
                {"measure": "HEADCOUNT"}]}]}
            return DashboardDraft(spec=DashboardSpec.model_validate(spec),
                                  omitted=["Headcount by department"])
        start = payload.get("previous_revision") or payload.get("template")
        if start:
            spec = {k: v for k, v in start.items() if k not in ("id", "order")}
            spec["sections"] = [dict(s) for s in spec["sections"]]
        else:
            spec = {"title": "Receivables by project", "default_period": "year_to_date",
                    "sections": [{"title": "Position", "tiles": [
                        {"measure": "AR_OPEN"}, {"measure": "AR_OVERDUE"}]},
                        {"title": "Ageing", "charts": [
                            {"id": "ageing", "title": "Receivables by project and age",
                             "kind": "stacked_bar", "measures": ["AR_OPEN"],
                             "group_by": ["project"], "series": "ageing_bucket"}]}]}
        if "collections" in instruction:
            spec["sections"].append({"title": "Collections", "charts": [
                {"id": "collections", "title": "Collections against plan by month",
                 "kind": "combo", "measures": ["COLLECTIONS_PLAN", "COLLECTIONS_ACTUAL",
                                               "COLLECTIONS_VS_PLAN"],
                 "line": ["COLLECTIONS_VS_PLAN"], "group_by": ["month"],
                 "period": "last_12_months"}]})
        if "drop ageing" in instruction:
            spec["sections"] = [s for s in spec["sections"] if s["title"] != "Ageing"]
        spec["sections"].append({"title": "Invalid", "charts": [
            {"title": "Cash by vendor", "kind": "line", "measures": ["CASH_BALANCE"],
             "group_by": ["vendor"]}]})
        return DashboardDraft(spec=DashboardSpec.model_validate(spec),
                              omitted=["Headcount by department"])

    def narrative(self, payload):
        number = first_token(payload["evidence"])
        as_of = payload.get("context_values", {}).get("as_of", {}).get("reference")
        paragraph = (f"The first figure is {number}" if number
                     else "The definitions explain the term") + (
            f", as of {as_of}." if as_of else ".")
        return Narrative(headline="Finance evidence", paragraphs=[paragraph],
                         observations=["The figures come from the sample ledger."],
                         suggested_questions=["Which project should I worry about on cash?"])


class InventingModel(FakeModels):
    """Writes a figure that is not in the evidence."""

    def narrative(self, payload):
        return Narrative(headline="Receivables", paragraphs=["Receivables rose 12 percent."])


def digits_outside_tokens(text):
    return re.sub(r"AED [\d,.]+|[\d,.]+%|\d{1,2} \w{3} \d{4}|\w{3} \d{4}", "", text)
