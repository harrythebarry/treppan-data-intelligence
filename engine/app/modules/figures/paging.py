"""Cursor pages over a list already in memory (the KPI catalogue, the widget library)."""

from __future__ import annotations

from collections.abc import Sequence

from app.platform.errors import DataError
from app.platform.http import PageParams, paged


def page_of(items: Sequence, page: PageParams) -> dict:
    after = page.after
    start = 0
    if after is not None:
        if len(after) != 1 or not isinstance(after[0], int) or after[0] < 0:
            raise DataError("invalid", "The cursor is not valid.")
        start = after[0] + 1
    window = [(i, item) for i, item in enumerate(items)][start:start + page.limit + 1]
    return paged(window, page.limit, key=lambda pair: (pair[0],), present=lambda pair: pair[1])
