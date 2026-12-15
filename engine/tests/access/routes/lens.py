"""The Data Lens routes for tests/access/test_every_route.py: one lens, signal, alert and watch of the person's own."""

from uuid import uuid4

from sqlalchemy import text

from app.db import json_param

D = "/api/data/v1"
LENS = {"name": "Cash floor", "objective": "Free cash holds", "kind": "threshold", "watches": {"kpis": ["FREE_CASH"]},
        "rule": {"kind": "threshold", "text": ""}, "slice": "company", "audience": {"groups": ["The KPI’s owner"]},
        "kpi": "FREE_CASH", "goal": {"op": "min", "value": 5}}
ALERT = {"widget": "w-free-cash", "slice": "Group", "op": "below", "value": 5}
SAME_LENS = "needs If-Match; answers the lens cut as GET /lenses/{lens_id} (tests/lens/test_lenses.py)"
SAME_ALERT = "needs If-Match; answers the alert cut as GET /me/alerts (tests/lens/test_alerts.py)"
WATCH = "places, a frequency and words: a watch holds no number"

ROUTES = {
    ("GET", D + "/lenses"): {},
    ("POST", D + "/lenses"): {"json": LENS, "refused": True},
    ("GET", D + "/lenses/{lens_id}"): {},
    ("PATCH", D + "/lenses/{lens_id}"): SAME_LENS,
    ("DELETE", D + "/lenses/{lens_id}"): "a type, an id and a date",
    ("POST", D + "/lenses/{lens_id}:pause"): SAME_LENS,
    ("POST", D + "/lenses/{lens_id}:resume"): SAME_LENS,
    ("POST", D + "/lenses/{lens_id}:approve"): SAME_LENS,
    ("POST", D + "/lenses/{lens_id}:reject"): "a type, an id and a date",
    ("POST", D + "/lenses/{lens_id}:restore"): {"path": {"lens_id": "lens-deleted"}},
    ("GET", D + "/signals"): {},
    ("GET", D + "/signals/monday"): {},
    ("GET", D + "/signals/{signal_id}"): {"refused": True},
    ("POST", D + "/signals/{signal_id}:acknowledge"): {"refused": True},
    ("POST", D + "/signals/{signal_id}:dismiss"): {"json": {"reason": "Known"}, "refused": True},
    ("POST", D + "/signals/{signal_id}:snooze"): {"json": {"until": "2099-01-01T00:00:00Z"}, "refused": True},
    ("POST", D + "/signals/{signal_id}:reopen"): {"refused": True},
    ("GET", D + "/me/lens-subscriptions"): "a lens id and a widget id",
    ("POST", D + "/me/lens-subscriptions"): {"json": {"lens": "lens-mine", "widget": "w-free-cash"}, "refused": True},
    ("DELETE", D + "/me/lens-subscriptions/{lens_id}/{widget}"): "nothing",
    ("GET", D + "/me/alerts"): {},
    ("GET", D + "/me/alerts/recipients"): {"params": {"widget": "w-free-cash"}, "refused": True},
    ("POST", D + "/me/alerts"): {"json": ALERT, "refused": True},
    ("PATCH", D + "/me/alerts/{alert_id}"): SAME_ALERT,
    ("DELETE", D + "/me/alerts/{alert_id}"): "a type, an id and a date",
    ("POST", D + "/me/alerts/{alert_id}:restore"): {"path": {"alert_id": "00000000-0000-0000-0000-0000000000a1"}},
    ("GET", D + "/me/watches"): WATCH,
    ("POST", D + "/me/watches"): WATCH,
    ("PATCH", D + "/me/watches/{watch_id}"): WATCH,
    ("DELETE", D + "/me/watches/{watch_id}"): "a type, an id and a date",
    ("POST", D + "/me/watches/{watch_id}:restore"): WATCH,
}
SHOWS = [("GET", D + "/lenses"), ("GET", D + "/lenses/{lens_id}"), ("GET", D + "/signals"), ("GET", D + "/signals/monday"),
         ("GET", D + "/signals/{signal_id}"), ("GET", D + "/me/alerts")]


def store(conn, owner: str, planted: str, publication_id) -> dict:
    ids = {"lens_id": "lens-mine", "signal_id": str(uuid4()), "alert_id": str(uuid4()), "watch_id": str(uuid4())}
    value = int(planted)
    for lens_id, gone in ((ids["lens_id"], False), ("lens-deleted", True)):
        conn.execute(text("""INSERT INTO di.lens_lenses(id,name,objective,kind,kpi,goal,watches,rule,slice,audience,owner,status,
                                created_by,deleted_at,deleted_by)
                             VALUES(:id,'Cash floor','Free cash holds','threshold','FREE_CASH',CAST(:g AS jsonb),
                                '{"boards":[],"kpis":["FREE_CASH"],"tables":[]}',CAST(:r AS jsonb),'company',
                                '{"groups":["The KPI’s owner"],"people":[]}','Treasury','active',:o,
                                CASE WHEN :gone THEN now() END,CASE WHEN :gone THEN :o END)"""),
                     {"id": lens_id, "g": json_param({"op": "min", "value": value}), "o": owner, "gone": gone,
                      "r": json_param({"kind": "threshold", "text": "", "threshold": value})})
    conn.execute(text("""INSERT INTO di.lens_signals(id,lens_id,fingerprint,kpi,slice,place,measures,headline,value,objective,
                            series,severity,owner,since,first_publication_id,last_publication_id)
                         VALUES(:id,'lens-mine','fp','FREE_CASH','Development','{"business":"Development"}','["FREE_CASH"]',
                            'Development free cash below the objective',:v,:v,CAST(:s AS jsonb),3,:o,now(),:p,:p)"""),
                 {"id": ids["signal_id"], "v": value, "s": json_param([value, value]), "o": owner, "p": publication_id})
    for alert_id, gone in ((ids["alert_id"], False), ("00000000-0000-0000-0000-0000000000a1", True)):
        conn.execute(text("""INSERT INTO di.lens_alerts(id,owner,widget,title,kpi,slice,op,value,frequency,base_value,created_by,
                                deleted_at,deleted_by)
                             VALUES(:id,:o,'w-free-cash','Alert on free cash','FREE_CASH','Group','below',:v,'first_load',:v,:o,
                                CASE WHEN :gone THEN now() END,CASE WHEN :gone THEN :o END)"""),
                     {"id": alert_id, "o": owner, "v": value, "gone": gone})
    conn.execute(text("""INSERT INTO di.lens_watches(id,owner,widget,title,kpi,sources,frequency,created_by)
                         VALUES(:id,:o,'w-free-cash','Watching free cash','FREE_CASH','["mail"]','digest',:o)"""),
                 {"id": ids["watch_id"], "o": owner})
    return ids
