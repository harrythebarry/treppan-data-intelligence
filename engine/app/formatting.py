"""How a figure reads in prose, PDFs and Excel. International grouping, AED, no lakh grouping."""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation

MONTH_DIMENSIONS = {"month", "due_month"}


def decimal(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and len(value) >= 10:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def grouped(number, places):
    text = f"{abs(number):,.{places}f}"
    return ("-" if number < 0 else "") + text


def plain_number(number):
    if number == number.to_integral_value():
        return grouped(number, 0)
    if abs(number) >= 1000:
        return grouped(number, 0)
    return grouped(number, 2).rstrip("0").rstrip(".")


def money(number):
    places = 0 if abs(number) >= 1000 or number == number.to_integral_value() else 2
    return ("-" if number < 0 else "") + "AED " + f"{abs(number):,.{places}f}"


def kind_of(meta, column=None):
    """money, percent, date, month, number or text, from column metadata."""
    meta = meta or {}
    fmt, unit = meta.get("format"), meta.get("unit")
    if fmt == "money" or unit == "AED":
        return "money"
    if fmt == "percent" or unit == "%":
        return "percent"
    if fmt == "date" or meta.get("semantic_role") == "date":
        name = meta.get("dimension") or column or ""
        return "month" if name in MONTH_DIMENSIONS or name.endswith("month") else "date"
    if meta.get("numeric") or fmt == "number":
        return "number"
    return "text"


def format_value(value, meta=None, column=None):
    """One value as a reader sees it: AED 1,234,567; 91.7%; 15 Oct 2026; Oct 2026."""
    if value is None:
        return "not supplied"
    kind = kind_of(meta, column)
    if kind in ("date", "month") or (kind == "text" and isinstance(value, (date, datetime))):
        day = as_date(value)
        if day is None:
            return str(value)
        if kind == "month" and day.day == 1:
            return day.strftime("%b %Y")
        return f"{day.day} {day:%b %Y}"
    number = decimal(value) if kind != "text" else None
    if number is None:
        return str(value)
    if kind == "money":
        return money(number)
    if kind == "percent":
        return f"{number:,.1f}%"
    return plain_number(number)
