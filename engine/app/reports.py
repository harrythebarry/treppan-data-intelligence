"""Trusted local PDF and Excel rendering. Models never supply markup, chart code or figures."""

import base64
import hashlib
import math
import re
from datetime import datetime
from io import BytesIO
from pathlib import Path
from threading import Lock
from zoneinfo import ZoneInfo

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import escape
from matplotlib.ticker import FuncFormatter
from playwright.sync_api import sync_playwright

from app.config import settings
from app.errors import ServiceError
from app.formatting import as_date, decimal, format_value, kind_of
from app.platform.actor import DOMAINS

PLOT_LOCK = Lock()
COLORS = ["#4f6d9a", "#7fa37a", "#c98e5c", "#8a7bb5", "#5a9aa8", "#b5737a", "#9c9c6a"]
INK, MUTED, PAPER = "#25303d", "#66727f", "#ffffff"


def column_label(chart, key):
    return (chart["data"].get("column_metadata", {}).get(key, {}).get("label")
            or key.replace("_", " ").capitalize())


def numeric(value):
    if value is None:
        return float("nan")
    try:
        result = float(value)
        if not math.isfinite(result):
            raise ValueError()
        return result
    except (ValueError, TypeError, OverflowError) as error:
        raise ServiceError("invalid_chart", "Cannot draw a non-numerical figure.", 422) from error


def compact(value, _position=None):
    size = abs(value)
    for limit, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if size >= limit:
            return f"{value / limit:,.1f}{suffix}"
    return f"{value:,.0f}" if size >= 10 or value == int(value) else f"{value:,.1f}"


def category(chart, row, key):
    meta = chart["data"].get("column_metadata", {}).get(key, {})
    return format_value(row.get(key), meta, key)[:34]


def pivot(chart, rows):
    """Long-format rows (x, series, one figure) as categories by series."""
    x, series, y = chart["x"], chart["series"], chart["y"][0]
    xs = list(dict.fromkeys(category(chart, r, x) for r in rows))
    names = list(dict.fromkeys(category(chart, r, series) for r in rows))
    values = {(category(chart, r, x), category(chart, r, series)): numeric(r.get(y)) for r in rows}
    groups = [(name, [values.get((xx, name), 0.0) for xx in xs]) for name in names]
    groups = [(name, [0.0 if v != v else v for v in vals]) for name, vals in groups]
    return xs, [g for g in groups if any(g[1])] or groups


def draw_parts(ax, chart, rows):
    x, y = chart["x"], chart["y"]
    values = [numeric(r.get(y[0])) for r in rows]
    labels = [category(chart, r, x) for r in rows]
    if any(v < 0 for v in values) or sum(v for v in values if v == v) <= 0:
        return False
    if chart["kind"] == "treemap":
        from matplotlib.patches import Rectangle

        def tile(items, x0=0, y0=0, width=1, height=1):
            if len(items) == 1:
                label, value, index = items[0]
                ax.add_patch(Rectangle((x0, y0), width, height,
                                       facecolor=COLORS[index % len(COLORS)],
                                       edgecolor=PAPER, linewidth=2))
                if width * height > 0.025:
                    ax.text(x0 + width / 2, y0 + height / 2, label[:28], ha="center",
                            va="center", fontsize=8, color=PAPER)
                return
            middle = max(1, len(items) // 2)
            ratio = sum(v for _, v, _ in items[:middle]) / sum(v for _, v, _ in items)
            if width >= height:
                tile(items[:middle], x0, y0, width * ratio, height)
                tile(items[middle:], x0 + width * ratio, y0, width * (1 - ratio), height)
            else:
                tile(items[:middle], x0, y0, width, height * ratio)
                tile(items[middle:], x0, y0 + height * ratio, width, height * (1 - ratio))

        tile(sorted([(lbl, v, i) for i, (lbl, v) in enumerate(zip(labels, values)) if v > 0],
                    key=lambda item: -item[1]))
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        ax.axis("off")
        return True
    wedges, _ = ax.pie(values, colors=[COLORS[i % len(COLORS)] for i in range(len(values))],
                       startangle=90,
                       wedgeprops={"width": 0.43} if chart["kind"] == "donut" else {})
    ax.legend(wedges, labels, loc="center left", bbox_to_anchor=(1, 0.5), fontsize=8,
              frameon=False)
    ax.axis("equal")
    return True


def draw_waterfall(ax, chart, rows):
    x, y = chart["x"], chart["y"][0]
    level, labels = 0.0, []
    for index, row in enumerate(rows):
        value = numeric(row.get(y))
        role = row.get("bridge_role", "movement")
        if role in ("opening", "closing"):
            ax.bar(index, value, color="#8592a3")
            level = value
        else:
            ax.bar(index, value, bottom=level, color=COLORS[1] if value >= 0 else COLORS[5])
            level += value
        labels.append(category(chart, row, x))
    ax.set_xticks(range(len(rows)), labels, rotation=35, ha="right", fontsize=7)
    ax.yaxis.set_major_formatter(FuncFormatter(compact))


def draw_combo(ax, chart, rows):
    x, line = chart["x"], set(chart.get("line") or [])
    bars = [k for k in chart["y"] if k not in line]
    labels = [category(chart, r, x) for r in rows]
    width = 0.8 / max(len(bars), 1)
    for i, key in enumerate(bars):
        ax.bar([p + i * width - 0.4 + width / 2 for p in range(len(rows))],
               [numeric(r.get(key)) for r in rows], width=width, color=COLORS[i % len(COLORS)],
               label=column_label(chart, key))
    ax.yaxis.set_major_formatter(FuncFormatter(compact))
    other = ax.twinx()
    for i, key in enumerate(k for k in chart["y"] if k in line):
        other.plot(range(len(rows)), [numeric(r.get(key)) for r in rows], marker="o",
                   color=COLORS[(len(bars) + i + 1) % len(COLORS)],
                   label=column_label(chart, key))
    other.spines[["top"]].set_visible(False)
    other.yaxis.set_major_formatter(FuncFormatter(compact))
    other.tick_params(colors=INK, labelsize=7)
    ax.set_xticks(range(len(rows)), labels, rotation=35, ha="right", fontsize=7)
    handles = ax.get_legend_handles_labels()
    extra = other.get_legend_handles_labels()
    ax.legend(handles[0] + extra[0], handles[1] + extra[1], fontsize=7, frameon=False)


def draw_bars(ax, chart, rows, vertical):
    x, y = chart["x"], chart["y"]
    labels = [category(chart, r, x) for r in rows]
    stacked = chart["kind"] == "stacked_bar"
    if stacked and chart.get("series"):
        labels, groups = pivot(chart, rows)
    else:
        groups = [(column_label(chart, key), [numeric(r.get(key)) for r in rows]) for key in y]
    positions = list(range(len(labels)))
    width = 0.8 if stacked else 0.8 / max(len(groups), 1)
    base = [0.0] * len(labels)
    for i, (name, values) in enumerate(groups):
        values = [0.0 if v != v else v for v in values]
        offset = 0 if stacked else i * width - 0.4 + width / 2
        place = [p + offset for p in positions]
        draw = ax.bar if vertical else ax.barh
        size = {"width": width} if vertical else {"height": width}
        draw(place, values, **size, color=COLORS[i % len(COLORS)], label=name,
             **({"bottom": base} if vertical else {"left": base}) if stacked else {})
        if stacked:
            base = [b + v for b, v in zip(base, values)]
    axis = ax.yaxis if vertical else ax.xaxis
    axis.set_major_formatter(FuncFormatter(compact))
    if vertical:
        ax.set_xticks(positions, labels, rotation=35, ha="right", fontsize=7)
    else:
        ax.set_yticks(positions, labels, fontsize=7)
        ax.invert_yaxis()
    if len(groups) > 1:
        ax.legend(fontsize=7, frameon=False)


def graph_image(chart, rows=None):
    rows = rows if rows is not None else chart["data"]["rows"]
    kind = chart["kind"]
    if kind in ("bar", "stacked_bar") and not chart.get("series"):
        rows = rows[:15]
    if not rows or kind == "table" or not chart.get("x") or not chart.get("y"):
        return None
    with PLOT_LOCK:
        horizontal = kind in ("bar", "stacked_bar") and not chart.get("series")
        height = max(1.8, min(4.2, 0.28 * len(rows) + 1.2)) if horizontal else 3.4
        fig, ax = plt.subplots(figsize=(8.4, height), layout="constrained")
        try:
            fig.set_facecolor(PAPER)
            ax.set_facecolor(PAPER)
            ax.tick_params(colors=INK, labelsize=7)
            if kind == "heatmap" and chart.get("series"):
                xs, groups = pivot(chart, rows)
                image = ax.imshow([values for _, values in groups], cmap="Blues", aspect="auto")
                ax.set_xticks(range(len(xs)), xs, rotation=35, ha="right", fontsize=7)
                ax.set_yticks(range(len(groups)), [g for g, _ in groups], fontsize=7)
                fig.colorbar(image, ax=ax, format=FuncFormatter(compact))
            elif kind in ("pie", "donut", "treemap"):
                if not draw_parts(ax, chart, rows):
                    return None
            elif kind == "waterfall":
                draw_waterfall(ax, chart, rows)
            elif kind == "combo":
                draw_combo(ax, chart, rows)
            elif kind in ("line", "area"):
                labels = [category(chart, r, chart["x"]) for r in rows]
                for i, key in enumerate(chart["y"]):
                    values = [numeric(r.get(key)) for r in rows]
                    ax.plot(range(len(rows)), values, marker="o", markersize=3,
                            color=COLORS[i % len(COLORS)], label=column_label(chart, key))
                    if kind == "area":
                        ax.fill_between(range(len(rows)), values, alpha=0.15,
                                        color=COLORS[i % len(COLORS)])
                ax.set_xticks(range(len(rows)), labels, rotation=35, ha="right", fontsize=7)
                ax.yaxis.set_major_formatter(FuncFormatter(compact))
                if len(chart["y"]) > 1:
                    ax.legend(fontsize=7, frameon=False)
            else:
                draw_bars(ax, chart, rows, vertical=kind == "column" or (
                    kind == "stacked_bar" and bool(chart.get("series"))))
            if kind not in ("pie", "donut", "treemap"):
                ax.spines[["top", "right"]].set_visible(False)
                ax.grid(axis="y" if kind != "bar" else "x", alpha=0.15)
                ax.set_axisbelow(True)
            output = BytesIO()
            fig.savefig(output, format="png", dpi=150)
            return "data:image/png;base64," + base64.b64encode(output.getvalue()).decode()
        finally:
            plt.close(fig)


def table_view(chart, limit=20):
    data = chart["data"]
    metadata = data.get("column_metadata", {})
    columns = [c for c in data["columns"] if c != "bridge_role"]
    rows = [["–" if row.get(c) is None else format_value(row.get(c), metadata.get(c), c)
             for c in columns] for row in data["rows"][:limit]]
    numeric_columns = [kind_of(metadata.get(c), c) in ("money", "percent", "number")
                       for c in columns]
    return {"headers": [column_label(chart, c) for c in columns], "rows": rows,
            "numeric": numeric_columns, "more": max(0, len(data["rows"]) - limit)}


# A person may see a figure and still not be allowed to export it, so a file says export, not data.
CLOSED = "Outside your export access"


def covers_text(actor):
    """Which part of the group a person's export covers, or None when it is all of it. A file is passed on, and
    "Cash" for one company must not be read as the group's."""
    if not actor.is_person:
        return None
    opened = [rows for rows in (actor.scope_for(d, "export") for d in DOMAINS) if rows != ()]
    if all(rows == "*" for rows in opened):
        return None
    parts = set()
    for rows in opened:
        if rows == "*":
            parts.add("the whole group for some figures")
            continue
        for grant in rows:
            where = "" if grant.projects is None else f" (projects {', '.join(sorted(grant.projects))})"
            parts.add(grant.business + where)
    return "Only " + ", ".join(sorted(parts))


def tile_view(tile):
    if tile.get("closed"):
        return {"label": tile["label"], "value": CLOSED, "closed": True, "signoff": None,
                "compare": None}
    compare = tile.get("compare") or None
    line = None
    if compare and compare.get("value") is not None:
        change = format_value(compare.get("delta"), tile)
        percent = compare.get("delta_pct")
        line = f"Against the {compare['label']}: {change}" + (
            f" ({'+' if percent > 0 else ''}{percent:.1f}%)" if percent is not None else "")
    return {"label": tile["label"], "value": format_value(tile.get("value"), tile),
            "signoff": (tile.get("signoff") or {}).get("label"), "compare": line}


def prepared(charts):
    return [dict(c, image=graph_image(c), view=table_view(c)) for c in charts]


def filters_text(filters):
    from app.semantic_model import COMPARE_MODES, period_label

    parts = []
    for key, value in (filters or {}).items():
        if value in (None, "", []):
            continue
        if key == "period":
            parts.append(period_label(value))
        elif key == "compare":
            parts.append("Compared with: " + COMPARE_MODES.get(value, value).lower())
        elif key in ("date_from", "date_to"):
            parts.append(("From " if key == "date_from" else "To ")
                         + format_value(value, {"format": "date"}))
        else:
            name = key.removeprefix("where.")
            parts.append(f"{name.replace('_', ' ').capitalize()}: "
                         + (", ".join(value) if isinstance(value, list) else str(value)))
    return " · ".join(parts)


def render_html(spec):
    provenance = spec.get("provenance") or {}
    if spec.get("sections"):
        sections = [{"title": s["title"], "description": s.get("description"),
                     "tiles": [tile_view(t) for t in s.get("tiles", [])],
                     "charts": prepared(s.get("charts", []))} for s in spec["sections"]]
    else:
        sections = [{"title": None, "description": None,
                     "tiles": [tile_view(t) for t in spec.get("cards", [])],
                     "charts": prepared(spec.get("charts", []))}]
    env = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"),
                      autoescape=select_autoescape(["html"]))
    return env.get_template("report.html").render(
        report=spec, sections=sections, provenance=provenance,
        as_of=format_value(provenance.get("as_of"), {"format": "date"})
        if provenance.get("as_of") else None,
        filters=filters_text(provenance.get("filters")), covers=provenance.get("covers"),
        signoff=(spec.get("signoff") or {}).get("label"),
        attention=spec.get("attention") or {}, notes=spec.get("notes") or [])


def footer(spec):
    provenance = spec.get("provenance") or {}
    parts = ["Treppan Finance on Syncra OS"]
    if provenance.get("as_of"):
        parts.append("As of " + format_value(provenance["as_of"], {"format": "date"}))
    if provenance.get("load_label"):
        parts.append("Load " + str(provenance["load_label"]))
    if provenance.get("exported_by"):
        parts.append("Exported by " + str(provenance["exported_by"]))
    if provenance.get("covers"):
        parts.append(str(provenance["covers"]))
    if provenance.get("sample"):
        parts.append("Sample data")
    text = escape(" · ".join(parts))
    return ('<div style="width:100%;font:8px Arial,Helvetica,sans-serif;color:#66727f;'
            'text-align:center">'
            f'{text} · <span class="pageNumber"></span> / <span class="totalPages"></span></div>')


def destination(export_id, lease_token, name):
    relative = Path(str(export_id)) / str(lease_token) / name
    path = settings().export_dir / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    return relative, path


def finished(export_id, relative, path, spec, fmt):
    return {
        "status": "succeeded", "type": "export", "format": fmt, "export_id": str(export_id),
        "relative_path": str(relative), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "download_url": f"/api/v1/exports/{export_id}/download",
        "provenance": spec.get("provenance", {}),
    }


def render_pdf(spec, export_id, lease_token):
    relative, path = destination(export_id, lease_token, "report.pdf")
    html = render_html(spec)
    path.with_suffix(".html").write_text(html, encoding="utf-8")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--disable-dev-shm-usage"])
        try:
            context = browser.new_context(java_script_enabled=False)
            context.route("**/*", lambda route: route.abort())
            page = context.new_page()
            page.set_content(html, wait_until="load", timeout=15000)
            page.pdf(path=str(path), format="A4", print_background=True,
                     margin={"top": "14mm", "bottom": "16mm", "left": "14mm", "right": "14mm"},
                     display_header_footer=True, header_template="<span></span>",
                     footer_template=footer(spec))
        finally:
            browser.close()
    return finished(export_id, relative, path, spec, "pdf")


# ---------------------------------------------------------------- Excel

NUMBER_FORMATS = {"money": "#,##0.00", "percent": '0.0"%"', "number": "#,##0.##",
                  "date": "d mmm yyyy", "month": "mmm yyyy"}


def sheet_name(title, used):
    base = re.sub(r"[\[\]:*?/\\]", " ", title or "Data").strip()[:28].strip() or "Data"
    name, index = base, 2
    while name.lower() in used:
        name = f"{base[:25]} {index}"
        index += 1
    used.add(name.lower())
    return name


def cell_value(value, meta, column):
    kind = kind_of(meta, column)
    if value is None:
        return None, None
    if kind in ("money", "percent", "number"):
        number = decimal(value)
        return (number, NUMBER_FORMATS[kind]) if number is not None else (str(value), None)
    if kind in ("date", "month"):
        day = as_date(value)
        return (day, NUMBER_FORMATS[kind]) if day else (str(value), None)
    return str(value), None


def figures_table(tiles):
    rows = []
    for tile in tiles:
        compare = tile.get("compare") or {}
        if tile.get("closed"):
            rows.append({"figure": tile["label"], "signoff": CLOSED})
            continue
        rows.append({"figure": tile["label"], "value": tile.get("value"),
                     "unit": tile.get("unit"), "compared_with": compare.get("label"),
                     "previous": compare.get("value"), "change": compare.get("delta"),
                     "signoff": (tile.get("signoff") or {}).get("label")})
    meta = {"figure": {"label": "Figure"}, "unit": {"label": "Unit"},
            "compared_with": {"label": "Compared with"}, "signoff": {"label": "Sign-off"}}
    return rows, meta


def write_table(sheet, title, columns, labels, rows, metas, row_meta=None):
    from openpyxl.styles import Font

    sheet.append([title])
    sheet["A1"].font = Font(bold=True, size=13)
    sheet.append(labels)
    for cell in sheet[2]:
        cell.font = Font(bold=True)
    for row in rows:
        values = []
        for column in columns:
            meta = (row_meta(row, column) if row_meta else None) or metas.get(column) or {}
            values.append(cell_value(row.get(column), meta, column))
        sheet.append([v for v, _ in values])
        for cell, (_, fmt) in zip(sheet[sheet.max_row], values):
            if fmt:
                cell.number_format = fmt
    for index, label in enumerate(labels, 1):
        width = max([len(str(label))] + [len(str(r.get(columns[index - 1]) or ""))
                                          for r in rows[:50]])
        sheet.column_dimensions[sheet.cell(2, index).column_letter].width = min(48, width + 3)


def render_xlsx(spec, export_id, lease_token):
    from openpyxl import Workbook
    from openpyxl.styles import Font

    relative, path = destination(export_id, lease_token, "export.xlsx")
    provenance = spec.get("provenance") or {}
    book = Workbook()
    about = book.active
    about.title = "About"
    about.append([spec.get("title") or "Treppan Finance"])
    about["A1"].font = Font(bold=True, size=14)
    as_of = as_date(provenance.get("as_of"))
    details = [("As of", as_of), ("Load", provenance.get("load_label")),
               ("Filters", filters_text(provenance.get("filters")) or "None"),
               ("Covers", provenance.get("covers")),
               ("Answer route", spec.get("route_label")),
               ("Sign-off", (spec.get("signoff") or {}).get("label")),
               ("Source", "Treppan Finance on Syncra OS"),
               ("Exported", datetime.now(ZoneInfo(settings().app_timezone)).strftime(
                   "%d %b %Y %H:%M")), ("Exported by", provenance.get("exported_by"))]
    if provenance.get("sample"):
        details.insert(0, ("Sample data", "Every figure in this file is generated sample data."))
    for label, value in details:
        if value is not None:
            about.append([label, value])
            if label == "As of":
                about.cell(about.max_row, 2).number_format = NUMBER_FORMATS["date"]
    about.column_dimensions["A"].width = 16
    about.column_dimensions["B"].width = 60
    used = {"about"}
    # A sheet has no headings: each figure names its section, and each table its own, when there are several.
    sections = spec.get("sections", [])
    several = len({s.get("title") for s in sections}) > 1
    tiles = spec.get("cards") or [t for s in sections for t in s.get("tiles", [])]
    if tiles:
        rows, metas = figures_table(tiles)
        columns = ["figure", "value", "unit", "compared_with", "previous", "change", "signoff"]
        labels = ["Figure", "Value", "Unit", "Compared with", "Previous", "Change", "Sign-off"]
        if several and not spec.get("cards"):
            named = [s.get("title") for s in sections for _ in s.get("tiles", [])]
            rows = [dict(row, section=title) for row, title in zip(rows, named, strict=True)]
            columns, labels = [*columns, "section"], [*labels, "Section"]      # last, so no column moves
            metas["section"] = {"label": "Section"}
        drawn = {id(row): tile for row, tile in zip(rows, tiles, strict=True)}     # two sections may name a figure alike
        write_table(book.create_sheet(sheet_name("Figures", used)), "Figures", columns,
                    labels, rows, metas,
                    row_meta=lambda row, column: drawn[id(row)]
                    if column in ("value", "previous", "change") else None)
    charts = [(c, None) for c in spec.get("charts") or []] or [
        (c, s.get("title") if several else None) for s in sections for c in s.get("charts", [])]
    items = [(c["title"], c["data"], section) for c, section in charts] or [
        (d.get("title") or "Data", d, None) for d in spec.get("datasets", []) if d.get("columns")]
    for title, data, section in items:
        metadata = data.get("column_metadata", {})
        columns = [c for c in data["columns"] if c != "bridge_role"]
        labels = [metadata.get(c, {}).get("label") or c.replace("_", " ").capitalize()
                  for c in columns]
        write_table(book.create_sheet(sheet_name(title, used)),
                    f"{section}: {title}" if section else title, columns, labels,
                    data["rows"], metadata)
        if data.get("closed"):
            book.worksheets[-1].append([CLOSED])
    book.save(path)
    return finished(export_id, relative, path, spec, "xlsx")


def render_export(spec, export_id, lease_token, fmt="pdf"):
    return (render_xlsx if fmt == "xlsx" else render_pdf)(spec, export_id, lease_token)

