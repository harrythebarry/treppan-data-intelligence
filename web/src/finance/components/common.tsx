/* oxlint-disable react/only-export-components, react/set-state-in-effect, react-hooks/exhaustive-deps -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  ArrowDownToLine,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  FileText,
  LoaderCircle,
  PlugZap,
  RefreshCw,
  ShieldAlert,
  X,
} from "lucide-react";
import { Button } from "./ui/button";
import { useJobs, terminal, stageLabel } from "../lib/jobs";
import { useMayExport } from "../lib/access";
import { ApiError, apiFile, isForbidden, isModelUnavailable, saveBlob } from "../lib/api";
import { formatCell, formatPeriod, humanize } from "../lib/format";
import { filterKeyLabel, WHERE } from "../lib/slicing";
import type { AnalysisResult, Dataset, Filters } from "../lib/contracts";

export function PageHeading({
  eyebrow,
  title,
  description,
  actions,
  children,
}: {
  eyebrow?: string;
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <header className="page-heading">
      <div className="page-heading-text">
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        {description && <p>{description}</p>}
        {children}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </header>
  );
}

export function ErrorNotice({ error, title }: { error: unknown; title?: string }) {
  if (!error) return null;
  const message =
    error instanceof Error ? error.message : "This request could not be completed.";
  if (isModelUnavailable(error)) return <ModelNotice>{message}</ModelNotice>;
  if (isForbidden(error))
    return (
      <div className="notice notice-model" role="status">
        <ShieldAlert size={17} />
        <div>
          <strong>{title ? `${title}: not available to your role` : "Not available to your role"}</strong>
          <p>{message}</p>
        </div>
      </div>
    );
  return (
    <div className="notice notice-error" role="alert">
      <CircleAlert size={17} />
      <div>
        <strong>{title ?? "This could not be completed"}</strong>
        <p>{message}</p>
        {error instanceof ApiError && error.requestId && (
          <small>Reference {error.requestId.slice(0, 8)}</small>
        )}
      </div>
    </div>
  );
}

/** Shown wherever a feature needs the model endpoint and none is configured. */
export function ModelNotice({ children }: { children?: ReactNode }) {
  return (
    <div className="notice notice-model" role="status">
      <PlugZap size={17} />
      <div>
        <strong>No model is configured</strong>
        <p>
          {children ??
            "This part needs a model endpoint. Figures, sources and saved work open without one."}
        </p>
      </div>
    </div>
  );
}

export function EmptyState({
  icon: Icon = FileText,
  title,
  children,
  action,
}: {
  icon?: typeof FileText;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="empty-state">
      <span className="empty-icon">
        <Icon size={20} />
      </span>
      <h3>{title}</h3>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div className="loading-state" role="status">
      <LoaderCircle className="spin" size={16} />
      {label}
    </div>
  );
}

export function SkeletonBlock({ className = "" }: { className?: string }) {
  return <div className={"skeleton " + className} aria-hidden="true" />;
}

export function DashboardSkeleton() {
  return (
    <div className="dashboard-skeleton" role="status" aria-label="Loading figures">
      <div className="tile-grid">
        {Array.from({ length: 4 }, (_, i) => (
          <SkeletonBlock key={i} className="skeleton-tile" />
        ))}
      </div>
      <div className="chart-grid">
        <SkeletonBlock className="skeleton-chart" />
        <SkeletonBlock className="skeleton-chart" />
      </div>
    </div>
  );
}

/** A job that has stopped: succeeded, failed, waiting for a reply, or cancelled. */
export const finished = (status?: string | null) => terminal(status ?? undefined) || status === "cancelled";

/** A job's stored error ({code, message}) in words, or null when it carries none. */
export function jobErrorText(error: unknown): string | null {
  if (typeof error === "string") return error.trim() || null;
  if (error && typeof error === "object" && "message" in error && typeof error.message === "string")
    return error.message.trim() || null;
  return null;
}

/** A job's stored error code, or "failed". */
export const jobErrorCode = (error: unknown) =>
  error && typeof error === "object" && "code" in error && typeof error.code === "string" ? error.code : "failed";

export function JobProgress({
  scope,
  onComplete,
  showClarification = true,
}: {
  scope: string;
  onComplete?: () => void;
  showClarification?: boolean;
}) {
  const { jobs, retry } = useJobs();
  const job = jobs[scope];
  const done = useRef("");
  const [error, setError] = useState<unknown>();
  useEffect(() => {
    // Every end refreshes the page, a failure included, so nothing waits on a job that has
    // stopped. Keyed by status too: a retried job keeps its id and ends again.
    const status = job?.job?.status;
    const key = job ? job.id + ":" + status : "";
    if (job && finished(status) && done.current !== key) {
      done.current = key;
      onComplete?.();
    }
  }, [job?.job?.status, job?.id, onComplete]);
  if (!job) return null;
  if (job.job?.status === "failed")
    return (
      <div className="job-failure">
        <ErrorNotice
          error={new ApiError(job.job.error?.code ?? "failed", job.job.error?.message ?? "The request could not complete.")}
        />
        {job.job.error?.code !== "job_unavailable" && (
          <Button variant="outline" size="sm" onClick={() => void retry(scope).catch(setError)}>
            <RefreshCw />
            Retry
          </Button>
        )}
        <ErrorNotice error={error} />
      </div>
    );
  if (job.job?.hidden)
    return (
      <p className="closed-note" role="note">
        <ShieldAlert size={15} aria-hidden="true" />
        <span>This result is no longer covered by your data access, so it is not shown.</span>
      </p>
    );
  if (job.job?.status === "needs_clarification")
    return showClarification ? (
      <div className="clarification">{job.job.result?.clarification ?? "Please say a little more."}</div>
    ) : null;
  if (finished(job.job?.status)) return null;
  return (
    <div className="job-progress" role="status" aria-live="polite">
      <LoaderCircle className="spin" size={16} />
      <div>
        <strong>{stageLabel(job.stage)}</strong>
        <span>{job.connectionError ? "Reconnecting. The request is saved." : "You can keep working while this runs."}</span>
      </div>
    </div>
  );
}

export function DownloadButton({
  path,
  body,
  scope,
  disabled = false,
  label = "Download PDF",
  readyLabel = "PDF ready",
}: {
  path: string;
  body: unknown;
  scope: string;
  disabled?: boolean;
  label?: string;
  readyLabel?: string;
}) {
  const { submit, jobs } = useJobs();
  const mayExport = useMayExport();
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<unknown>();
  const job = jobs[scope];
  const running = sending || (!!job && !terminal(job.job?.status));
  const url = job?.job?.result?.download_url;
  const valid = !!url && /^\/api\/v1\/exports\/[\w-]+\/download$/.test(url);
  async function start() {
    setSending(true);
    setError(undefined);
    try {
      await submit(path, body, scope);
    } catch (e) {
      setError(e);
    } finally {
      setSending(false);
    }
  }
  /** The file is fetched with the person's token: a plain link would reach the engine without it. */
  async function save(path: string) {
    setSending(true);
    setError(undefined);
    try {
      const { blob, name } = await apiFile(path);
      saveBlob(blob, name);
    } catch (e) {
      setError(e);
    } finally {
      setSending(false);
    }
  }
  return (
    <div className="download-control">
      {valid && job?.job?.status === "succeeded" ? (
        <Button variant="outline" size="sm" disabled={sending} onClick={() => void save((url ?? "").replace(/^\/api\/v1/, ""))}>
          <Check />
          {readyLabel} · save
        </Button>
      ) : (
        <Button
          variant="outline"
          size="sm"
          disabled={disabled || running || !mayExport}
          title={mayExport ? undefined : "Exporting needs export access, which your role does not have"}
          onClick={() => void start()}
        >
          {running ? <LoaderCircle className="spin" /> : <ArrowDownToLine />}
          {running ? "Preparing…" : label}
        </Button>
      )}
      {error !== undefined && (
        <div className="download-error" role="alert">
          {isForbidden(error) ? "Your role does not include exporting." : isModelUnavailable(error) ? "Export is not available: no model endpoint is configured for this service." : error instanceof ApiError && error.status === 404 ? "Export is not available on this server yet." : error instanceof Error ? error.message : "Export failed."}
          <button aria-label="Dismiss" onClick={() => setError(undefined)}>
            <X size={13} />
          </button>
        </div>
      )}
      {job?.job?.status === "failed" && <JobProgress scope={scope} />}
    </div>
  );
}

export function NarrativeView({ result, compact = false }: { result: AnalysisResult; compact?: boolean }) {
  const n = result.narrative;
  if (result.clarification) return <div className="clarification">{result.clarification}</div>;
  if (!n) return null;
  return (
    <div className={"narrative" + (compact ? " compact" : "")}>
      <h3>{n.headline}</h3>
      {n.paragraphs.map((p, i) => (
        <p key={i}>{p}</p>
      ))}
      {n.observations.length > 0 && (
        <ul>
          {n.observations.map((p, i) => (
            <li key={i}>{p}</li>
          ))}
        </ul>
      )}
      {n.caveats.length > 0 && (
        <details className="caveats">
          <summary>Caveats</summary>
          {n.caveats.map((p, i) => (
            <p key={i}>{p}</p>
          ))}
        </details>
      )}
    </div>
  );
}

export function Suggestions({ questions, onSelect }: { questions: string[]; onSelect: (q: string) => void }) {
  if (!questions.length) return null;
  return (
    <div className="suggestions">
      {questions.map((q) => (
        <button key={q} onClick={() => onSelect(q)}>
          {q}
        </button>
      ))}
    </div>
  );
}

const FILTER_NAMES: Record<string, string> = {
  business: "Business",
  entity: "Entity",
  project: "Project",
  period: "Period",
  date_from: "From",
  date_to: "To",
};

export function FilterChips({
  filters,
  labels = {},
  onRemove,
}: {
  filters: Filters;
  labels?: Record<string, string>;
  onRemove?: (key: string) => void;
}) {
  const entries = Object.entries(filters).filter(([, v]) => (Array.isArray(v) ? v.length : v));
  if (!entries.length) return null;
  return (
    <div className="filter-chips">
      {entries.map(([key, value]) => {
        const name = labels[key] ?? FILTER_NAMES[key] ?? humanize(key);
        const text = Array.isArray(value) ? value.join(", ") : formatCell(value, key);
        return onRemove ? (
          <button key={key} className="chip" onClick={() => onRemove(key)} aria-label={`Remove ${name}: ${text}`}>
            {name}: <b>{text}</b>
            <X size={12} />
          </button>
        ) : (
          <span key={key} className="chip">
            {name}: <b>{text}</b>
          </span>
        );
      })}
    </div>
  );
}

/** One part of a figure's scope in words: "Project: Treppan Tower". */
export type ScopePart = { key: string; name: string; text: string };

type FilterValues = Record<string, string | string[] | null | undefined>;

const SCOPE_KEYS = ["business", "entity", "project"];
const TIME_KEYS = new Set(["period", "date_from", "date_to", "compare"]);
const present = (value: string | string[] | null | undefined): value is string | string[] =>
  Array.isArray(value) ? value.length > 0 : !!value;
const single = (value: string | string[] | null | undefined) => (typeof value === "string" ? value : null);

/** A period's name: its label from GET /filters, else the preset in words ("next_13_weeks" → "Next 13 weeks"). */
export function periodName(value: string, labelFor: (key: string, value: string) => string = (_k, v) => v) {
  const label = labelFor("period", value);
  return label === value && /^[a-z][a-z0-9_]*$/.test(value) ? humanize(value) : label;
}

/**
 * The scope a figure is read with, in words and in a fixed order: business, entity, project, any
 * other dimension filter, then the period. `pageFilters` hold codes, named with `labelFor`
 * (`useFilterLabels`); `filters` are a figure's own dimension filters, already display values.
 * `period` is the figure's own period, which wins over the page's; `periodLabel` is a period
 * already in words (from a rendered figure). `dates` are the dates the period was fixed to:
 * shown after its name, or alone for a custom range. Pure, for tests.
 */
export function scopeParts(
  {
    pageFilters = {},
    filters = {},
    period,
    periodLabel,
    dates,
  }: {
    pageFilters?: FilterValues;
    filters?: FilterValues;
    period?: string | null;
    periodLabel?: string | null;
    dates?: { date_from?: string | null; date_to?: string | null } | null;
  },
  labelFor: (key: string, value: string) => string = (_k, v) => v,
): ScopePart[] {
  const parts: ScopePart[] = [];
  const add = (key: string, name: string, text: string) => {
    if (text && !parts.some((p) => p.name === name && p.text === text)) parts.push({ key, name, text });
  };
  for (const key of SCOPE_KEYS) {
    const value = pageFilters[key];
    if (present(value))
      add(key, FILTER_NAMES[key], Array.isArray(value) ? value.map((v) => labelFor(key, v)).join(", ") : labelFor(key, value));
  }
  for (const [key, value] of Object.entries(pageFilters))
    if (key.startsWith(WHERE) && present(value)) add(key, filterKeyLabel(key), Array.isArray(value) ? value.join(", ") : value);
  for (const [key, value] of Object.entries(filters))
    if (!TIME_KEYS.has(key) && present(value))
      add(
        key,
        key.startsWith(WHERE) ? filterKeyLabel(key) : (FILTER_NAMES[key] ?? humanize(key)),
        Array.isArray(value) ? value.join(", ") : formatCell(value, key),
      );
  const range = formatPeriod(dates ?? { date_from: single(pageFilters.date_from), date_to: single(pageFilters.date_to) });
  const preset = period || single(pageFilters.period);
  const name = periodLabel || (preset ? periodName(preset, labelFor) : null);
  const text = name && range && name !== range ? `${name}, ${range}` : (name ?? range);
  if (text) add("period", "Period", text);
  return parts;
}

/** The scope on one line: "Hospitality · Q3 2026". */
export const scopeText = (parts: ScopePart[]) => parts.map((p) => p.text).join(" · ");

/** The scope as chips: "Project: Treppan Tower", "Period: Year to date". */
export function ScopeChips({ parts, label = "Scope" }: { parts: ScopePart[]; label?: string }) {
  if (!parts.length) return null;
  return (
    <div className="filter-chips" aria-label={label}>
      {parts.map((p) => (
        <span key={p.key + ":" + p.text} className="chip">
          {p.name}: <b>{p.text}</b>
        </span>
      ))}
    </div>
  );
}

/** Column header with its unit: "Overdue (AED)". */
export function columnHeader(dataset: Dataset, column: string) {
  const m = dataset.column_metadata[column];
  const label = m?.label ?? humanize(column);
  const unit =
    m?.unit && m.format !== "percent" && m.unit !== "%" && !label.toLowerCase().includes(m.unit.toLowerCase())
      ? m.unit
      : null;
  return unit ? `${label} (${unit})` : label;
}

export const isNumericColumn = (dataset: Dataset, column: string) => {
  const m = dataset.column_metadata[column];
  return !!m && (m.numeric || ["money", "percent", "number"].includes(m.format ?? ""));
};

export function DataTable({
  dataset,
  rows = dataset.rows,
  pageSize = 12,
  onRowClick,
  rowLabel,
  footer,
  columns = dataset.columns,
}: {
  dataset: Dataset;
  rows?: Dataset["rows"];
  pageSize?: number;
  /** A click or Enter on a row, with where it happened (for a menu at that point). */
  onRowClick?: (row: Dataset["rows"][number], at: { x: number; y: number }) => void;
  rowLabel?: (row: Dataset["rows"][number]) => string;
  footer?: ReactNode;
  columns?: string[];
}) {
  const [page, setPage] = useState(0);
  useEffect(() => {
    setPage(0);
  }, [rows]);
  if (!rows.length) return <EmptyState title="No rows">Nothing matches this selection on this load.</EmptyState>;
  const visible = rows.slice(page * pageSize, page * pageSize + pageSize);
  const pages = Math.ceil(rows.length / pageSize);
  return (
    <div className="data-table">
      <div className="table-scroll" tabIndex={0} role="region" aria-label="Table">
        <table>
          <thead>
            <tr>
              {columns.map((c) => (
                <th key={c} className={isNumericColumn(dataset, c) ? "numeric" : ""} scope="col">
                  {columnHeader(dataset, c)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visible.map((row, i) => (
              <tr
                key={i}
                className={onRowClick ? "clickable" : ""}
                tabIndex={onRowClick ? 0 : undefined}
                aria-label={onRowClick && rowLabel ? rowLabel(row) : undefined}
                onClick={onRowClick ? (e) => onRowClick(row, { x: e.clientX, y: e.clientY }) : undefined}
                onKeyDown={
                  onRowClick
                    ? (e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          const box = e.currentTarget.getBoundingClientRect();
                          onRowClick(row, { x: box.left + 24, y: box.bottom });
                        }
                      }
                    : undefined
                }
              >
                {columns.map((c) => {
                  const numeric = isNumericColumn(dataset, c);
                  const v = row[c];
                  const negative = numeric && typeof v !== "undefined" && Number(v) < 0;
                  return (
                    <td key={c} className={(numeric ? "numeric" : "") + (negative ? " negative" : "")}>
                      {formatCell(v, c, dataset.column_metadata[c])}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {(pages > 1 || footer || dataset.truncated) && (
        <div className="table-footer">
          <span>
            {pages > 1
              ? `${page * pageSize + 1}–${Math.min((page + 1) * pageSize, rows.length)} of ${rows.length}`
              : `${rows.length} rows`}
            {dataset.truncated ? ` · showing the first ${rows.length}` : ""}
          </span>
          {footer}
          {pages > 1 && (
            <div className="pager">
              <Button variant="ghost" size="icon-sm" aria-label="Previous rows" disabled={!page} onClick={() => setPage(page - 1)}>
                <ChevronLeft />
              </Button>
              <Button variant="ghost" size="icon-sm" aria-label="Next rows" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>
                <ChevronRight />
              </Button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
