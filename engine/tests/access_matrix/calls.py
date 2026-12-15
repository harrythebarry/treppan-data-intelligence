"""Every route the app serves now, asked as every role, and what came back in one word.

`yes`   answered, and what came back is what the group CFO gets (for a change: the role may ask for it)
`cut`   answered, with what this person's access covers: less than the CFO's, or their own
`none`  there is no such thing for them: it is the CFO's object, and they are told nothing more than that
`no`    refused: not signed in, or not in their role

The route list is the app's own. How to call a route that answers with figures is told in tests/access (ROUTES), which a
new route has to join; a route that only changes something is asked with an empty change on an object that is not there,
so nothing is changed by asking."""

import json
import re
from pathlib import Path
from uuid import uuid4

import httpx

from app.main import app
from app.platform.routes import route_list
from tests.access.test_every_route import ROUTES
from tests.access_matrix.people import ROLES, headers_for

SAVED = Path(__file__).with_name("matrix.json")
NOTHING = "00000000-0000-4000-8000-000000000000"
SAYS_ALWAYS = re.compile(r'"(requestId|request_id|id|key|reference|at|createdAt|updatedAt|generated_at|job_id|export_id|query_id)":"[^"]*"'
                         r'|\d{4}-\d\d-\d\dT[\d:.+Z-]+|"duration_ms":\d+|[0-9a-f]{8}-[0-9a-f-]{27}')
# A POST that only reads: what it answers is compared. Every other one is a change.
READS = {"/api/v1/metrics/query", "/api/v1/drill", "/api/v1/drill/export", "/api/v1/elements/render", "/api/v1/charts/drill",
         "/api/v1/claims/recheck", "/api/data/v1/widgets/{widget_id}:export", "/api/data/v1/ask"}
STREAM = "/rooms/{room_id}/events"


def live():
    """[(method, path, what it needs)], as the app has them."""
    return [(r["method"], r["path"], str(r["access"])) for r in route_list(app)]


def changes(method, template):
    return (method != "GET" and template not in READS) or template.endswith(STREAM)      # a feed never ends: asked on nothing


def call_of(method, template, stored):
    """(path, request) for a real question; a change is asked on nothing, with nothing in it."""
    how = ROUTES.get((method, template))
    real = isinstance(how, dict) and not changes(method, template)
    values = {**stored, **how.get("path", {})} if real else {}
    if method == "GET":
        values |= {"domain": "receivables"} | ({"load_id": stored["load_id"]} if "load_id" in stored else {})
    path = re.sub(r"\{(\w+)(?::path)?\}", lambda m: str(values.get(m.group(1), NOTHING)), template)
    sent = {k: v for k, v in how.items() if k in ("json", "params")} if real else {}
    if method != "GET":
        sent.setdefault("json", {})
    return path, sent


def ask(client, role, method, path, sent):
    headers = headers_for(role, method, path)
    if method != "GET":
        headers |= {"Idempotency-Key": uuid4().hex, "If-Match": "1"}
    try:
        return client.request(method, path, headers=headers, **sent)
    except Exception as error:          # the test client raises what a server would answer 500 for
        return httpx.Response(500, text=f"{type(error).__name__}: {error}")


def plain(answer):
    raw = answer.text if "json" in answer.headers.get("content-type", "") else answer.headers.get("content-type", "")
    return SAYS_ALWAYS.sub("", raw)


def word(answer, cfos, change):
    if answer.status_code == 500:
        return "error"
    if answer.status_code in (401, 403):
        return "no"
    if change:
        return "yes"
    if answer.status_code == 404:
        return "none"
    assert answer.status_code < 400, (str(answer.request.url), answer.status_code, answer.text[:300])
    return "yes" if cfos is not None and plain(answer) == plain(cfos) else "cut"


def table(client, stored):
    """{"GET /path": {"needs": ..., role: word}} for every route, and the answers the words came from."""
    out, answers = {}, {}
    for method, template, needs in live():
        path, sent = call_of(method, template, stored)
        change = changes(method, template)
        cfos = ask(client, "cfo", method, path, sent)
        row = {}
        for role in ROLES:
            answer = cfos if role == "cfo" else ask(client, role, method, path, sent)
            row[role] = word(answer, cfos if cfos.status_code < 400 else None, change)
            answers[method, template, role] = answer
        if row["cfo"] == "cut":
            row["cfo"] = "yes"
        out[f"{method} {template}"] = {"needs": needs, **row}
    return out, answers


def saved():
    return json.loads(SAVED.read_text(encoding="utf-8")) if SAVED.exists() else {}
