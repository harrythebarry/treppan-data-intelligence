"""Words that leave the engine: names and directions, never a digit. A KPI's own name may hold one ("Receivables over
90 days"), so known numbers are spelled out and anything else is taken out."""

from __future__ import annotations

import calendar
import re

from app.platform.outbox import has_figure, without_figures

ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen").split()
TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")


def spell(number: int) -> str:
    if number < 20:
        return ONES[number]
    return TENS[number // 10] + (f"-{ONES[number % 10]}" if number % 10 else "")


def plain(words: str) -> str:
    """Words with no digit in them: whole numbers under a hundred spelled out, any other figure removed."""
    spelled = re.sub(r"(?<![\d.,])([1-9]?\d)(?![\d%]|[.,]\d)", lambda m: spell(int(m.group(1))), words or "",
                     flags=re.ASCII)
    return without_figures(spelled) if has_figure(spelled) else spelled


def month_word(key: str | None) -> str | None:
    """'2026-10' -> 'October'."""
    found = re.fullmatch(r"\d{4}-(\d{2})", key or "")
    return calendar.month_name[int(found.group(1))] if found else None
