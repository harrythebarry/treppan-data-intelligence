/* oxlint-disable react/only-export-components, react/refs, react-hooks/exhaustive-deps, typescript/no-explicit-any -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { useEffect, useMemo, useRef, useState } from "react";
import * as echarts from "echarts/core";
import { BarChart, HeatmapChart, LineChart, PieChart, TreemapChart } from "echarts/charts";
import {
  AriaComponent,
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  MarkPointComponent,
  TooltipComponent,
  VisualMapComponent,
} from "echarts/components";
import { LegacyGridContainLabel } from "echarts/features";
import { CanvasRenderer } from "echarts/renderers";
import type { Chart } from "../lib/contracts";
import {
  columnLabel,
  comboParts,
  elideShared,
  meta,
  num,
  pivot,
  waterfall,
} from "../lib/chart";
import { formatAxis, formatCategory, formatWithUnit } from "../lib/format";

echarts.use([
  LegacyGridContainLabel,
  BarChart,
  LineChart,
  PieChart,
  TreemapChart,
  HeatmapChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  MarkLineComponent,
  MarkPointComponent,
  VisualMapComponent,
  DataZoomComponent,
  AriaComponent,
  CanvasRenderer,
]);

export const DRAWABLE = [
  "bar",
  "column",
  "stacked_bar",
  "line",
  "area",
  "donut",
  "pie",
  "treemap",
  "waterfall",
  "combo",
  "heatmap",
];

type Theme = {
  dark: boolean;
  series: string[];
  ink: string;
  muted: string;
  grid: string;
  axis: string;
  surface: string;
  good: string;
  bad: string;
  total: string;
  tooltipBg: string;
  tooltipBorder: string;
  sequential: string[];
  ordinal: string[];
};

/** The app's theme is `data-theme` on the `.di-app` root, and the colour tokens are defined there, so read both from the chart's own element. */
export const themeRoot = (node: Element | null): HTMLElement | null => node?.closest<HTMLElement>(".di-app") ?? null;
export const themeOf = (node: Element | null): string => themeRoot(node)?.dataset.theme ?? "light";

function readTheme(node: HTMLElement): Theme {
  const style = getComputedStyle(node);
  const v = (name: string, fallback: string) => style.getPropertyValue(name).trim() || fallback;
  return {
    dark: themeOf(node) === "dark",
    series: [1, 2, 3, 4, 5, 6, 7, 8].map((i) => v(`--series-${i}`, "#2a78d6")),
    ink: v("--foreground", "#171b21"),
    muted: v("--chart-ink", "#657080"),
    grid: v("--chart-grid", "#e3e7ed"),
    axis: v("--chart-axis", "#c3c8cf"),
    surface: v("--surface", "#ffffff"),
    good: v("--chart-good", "#1f8a4c"),
    bad: v("--chart-bad", "#d03b3b"),
    total: v("--chart-total", "#2a78d6"),
    tooltipBg: v("--surface", "#ffffff"),
    tooltipBorder: v("--border", "#e3e6ea"),
    sequential: [v("--seq-1", "#cde2fb"), v("--seq-2", "#6da7ec"), v("--seq-3", "#1c5cab")],
    ordinal: [1, 2, 3, 4, 5].map((i) => v(`--ord-${i}`, "#2a78d6")),
  };
}

/** A vertical gradient from the series colour to transparent, under a line or an area. */
function fade(color: string, opacity: number) {
  return new echarts.graphic.LinearGradient(0, 0, 0, 1, [
    { offset: 0, color: withAlpha(color, opacity) },
    { offset: 1, color: withAlpha(color, 0) },
  ]);
}

function withAlpha(color: string, alpha: number) {
  const hex = color.trim().replace("#", "");
  if (!/^[0-9a-f]{6}$/i.test(hex)) return color;
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16));
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

const esc = (s: unknown) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);

/** Full value with unit, from the column's own metadata. */
function full(chart: Chart, column: string, value: unknown) {
  const m = meta(chart, column);
  return formatWithUnit(value, m?.format, m?.unit);
}

function axisFor(chart: Chart, column: string | undefined, theme: Theme, extra: object = {}) {
  const m = column ? meta(chart, column) : undefined;
  return {
    type: "value",
    splitNumber: 4,
    axisLabel: {
      color: theme.muted,
      fontSize: 11,
      hideOverlap: true,
      formatter: (v: number) => formatAxis(v, m?.format, m?.unit),
    },
    splitLine: { lineStyle: { color: theme.grid, type: [4, 4] } },
    axisLine: { show: false },
    axisTick: { show: false },
    ...extra,
  };
}

function categoryAxis(labels: string[], theme: Theme, horizontal: boolean) {
  return {
    type: "category",
    data: elideShared(labels),
    inverse: horizontal,
    axisLabel: {
      color: theme.muted,
      fontSize: 11,
      width: horizontal ? 150 : 96,
      overflow: "truncate",
      hideOverlap: true,
    },
    axisTick: { show: false },
    axisLine: { show: true, onZero: true, lineStyle: { color: theme.axis } },
  };
}

function rowTooltip(
  chart: Chart,
  labels: string[],
  entries: (index: number) => { color: string; name: string; text: string }[],
) {
  return (params: any) => {
    const list = Array.isArray(params) ? params : [params];
    const index = list[0]?.dataIndex ?? 0;
    const lines = entries(index)
      .filter((e) => e.text !== "–")
      .map(
        (e) =>
          `<div class="ct-row"><span class="ct-dot" style="background:${e.color}"></span>${esc(e.name)}<b>${esc(e.text)}</b></div>`,
      )
      .join("");
    return `<div class="ct"><div class="ct-title">${esc(labels[index] ?? chart.title)}</div>${lines}</div>`;
  };
}

/** ECharts options for every chart kind in the contract. */
export function chartOptions(chart: Chart, theme: Theme): any {
  const reduced = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const base: any = {
    color: theme.series,
    textStyle: { fontFamily: "Inter Variable, Inter, system-ui, sans-serif", color: theme.muted },
    animation: !reduced,
    animationDuration: 350,
    aria: { enabled: true, description: chart.title + (chart.note ? ". " + chart.note : "") },
    tooltip: {
      trigger: "axis",
      confine: true,
      axisPointer: { type: "shadow", shadowStyle: { color: theme.dark ? "rgba(255,255,255,0.04)" : "rgba(23,27,33,0.04)" } },
      backgroundColor: theme.tooltipBg,
      borderColor: theme.tooltipBorder,
      padding: [8, 10],
      textStyle: { color: theme.ink, fontSize: 12 },
      extraCssText: "box-shadow: 0 12px 32px -8px rgba(9,9,11,0.25); border-radius: 10px;",
    },
    grid: { top: 16, bottom: 8, left: 8, right: 20, containLabel: true },
  };
  const x = chart.x ?? chart.data.columns[0];
  const rows = chart.data.rows;
  const legend = (show: boolean) =>
    show
      ? {
          top: 0,
          left: 0,
          type: "scroll",
          icon: "roundRect",
          itemWidth: 10,
          itemHeight: 10,
          textStyle: { color: theme.muted, fontSize: 11 },
        }
      : undefined;

  if (chart.kind === "donut" || chart.kind === "pie" || chart.kind === "treemap") {
    const y = chart.y[0];
    const data = rows.map((row) => ({
      name: formatCategory(row[x], x, meta(chart, x)),
      value: num(row[y]),
      raw: row[x],
    }));
    const tooltip = {
      ...base.tooltip,
      trigger: "item",
      formatter: (p: any) =>
        `<div class="ct"><div class="ct-title">${esc(p.name)}</div><div class="ct-row">${esc(columnLabel(chart, y))}<b>${esc(full(chart, y, p.value))}</b></div>${p.percent !== undefined ? `<div class="ct-row">Share<b>${p.percent}%</b></div>` : ""}</div>`,
    };
    if (chart.kind === "treemap")
      return {
        ...base,
        tooltip,
        series: [
          {
            type: "treemap",
            data: data.filter((d) => (d.value ?? 0) > 0),
            roam: false,
            nodeClick: false,
            breadcrumb: { show: false },
            top: 4,
            bottom: 4,
            left: 4,
            right: 4,
            colorMappingBy: "index",
            color: theme.series,
            label: {
              show: true,
              color: "#fff",
              fontSize: 11,
              formatter: (p: any) => `${p.name}\n${formatAxis(p.value, meta(chart, y)?.format, meta(chart, y)?.unit)}`,
            },
            itemStyle: { borderColor: theme.surface, borderWidth: 2, gapWidth: 2, borderRadius: 4 },
          },
        ],
      };
    return {
      ...base,
      tooltip,
      legend: { ...legend(true), top: undefined, bottom: 0 },
      series: [
        {
          type: "pie",
          radius: chart.kind === "donut" ? ["46%", "70%"] : ["0%", "70%"],
          center: ["50%", "45%"],
          data: data.filter((d) => (d.value ?? 0) > 0),
          label: { color: theme.muted, fontSize: 11, formatter: "{d}%" },
          labelLine: { lineStyle: { color: theme.axis } },
          itemStyle: { borderColor: theme.surface, borderWidth: 2, borderRadius: 3 },
          emphasis: { scaleSize: 4 },
        },
      ],
    };
  }

  if (chart.kind === "heatmap") {
    const series = chart.series ?? chart.data.columns.find((c) => c !== x && !meta(chart, c)?.numeric) ?? x;
    const y = chart.y[0];
    const xs = [...new Set(rows.map((r) => String(r[x] ?? "")))];
    const ys = [...new Set(rows.map((r) => String(r[series] ?? "")))];
    const values = rows.map((r) => num(r[y]) ?? 0);
    return {
      ...base,
      grid: { top: 8, bottom: 56, left: 8, right: 16, containLabel: true },
      tooltip: {
        ...base.tooltip,
        trigger: "item",
        formatter: (p: any) => {
          const r = rows[p.dataIndex];
          return `<div class="ct"><div class="ct-title">${esc(formatCategory(r?.[series], series, meta(chart, series)))} · ${esc(formatCategory(r?.[x], x, meta(chart, x)))}</div><div class="ct-row">${esc(columnLabel(chart, y))}<b>${esc(full(chart, y, r?.[y]))}</b></div></div>`;
        },
      },
      xAxis: { ...categoryAxis(xs.map((v) => formatCategory(v, x, meta(chart, x))), theme, false), splitArea: { show: false } },
      yAxis: { ...categoryAxis(ys.map((v) => formatCategory(v, series, meta(chart, series))), theme, true) },
      visualMap: {
        min: Math.min(0, ...values),
        max: Math.max(1, ...values),
        orient: "horizontal",
        left: "center",
        bottom: 0,
        itemHeight: 120,
        itemWidth: 8,
        textStyle: { color: theme.muted, fontSize: 10 },
        formatter: (v: number) => formatAxis(v, meta(chart, y)?.format, meta(chart, y)?.unit),
        inRange: { color: theme.sequential },
      },
      series: [
        {
          type: "heatmap",
          data: rows.map((r) => [xs.indexOf(String(r[x] ?? "")), ys.indexOf(String(r[series] ?? "")), num(r[y])]),
          itemStyle: { borderColor: theme.surface, borderWidth: 2, borderRadius: 3 },
        },
      ],
    };
  }

  if (chart.kind === "waterfall") {
    const y = chart.y[0];
    const steps = waterfall(chart);
    const labels = steps.map((s) => s.label);
    const color = (s: (typeof steps)[number]) =>
      s.role !== "movement" ? theme.total : s.value >= 0 ? theme.good : theme.bad;
    return {
      ...base,
      tooltip: {
        ...base.tooltip,
        formatter: rowTooltip(chart, labels, (i) => {
          const s = steps[i];
          return [
            {
              color: color(s),
              name: s.role === "movement" ? (s.value >= 0 ? "In" : "Out") : "Balance",
              text: full(chart, y, s.value),
            },
            ...(s.role === "movement" ? [{ color: theme.axis, name: "Running total", text: full(chart, y, s.end) }] : []),
          ];
        }),
      },
      xAxis: { ...categoryAxis(labels, theme, false), axisLabel: { ...categoryAxis(labels, theme, false).axisLabel, rotate: 30, width: 110, interval: 0 } },
      yAxis: axisFor(chart, y, theme),
      series: [
        {
          type: "bar",
          stack: "bridge",
          silent: true,
          itemStyle: { color: "transparent" },
          emphasis: { disabled: true },
          data: steps.map((s) => s.offset),
          tooltip: { show: false },
        },
        {
          type: "bar",
          stack: "bridge",
          name: columnLabel(chart, y),
          barMaxWidth: 36,
          data: steps.map((s) => ({ value: s.size, itemStyle: { color: color(s), borderRadius: 3 } })),
        },
        ...(steps.some((s) => s.below !== null)
          ? [
              {
                type: "bar",
                stack: "bridge",
                barMaxWidth: 36,
                tooltip: { show: false },
                data: steps.map((s) => (s.below === null ? null : { value: s.below, itemStyle: { color: color(s), borderRadius: 3 } })),
              },
            ]
          : []),
      ],
    };
  }

  const horizontal = chart.kind === "bar" || chart.kind === "stacked_bar";
  if (chart.kind === "combo") {
    const p = pivot({ ...chart, series: null });
    const { bars, lines } = comboParts(chart);
    const barSeries = p.series.filter((s) => bars.includes(s.column));
    const lineSeries = p.series.filter((s) => lines.includes(s.column));
    const colorOf = (column: string) => theme.series[chart.y.indexOf(column) % theme.series.length];
    return {
      ...base,
      legend: legend(true),
      grid: { ...base.grid, top: 36 },
      tooltip: {
        ...base.tooltip,
        formatter: rowTooltip(chart, p.labels, (i) =>
          p.series.map((s) => ({ color: colorOf(s.column), name: s.label, text: full(chart, s.column, s.values[i]) })),
        ),
      },
      xAxis: categoryAxis(p.labels, theme, false),
      yAxis: [
        axisFor(chart, bars[0], theme),
        axisFor(chart, lines[0], theme, { splitLine: { show: false }, position: "right" }),
      ],
      series: [
        ...barSeries.map((s) => ({
          id: s.key,
          name: s.label,
          type: "bar",
          yAxisIndex: 0,
          barMaxWidth: 18,
          barGap: "15%",
          itemStyle: { color: colorOf(s.column), borderRadius: [3, 3, 0, 0] },
          data: s.values,
        })),
        ...lineSeries.map((s) => ({
          id: s.key,
          name: s.label,
          type: "line",
          yAxisIndex: 1,
          symbol: "circle",
          symbolSize: 7,
          lineStyle: { width: 2 },
          itemStyle: { color: colorOf(s.column), borderColor: theme.surface, borderWidth: 2 },
          data: s.values,
        })),
      ],
    };
  }

  const p = pivot(chart);
  const stacked = chart.kind === "stacked_bar";
  const lineLike = chart.kind === "line" || chart.kind === "area";
  const measureColumn = chart.y[0];
  const single = p.series.length === 1;
  const ramp = (i: number) => {
    const n = p.series.length;
    const at = n <= 1 ? 4 : Math.round((i * 4) / (n - 1));
    return theme.ordinal[Math.min(4, at)];
  };
  const seriesColor = (i: number) => (p.ordinal && p.series.length <= 6 ? ramp(i) : theme.series[i % theme.series.length]);
  const valueAxis = axisFor(chart, measureColumn, theme);
  const catAxis = categoryAxis(p.labels, theme, horizontal);
  const zoom =
    horizontal && p.labels.length > 14
      ? [
          { type: "inside", yAxisIndex: 0, startValue: 0, endValue: 13, zoomOnMouseWheel: false, moveOnMouseWheel: true },
          { type: "slider", yAxisIndex: 0, right: 0, width: 8, startValue: 0, endValue: 13, showDetail: false, borderColor: "transparent", fillerColor: theme.grid },
        ]
      : [];
  return {
    ...base,
    legend: legend(p.series.length > 1),
    grid: { ...base.grid, top: p.series.length > 1 ? 36 : 12, right: zoom.length ? 40 : horizontal ? 32 : 20 } /* half the last amount stands past the axis */,
    tooltip: {
      ...base.tooltip,
      ...(lineLike ? { axisPointer: { type: "line", lineStyle: { color: theme.axis } } } : {}),
      formatter: rowTooltip(chart, p.labels, (i) =>
        p.series.map((s, k) => ({
          color: single && !lineLike && (s.values[i] ?? 0) < 0 ? theme.bad : seriesColor(k),
          name: s.label,
          text: full(chart, s.column, s.values[i]),
        })),
      ),
    },
    xAxis: horizontal ? valueAxis : catAxis,
    yAxis: horizontal ? catAxis : valueAxis,
    dataZoom: zoom,
    series: p.series.map((s, k) => {
      if (lineLike)
        return {
          id: s.key,
          name: s.label,
          type: "line",
          data: s.values,
          symbol: "circle",
          symbolSize: 7,
          showSymbol: p.labels.length <= 24,
          lineStyle: { width: 2 },
          itemStyle: { color: seriesColor(k), borderColor: theme.surface, borderWidth: 2 },
          areaStyle: { color: fade(seriesColor(k), chart.kind === "area" ? 0.26 : 0.1) },
        };
      const radius = horizontal ? [0, 3, 3, 0] : [3, 3, 0, 0];
      return {
        id: s.key,
        name: s.label,
        type: "bar",
        stack: stacked ? "total" : undefined,
        barMaxWidth: stacked ? 22 : p.series.length > 1 ? 14 : 22,
        barGap: "20%",
        itemStyle: stacked ? { color: seriesColor(k), borderColor: theme.surface, borderWidth: 1 } : { color: seriesColor(k) },
        emphasis: { focus: "series" },
        data: s.values.map((v) =>
          stacked
            ? v
            : {
                value: v,
                itemStyle: {
                  color: single && (v ?? 0) < 0 ? theme.bad : seriesColor(k),
                  borderRadius: (v ?? 0) < 0 ? [...radius].reverse() : radius,
                },
              },
        ),
      };
    }),
  };
}

/** A numbered marker on a point of a shared chart (rooms). */
export type Anchor = { category: unknown; series?: string | null; n: number };

function addAnchors(options: any, chart: Chart, anchors: Anchor[], theme: Theme) {
  if (!anchors.length || !["bar", "column", "stacked_bar", "line", "area", "combo"].includes(chart.kind)) return options;
  const p = pivot(chart.kind === "combo" ? { ...chart, series: null } : chart);
  const horizontal = chart.kind === "bar" || chart.kind === "stacked_bar";
  const data = anchors
    .map((a) => {
      const index = p.categories.findIndex((c) => String(c ?? "") === String(a.category ?? ""));
      if (index < 0) return null;
      const target = p.series.find((s) => s.key === a.series) ?? p.series[0];
      const value =
        chart.kind === "stacked_bar"
          ? p.series.reduce((top, s) => top + Math.max(0, s.values[index] ?? 0), 0)
          : (target?.values[index] ?? 0);
      return { coord: horizontal ? [value, index] : [index, value], value: a.n, name: "#" + a.n };
    })
    .filter(Boolean);
  if (!data.length) return options;
  const series = options.series.slice();
  const last = series.length - 1;
  series[last] = {
    ...series[last],
    markPoint: {
      symbol: "pin",
      symbolSize: 30,
      symbolRotate: horizontal ? -90 : 0,
      itemStyle: { color: theme.ink },
      label: { color: theme.surface, fontSize: 11, fontWeight: 600, formatter: (d: any) => String(d.value), rotate: 0 },
      data,
    },
  };
  return { ...options, series };
}

export function chartHeight(chart: Chart): number {
  if (chart.kind === "bar" || chart.kind === "stacked_bar") {
    const count = new Set(chart.data.rows.map((r) => String(r[chart.x ?? ""] ?? ""))).size;
    return Math.min(440, Math.max(200, Math.min(count, 14) * 26 + (chart.y.length > 1 || chart.series ? 70 : 40)));
  }
  if (chart.kind === "waterfall") return 340;
  if (chart.kind === "donut" || chart.kind === "pie") return 280;
  return 280;
}

export type PointHandler = (category: unknown, series: string | null, at?: { x: number; y: number }) => void;

/** Draws one chart. A click passes the category clicked, the series if any, and where it landed. */
export function FinanceChart({
  chart,
  onPoint,
  height,
  anchors = [],
  quiet = false,
}: {
  chart: Chart;
  onPoint?: PointHandler;
  height?: number;
  anchors?: Anchor[];
  /** A menu is open over the chart: hide the tooltip and stop hovering until it closes. */
  quiet?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    if (quiet) echarts.getInstanceByDom(node)?.dispatchAction({ type: "hideTip" });
    node.style.pointerEvents = quiet ? "none" : "";
  }, [quiet]);
  const [themeKey, setThemeKey] = useState("light");
  useEffect(() => {
    // Redraw when the app's theme changes: watch the root's attribute.
    const root = themeRoot(ref.current);
    setThemeKey(themeOf(ref.current));
    if (!root) return;
    const watch = new MutationObserver(() => setThemeKey(themeOf(ref.current)));
    watch.observe(root, { attributes: true, attributeFilter: ["data-theme"] });
    return () => watch.disconnect();
  }, []);
  const pointRef = useRef(onPoint);
  pointRef.current = onPoint;
  const categories = useMemo(() => {
    if (chart.kind === "waterfall") return waterfall(chart).map((s) => (s.role === "movement" ? s.raw : null));
    if (chart.kind === "heatmap") return [...new Set(chart.data.rows.map((r) => r[chart.x ?? ""]))];
    if (["donut", "pie", "treemap"].includes(chart.kind)) return chart.data.rows.map((r) => r[chart.x ?? ""]);
    return pivot(chart.kind === "combo" ? { ...chart, series: null } : chart).categories;
  }, [chart]);
  useEffect(() => {
    if (!ref.current) return;
    const plot = echarts.init(ref.current, undefined, { renderer: "canvas" });
    const theme = readTheme(ref.current);
    plot.setOption(addAnchors(chartOptions(chart, theme), chart, anchors, theme));
    plot.on("click", (params: any) => {
      if (!pointRef.current) return;
      const native = params.event?.event as MouseEvent | undefined;
      const box = ref.current?.getBoundingClientRect();
      const at =
        native && typeof native.clientX === "number"
          ? { x: native.clientX, y: native.clientY }
          : box
            ? { x: box.left + box.width / 2, y: box.top + box.height / 2 }
            : undefined;
      let category: unknown;
      if (["donut", "pie", "treemap"].includes(chart.kind)) {
        const row = chart.data.rows.find(
          (r) => formatCategory(r[chart.x ?? ""], chart.x ?? "", meta(chart, chart.x)) === params.name,
        );
        category = row?.[chart.x ?? ""];
      } else if (chart.kind === "heatmap") {
        const r = chart.data.rows[params.dataIndex];
        pointRef.current(r?.[chart.x ?? ""], chart.series ? String(r?.[chart.series] ?? "") : null, at);
        return;
      } else category = categories[params.dataIndex];
      if (chart.kind === "waterfall" && (category === null || category === undefined)) {
        pointRef.current(undefined, null, at);
        return;
      }
      pointRef.current(category, typeof params.seriesId === "string" && !params.seriesId.startsWith("\0") ? params.seriesId : null, at);
    });
    const observer = new ResizeObserver(() => plot.resize());
    observer.observe(ref.current);
    return () => {
      observer.disconnect();
      plot.dispose();
    };
  }, [chart, themeKey, categories, JSON.stringify(anchors)]);
  return (
    <div
      ref={ref}
      className={"chart-canvas" + (onPoint ? " clickable" : "")}
      style={{ height: height ?? chartHeight(chart) }}
      role="img"
      aria-label={chart.title + ". Use the table view for the values."}
    />
  );
}
