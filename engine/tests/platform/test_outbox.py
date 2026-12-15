"""The outbox (docs/ARCHITECTURE.md section 8) and the figure guard on words that leave the
engine, which agrees with the app's `hasFigure` / `withoutFigures`."""

import pytest

from app.platform import outbox
from app.platform.errors import DataError
from tests.conftest import service_headers

# The app's own examples and edge cases (web/src/features/data/access.ts).
FIGURES = ["Raise collections on Tréppan Tower to 90%", "AED 4.2M overdue", "Q3 close",
           "3 invoices", "Collections fell 12 percent", "١٢ invoices"]
WORDS = ["Raise collections on Tréppan Tower", "Collections below plan, third load",
         "Payables ahead of schedule"]


@pytest.mark.parametrize("words", FIGURES)
def test_words_with_a_figure_are_refused(words):
    assert outbox.has_figure(words)
    with pytest.raises(DataError) as refused:
        outbox.guard_words(words)
    assert refused.value.code == "figure_in_title" and refused.value.status_code == 422


@pytest.mark.parametrize("words", WORDS)
def test_names_and_directions_pass(words):
    assert not outbox.has_figure(words)
    outbox.guard_words(words)


def test_figures_are_taken_out_as_the_app_takes_them_out():
    assert outbox.without_figures("Raise collections on Tréppan Tower to 90%") == \
        "Raise collections on Tréppan Tower to"
    assert outbox.without_figures("AED 4.2M overdue on 3 invoices") == "overdue on invoices"
    assert not outbox.has_figure(outbox.without_figures("Cut 1,200,000 by 15 March"))


@pytest.mark.parametrize("link", ["/data/lens/90", "/data/rooms?value=4200000", "https://x/data",
                                  "/data/lens/a#9", "/evidence/1"])
def test_a_link_carries_ids_only(link):
    with pytest.raises(DataError):
        outbox.guard_link(link)


def test_claim_and_acknowledge_through_the_internal_routes(client, anonymous):
    from app.db import engine

    with engine().begin() as conn:
        first = outbox.emit(conn, "signal.escalated", ["p-1"], "signal",
                            "0b8f5a8e-6c1e-4f7e-9d43-2b1c9a7e5d10",
                            "Tréppan Tower collections below plan, third load",
                            link="/data/lens/signals/0b8f5a8e-6c1e-4f7e-9d43-2b1c9a7e5d10",
                            id_="evt_one")
        assert outbox.emit(conn, "signal.escalated", ["p-1"], "signal", "s", "Repeat",
                           id_="evt_one") == first
        outbox.emit(conn, "task.met", ["p-2"], "task", "t-1", "Target met on the latest load",
                    channels=["app", "email"], bundle=False, id_="evt_two")
        with pytest.raises(DataError):
            outbox.emit(conn, "task.met", ["p-2"], "task", "t-1", "Collections at 91%")
    claim = "/internal/v1/outbox:claim"
    got = anonymous.post(claim, json={"limit": 10}, headers=service_headers("POST", claim))
    assert got.status_code == 200
    events = got.json()["items"]
    assert [e["id"] for e in events] == ["evt_one", "evt_two"]
    assert events[0] == {**events[0], "type": "signal.escalated", "to": ["p-1"],
                         "object": {"type": "signal",
                                    "id": "0b8f5a8e-6c1e-4f7e-9d43-2b1c9a7e5d10"},
                         "text": "Tréppan Tower collections below plan, third load",
                         "channels": ["app"], "bundle": True}
    assert events[1]["bundle"] is False and events[0]["at"].endswith("Z")
    again = anonymous.post(claim, json={}, headers=service_headers("POST", claim))
    assert again.json()["items"] == []  # leased
    ack = "/internal/v1/outbox:ack"
    done = anonymous.post(ack, json={"ids": ["evt_one"]}, headers=service_headers("POST", ack))
    assert done.json() == {"acknowledged": 1}
    with engine().begin() as conn:
        conn.execute(__import__("sqlalchemy").text(
            "UPDATE di.outbox SET claimed_until=now()-interval '1 second'"))
    offered = anonymous.post(claim, json={}, headers=service_headers("POST", claim)).json()
    assert [e["id"] for e in offered["items"]] == ["evt_two"]
    assert client.post(claim, json={}).status_code == 401  # a person cannot claim
