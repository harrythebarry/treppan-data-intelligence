"""A reason is kept without its figures, except where it says why access or the plumbing changed."""

import pytest

from app.db import engine
from app.platform import audit


@pytest.mark.parametrize("kind,kept", [("signal", "They still owe this month"), ("kpi", "They still owe this month"),
                                       ("role", "They still owe AED 87,654 this month")])
def test_a_reason_keeps_its_figures_only_where_no_figure_can_be_meant(client, kind, kept):
    with engine().begin() as conn:
        audit.record(conn, f"{kind}.changed", kind, "x-reason", reason="They still owe AED 87,654 this month")
        assert audit.events(conn, kind, "x-reason")[0]["reason"] == kept


@pytest.mark.parametrize("typed,kept", [
    ("AED 87654321", ""), ("Owed AED 12.5 million now", "Owed now"), ("87654321", ""), ("Over 1,250,000", "Over"),
    ("Below 90%", "Below"), ("12M late", "late"), ("2026-10-31", "2026-10-31"), ("06:30", "06:30"), ("90+ days", "90+ days"),
    ("Lake Central 2", "Lake Central 2"), ("PRJ-00123", "PRJ-00123"), ("Q3 2026", "Q3 2026"),
    ("12345678-1234-4234-8234-123456789012", "12345678-1234-4234-8234-123456789012")])
def test_an_amount_somebody_typed_is_not_kept_and_ids_dates_and_codes_are(client, typed, kept):
    with engine().begin() as conn:
        audit.record(conn, "page.updated", "page", "x-typed", after={"filters": {"cross": typed}, "tiles": [typed], "version": 12345})
        assert audit.events(conn, "page", "x-typed")[0]["after"] == {"filters": {"cross": kept}, "tiles": [kept], "version": 12345}
