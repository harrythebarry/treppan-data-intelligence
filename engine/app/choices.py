"""Clarification choices backed by values in the data. Models may ask; code supplies the values."""

import re

from app.analytics import filter_options, provenance

DIMENSIONS = {
    "business": ("which business", "what business", "a business", "business should",
                 "which of the businesses"),
    "entity": ("which entity", "which legal entity", "what entity", "a legal entity",
               "which company"),
    "project": ("which project", "what project", "a project", "project should",
                "which development"),
    "period": ("which period", "what period", "time period", "which months", "date range",
               "time frame", "timeframe", "which quarter", "which year"),
}
LABELS = {"business": "business", "entity": "legal entity", "project": "project",
          "period": "period"}


def values_for(available, dimension):
    """(label, filter value) pairs for one dimension, within what this person may see."""
    if dimension == "business":
        return [(name, name) for name in available["businesses"]]
    key = {"entity": "entities", "project": "projects", "period": "periods"}[dimension]
    return [(item["label"], item["value"]) for item in available[key]]


def safe_options(options):
    """Placeholder replies are never actionable UI content."""
    return [s for s in options if s.strip() and not re.search(
        r"\[|\]|<|>|\{\}|enter here|insert here|exact (?:project|business|entity)", s, re.I)]


def clarify(state, question, options=None):
    available = filter_options(state["publication"])
    lowered = question.lower()
    dimension = next((key for key, terms in DIMENSIONS.items()
                      if any(term in lowered for term in terms)), None)
    choices = []
    if dimension:
        for label, value in values_for(available, dimension):
            choices.append({"label": label, "reply": f"Use {LABELS[dimension]}: {label}.",
                            "filters": {dimension: value}})
    return {
        "status": "needs_clarification",
        "type": "clarify",
        "clarification": question,
        "options": [] if choices else safe_options(options or []),
        "choices": choices,
        "clarification_context": {
            "question": state.get("route", {}).get("resolved_question") or state["question"],
            "dimension": dimension,
        },
        "provenance": provenance(state["publication"], state["filters"]),
    }


def resume_choice(state):
    """A reply that picks one of the offered choices resumes the original question."""
    if not state.get("history"):
        return None
    previous = state["history"][-1]
    pending = previous.get("clarification_context", {})
    reply = state["question"].strip().casefold()
    for choice in previous.get("choices", []):
        if reply not in (choice["reply"].casefold(), choice["label"].casefold()):
            continue
        selected = choice.get("filters", {})
        available = filter_options(state["publication"])
        if all(value in (None, "") or value in {v for _, v in values_for(available, key)}
               for key, value in selected.items() if key in DIMENSIONS):
            return {"question": pending.get("question") or previous["question"],
                    "filters": {**state["filters"], **selected}}
    return None
