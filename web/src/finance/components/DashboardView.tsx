/* oxlint-disable react/only-export-components -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { useState, type CSSProperties, type ReactNode } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDownRight,
  ArrowUpLeft,
  ArrowUpRight,
  BarChart3,
  ChevronRight,
  Database,
  LoaderCircle,
  Lock,
  Minus,
  MoreHorizontal,
  Sparkles,
  Table2,
} from "lucide-react";
import { chartDrillSchema, chartSchema, type Chart, type Closed, type PageFilters, type RenderedDashboard, type Section, type Tile } from "../lib/contracts";
import { api, jsonPost } from "../lib/api";
import { useFilterOptions } from "../lib/catalog";
import { dimensionOf, meta, measureOf, num, pointTarget, worstSignoff } from "../lib/chart";
import { compareText, formatCategory, formatDate, tileFigure, tileText } from "../lib/format";
import { forElement, pageFilterFor, regrain } from "../lib/slicing";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger } from "./ui/dropdown-menu";
import { AnimatedNumber, Sparkline } from "./ui/motion";
import { DataTable, EmptyState, ErrorNotice } from "./common";
import { SignoffChip } from "./SignoffChip";
import { DRAWABLE, FinanceChart, type Anchor, type PointHandler } from "./FinanceChart";
import { PointMenu, type Point } from "./PointMenu";
import { periodSummary } from "./Filters";
import { useActions } from "./actionsContext";
import { useFigureItems } from "./figureItems";

export type MenuAction = { icon: typeof Database; label: string; onSelect: () => void; hidden?: boolean };

/** A figure's actions behind one menu button: Source and Explain, then what the four modules offer (figureItems.ts). */
export function FigureMenu({ label, items }: { label: string; items: MenuAction[] }) {
  const shown = items.filter((i) => !i.hidden);
  if (!shown.length) return null;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button className="figure-menu-trigger" aria-label={`Actions for ${label}`} onClick={(e) => e.stopPropagation()}>
          <MoreHorizontal size={16} />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent>
        <DropdownMenuLabel>{label}</DropdownMenuLabel>
        {shown.map(({ icon: Icon, label: text, onSelect }) => (
          <DropdownMenuItem key={text} onSelect={onSelect}>
            <Icon size={15} />
            {text}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export type FigureOptions = {
  /** Hide the pin action (an answer without a specification cannot be pinned). */
  canPin?: boolean;
  actions?: boolean;
  /** Extra controls for a pinned figure (rename, move, remove). */
  menu?: ReactNode;
  /** Replaces the figure's actions: the studio's menu edits the figure instead. */
  items?: MenuAction[];
  /** A fired alert outlines the figure and shows its message. */
  alert?: string | null;
  title?: string;
};

/**
 * The date a balance is as of, when the page's period does not say it: a month-end balance
 * ("At 30 Sep 2026"), or a balance that stays at the load date although the period ends
 * earlier. Null for flows and for balances on the period's last day. Pure, for tests.
 */
export function balanceDate(tile: Pick<Tile, "kind" | "as_of" | "as_at" | "period">) {
  if (tile.kind !== "balance" || !tile.as_of) return null;
  if (tile.as_at) return { text: `At ${formatDate(tile.as_at)}`, held: false };
  const end = tile.period?.date_to;
  if (end && end < tile.as_of) return { text: `As of ${formatDate(tile.as_of)}, the load date`, held: true };
  return null;
}

export function tileElement(tile: Tile) {
  return {
    measure: tile.request?.measures?.[0] ?? tile.id,
    filters: tile.request?.filters ?? {},
    period: tile.request?.period ?? null,
  };
}

/**
 * A stat card: the figure (animated to the exact value the server sent), its change against
 * the comparison period as a badge, and a sparkline of the twelve months behind it.
 */
export function FigureTile(props: { tile: Tile; pageFilters: PageFilters; options?: FigureOptions }) {
  const { tile } = props;
  if (tile.closed) return <ClosedTile label={props.options?.title ?? tile.label} closed={tile.closed} definition={tile.definition} />;
  return <OpenTile {...props} />;
}

/** A figure outside the person's access: its name and the engine's words, and nothing to open, explain, drill or export. */
function ClosedTile({ label, closed, definition }: { label: string; closed: Closed; definition?: string | null }) {
  return (
    <article className="tile closed" aria-label={label}>
      <header className="tile-head">
        <span className="tile-label" title={definition ?? undefined}>
          {label}
        </span>
      </header>
      <p className="closed-note" role="note">
        <Lock size={15} aria-hidden="true" />
        <span>{closed.label}</span>
      </p>
    </article>
  );
}

function OpenTile({ tile, pageFilters, options = {} }: { tile: Tile; pageFilters: PageFilters; options?: FigureOptions }) {
  const actions = useActions();
  const figure = tileFigure(tile.value, tile.format, tile.unit);
  const element = tileElement(tile);
  const label = options.title ?? tile.label;
  const more = useFigureItems(label, element.measure, element.filters, pageFilters);
  const compare = tile.compare;
  const change = compare ? compareText(compare, tile.format, tile.unit) : null;
  const tone = compare ? (compare.favourable === true ? "good" : compare.favourable === false ? "bad" : "neutral") : "neutral";
  const Arrow = !change?.sign ? Minus : change.sign > 0 ? ArrowUpRight : ArrowDownRight;
  const value = num(tile.value);
  const dated = balanceDate(tile);
  const trend = (tile.trend ?? []).map((p) => num(p.value));
  // A settled sign-off is a small mark in the corner; anything else is said beside the change.
  const settled = !tile.signoff || tile.signoff.state === "reconciled" || tile.signoff.state === "certified";
  const openSource = () =>
    actions.source({
      measure: element.measure,
      label: tile.label,
      filters: element.filters,
      period: element.period,
      pageFilters,
      drillPath: tile.drill_path.length ? tile.drill_path : undefined,
    });
  return (
    <article className={"tile" + (options.alert ? " fired" : "")} aria-label={label}>
      <header className="tile-head">
        <span className="tile-label" title={tile.definition ?? undefined}>
          {label}
        </span>
        <div className="tile-tools">
          {settled && <SignoffChip signoff={tile.signoff} compact />}
          {options.menu}
          {options.actions !== false && (
            <FigureMenu
              label={label}
              items={options.items ?? [
                { icon: Database, label: "Source", onSelect: openSource },
                {
                  icon: Sparkles,
                  label: "Explain",
                  onSelect: () =>
                    actions.explain({
                      kind: "tile",
                      title: tile.label,
                      element,
                      filters: pageFilters,
                      measure: element.measure,
                      value: tileText(tile.value, tile.format, tile.unit),
                    }),
                },
                ...more,
              ]}
            />
          )}
        </div>
      </header>
      {/* The name comes from the content, so it always matches what is shown, mid-count included. */}
      <button className="tile-value" onClick={openSource} title="Open source">
        <span className="sr-only">{label}:</span>{" "}
        {figure.prefix && (
          <>
            <span className="tile-unit">{figure.prefix}</span>{" "}
          </>
        )}
        <span className="tile-number">
          {value !== null && !figure.text.startsWith("–") ? (
            <AnimatedNumber value={value} format={(n) => tileFigure(n, tile.format, tile.unit).text} />
          ) : (
            figure.text
          )}
        </span>
        {figure.suffix && (
          <>
            {" "}
            <span className="tile-unit after">{figure.suffix}</span>
          </>
        )}
        <span className="sr-only">. Open source</span>
      </button>
      <div className="tile-foot">
        {compare ? (
          <div className="tile-compare" title={compare.value !== undefined ? `Then: ${tileText(compare.value, tile.format, tile.unit)}` : undefined}>
            <span className={"delta-badge " + tone}>
              <Arrow size={13} aria-hidden="true" />
              {change?.text}
            </span>
            <span className="tile-vs">vs {compare.label}</span>
            {!settled && <SignoffChip signoff={tile.signoff} />}
          </div>
        ) : (
          <div className="tile-compare none">
            {tile.value === null ? "No figure for this selection" : null}
            {!settled && <SignoffChip signoff={tile.signoff} />}
          </div>
        )}
        {trend.length > 1 && (
          <Sparkline
            values={trend}
            unfinished={tile.trend?.[tile.trend.length - 1]?.complete === false}
            label={`${label}, the last ${trend.length} months`}
          />
        )}
      </div>
      {dated && (
        <p
          className={"figure-date" + (dated.held ? " held" : "")}
          title={
            dated.held
              ? "This balance has no month-end history, so it shows the position on the load date whatever period is chosen."
              : "The balance at the end of the period chosen, from the month-end history."
          }
        >
          {dated.text}
        </p>
      )}
      {tile.not_filtered_by.length > 0 && (
        <p className="figure-unfiltered" title="This figure is not held by that dimension, so the page filter does not narrow it.">
          Not filtered by {tile.not_filtered_by.join(" or ").toLowerCase()}
        </p>
      )}
      {options.alert && <p className="tile-alert" role="alert">{options.alert}</p>}
    </article>
  );
}

/** A wide chart takes both columns of the grid. */
export const isWide = (chart: Chart) =>
  chart.kind === "waterfall" ||
  chart.kind === "heatmap" ||
  (chart.kind === "table" && chart.data.columns.length >= 5);

type Level = { spec: Record<string, unknown>; crumb: string };

/** A chart's own time window: the period for flows, the as-of date for balances. */
function chartWhen(chart: Chart) {
  const moves = chart.y.some((c) => ["flow", "series", "projection"].includes(String(meta(chart, c)?.kind ?? "")));
  if (moves && chart.period?.label) return periodSummary(chart.period);
  if (moves && chart.period?.date_from) return periodSummary({ label: "Custom range", ...chart.period });
  if (!moves && chart.data.as_of) return `As of ${formatDate(chart.data.as_of)}`;
  return null;
}

export function FigureChart(props: ChartProps) {
  const { chart } = props;
  if (chart.closed)
    return (
      <section className="figure-chart closed" aria-label={chart.title}>
        <header className="chart-head">
          <div>
            <h3>{chart.title}</h3>
          </div>
        </header>
        <p className="closed-note" role="note">
          <Lock size={15} aria-hidden="true" />
          <span>{chart.closed.label}</span>
        </p>
      </section>
    );
  return <OpenChart {...props} />;
}

type ChartProps = {
  chart: Chart;
  pageFilters: PageFilters;
  options?: FigureOptions;
  onPoint?: PointHandler;
  anchors?: Anchor[];
  /** A click on a point opens the drill menu, and the chart can be drilled down in place. */
  drillable?: boolean;
  /** Narrows the whole page to a clicked value ("Show only Development on this page"). */
  onPageFilter?: (patch: PageFilters) => void;
};

function OpenChart({
  chart: given,
  pageFilters,
  options = {},
  onPoint,
  anchors,
  drillable = false,
  onPageFilter,
}: ChartProps) {
  const actions = useActions();
  const client = useQueryClient();
  const filterOptions = useFilterOptions();
  // Drill-down and the time grain are this chart's own state: each level is a specification.
  const [levels, setLevels] = useState<Level[]>([]);
  const [grain, setGrain] = useState<string | null>(null);
  const [point, setPoint] = useState<(Point & { row?: Record<string, unknown> }) | null>(null);
  const [busy, setBusy] = useState(false);
  const [drillError, setDrillError] = useState<unknown>();
  const topSpec = levels.length ? levels[levels.length - 1].spec : (given.spec ?? null);
  const shownSpec = topSpec && grain ? regrain(topSpec, grain) : topSpec;
  const overridden = levels.length > 0 || !!grain;
  const shown = useQuery({
    queryKey: ["element", shownSpec, pageFilters],
    queryFn: () => api("/elements/render", chartSchema, jsonPost({ kind: "chart", element: shownSpec, filters: pageFilters })),
    enabled: overridden && !!shownSpec,
    placeholderData: keepPreviousData,
  });
  const chart = overridden ? (shown.data ?? given) : given;
  // Measures in different units cannot share one axis; outside a combo they are read as a table.
  const units = new Set(chart.y.map((c) => chart.data.column_metadata[c]?.unit ?? ""));
  const drawable =
    DRAWABLE.includes(chart.kind) &&
    chart.data.rows.length > 0 &&
    !!chart.x &&
    chart.y.length > 0 &&
    (chart.kind === "combo" || units.size <= 1);
  const [view, setView] = useState<"chart" | "table">(drawable ? "chart" : "table");
  const spec = chart.spec ?? null;
  const measure = measureOf(chart);
  const signoff = worstSignoff(chart.measures.map((m) => m.signoff));
  const canDrill = !!chart.request && !!measure;
  const more = useFigureItems(options.title ?? chart.title, measure, chart.request?.filters, pageFilters);
  const title = options.title ?? chart.title;
  const when = chartWhen(chart);
  const sourceFor = (category: unknown, series: string | null) => {
    const t = pointTarget(chart, category, series);
    if (!t.measure) return;
    actions.source({ measure: t.measure, label: chart.title, filters: t.filters, period: t.period, pageFilters });
  };
  const rowSource = (row: Record<string, unknown>) => {
    if (!canDrill) return;
    const filters: Record<string, string> = { ...((chart.request?.filters as Record<string, string>) ?? {}) };
    for (const column of chart.request?.group_by?.length ? chart.request.group_by : chart.x ? [chart.x] : []) {
      const value = row[column];
      if (value !== null && value !== undefined && value !== "") filters[dimensionOf(chart, column)] = String(value);
    }
    actions.source({ measure: measure!, label: chart.title, filters, period: chart.request?.period ?? null, pageFilters });
  };
  const pointLabel = (category: unknown, series: string | null) =>
    [
      chart.x ? formatCategory(category, chart.x, meta(chart, chart.x)) : String(category ?? ""),
      chart.series && series ? formatCategory(series, chart.series, meta(chart, chart.series)) : null,
    ]
      .filter(Boolean)
      .join(" · ");
  const openMenu = (category: unknown, series: string | null, at?: { x: number; y: number }, row?: Record<string, unknown>) => {
    // Opening and closing cash, or a click without a position, go straight to the source.
    if (category === undefined || category === null || category === "" || !chart.drill || !at) {
      if (row) rowSource(row);
      else sourceFor(category, series);
      return;
    }
    const seriesValue = chart.series ? series : null;
    setDrillError(undefined);
    setPoint({ at, category, series: seriesValue, label: pointLabel(category, seriesValue), row });
  };
  async function drillTo(to: string) {
    if (!point || !shownSpec) return;
    setBusy(true);
    setDrillError(undefined);
    try {
      const result = await api(
        "/charts/drill",
        chartDrillSchema,
        jsonPost({ chart: shownSpec, value: point.category, series_value: point.series ?? undefined, to, filters: pageFilters }),
      );
      const next = (result.chart.spec ?? {}) as Record<string, unknown>;
      client.setQueryData(["element", next, pageFilters], result.chart);
      setLevels([...levels, { spec: next, crumb: point.label }]);
      setGrain(null);
      setPoint(null);
    } catch (e) {
      setDrillError(e);
      setPoint(null);
    } finally {
      setBusy(false);
    }
  }
  const drill = chart.drill;
  const patch = point && drill ? pageFilterFor(drill.filter, drill.dimension, point.category, filterOptions.data) : null;
  const seriesPatch =
    point && drill && chart.series && point.series ? pageFilterFor(drill.series_filter, chart.series, point.series, filterOptions.data) : null;
  const pagePatch = patch ? { ...patch, ...(seriesPatch ?? {}) } : null;
  const filterLabel =
    pagePatch && onPageFilter && point
      ? drill?.time
        ? `Show ${point.label} across this page`
        : `Show only ${point.label} on this page`
      : null;
  const back = (index: number) => {
    setLevels(levels.slice(0, index));
    setGrain(null);
  };
  const handler: PointHandler | undefined = onPoint ?? (drillable ? openMenu : canDrill ? sourceFor : undefined);
  const element = spec ?? {};
  return (
    <section className={"figure-chart" + (options.alert ? " fired" : "")} aria-label={title}>
      {levels.length > 0 && (
        <nav className="drill-trail" aria-label="Drill-down path">
          <button className="link-button" onClick={() => back(0)}>
            {given.title}
          </button>
          {levels.map((level, i) => (
            <span key={i} className="drill-step">
              <ChevronRight size={12} aria-hidden="true" />
              {i === levels.length - 1 ? (
                <b aria-current="step">{level.crumb}</b>
              ) : (
                <button className="link-button" onClick={() => back(i + 1)}>
                  {level.crumb}
                </button>
              )}
            </span>
          ))}
        </nav>
      )}
      <header className="chart-head">
        <div className="chart-title">
          <h3>{title}</h3>
          {when && <p className="chart-period">{when}</p>}
          {chart.note && <p className="chart-note">{chart.note}</p>}
          {chart.not_filtered_by.length > 0 && (
            <p className="figure-unfiltered">Not filtered by {chart.not_filtered_by.join(" or ").toLowerCase()}</p>
          )}
          {chart.data.truncated && view === "chart" && drawable && (
            <p className="chart-note">Showing the first {chart.data.rows.length}.</p>
          )}
        </div>
        <div className="chart-tools">
          {overridden && shown.isFetching && <LoaderCircle className="spin" size={14} aria-label="Updating" />}
          {levels.length > 0 && (
            <button className="figure-action drill-up" onClick={() => back(levels.length - 1)} aria-label="Up one level">
              <ArrowUpLeft size={14} />
              <span className="figure-action-text">Up one level</span>
            </button>
          )}
          <SignoffChip signoff={signoff} compact={signoff?.state === "reconciled"} />
          {chart.time_grains.length > 1 && (
            <div className="view-switch grain-switch" role="group" aria-label="Show by">
              {chart.time_grains.map((g) => (
                <button
                  key={g.id}
                  aria-pressed={chart.x === g.id}
                  onClick={() => setGrain(Array.isArray(topSpec?.group_by) && topSpec.group_by[0] === g.id ? null : g.id)}
                >
                  {g.label}
                </button>
              ))}
            </div>
          )}
          {drawable && (
            <div className="view-switch" role="group" aria-label="Chart or table">
              <button aria-pressed={view === "chart"} aria-label="Show chart" onClick={() => setView("chart")}>
                <BarChart3 size={14} />
              </button>
              <button aria-pressed={view === "table"} aria-label="Show table" onClick={() => setView("table")}>
                <Table2 size={14} />
              </button>
            </div>
          )}
          {options.menu}
          {options.actions !== false && (
            <FigureMenu
              label={title}
              items={options.items ?? [
                {
                  icon: Database,
                  label: "Source",
                  hidden: !canDrill,
                  onSelect: () =>
                    actions.source({ measure: measure!, label: chart.title, filters: chart.request?.filters ?? {}, period: chart.request?.period ?? null, pageFilters }),
                },
                { icon: Sparkles, label: "Explain", hidden: !spec, onSelect: () => actions.explain({ kind: "chart", title: chart.title, element, filters: pageFilters }) },
                ...more,
              ]}
            />
          )}
        </div>
      </header>
      {options.alert && <p className="tile-alert" role="alert">{options.alert}</p>}
      <ErrorNotice error={drillError ?? (overridden ? shown.error : undefined)} />
      <div className="chart-body">
        {!chart.data.rows.length ? (
          <EmptyState title="No values">Nothing matches this selection on this load.</EmptyState>
        ) : view === "chart" && drawable ? (
          <FinanceChart chart={chart} onPoint={handler} anchors={anchors} quiet={!!point} />
        ) : (
          <DataTable
            dataset={chart.data}
            columns={chart.data.columns.filter((c) => c !== "bridge_role")}
            onRowClick={
              canDrill
                ? drillable && !onPoint && chart.x
                  ? (row, at) => openMenu(row[chart.x!], chart.series ? String(row[chart.series] ?? "") || null : null, at, row)
                  : rowSource
                : undefined
            }
            rowLabel={(row) =>
              `${drillable ? "Drill down or open source" : "Open source"} for ${chart.data.columns
                .map((c) => row[c])
                .filter((v) => typeof v === "string")
                .join(", ")}`
            }
            pageSize={chart.kind === "table" ? 10 : 12}
          />
        )}
      </div>
      {drillable && (
        <PointMenu
          point={point}
          drill={drill}
          busy={busy}
          filterLabel={filterLabel}
          onDrill={(to) => void drillTo(to)}
          onFilter={() => {
            if (pagePatch && onPageFilter) onPageFilter(pagePatch);
            setPoint(null);
          }}
          onSource={() => {
            if (point?.row) rowSource(point.row);
            else if (point) sourceFor(point.category, point.series);
            setPoint(null);
          }}
          onClose={() => setPoint(null)}
        />
      )}
      {canDrill && view === "chart" && drawable && (
        <footer className="chart-foot">
          <span className="chart-hint">{drillable && !onPoint ? "Click a point to drill down" : "Click a point to see its source"}</span>
        </footer>
      )}
    </section>
  );
}

/** Charts sit two to a row; a wide chart, or one left without a partner, takes the full row. */
export function chartSpans(charts: Chart[]): boolean[] {
  const wide = charts.map(isWide);
  let run: number[] = [];
  const close = () => {
    if (run.length % 2 === 1) wide[run[run.length - 1]] = true;
    run = [];
  };
  charts.forEach((_, i) => (wide[i] ? close() : run.push(i)));
  close();
  return wide;
}

/** Tiles per row: all of them up to five, six as two rows of three, more in rows of four. */
export const tileColumns = (n: number) => (n <= 5 ? Math.max(n, 1) : n === 6 ? 3 : 4);
/** The style that gives a tile grid its balanced number of columns. */
export const tileGridStyle = (n: number) => ({ "--tile-cols": tileColumns(n) }) as CSSProperties;

const PART_TO_WHOLE = ["donut", "pie", "treemap"];

/**
 * Bento spans on a twelve-column grid. A wide chart, or one left without a partner, takes the
 * row; a pair splits 6/6, or 8/4 when one of the two is a part-to-whole chart.
 */
export function bentoSpans(charts: Chart[]): number[] {
  const wide = chartSpans(charts);
  const spans = charts.map(() => 12);
  let i = 0;
  while (i < charts.length) {
    if (wide[i] || i + 1 >= charts.length || wide[i + 1]) {
      i += 1;
      continue;
    }
    const a = PART_TO_WHOLE.includes(charts[i].kind);
    const b = PART_TO_WHOLE.includes(charts[i + 1].kind);
    [spans[i], spans[i + 1]] = a && !b ? [4, 8] : b && !a ? [8, 4] : [6, 6];
    i += 2;
  }
  return spans;
}

/** A tile or chart by position: its section, and its place among that section's tiles or charts. */
export type ElementRef = { section: number; kind: "tile" | "chart"; index: number; count: number };
export type ElementMenu = (ref: ElementRef) => MenuAction[];

export function SectionView({
  section,
  index = 0,
  pageFilters,
  chosen = false,
  onPageFilter,
  menuFor,
}: {
  section: Section;
  index?: number;
  pageFilters: PageFilters;
  /** The reader chose the period, so it applies over each figure's own. */
  chosen?: boolean;
  onPageFilter?: (patch: PageFilters) => void;
  menuFor?: ElementMenu;
}) {
  const charts = section.charts;
  const spans = bentoSpans(charts);
  return (
    <section className="dash-section">
      <header className="dash-section-head">
        <h2>{section.title}</h2>
        {section.description && <p>{section.description}</p>}
      </header>
      {section.tiles.length > 0 && (
        <div className="tile-grid" style={tileGridStyle(section.tiles.length)}>
          {section.tiles.map((tile, i) => (
            <FigureTile
              key={tile.id + i}
              tile={tile}
              pageFilters={forElement(tile.spec, pageFilters, chosen)}
              options={menuFor ? { items: menuFor({ section: index, kind: "tile", index: i, count: section.tiles.length }) } : undefined}
            />
          ))}
        </div>
      )}
      {charts.length > 0 && (
        <div className="chart-grid">
          {charts.map((chart, i) => (
            <div key={chart.id + i} className={`chart-cell span-${spans[i]}`}>
              <FigureChart
                chart={chart}
                pageFilters={forElement(chart.spec, pageFilters, chosen)}
                drillable
                onPageFilter={onPageFilter}
                options={menuFor ? { items: menuFor({ section: index, kind: "chart", index: i, count: charts.length }) } : undefined}
              />
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

/**
 * The one renderer: standard views, generated dashboards, pins and rooms all draw through here.
 * `pageFilters` are the filters the dashboard was drawn with (its own default period included),
 * so Source, pins and drill-down show the same figures as the page.
 */
export function DashboardView({
  dashboard,
  pageFilters,
  onPageFilter,
  menuFor,
}: {
  dashboard: RenderedDashboard;
  pageFilters: PageFilters;
  onPageFilter?: (patch: PageFilters) => void;
  /** The studio's editing menu for each tile and chart, in place of the figure actions. */
  menuFor?: ElementMenu;
}) {
  if (!dashboard.sections.length)
    return <EmptyState title="Nothing to show">This dashboard has no sections on this load.</EmptyState>;
  const chosen = !!(dashboard.period as { chosen?: boolean } | null | undefined)?.chosen;
  const elements = dashboard.sections.flatMap((section) => [...section.tiles, ...section.charts]);
  if (elements.length && elements.every((e) => e.closed))
    return (
      <div className="dashboard-view">
        <EmptyState icon={Lock} title="Nothing on this view is open to your role">
          Every figure here is outside your data access. Ask your data administrator if you need it.
        </EmptyState>
      </div>
    );
  return (
    <div className="dashboard-view">
      {dashboard.sections.map((section, i) => (
        <SectionView
          key={section.title + i}
          section={section}
          index={i}
          pageFilters={pageFilters}
          chosen={chosen}
          onPageFilter={onPageFilter}
          menuFor={menuFor}
        />
      ))}
    </div>
  );
}

/** The filters a rendered dashboard was drawn with, as page filters. */
export function drawnFilters(dashboard: RenderedDashboard | undefined, fallback: PageFilters): PageFilters {
  if (!dashboard) return fallback;
  return Object.fromEntries(
    Object.entries(dashboard.filters).filter((e): e is [string, string] => typeof e[1] === "string" && !!e[1]),
  );
}
