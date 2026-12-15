"""Everything a person can read, through every GET the app serves now.

The paths come from the live route list, so a new one is read too. A path that names an object is asked once for each
object this run made, whoever made it: the ids are known to the reader, as they would be from a link."""

import re

from app.main import app
from app.platform.routes import route_list
from tests.access.conftest import as_brain
from tests.leaks.conftest import spoken

API = "/api/data/v1"
# What a path's name stands for. Every other one is asked with the id of nothing.
MEANS = {"tracked_id": "task", "ref": "task", "tile_id": "tile", "person_id": "person", "kpi_id": "kpi",
         "finding_id": "finding", "publication_id": "load", "load_id": "load"}
ASKED = {
    API + "/figures": [{"kpi": "{kpi}", "slice": "{slice}"}],
    API + "/figures/transactions": [{"kpi": "{kpi}", "slice": "{slice}"}],
    API + "/evidence/figure": [{"kpi": "{kpi}", "slice": "{slice}"}],
    API + "/evidence/context": [{"kpi": "{kpi}", "slice": "{slice}"}],
    API + "/tracked-tasks/suggest": [{"kpi": "{kpi}", "slice": "{slice}"}],
    API + "/tracked-tasks": [{}, {"kpi": "{kpi}", "slice": "{slice}"}],
    API + "/search": [{"q": "{word}"}, {"q": "{label}"}],
    API + "/cases": [{"queue": q} for q in ("all", "review", "mine")],
    API + "/widgets": [{"limit": 200}], API + "/boards": [{"limit": 200}], API + "/audit": [{"limit": 200}],
    API + "/me/alerts/recipients": [{"widget": "{widget}", "slice": "{slice}"}],
    "/api/v1/filters/values": [{"dimension": "project"}],
}
NOTHING = "00000000-0000-4000-8000-000000000000"
STREAMS = (API + "/rooms/{room_id}/events",)


def call(desk, who, path, params=None, preview=None):
    headers = as_brain(who, "GET", path) | ({"X-Data-Preview-As": preview} if preview else {})
    return desk.anonymous.get(path, headers=headers, params=params)


def filled(template, ids):
    """The path with each object of its kind in turn."""
    names = re.findall(r"{(\w+)(?::path)?}", template)
    paths = [template]
    for name in names:
        held = ids.get(MEANS.get(name, name.removesuffix("_id")), []) or [NOTHING]
        paths = [re.sub(r"{%s(:path)?}" % name, str(i), p) for p in paths for i in held]
    return paths


def everything(desk, who, ids, preview=None):
    """{what was asked: (status, the raw answer)} for every GET."""
    out = {}
    for route in route_list(app):
        path = route["path"]
        if route["method"] != "GET" or path.startswith("/internal") or path in STREAMS:
            continue
        for at in filled(path, ids):
            for asked in ASKED.get(path, [{}]):
                params = {k: v.format(**{n: i[0] for n, i in ids.items() if i}) if isinstance(v, str) else v
                          for k, v in asked.items()}
                answer = call(desk, who, at, params, preview)
                assert answer.status_code < 500 and answer.status_code != 401, (who, at, params, answer.text[:300])
                out[f"{at} {params or ''}".strip()] = (answer.status_code, spoken(answer.text))
    return out


def told(read, *marks):
    """The questions whose answers hold any of these."""
    return sorted(asked for asked, (_, raw) in read.items() if any(m in raw for m in marks))
