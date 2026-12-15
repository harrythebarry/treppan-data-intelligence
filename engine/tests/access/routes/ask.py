"""Ask: an answer holds figures and belongs to its asker. The planted answer was worked out with access its asker no longer
holds, so reading it is refused; asking again, or through the assistants' door, is refused figure by figure."""

from __future__ import annotations

from sqlalchemy import text

from app.db import json_param

D = "/api/data/v1"
ANSWER = "planted" + "a" * 19
CALL = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "read_figure", "arguments": {"kpi": "FREE_CASH"}}}
ROUTES = {
    ("POST", D + "/ask"): {"json": {"question": "How much free cash do we have?"}, "refused": True},
    ("GET", D + "/ask/suggestions"): {},
    ("GET", D + "/ask/answers/{answer_id}"): {"refused": True},
    ("GET", D + "/ask/answers/{answer_id}/reference"): {"refused": True},
    ("POST", D + "/ask/tiles"): {"json": {"sentence": "free cash"}, "refused": True},
    ("POST", D + "/mcp"): {"json": CALL},
}
SHOWS = [("POST", D + "/mcp")]        # POST /ask shows one too, with the Idempotency-Key a change carries: tests/ask


def store(conn, owner, planted, publication_id) -> dict:
    card = {"id": ANSWER, "route": "certified", "title": "Free cash", "value": planted, "note": planted, "spoken": planted}
    conn.execute(text("""
        INSERT INTO di.ask_answers(id, asker, key, channel, question, status, route, kpi, slice, card, publication_id,
                                   computed_scope, computed_reads, finished_at)
        VALUES(:id, :me, 'planted', 'app', 'Free cash?', 'answered', 'certified', 'FREE_CASH', 'Group', CAST(:c AS jsonb),
               :p, '*', '{"cash": "*"}', now())"""),
        {"id": ANSWER, "me": owner, "c": json_param(card), "p": publication_id})
    return {"answer_id": ANSWER}
