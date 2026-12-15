import Decimal from "decimal.js";

/** Display only. Business totals always come from the backend; nothing here adds figures up. */
export const NULL_TEXT = "–";
export const TIMEZONE = "Asia/Dubai";

type Raw = unknown;

const NUMERIC = /^-?\d+(\.\d+)?(e[+-]?\d+)?$/i;

function decimal(value: Raw): Decimal | null {
  if (value === null || value === undefined || value === "") return null;
  if (typeof value === "number") return Number.isFinite(value) ? new Decimal(value) : null;
  if (typeof value === "string" && NUMERIC.test(value.trim())) return new Decimal(value.trim());
  return null;
}

export const isNumeric = (value: Raw) => decimal(value) !== null;

function group(digits: string) {
  return digits.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** International grouping. `places` fixes the decimals; otherwise the value's own decimals are kept. */
export function formatNumber(value: Raw, places?: number): string {
  const d = decimal(value);
  if (!d) return value === null || value === undefined || value === "" ? NULL_TEXT : String(value);
  const fixed = places === undefined ? d.toFixed() : d.toFixed(places);
  const negative = fixed.startsWith("-");
  const [whole, fraction] = (negative ? fixed.slice(1) : fixed).split(".");
  const text = group(whole) + (fraction ? "." + fraction : "");
  return negative && !/^[0.,]+$/.test(text) ? "-" + text : text;
}

/** Money in full, as in tables and the source panel: 1,234,567.00 */
export const formatMoneyFull = (value: Raw) => formatNumber(value, 2);

const SCALES: [number, string][] = [
  [1e9, "B"],
  [1e6, "M"],
  [1e3, "K"],
];

/** Compact magnitude: 469.3M, 2.4K, 950. */
export function abbreviate(value: Raw, places = 1, trim = false): string {
  const d = decimal(value);
  if (!d) return NULL_TEXT;
  const abs = d.abs();
  for (const [size, suffix] of SCALES)
    if (abs.gte(size)) {
      let text = abs.div(size).toFixed(places);
      if (trim) text = text.replace(/\.0+$/, "");
      return (d.isNeg() ? "-" : "") + text + suffix;
    }
  return (d.isNeg() && !abs.isZero() ? "-" : "") + group(abs.toFixed(0));
}

/** Money on tiles: AED 469.3M, -AED 2.4M. */
export function formatMoneyShort(value: Raw, unit = "AED", trim = false): string {
  const d = decimal(value);
  if (!d) return NULL_TEXT;
  const text = abbreviate(d.abs().toFixed(), 1, trim);
  return (d.isNeg() && !d.isZero() ? "-" : "") + unit + " " + text;
}

export function formatPercent(value: Raw, places = 1): string {
  const d = decimal(value);
  return d ? formatNumber(d.toFixed(places)) + "%" : NULL_TEXT;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DATE_ONLY = /^(\d{4})-(\d{2})(?:-(\d{2}))?$/;

/** 17 Nov 2026. Date-only values are read as calendar dates; timestamps are shown in Dubai time. */
export function formatDate(value: Raw, withTime = false): string {
  if (value === null || value === undefined || value === "") return NULL_TEXT;
  const text = String(value);
  const plain = DATE_ONLY.exec(text);
  if (plain) {
    const [, y, m, d] = plain;
    return (d ? Number(d) + " " : "") + MONTHS[Number(m) - 1] + " " + y;
  }
  const parsed = new Date(text.replace(" ", "T"));
  if (Number.isNaN(parsed.getTime())) return text;
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: TIMEZONE,
    day: "numeric",
    month: "short",
    year: "numeric",
    ...(withTime ? { hour: "2-digit", minute: "2-digit", hour12: false } : {}),
  }).format(parsed);
}

/** Nov 2026 */
export function formatMonth(value: Raw): string {
  const plain = DATE_ONLY.exec(String(value ?? ""));
  return plain ? MONTHS[Number(plain[2]) - 1] + " " + plain[1] : value == null ? NULL_TEXT : String(value);
}

/** w/c 16 Nov */
export function formatWeek(value: Raw): string {
  const plain = DATE_ONLY.exec(String(value ?? ""));
  return plain && plain[3]
    ? "w/c " + Number(plain[3]) + " " + MONTHS[Number(plain[2]) - 1]
    : value == null
      ? NULL_TEXT
      : String(value);
}

export type ColumnFormat = {
  label?: string | null;
  format?: string | null;
  unit?: string | null;
  numeric?: boolean;
  dimension?: string | null;
};

/** Which date grain a column carries, from its dimension id or name. */
export function dateGrain(column: string, meta?: ColumnFormat): "week" | "month" | "day" {
  const key = (meta?.dimension ?? column).toLowerCase();
  if (key.includes("week")) return "week";
  if (key.includes("month")) return "month";
  return "day";
}

/** One cell, in full, driven by the column's metadata. */
export function formatCell(value: Raw, column: string, meta?: ColumnFormat): string {
  if (value === null || value === undefined || value === "") return NULL_TEXT;
  const format = meta?.format ?? (meta?.numeric ? "number" : "text");
  if (format === "money") return formatMoneyFull(value);
  if (format === "percent") return formatPercent(value);
  if (format === "number") return formatNumber(value);
  if (format === "date" || (typeof value === "string" && DATE_ONLY.test(value))) {
    const grain = dateGrain(column, meta);
    return grain === "week" ? formatWeek(value) : grain === "month" ? formatMonth(value) : formatDate(value);
  }
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

/** How a missing dimension value reads: "No project", not a blank or a code. */
export function emptyLabel(column: string, meta?: { label?: string | null } | null): string {
  const label = meta?.label || column.replaceAll("_", " ");
  return "No " + label.charAt(0).toLowerCase() + label.slice(1);
}

/** A category label on a chart axis. */
export function formatCategory(value: Raw, column: string, meta?: ColumnFormat): string {
  if (value === null || value === undefined || value === "") return emptyLabel(column, meta);
  return formatCell(value, column, meta);
}

/** A compact value for chart axes: AED 20M, 45%, 1.2K. */
export function formatAxis(value: number, format?: string | null, unit?: string | null): string {
  if (format === "money") return formatMoneyShort(value, unit ?? "AED", true);
  if (format === "percent") return formatNumber(Math.round(value * 10) / 10) + "%";
  return abbreviate(value, 1, true);
}

/** A value with its unit, as a sentence would carry it: AED 1,234,567.00 · 91.7% · 37.8 days. */
export function formatWithUnit(value: Raw, format?: string | null, unit?: string | null): string {
  if (value === null || value === undefined || value === "") return NULL_TEXT;
  if (format === "money") return (unit ?? "AED") + " " + formatMoneyFull(value);
  if (format === "percent" || unit === "%") return formatPercent(value);
  const text = formatNumber(value);
  return unit ? text + " " + unit : text;
}

/** The big figure on a tile, split so the unit can be set smaller. */
export function tileFigure(
  value: Raw,
  format?: string | null,
  unit?: string | null,
): { prefix?: string; text: string; suffix?: string } {
  if (value === null || value === undefined || value === "") return { text: NULL_TEXT };
  if (format === "money") {
    const d = decimal(value);
    if (!d) return { text: String(value) };
    return {
      prefix: (d.isNeg() && !d.isZero() ? "-" : "") + (unit ?? "AED"),
      text: abbreviate(d.abs().toFixed(), 1),
    };
  }
  if (format === "percent" || unit === "%") return { text: formatPercent(value) };
  const one = decimal(value)?.abs().eq(1);
  return { text: formatNumber(value), suffix: (one && unit && /[a-z]s$/.test(unit) ? unit.slice(0, -1) : unit) ?? undefined };
}

/** A tile's figure as one line of text, for labels and aria. */
export function tileText(value: Raw, format?: string | null, unit?: string | null): string {
  const f = tileFigure(value, format, unit);
  return [f.prefix, f.text, f.suffix].filter(Boolean).join(" ").replace(/^-(\S+) /, "-$1 ");
}

export function formatDelta(pct: number | null | undefined): string {
  if (pct === null || pct === undefined || !Number.isFinite(pct)) return NULL_TEXT;
  const sign = pct > 0 ? "+" : pct < 0 ? "−" : "";
  return sign + formatNumber(Math.abs(pct).toFixed(1)) + "%";
}

/** The change on a tile: +5.7% where a percentage exists, otherwise the change itself (+0.6 pts). */
export function compareText(
  compare: { delta?: unknown; delta_pct?: number | null },
  format?: string | null,
  unit?: string | null,
): { text: string; sign: number } {
  if (compare.delta_pct !== null && compare.delta_pct !== undefined)
    return { text: formatDelta(compare.delta_pct), sign: Math.sign(compare.delta_pct) };
  const d = decimal(compare.delta);
  if (!d) return { text: NULL_TEXT, sign: 0 };
  const sign = d.isZero() ? 0 : d.isNeg() ? -1 : 1;
  const mark = sign > 0 ? "+" : sign < 0 ? "−" : "";
  const abs = d.abs().toFixed();
  if (format === "percent" || unit === "%") return { text: mark + formatNumber(d.abs().toFixed(1)) + " pts", sign };
  if (format === "money") return { text: mark + formatMoneyShort(abs, unit ?? "AED"), sign };
  return { text: mark + formatNumber(abs) + (unit ? " " + unit : ""), sign };
}

export function formatPeriod(period?: { date_from?: string | null; date_to?: string | null } | null) {
  if (!period?.date_from && !period?.date_to) return null;
  if (period.date_from && period.date_to)
    return formatDate(period.date_from) + " – " + formatDate(period.date_to);
  return period.date_from ? "From " + formatDate(period.date_from) : "To " + formatDate(period.date_to);
}

export const humanize = (key: string) =>
  key.replaceAll("_", " ").replace(/^\w/, (c) => c.toUpperCase());
