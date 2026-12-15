import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { BellRing, RefreshCw, Sparkles, SquareCheckBig } from "lucide-react";
import { api, ApiError, isModelUnavailable, jsonPost } from "../lib/api";
import { alertsSchema, briefSchema, renderedDashboardSchema, taskSchema, acceptedSchema } from "../lib/contracts";
import { formatDate } from "../lib/format";
import { useJobs } from "../lib/jobs";
import { useWorkspace } from "../lib/workspace";
import { Button } from "../components/ui/button";
import { DashboardSkeleton, DownloadButton, ErrorNotice, JobProgress, ModelNotice, NarrativeView, PageHeading } from "../components/common";
import { FigureChart, FigureTile, tileGridStyle } from "../components/DashboardView";

const alertItem = alertsSchema.shape.alerts.element;

function Attention({ alerts, tasks }: { alerts: z.infer<typeof alertItem>[]; tasks: z.infer<typeof taskSchema>[] }) {
  return (
    <section className="dash-section" aria-labelledby="attention-title">
      <header className="dash-section-head">
        <h2 id="attention-title">For your attention</h2>
        <p>Alerts that fired on your pins, and tasks waiting on their figure.</p>
      </header>
      {!alerts.length && !tasks.length ? (
        <p className="small-muted">Nothing needs you on this load.</p>
      ) : (
        <div className="attention-block">
          <div className="list">
            {alerts.length ? (
              alerts.map((a) => (
                <div className="list-row" key={a.pin_id}>
                  <BellRing size={16} className="tone-bad" />
                  <div>
                    <b>{a.title}</b>
                    <small>{a.message}</small>
                  </div>
                </div>
              ))
            ) : (
              <div className="list-row">
                <small>No alerts fired.</small>
              </div>
            )}
          </div>
          <div className="list">
            {tasks.length ? (
              tasks.map((t) => (
                <div className="list-row" key={t.id}>
                  <SquareCheckBig size={16} className={t.state === "figure_moved" ? "tone-good" : "tone-warn"} />
                  <div>
                    <b>{t.title}</b>
                    <small>
                      {t.state_label} · {t.owner_name}
                    </small>
                  </div>
                </div>
              ))
            ) : (
              <div className="list-row">
                <small>No tasks waiting on a figure.</small>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}

const parseList = <T,>(schema: z.ZodType<T>, items: unknown[] = []) =>
  items.map((i) => schema.safeParse(i)).flatMap((r) => (r.success ? [r.data] : []));

export function BriefPage() {
  const { publication, modelReady, readyKnown, asOf } = useWorkspace();
  const client = useQueryClient();
  const { track } = useJobs();
  const [error, setError] = useState<unknown>();
  const brief = useQuery({
    queryKey: ["brief", publication],
    queryFn: async () => {
      try {
        return await api("/briefs/today", briefSchema);
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      }
    },
    enabled: !!publication,
  });
  const overview = useQuery({
    queryKey: ["standard", "overview", {}],
    queryFn: () => api("/dashboards/standard/overview", renderedDashboardSchema),
    enabled: !brief.data,
  });
  const alerts = useQuery({ queryKey: ["alerts", publication], queryFn: () => api("/alerts", alertsSchema), enabled: !!publication });
  async function prepare(regenerate: boolean) {
    setError(undefined);
    try {
      const response = await api(
        "/briefs/daily",
        z.union([acceptedSchema, briefSchema]),
        jsonPost({ regenerate }, crypto.randomUUID()),
      );
      const accepted = acceptedSchema.safeParse(response);
      if (accepted.success) track("brief:" + publication, accepted.data.job_id);
      else void client.invalidateQueries({ queryKey: ["brief"] });
    } catch (e) {
      setError(e);
    }
  }
  const content = brief.data?.content;
  const attentionAlerts = content?.attention ? parseList(alertItem, content.attention.alerts) : (alerts.data?.alerts ?? []);
  const attentionTasks = content?.attention ? parseList(taskSchema, content.attention.tasks) : (alerts.data?.tasks ?? []);
  const position = overview.data?.sections.find((s) => s.tiles.length);
  return (
    <div className="page">
      <PageHeading
        eyebrow={`Brief · ${formatDate(asOf)}`}
        title="The finance brief"
        description="Cash position, what moved since the last load, the largest overdue items, alerts and tasks waiting on their figure."
        actions={
          brief.data ? (
            <>
              <DownloadButton path={`/briefs/${brief.data.id}/exports`} body={{ format: "pdf" }} scope={"export:brief:" + brief.data.id} />
              {modelReady && (
                <Button variant="outline" size="sm" onClick={() => void prepare(true)}>
                  <RefreshCw /> Write again
                </Button>
              )}
            </>
          ) : modelReady ? (
            <Button size="sm" onClick={() => void prepare(false)}>
              <Sparkles /> Write today's brief
            </Button>
          ) : undefined
        }
      />
      <JobProgress scope={"brief:" + publication} onComplete={() => void client.invalidateQueries({ queryKey: ["brief"] })} />
      {isModelUnavailable(error) ? <ModelNotice /> : <ErrorNotice error={error} />}
      <ErrorNotice error={brief.error} />
      {content ? (
        <>
          <div className="brief-hero">
            <NarrativeView result={content} />
          </div>
          {content.cards.length > 0 && (
            <div className="tile-grid" style={tileGridStyle(content.cards.length)}>
              {content.cards.map((c, i) => (
                <FigureTile key={c.id + i} tile={c} pageFilters={{}} />
              ))}
            </div>
          )}
          {content.charts.length > 0 && (
            <div className="chart-grid">
              {content.charts.map((c, i) => (
                <div className="chart-cell" key={c.id + i}>
                  <FigureChart chart={c} pageFilters={{}} />
                </div>
              ))}
            </div>
          )}
        </>
      ) : (
        <>
          {readyKnown && !modelReady && (
            <ModelNotice>
              The written brief needs a model endpoint, and none is configured here. The position below and the items for your
              attention come straight from the current load.
            </ModelNotice>
          )}
          {overview.isPending ? (
            <DashboardSkeleton />
          ) : overview.error ? (
            <ErrorNotice error={overview.error} />
          ) : (
            position && (
              <section className="dash-section">
                <header className="dash-section-head">
                  <h2>{position.title}</h2>
                  <p>From the group overview{overview.data?.period?.label ? ` · ${overview.data.period.label}` : ""}</p>
                </header>
                <div className="tile-grid" style={tileGridStyle(position.tiles.length)}>
                  {position.tiles.map((t) => (
                    <FigureTile key={t.id} tile={t} pageFilters={{}} />
                  ))}
                </div>
              </section>
            )
          )}
        </>
      )}
      <Attention alerts={attentionAlerts} tasks={attentionTasks} />
    </div>
  );
}
