/* oxlint-disable react/set-state-in-effect -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { useEffect, useMemo, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import {
  ArrowDownToLine,
  ChevronLeft,
  ChevronRight,
  Code2,
  Lock,
  ListTree,
  LoaderCircle,
  MessageCircleQuestion,
  X,
} from "lucide-react";
import { api, apiFile, jsonPost, queryString, saveBlob } from "../lib/api";
import { drillSchema, type Drill, type Filters, type PageFilters } from "../lib/contracts";
import { useCatalog, useFilterLabels } from "../lib/catalog";
import { addStep, drillFilters, nextDimension, removeStep, stepBack, type DrillStep } from "../lib/drill";
import { filterKeyLabel, WHERE } from "../lib/slicing";
import {
  emptyLabel,
  formatCell,
  formatDate,
  formatPeriod,
  formatWithUnit,
  humanize,
} from "../lib/format";
import { useWorkspace } from "../lib/workspace";
import { Sheet } from "./ui/sheet";
import { Button } from "./ui/button";
import { DataTable, ErrorNotice } from "./common";
import { SignoffChip } from "./SignoffChip";
import { type SourceTarget } from "./actionsContext";

const PAGE = 50;

export function SourcePanel({ target, onClose }: { target: SourceTarget | null; onClose: () => void }) {
  const key = target ? JSON.stringify(target) : "closed";
  return (
    <Sheet open={!!target} onOpenChange={(open) => !open && onClose()} title={target?.label ?? "Source"} className="source-sheet">
      {target && <SourceBody key={key} target={target} onClose={onClose} />}
    </Sheet>
  );
}

function SourceBody({ target, onClose }: { target: SourceTarget; onClose: () => void }) {
  const navigate = useNavigate();
  const { status } = useWorkspace();
  const labelFor = useFilterLabels();
  const catalog = useCatalog(!target.drillPath);
  const [base, setBase] = useState<Filters>(target.filters ?? {});
  const [trail, setTrail] = useState<DrillStep[]>([]);
  const [chosen, setChosen] = useState<string | null | undefined>(undefined);
  const [offset, setOffset] = useState(0);
  const [downloading, setDownloading] = useState(false);
  const [problem, setProblem] = useState<unknown>();
  const pageFilters: PageFilters = target.pageFilters ?? {};
  const measureInfo = catalog.data?.measures.find((m) => m.id === target.measure);
  const drillPath = target.drillPath ?? measureInfo?.drill_path;
  const dimensionIds = measureInfo?.dimensions.map((d) => d.id) ?? [];
  const filters = useMemo(() => drillFilters(base, trail), [base, trail]);
  const automatic = drillPath ? nextDimension(drillPath, dimensionIds, Object.keys(filters)) : undefined;
  const breakdown = chosen !== undefined && !(chosen && chosen in filters) ? chosen : automatic;
  const waiting = breakdown === undefined && !catalog.isError;
  const body = {
    measure: target.measure,
    filters,
    page_filters: pageFilters,
    period: target.period ?? null,
    breakdown: breakdown ?? null,
    limit: PAGE,
    offset,
  };
  const drill = useQuery({
    queryKey: ["drill", body],
    queryFn: () => api("/drill", drillSchema, jsonPost(body)),
    placeholderData: keepPreviousData,
    enabled: !waiting,
    staleTime: 60000,
  });
  const data = drill.data;
  // Without a catalogue entry, the drill path arrives with the first response.
  useEffect(() => {
    if (chosen === undefined && !drillPath && data?.drill_path.length) {
      const next = nextDimension(data.drill_path, data.dimensions.map((d) => d.id), Object.keys(filters));
      if (next) setChosen(next);
    }
  }, [data, chosen, drillPath, filters]);
  const measure = data?.measure;
  const label = measure?.label ?? target.label ?? target.measure;
  const dims = data?.dimensions ?? measureInfo?.dimensions ?? [];
  const dimLabel = (id: string) => dims.find((d) => d.id === id)?.label ?? humanize(id);
  const valueText = data ? formatWithUnit(data.value, measure?.format, measure?.unit) : "";

  function step(value: unknown) {
    if (!data?.breakdown_dimension || value === null || value === undefined) return;
    setTrail(addStep(trail, { dimension: data.breakdown_dimension, value: String(value) }));
    setChosen(undefined);
    setOffset(0);
  }
  function filterText() {
    const parts = Object.entries(filters).map(([k, v]) => (Array.isArray(v) ? v.join(", ") : formatCell(v, k)));
    return parts.length ? parts.join(" · ") : "All businesses";
  }
  async function download() {
    setDownloading(true);
    setProblem(undefined);
    try {
      const { blob, name } = await apiFile("/drill/export", jsonPost({ ...body, offset: 0 }));
      saveBlob(blob, name);
    } catch (e) {
      setProblem(e);
    } finally {
      setDownloading(false);
    }
  }

  const loadLabel = status?.label ?? null;
  const asOf = data?.as_of ?? status?.as_of;
  const balance = measure?.kind === "balance";
  const rowsFrom = data ? data.offset + 1 : 0;
  const rowsTo = data ? Math.min(data.offset + data.rows.rows.length, data.row_total) : 0;
  const maxBreakdown = data?.breakdown
    ? Math.max(1e-9, ...data.breakdown.rows.map((r) => Math.abs(Number(r[data.breakdown!.columns.at(-1)!] ?? 0))))
    : 1;
  const breakdownMeasure = data?.breakdown?.columns.find((c) => c !== data.breakdown_dimension) ?? "";

  return (
    <div className="source">
      <header className="source-head">
        <div className="eyebrow">Source</div>
        <h2>{label}</h2>
        <div className="source-figure" aria-live="polite">
          {drill.isPending ? <span className="skeleton skeleton-line" /> : valueText}
          {drill.isFetching && !drill.isPending && <LoaderCircle className="spin" size={15} aria-label="Updating" />}
        </div>
        <div className="source-meta">
          <SignoffChip signoff={measure?.signoff} />
          {asOf && (
            <span>
              As of {formatDate(asOf)}
              {loadLabel ? ` · Load: ${loadLabel}` : ""}
            </span>
          )}
        </div>
      </header>

      <div className="source-scroll">
        <ErrorNotice error={drill.error ?? catalog.error} />
        <ErrorNotice error={problem} />

        <section className="source-section">
          <h3>What this is</h3>
          {measure?.definition && <p className="source-definition">{measure.definition}</p>}
          <dl className="facts">
            {measure?.formula && (
              <div>
                <dt>Formula</dt>
                <dd>{measure.formula}</dd>
              </div>
            )}
            {measure?.owner && (
              <div>
                <dt>Owner</dt>
                <dd>{measure.owner}</dd>
              </div>
            )}
            {measure?.reconciles_to && (
              <div>
                <dt>Reconciles to</dt>
                <dd>{measure.reconciles_to}</dd>
              </div>
            )}
            {measure?.view_label && (
              <div>
                <dt>Source</dt>
                <dd>
                  {measure.view_label}
                  {measure.grain ? ` · ${measure.grain}` : ""}
                  {measure.source_system ? <small>{measure.source_system}</small> : null}
                </dd>
              </div>
            )}
            <div>
              <dt>Period</dt>
              <dd>
                {balance
                  ? `Balance as of ${formatDate(asOf)}`
                  : (formatPeriod(data?.period) ?? "As set on the page")}
              </dd>
            </div>
            {Object.keys(pageFilters).filter((k) => !["period", "date_from", "date_to", "compare"].includes(k)).length > 0 && (
              <div>
                <dt>Page filters</dt>
                <dd>
                  {Object.entries(pageFilters)
                    .filter(([k]) => !["period", "date_from", "date_to", "compare"].includes(k))
                    .map(([k, v]) => `${k.startsWith(WHERE) ? filterKeyLabel(k) : humanize(k)}: ${labelFor(k, v)}`)
                    .join(" · ")}
                </dd>
              </div>
            )}
          </dl>
          {Object.keys(base).length > 0 && (
            <div className="filter-chips" aria-label="Filters on this figure">
              {Object.entries(base).map(([k, v]) => (
                <button
                  key={k}
                  className="chip"
                  onClick={() => {
                    const next = { ...base };
                    delete next[k];
                    setBase(next);
                    setChosen(undefined);
                    setOffset(0);
                  }}
                  aria-label={`Remove filter ${dimLabel(k)}`}
                >
                  {dimLabel(k)}: <b>{Array.isArray(v) ? v.join(", ") : formatCell(v, k)}</b>
                  <X size={12} />
                </button>
              ))}
            </div>
          )}
        </section>

        <section className="source-section">
          <div className="source-section-head">
            <h3>
              <ListTree size={15} /> Break down by
            </h3>
            <select
              aria-label="Break down by"
              value={breakdown ?? ""}
              onChange={(e) => {
                setChosen(e.target.value || null);
                setOffset(0);
              }}
            >
              <option value="">No breakdown</option>
              {(drillPath ?? []).some((id) => !(id in filters)) && (
                <optgroup label="Drill path">
                  {(drillPath ?? [])
                    .filter((id) => !(id in filters))
                    .map((id) => (
                      <option key={id} value={id}>
                        {dimLabel(id)}
                      </option>
                    ))}
                </optgroup>
              )}
              <optgroup label="Other dimensions">
                {dims
                  .filter((d) => !(d.id in filters) && !drillPath?.includes(d.id))
                  .map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.label}
                    </option>
                  ))}
              </optgroup>
            </select>
          </div>
          <nav className="drill-trail" aria-label="Drill trail">
            <button className={trail.length ? "" : "current"} onClick={() => { setTrail([]); setChosen(undefined); setOffset(0); }}>
              {Object.keys(base).length ? "This figure" : "All"}
            </button>
            {trail.map((s, i) => (
              <span key={s.dimension} className="drill-crumb">
                <ChevronRight size={13} aria-hidden="true" />
                <button
                  className={i === trail.length - 1 ? "current" : ""}
                  onClick={() => {
                    setTrail(stepBack(trail, i + 1));
                    setChosen(undefined);
                    setOffset(0);
                  }}
                >
                  <small>{dimLabel(s.dimension)}</small> {formatCell(s.value, s.dimension)}
                </button>
                <button
                  className="crumb-remove"
                  aria-label={`Remove ${dimLabel(s.dimension)} ${s.value}`}
                  onClick={() => {
                    setTrail(removeStep(trail, i));
                    setChosen(undefined);
                    setOffset(0);
                  }}
                >
                  <X size={12} />
                </button>
              </span>
            ))}
          </nav>
          {data?.breakdown && data.breakdown_dimension ? (
            <BreakdownList
              drill={data}
              measureColumn={breakdownMeasure}
              max={maxBreakdown}
              onStep={step}
              more={!!nextDimension(drillPath ?? data.drill_path, [], [...Object.keys(filters), data.breakdown_dimension])}
            />
          ) : (
            !drill.isPending && (
              <p className="small-muted">
                {breakdown === null
                  ? "Choose a dimension to break this figure down, or read the transactions below."
                  : "Every step of the drill path is fixed. The transactions below are the detail."}
              </p>
            )
          )}
        </section>

        <section className="source-section">
          <div className="source-section-head">
            <h3>Transactions</h3>
            <Button variant="outline" size="sm" onClick={() => void download()} disabled={downloading || !data || !!data.rows_closed} title={data?.rows_closed ? "The rows behind this figure are outside your data access" : undefined}>
              {downloading ? <LoaderCircle className="spin" /> : <ArrowDownToLine />}
              Download CSV
            </Button>
          </div>
          {data?.rows_closed && (
            <p className="closed-note" role="note">
              <Lock size={15} aria-hidden="true" />
              <span>The rows behind this figure are outside your data access.</span>
            </p>
          )}
          {data && !data.rows_closed && (
            <>
              <DataTable dataset={data.rows} pageSize={PAGE} />
              <div className="table-footer server-pager">
                <span>
                  {data.row_total ? `${rowsFrom}–${rowsTo} of ${data.row_total.toLocaleString("en-US")}` : "No transactions"}
                </span>
                <div className="pager">
                  <Button variant="ghost" size="icon-sm" aria-label="Previous transactions" disabled={!data.offset} onClick={() => setOffset(Math.max(0, data.offset - PAGE))}>
                    <ChevronLeft />
                  </Button>
                  <Button variant="ghost" size="icon-sm" aria-label="Next transactions" disabled={rowsTo >= data.row_total} onClick={() => setOffset(data.offset + PAGE)}>
                    <ChevronRight />
                  </Button>
                </div>
              </div>
            </>
          )}
        </section>

        {data && data.total.executed_queries.length > 0 && (
          <details className="source-section sql-details">
            <summary>
              <Code2 size={15} /> How it was calculated
            </summary>
            {data.total.executed_queries.map((q, i) => (
              <div key={i}>
                <pre>{q.sql}</pre>
                {Object.keys(q.parameters).length > 0 && (
                  <pre className="params">{JSON.stringify(q.parameters, null, 2)}</pre>
                )}
              </div>
            ))}
            {data.total.query_id && <p className="small-muted">Query {data.total.query_id}</p>}
          </details>
        )}
      </div>

      <footer className="source-actions">
        <Button
          variant="outline"
          size="sm"
          onClick={() => {
            onClose();
            navigate("/data/ask" + queryString({ ...pageFilters, question: `Explain ${label} for ${filterText()}` }));
          }}
        >
          <MessageCircleQuestion /> Ask about this
        </Button>
      </footer>
    </div>
  );
}

function BreakdownList({
  drill,
  measureColumn,
  max,
  onStep,
  more,
}: {
  drill: Drill;
  measureColumn: string;
  max: number;
  onStep: (value: unknown) => void;
  more: boolean;
}) {
  const dataset = drill.breakdown!;
  const dimension = drill.breakdown_dimension!;
  const m = dataset.column_metadata[measureColumn];
  if (!dataset.rows.length) return <p className="small-muted">No values for this breakdown.</p>;
  return (
    <ol className="breakdown" aria-label={`Breakdown by ${dataset.column_metadata[dimension]?.label ?? dimension}`}>
      {dataset.rows.map((row, i) => {
        const raw = row[dimension];
        const v = Number(row[measureColumn] ?? 0);
        const width = `${Math.max(1.5, (Math.abs(v) / max) * 100)}%`;
        const name = raw === null || raw === undefined || raw === "" ? emptyLabel(dimension, dataset.column_metadata[dimension]) : formatCell(raw, dimension, dataset.column_metadata[dimension]);
        const disabled = raw === null || raw === undefined || raw === "";
        return (
          <li key={i}>
            <button disabled={disabled} onClick={() => onStep(raw)} title={disabled ? "Rows with no value here cannot be narrowed further" : `Narrow to ${name}`}>
              <span className="breakdown-label">{name}</span>
              <span className={"breakdown-value" + (v < 0 ? " negative" : "")}>{formatCell(row[measureColumn], measureColumn, m)}</span>
              <span className="breakdown-bar" aria-hidden="true">
                <i style={{ width }} className={v < 0 ? "negative" : ""} />
              </span>
              {!disabled && <ChevronRight size={14} className="breakdown-go" aria-hidden="true" />}
            </button>
          </li>
        );
      })}
      {!more && <li className="breakdown-note">Last step of the drill path. Choose another dimension above to keep going.</li>}
    </ol>
  );
}
