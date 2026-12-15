"""The product API's write helpers: Idempotency-Key replay, If-Match versions with the 409 body,
soft delete and restore within 30 days, the purge, records never deleted, cursor pages, and
the audit written in the same transaction (docs/ARCHITECTURE.md section 5).

A throwaway app with one throwaway table in the di schema stands in for a module."""

from datetime import timedelta
from uuid import UUID

import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import text

from app.errors import ServiceError
from app.platform import audit, lifecycle
from app.platform.access import needs, signed_in
from app.platform.errors import DataError
from app.platform.http import PageParams, if_match, paged, write
from app.platform.lifecycle import LIFECYCLE_COLUMNS

TYPE = "kernel_item"
TABLE = "di.kernel_test_items"


class ItemIn(BaseModel):
    title: str


def present(row):
    return {"id": str(row["id"]), "title": row["title"], **lifecycle.lifecycle_of(row)}


def build_app():
    from app.identity import set_user
    from app.platform.actor import reset_actor
    from app.platform.errors import error_response

    app = FastAPI()

    @app.middleware("http")
    async def sign_in(request: Request, call_next):
        request.state.body = await request.body()
        token = set_user(request.headers.get("x-test-person", "cfo"))
        try:
            return await call_next(request)
        finally:
            reset_actor(token)

    @app.exception_handler(ServiceError)
    async def failed(request, error):
        return error_response(request.url.path, error)

    actor = Depends(needs(signed_in()))

    @app.post("/api/data/v1/items", status_code=201)
    def create(body: ItemIn, request: Request, me=actor):
        def work(conn):
            row = conn.execute(text(
                f"INSERT INTO {TABLE}(title,created_by) VALUES(:t,:by) RETURNING *"),
                {"t": body.title, "by": me.id}).mappings().one()
            audit.record(conn, f"{TYPE}.created", TYPE, row["id"], after=dict(row))
            return present(row)
        return write(request, work, status=201)

    @app.patch("/api/data/v1/items/{item_id}")
    def change(item_id: UUID, body: ItemIn, request: Request, me=actor):
        version = if_match(request)
        return write(request, lambda conn: present(lifecycle.update(
            conn, TYPE, item_id, version, {"title": body.title}, present)))

    @app.delete("/api/data/v1/items/{item_id}")
    def delete(item_id: UUID, request: Request, me=actor):
        version = if_match(request)
        return write(request, lambda conn: lifecycle.soft_delete(conn, TYPE, item_id, version,
                                                                 present))

    @app.post("/api/data/v1/items/{item_id}:restore")
    def restore(item_id: UUID, request: Request, me=actor):
        return write(request, lambda conn: present(lifecycle.restore(conn, TYPE, item_id)))

    @app.get("/api/data/v1/items")
    def listing(page: PageParams = Depends(), me=actor):
        from app.db import engine

        after = page.after or ["1970-01-01T00:00:00+00:00", "00000000-0000-0000-0000-000000000000"]
        with engine().connect() as conn:
            rows = conn.execute(text(
                f"""SELECT * FROM {TABLE} WHERE deleted_at IS NULL
                    AND (created_at, id) > (CAST(:at AS timestamptz), CAST(:id AS uuid))
                    ORDER BY created_at, id LIMIT :n"""),
                {"at": after[0], "id": after[1], "n": page.limit + 1}).mappings().all()
        return paged(rows, page.limit, lambda r: (r["created_at"], r["id"]), present)

    return app


@pytest.fixture
def items(client):
    from app.db import engine

    with engine("admin").begin() as conn:
        conn.execute(text(f"""CREATE TABLE IF NOT EXISTS {TABLE} (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(), title text NOT NULL,
            decided boolean NOT NULL DEFAULT false, {LIFECYCLE_COLUMNS})"""))
        conn.execute(text(f"TRUNCATE {TABLE}"))
    lifecycle.register(TYPE, TABLE, is_record="decided", name_column="title")
    with TestClient(build_app()) as test_client:
        yield test_client
    lifecycle.REGISTRY.pop(TYPE, None)


def key(value):
    return {"Idempotency-Key": value}


def audit_rows(object_id=None):
    from app.db import engine

    with engine().connect() as conn:
        return audit.events(conn, TYPE, object_id)


def test_a_write_needs_an_idempotency_key_and_a_repeat_answers_the_same(items):
    missing = items.post("/api/data/v1/items", json={"title": "Collections"})
    assert missing.status_code == 422 and missing.json()["code"] == "invalid"
    first = items.post("/api/data/v1/items", json={"title": "Collections"}, headers=key("k1"))
    again = items.post("/api/data/v1/items", json={"title": "Collections"}, headers=key("k1"))
    assert first.status_code == again.status_code == 201
    assert again.json() == first.json() and again.headers["Idempotent-Replayed"] == "true"
    assert len(items.get("/api/data/v1/items").json()["items"]) == 1
    other = items.post("/api/data/v1/items", json={"title": "Payables"}, headers=key("k1"))
    assert other.status_code == 422 and other.json()["code"] == "invalid"
    # Keys belong to a person: someone else's same key is a new change.
    theirs = items.post("/api/data/v1/items", json={"title": "Collections"},
                        headers=key("k1") | {"x-test-person": "ceo"})
    assert theirs.status_code == 201 and theirs.json()["id"] != first.json()["id"]


def test_a_failed_write_leaves_no_key_no_row_and_no_audit(items):
    created = items.post("/api/data/v1/items", json={"title": "A"}, headers=key("c")).json()
    stale = items.patch(f"/api/data/v1/items/{created['id']}", json={"title": "B"},
                        headers=key("u1") | {"If-Match": "9"})
    assert stale.status_code == 409
    assert [e["action"] for e in audit_rows(created["id"])] == [f"{TYPE}.created"]
    retried = items.patch(f"/api/data/v1/items/{created['id']}", json={"title": "B"},
                          headers=key("u1") | {"If-Match": "1"})
    assert retried.status_code == 200 and retried.json()["version"] == 2


def test_if_match_is_required_and_a_stale_version_answers_the_current_object(items):
    created = items.post("/api/data/v1/items", json={"title": "A"}, headers=key("c")).json()
    path = f"/api/data/v1/items/{created['id']}"
    assert items.patch(path, json={"title": "B"}, headers=key("u0")).status_code == 428
    changed = items.patch(path, json={"title": "B"}, headers=key("u1") | {"If-Match": "1"})
    assert changed.json()["title"] == "B" and changed.json()["version"] == 2
    stale = items.patch(path, json={"title": "C"}, headers=key("u2") | {"If-Match": '"1"'})
    body = stale.json()
    assert stale.status_code == 409 and body["code"] == "version_conflict"
    assert stale.headers["content-type"].startswith("application/problem+json")
    assert body["current"]["title"] == "B" and body["current"]["version"] == 2
    entry = audit_rows(created["id"])[0]
    assert entry["action"] == f"{TYPE}.updated" and entry["actor"] == "cfo"
    # Whoever reads the audit may open no figure, so it names what changed and never holds the row.
    assert entry["before"] == {"name": "A", "version": 1}
    assert entry["after"] == {"name": "B", "version": 2, "changed": ["title"]}
    assert entry["scope"] == "*" and entry["scope_hash"]


def test_soft_delete_restore_and_the_purge_after_thirty_days(items):
    from app.db import engine

    created = items.post("/api/data/v1/items", json={"title": "A"}, headers=key("c")).json()
    path = f"/api/data/v1/items/{created['id']}"
    deleted = items.delete(path, headers=key("d1") | {"If-Match": "1"})
    body = deleted.json()
    assert deleted.status_code == 200 and body["type"] == TYPE and body["id"] == created["id"]
    with engine().connect() as conn:
        row = lifecycle.fetch(conn, TYPE, created["id"], include_deleted=True)
    assert row["deleted_by"] == "cfo"
    assert (row["deleted_at"] + timedelta(days=30)).isoformat()[:19] == body["restoreUntil"][:19]
    assert items.get("/api/data/v1/items").json()["items"] == []
    restored = items.post(path + ":restore", headers=key("r1"))
    assert restored.status_code == 200 and restored.json()["version"] == 3
    items.delete(path, headers=key("d2") | {"If-Match": "3"})
    with engine("admin").begin() as conn:
        conn.execute(text(f"UPDATE {TABLE} SET deleted_at=now()-interval '31 days'"))
    late = items.post(path + ":restore", headers=key("r2"))
    assert late.status_code == 404 and late.json()["code"] == "not_found"
    with engine().begin() as conn:
        assert lifecycle.purge(conn)[TYPE] == 1
    actions = [e["action"] for e in audit_rows(created["id"])]
    assert actions[:3] == [f"{TYPE}.deleted", f"{TYPE}.restored", f"{TYPE}.deleted"]


def test_a_private_row_is_there_only_for_who_deleted_it_and_the_audit_keeps_nothing_of_it(items):
    from types import SimpleNamespace

    from app.db import engine
    from app.modules.admin import service as admin
    from app.platform.actor import acting_as, system_actor

    lifecycle.register(TYPE, TABLE, is_record="decided", name_column="title",
                       is_private="title LIKE 'Private%'")
    author = SimpleNamespace(id="cfo", has=lambda part: False)
    keeper = SimpleNamespace(id="keeper", has=lambda part: part == "admin")
    made = {title: items.post("/api/data/v1/items", json={"title": title},
                              headers=key(title)).json()["id"] for title in ("Private 55.0", "Open 55.0")}
    private, shared = made["Private 55.0"], made["Open 55.0"]
    with engine("admin").begin() as conn:
        before = conn.execute(text("SELECT COALESCE(max(id),0) FROM di.audit")).scalar_one()
    items.patch(f"/api/data/v1/items/{private}", json={"title": "Now open 55.0"},
                headers=key("p1") | {"If-Match": "1"})
    items.patch(f"/api/data/v1/items/{private}", json={"title": "Private 55.0"},
                headers=key("p2") | {"If-Match": "2"})
    for item, version in ((private, "3"), (shared, "1")):
        assert items.delete(f"/api/data/v1/items/{item}",
                            headers=key("d" + item) | {"If-Match": version}).status_code == 200

    def listed(actor):
        with engine().connect() as conn:
            return {d["id"] for d in admin.deleted(conn, actor) if d["type"] == TYPE}

    assert listed(author) == {private, shared} and listed(keeper) == {shared}
    with acting_as(system_actor("system:schedule")), engine().begin() as conn:
        with pytest.raises(DataError) as refused:
            admin.restore(conn, keeper, TYPE, private)
        assert refused.value.code == "not_found"
        admin.restore(conn, keeper, TYPE, shared)
        admin.restore(conn, author, TYPE, private)
    said = [e for e in audit_rows(private) if e["id"] > before]
    assert sorted(e["action"].split(".")[1] for e in said) == ["deleted", "restored", "updated", "updated"]
    assert all(e["before"] is None and e["after"] is None and e["reason"] is None for e in said)
    assert any((e["before"] or {}).get("name") == "Open" for e in audit_rows(shared))      # a name, without its figure
    assert not any("55.0" in str((e["before"], e["after"])) for e in audit_rows(shared) if e["id"] > before)


def test_a_record_is_never_deleted_nor_purged(items):
    from app.db import engine

    created = items.post("/api/data/v1/items", json={"title": "A"}, headers=key("c")).json()
    with engine("admin").begin() as conn:
        conn.execute(text(f"UPDATE {TABLE} SET decided=true"))
    refused = items.delete(f"/api/data/v1/items/{created['id']}",
                           headers=key("d") | {"If-Match": "1"})
    assert refused.status_code == 409 and refused.json()["code"] == "is_record"
    with engine("admin").begin() as conn:
        conn.execute(text(f"UPDATE {TABLE} SET deleted_at=now()-interval '40 days'"))
    with engine().begin() as conn:
        assert lifecycle.purge(conn)[TYPE] == 0


def test_lists_are_cursor_pages(items):
    for n in range(5):
        items.post("/api/data/v1/items", json={"title": f"Item {chr(65 + n)}"},
                   headers=key(f"c{n}"))
    seen, cursor = [], None
    while True:
        page = items.get("/api/data/v1/items", params={"limit": 2}
                         | ({"cursor": cursor} if cursor else {})).json()
        seen += [i["title"] for i in page["items"]]
        cursor = page["next"]
        if cursor is None:
            break
    assert seen == [f"Item {chr(65 + n)}" for n in range(5)]
    bad = items.get("/api/data/v1/items", params={"cursor": "!!"})
    assert bad.status_code == 422 and bad.json()["code"] == "invalid"


def test_the_audit_is_append_only(items):
    from sqlalchemy.exc import DBAPIError

    from app.db import engine

    items.post("/api/data/v1/items", json={"title": "A"}, headers=key("c"))
    for statement in ("UPDATE di.audit SET reason='x'", "DELETE FROM di.audit",
                      "TRUNCATE di.audit"):
        with pytest.raises(DBAPIError):
            with engine().begin() as conn:
                conn.execute(text(statement))
        with pytest.raises(DBAPIError):  # not even the administrator
            with engine("admin").begin() as conn:
                conn.execute(text(statement))


def test_housekeeping_purges_as_a_system_actor(items):
    from app.db import engine
    from app.platform.lifecycle import housekeeping

    created = items.post("/api/data/v1/items", json={"title": "A"}, headers=key("c")).json()
    items.delete(f"/api/data/v1/items/{created['id']}", headers=key("d") | {"If-Match": "1"})
    with engine("admin").begin() as conn:
        conn.execute(text(f"UPDATE {TABLE} SET deleted_at=now()-interval '31 days'"))
        conn.execute(text("UPDATE di.idempotency SET created_at=now()-interval '2 days'"))
    counts = housekeeping()
    assert counts[TYPE] == 1 and counts["idempotency_keys"] == 2
