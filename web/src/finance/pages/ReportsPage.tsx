/* oxlint-disable react/only-export-components, react-hooks/exhaustive-deps -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ArrowLeft, ArrowRight, ArrowUp, FileBarChart2, FileText, Lock, Maximize2, Minimize2, Plus, RefreshCw, Wand2 } from "lucide-react";
import { api, ApiError, isModelUnavailable, jsonPost, queryString } from "../lib/api";
import { acceptedSchema, reportSchema, reportTemplatesSchema, reportsSchema, revisionSchema, revisionsSchema } from "../lib/contracts";
import { readFilters, useWorkspace, FILTER_KEYS } from "../lib/workspace";
import { useJobs } from "../lib/jobs";
import { formatDate } from "../lib/format";
import { Button } from "../components/ui/button";
import { Results } from "../components/Results";
import { ReplyChoices } from "../components/ReplyChoices";
import { FilterBar } from "../components/Filters";
import { usePageTitle } from "../../data/layout/pageTitle";
import {
  DownloadButton,
  EmptyState,
  ErrorNotice,
  finished,
  jobErrorCode,
  jobErrorText,
  JobProgress,
  Loading,
  ModelNotice,
  PageHeading,
} from "../components/common";

const FAILED = "The report could not be prepared.";

/**
 * What the empty preview says when there is no revision to show: being prepared, the reason the
 * last instruction failed, a question waiting for a reply, or how to start. Pure, for tests.
 */
export function previewState({
  creating,
  active,
  lastTurn,
}: {
  creating: boolean;
  active: boolean;
  lastTurn?: { status: string; error?: unknown; result?: { clarification?: string | null } | null } | null;
}) {
  if (active) return { title: "The report is being prepared", text: "The finished revision appears here when it is ready." };
  if (creating || !lastTurn)
    return creating
      ? { title: "The report appears here", text: "Choose a template or quick start, set the scope, and describe what the report should show." }
      : { title: "The report appears here", text: "Describe what the report should show." };
  if (lastTurn.status === "failed")
    return {
      title: "The report could not be prepared",
      text: `${jobErrorText(lastTurn.error) ?? FAILED} Retry the instruction, or describe the report again.`,
    };
  if (lastTurn.result?.clarification)
    return { title: "The report needs a little more detail", text: "Answer the question beside the preview, and the first revision appears here." };
  return { title: "The report appears here", text: "Describe what the report should show." };
}

const QUICK_STARTS = [
  "Month-end cash report: receipts, payments and closing cash by business, with the largest movements",
  "Receivables ageing report by project, with the largest overdue customers",
  "Payables due in the next 30 days by vendor and business",
  "Quarterly profit and loss by business, with revenue and margin by month",
  "VAT returns by entity and period, with refunds pending and blocked",
];

const NO_MODEL = "Building a report needs a model endpoint, and none is configured here. Saved reports still open and export.";

function useReportTemplates() {
  return useQuery({ queryKey: ["report-templates"], queryFn: () => api("/report-templates", reportTemplatesSchema), staleTime: 300000 });
}

export function ReportsPage() {
  const reports = useQuery({ queryKey: ["reports"], queryFn: () => api("/reports", reportsSchema) });
  const templates = useReportTemplates();
  const { modelReady, readyKnown } = useWorkspace();
  return (
    <div className="page">
      <PageHeading
        eyebrow="Reports"
        title="Reports"
        description="A report built by conversation, saved as revisions, and exported to PDF or Excel."
        actions={
          <Button asChild size="sm">
            <Link to="/data/reports/new">
              <Plus /> New report
            </Link>
          </Button>
        }
      />
      {readyKnown && !modelReady && <ModelNotice>{NO_MODEL}</ModelNotice>}
      <div className="section-title">
        <h2>Start from a template</h2>
      </div>
      <div className="card-grid">
        {templates.data?.templates.map((t) => (
          <Link key={t.id} className="card" to={"/data/reports/new" + queryString({ template_id: t.id })}>
            <span className="card-kicker">
              <span className="card-icon">
                <FileBarChart2 size={15} />
              </span>
              Template
            </span>
            <h3>{t.name}</h3>
            {t.description && <p>{t.description}</p>}
          </Link>
        ))}
        {QUICK_STARTS.slice(0, 3).map((q) => (
          <Link key={q} className="card" to={"/data/reports/new" + queryString({ question: q })}>
            <span className="card-kicker">
              <span className="card-icon">
                <Wand2 size={15} />
              </span>
              Quick start
            </span>
            <p>{q}</p>
          </Link>
        ))}
      </div>
      <ErrorNotice error={templates.error} />
      <div className="section-title">
        <h2>Saved reports</h2>
        <span>{reports.data?.reports.length ?? 0}</span>
      </div>
      {reports.isPending ? (
        <Loading label="Reading reports" />
      ) : reports.error ? (
        <ErrorNotice error={reports.error} />
      ) : reports.data?.reports.length ? (
        <div className="list">
          {reports.data.reports.map((r) => (
            <div className="list-row" key={r.id}>
              <FileText size={17} />
              <Link to={"/data/reports/" + r.id}>
                <b>{r.title}</b>
                <small>
                  {formatDate(r.created_at)} · {r.revision ? "Revision " + r.revision : "Draft"}
                </small>
              </Link>
              <ArrowRight size={16} />
            </div>
          ))}
        </div>
      ) : (
        <EmptyState icon={FileText} title="No reports yet">
          Choose a template or a quick start, or describe the report you need.
        </EmptyState>
      )}
    </div>
  );
}

export function ReportBuilder() {
  usePageTitle("Report");
  const { reportId } = useParams();
  const creating = !reportId;
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const { modelReady, readyKnown } = useWorkspace();
  const { submit, jobs, track } = useJobs();
  const [question, setQuestion] = useState(params.get("question") ?? "");
  const [error, setError] = useState<unknown>();
  const [sending, setSending] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const filters = readFilters(params);
  const selected = params.get("revision");
  const template = params.get("template_id") ?? "";
  const templates = useReportTemplates();
  const report = useQuery({ queryKey: ["report", reportId], queryFn: () => api("/reports/" + reportId, reportSchema), enabled: !!reportId });
  const revisions = useQuery({
    queryKey: ["revisions", reportId],
    queryFn: () => api(`/reports/${reportId}/revisions`, revisionsSchema),
    enabled: !!reportId,
  });
  const historical = useQuery({
    queryKey: ["revision", reportId, selected],
    queryFn: () => api(`/reports/${reportId}/revisions/${selected}`, revisionSchema),
    enabled: !!reportId && !!selected,
    staleTime: Infinity,
  });
  const latest = report.data?.latest_revision;
  const revision = selected ? historical.data : latest;
  const scope = "report:" + reportId;
  const job = jobs[scope];
  const latestJob = report.data?.latest_job;
  const turns = report.data?.turns ?? [];
  const lastTurn = turns.at(-1);
  // The tracked job is fresher than the cached report: once it has stopped (failed included),
  // the report's latest job has stopped too, whatever the cache still says.
  const latestRunning =
    !!latestJob && !finished(latestJob.status) && !(job?.id === latestJob.id && finished(job.job?.status));
  const active = sending || (!!job && !finished(job.job?.status)) || latestRunning;
  const oldVersion = !!selected && selected !== latest?.id;
  // Also when the jobs map loses it (a workspace reset on a browser's first load clears it).
  useEffect(() => {
    if (latestJob && !finished(latestJob.status) && jobs[scope]?.id !== latestJob.id) track(scope, latestJob.id);
  }, [report.data, jobs[scope]?.id]);
  /** Retry a failed instruction this browser is not tracking (after a reload, or elsewhere). */
  async function retryTurn(jobId: string) {
    if (active) return;
    setSending(true);
    setError(undefined);
    try {
      await api(`/jobs/${jobId}/retry`, acceptedSchema, jsonPost({}));
      track(scope, jobId);
      await client.invalidateQueries({ queryKey: ["job", jobId] });
      refreshed();
    } catch (e) {
      setError(e);
    } finally {
      setSending(false);
    }
  }
  // Revisions, questions waiting for a reply and failed instructions, in the order they happened.
  const timeline = [
    ...(revisions.data?.revisions ?? []).map((r) => ({ at: r.created_at, revision: r, turn: undefined })),
    ...turns
      .filter((t) => t.result?.clarification || t.status === "failed")
      .map((t) => ({ at: t.created_at, revision: undefined, turn: t })),
  ].sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  const preview = previewState({ creating, active, lastTurn });
  function refreshed() {
    void client.invalidateQueries({ queryKey: ["report", reportId] });
    void client.invalidateQueries({ queryKey: ["revisions", reportId] });
    void client.invalidateQueries({ queryKey: ["reports"] });
  }
  function setFilters(next: Record<string, string>) {
    const merged = new URLSearchParams(params);
    for (const k of FILTER_KEYS) merged.delete(k);
    for (const [k, v] of Object.entries(next)) if (v) merged.set(k, v);
    setParams(merged, { replace: true });
  }
  function setTemplate(id: string) {
    const p = new URLSearchParams(params);
    if (id) p.set("template_id", id);
    else p.delete("template_id");
    setParams(p);
  }
  async function send(reply?: string, selectedFilters: Record<string, string> = {}) {
    const prompt = (reply ?? question).trim();
    if (!prompt || active || oldVersion) return;
    setSending(true);
    setError(undefined);
    try {
      const body = creating
        ? { question: prompt, filters: { ...filters, ...selectedFilters }, ...(template ? { template_id: template } : {}) }
        : { question: prompt, ...(Object.keys(selectedFilters).length ? { filters: { ...filters, ...selectedFilters } } : {}) };
      const accepted = await submit(creating ? "/reports" : `/reports/${reportId}/revisions`, body, (a) => "report:" + a.resources.report_id);
      setQuestion("");
      if (creating) navigate("/data/reports/" + accepted.resources.report_id);
      else void client.invalidateQueries({ queryKey: ["report", reportId] });
    } catch (e) {
      setError(e);
    } finally {
      setSending(false);
    }
  }
  return (
    <div className={"studio" + (expanded ? " expanded" : "")}>
      <aside className="studio-side" aria-label="Report conversation">
        <div className="studio-side-head">
          <Link to="/data/reports">
            <ArrowLeft size={13} /> Reports
          </Link>
          <b>Report studio</b>
          <span className="small-muted">{creating ? "Describe the report and its scope." : "Refine the latest revision."}</span>
        </div>
        <div className="studio-side-scroll">
          {readyKnown && !modelReady && <ModelNotice>{NO_MODEL}</ModelNotice>}
          {creating ? (
            <>
              <div className="template-picker" role="group" aria-label="Template">
                <button aria-pressed={!template} onClick={() => setTemplate("")}>
                  <b>Your own report</b>
                  <small>Start from the question alone</small>
                </button>
                {templates.data?.templates.map((t) => (
                  <button key={t.id} aria-pressed={template === t.id} onClick={() => setTemplate(t.id)}>
                    <b>{t.name}</b>
                    <small>{t.description}</small>
                  </button>
                ))}
              </div>
              <details>
                <summary className="small-muted">Scope: business, entity, project, period</summary>
                <FilterBar filters={filters} onChange={setFilters} />
              </details>
              <div className="prompt-examples">
                {QUICK_STARTS.map((q) => (
                  <button key={q} type="button" onClick={() => setQuestion(q)}>
                    <Wand2 size={14} />
                    {q}
                  </button>
                ))}
              </div>
            </>
          ) : (
            <>
              {timeline.map(({ revision: r, turn: t }) =>
                r ? (
                  <div className="studio-turn" key={r.id}>
                    <div className="user-message">{r.question}</div>
                    <div className="revision-list">
                      <button
                        aria-current={revision?.id === r.id}
                        onClick={() => {
                          const p = new URLSearchParams(params);
                          if (r.id === latest?.id) p.delete("revision");
                          else p.set("revision", r.id);
                          setParams(p);
                        }}
                      >
                        <b>Revision {r.revision}</b>
                        <small>{r.title ?? "Saved report"}</small>
                      </button>
                    </div>
                  </div>
                ) : t?.result?.clarification ? (
                  <div className="studio-turn" key={t.job_id}>
                    <div className="user-message">{t.question}</div>
                    <div className="clarification">{t.result.clarification}</div>
                    {t === lastTurn && (
                      <ReplyChoices result={t.result} disabled={active} onReply={(reply, f) => void send(reply, f)} />
                    )}
                  </div>
                ) : t ? (
                  <div className="studio-turn" key={t.job_id}>
                    <div className="user-message">{t.question}</div>
                    {/* The job this browser tracks shows its own failure and Retry below. */}
                    {job?.id !== t.job_id && (
                      <div className="job-failure">
                        <ErrorNotice
                          title="This instruction failed"
                          error={new ApiError(jobErrorCode(t.error), jobErrorText(t.error) ?? FAILED)}
                        />
                        {/* A later turn cannot be rewritten (409 later_turn_exists): only the last one retries. */}
                        {t === lastTurn && (
                          <Button variant="outline" size="sm" disabled={active || !modelReady} onClick={() => void retryTurn(t.job_id)}>
                            <RefreshCw />
                            Retry
                          </Button>
                        )}
                      </div>
                    )}
                  </div>
                ) : null,
              )}
            </>
          )}
          <JobProgress showClarification={false} scope={scope} onComplete={refreshed} />
          {isModelUnavailable(error) ? <ModelNotice>{NO_MODEL}</ModelNotice> : <ErrorNotice error={error} />}
        </div>
        <form
          className="studio-composer"
          onSubmit={(e) => {
            e.preventDefault();
            void send();
          }}
        >
          {oldVersion && <p className="small-muted">You are reading an earlier revision. Return to the latest to refine it.</p>}
          <textarea
            aria-label={creating ? "Report question" : "Refine report"}
            rows={3}
            placeholder={creating ? "What should this report show?" : "How should the report change?"}
            value={question}
            maxLength={4000}
            disabled={oldVersion || !modelReady}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void send();
              }
            }}
          />
          <div className="studio-composer-row">
            <span>{modelReady ? "Figures come from the catalogue and the guarded query path" : "Needs a model endpoint"}</span>
            <Button
              type="submit"
              size="icon-sm"
              aria-label={creating ? "Build report" : "Send refinement"}
              disabled={!question.trim() || active || oldVersion || !modelReady}
            >
              <ArrowUp />
            </Button>
          </div>
        </form>
      </aside>
      <section className="studio-main" aria-label="Report preview">
        <header className="studio-main-head">
          <div className="studio-title">
            <h1>{revision?.spec?.title ?? report.data?.title ?? "New report"}</h1>
            {revision && <span className="count-badge neutral">Revision {revision.revision}</span>}
          </div>
          <div className="page-actions">
            {revisions.data && revisions.data.revisions.length > 1 && (
              <select
                aria-label="Revision"
                value={selected ?? latest?.id ?? ""}
                onChange={(e) => {
                  const p = new URLSearchParams(params);
                  if (e.target.value === latest?.id) p.delete("revision");
                  else p.set("revision", e.target.value);
                  setParams(p);
                }}
                style={{ width: "auto" }}
              >
                {revisions.data.revisions.map((r) => (
                  <option key={r.id} value={r.id}>
                    Revision {r.revision}
                  </option>
                ))}
              </select>
            )}
            {reportId && revision && (
              <>
                <DownloadButton
                  path={`/reports/${reportId}/exports`}
                  body={{ format: "pdf", revision_id: revision.id }}
                  scope={"export:report:pdf:" + revision.id}
                />
                <DownloadButton
                  path={`/reports/${reportId}/exports`}
                  body={{ format: "xlsx", revision_id: revision.id }}
                  scope={"export:report:xlsx:" + revision.id}
                  label="Download Excel"
                  readyLabel="Excel ready"
                />
              </>
            )}
            <Button variant="ghost" size="icon-sm" aria-label={expanded ? "Show studio" : "Expand preview"} onClick={() => setExpanded(!expanded)}>
              {expanded ? <Minimize2 /> : <Maximize2 />}
            </Button>
          </div>
        </header>
        <div className="studio-body">
          {report.isPending && !creating ? (
            <Loading label="Opening the report" />
          ) : report.error ? (
            <ErrorNotice error={report.error} />
          ) : historical.error ? (
            <ErrorNotice error={historical.error} />
          ) : revision ? (
            <article className="report-paper">
              <div className="paper-brand">
                <span>Treppan Finance · Fakhruddin Properties</span>
                <span>Revision {revision.revision}</span>
              </div>
              <h1>{revision.spec?.title ?? report.data?.title}</h1>
              <p className="small-muted">Prepared {formatDate(revision.created_at, true)}</p>
              {revision.spec ? (
                <Results result={revision.spec} suggestions={false} />
              ) : (
                <p className="closed-note" role="note">
                  <Lock size={15} aria-hidden="true" />
                  <span>This revision was worked out with data access you no longer have, so it is not shown.</span>
                </p>
              )}
            </article>
          ) : (
            <EmptyState icon={FileBarChart2} title={preview.title}>
              {preview.text}
            </EmptyState>
          )}
        </div>
      </section>
    </div>
  );
}
