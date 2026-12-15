"""The stored-results rule (docs/ARCHITECTURE.md section 4): a result records the scope it was
computed under and is shown only to a reader whose levels
and scope cover both, with the domains it read."""

import json
from uuid import uuid4

from sqlalchemy import text

from app.platform.actor import ScopeGrant, covers, grants_setting
from tests.conftest import as_persona

HOSPITALITY = (ScopeGrant("Hospitality", None),)
TRT = (ScopeGrant("Development", ("TRT",)),)


def test_scope_coverage():
    assert covers("*", HOSPITALITY) and covers("*", "*")
    assert not covers(HOSPITALITY, "*")
    assert covers(HOSPITALITY, HOSPITALITY)
    assert covers((ScopeGrant("Development", None),), TRT)
    assert not covers(TRT, (ScopeGrant("Development", None),))
    assert not covers(TRT, (ScopeGrant("Development", ("TRT", "LKC")),))
    assert covers((ScopeGrant("Development", ("LKC", "TRT")),), TRT)
    assert covers(HOSPITALITY, ())


def test_the_database_records_the_scope_a_result_was_computed_under(client, loads):
    from app.db import engine
    from app.identity import set_user
    from app.platform.actor import reset_actor

    token = set_user("hospitality_head")
    try:
        with engine().begin() as conn:
            brief = conn.execute(text(
                """INSERT INTO app.briefs(user_id,day,publication_id,revision,content)
                   VALUES('hospitality_head',current_date,:p,1,'{}') RETURNING computed_scope"""),
                {"p": loads[-1]["id"]}).scalar_one()
    finally:
        reset_actor(token)
    assert brief == grants_setting(HOSPITALITY)


def brief_for(person, pub, scope):
    from app.db import engine

    with engine("admin").begin() as conn:
        conn.execute(text("DELETE FROM app.briefs WHERE user_id=:u"), {"u": person})
        conn.execute(text(
            """INSERT INTO app.briefs(id,user_id,day,publication_id,revision,content,
                                      computed_scope,computed_reads)
               VALUES(:id,:u,(now() AT TIME ZONE 'Asia/Dubai')::date,:p,1,'{"text":"x"}',:s,
                      CAST(:r AS jsonb))"""),
            {"id": uuid4(), "u": person, "p": pub["id"], "s": scope,
             "r": None if scope is None else json.dumps({"cash": scope})})


def test_a_brief_computed_under_a_wider_scope_is_drawn_again(client, loads):
    pub = loads[-1]
    headers = as_persona("hospitality_head")
    brief_for("hospitality_head", pub, grants_setting(HOSPITALITY))
    assert client.get("/api/v1/briefs/today", headers=headers).status_code == 200
    brief_for("hospitality_head", pub, "*")
    hidden = client.get("/api/v1/briefs/today", headers=headers)
    assert hidden.status_code == 404 and hidden.json()["error"]["code"] == "brief_not_generated"
    brief_for("hospitality_head", pub, None)  # no recorded scope: group readers only
    assert client.get("/api/v1/briefs/today", headers=headers).status_code == 404
    brief_for("cfo", pub, grants_setting(HOSPITALITY))
    assert client.get("/api/v1/briefs/today").status_code == 200


def test_a_query_result_outside_the_readers_scope_is_refused(client, loads):
    from app.db import engine

    pub = loads[-1]
    rows = {}
    with engine("admin").begin() as conn:
        for scope in (grants_setting(HOSPITALITY), "*"):
            rows[scope] = conn.execute(text(
                """INSERT INTO ops.queries(user_id,publication_id,sql_query,parameters,filters,
                                           result,duration_ms,computed_scope,computed_reads)
                   VALUES('hospitality_head',:p,'SELECT 1','{}','{}','{}',1,:s,
                          CAST(:r AS jsonb)) RETURNING id"""),
                {"p": pub["id"], "s": scope, "r": json.dumps({"cash": scope})}).scalar_one()
    headers = as_persona("hospitality_head")
    mine = client.get(f"/api/v1/queries/{rows[grants_setting(HOSPITALITY)]}", headers=headers)
    assert mine.status_code == 200 and "computed_scope" not in mine.json()
    wider = client.get(f"/api/v1/queries/{rows['*']}", headers=headers)
    assert wider.status_code == 403 and wider.json()["error"]["code"] == "out_of_scope"
