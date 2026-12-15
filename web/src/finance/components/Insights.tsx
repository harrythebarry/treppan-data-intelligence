/* oxlint-disable react-hooks/exhaustive-deps -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Database, MessageCircleQuestion, Sparkles } from "lucide-react";
import { queryString } from "../lib/api";
import { useJobs } from "../lib/jobs";
import { useWorkspace } from "../lib/workspace";
import { Sheet } from "./ui/sheet";
import { Button } from "./ui/button";
import { ErrorNotice, JobProgress, ModelNotice, NarrativeView, ScopeChips, scopeParts, Suggestions } from "./common";
import { useFilterLabels } from "../lib/catalog";
import { useOptionalActions, type ExplainTarget } from "./actionsContext";
import { Evidence } from "./Evidence";
import { FigureChart } from "./DashboardView";
import { z } from "zod";
import { chartSchema } from "../lib/contracts";

const evidenceSchema = z
  .object({ related_chart: chartSchema.nullable().optional(), chart: chartSchema.nullable().optional() })
  .passthrough();

/** Explain: the existing insight, asked of one tile or chart. Needs a model endpoint. */
export function ExplainDrawer({ target, onClose }: { target: ExplainTarget | null; onClose: () => void }) {
  return (
    <Sheet open={!!target} onOpenChange={(open) => !open && onClose()} title={target?.title ?? "Explain"} className="explain-sheet">
      {target && <ExplainBody key={JSON.stringify(target)} target={target} onClose={onClose} />}
    </Sheet>
  );
}

function ExplainBody({ target, onClose }: { target: ExplainTarget; onClose: () => void }) {
  const { submit, jobs } = useJobs();
  const { modelReady, readyKnown, publication } = useWorkspace();
  const actions = useOptionalActions();
  const navigate = useNavigate();
  const labelFor = useFilterLabels();
  const [error, setError] = useState<unknown>();
  const asked = useRef(false);
  const scope = "insight:" + publication + ":" + JSON.stringify([target.kind, target.element, target.filters]);
  const job = jobs[scope];
  const result = job?.job?.result;
  async function generate() {
    setError(undefined);
    try {
      await submit(
        "/insights",
        {
          target_type: target.kind === "tile" ? "metric" : "chart",
          ...(target.kind === "tile" && target.measure ? { target_id: target.measure } : {}),
          element: target.element,
          filters: target.filters,
          publication_id: publication,
        },
        scope,
      );
    } catch (e) {
      setError(e);
    }
  }
  useEffect(() => {
    if (readyKnown && modelReady && !job && !asked.current) {
      asked.current = true;
      void generate();
    }
  }, [readyKnown, modelReady]);
  const evidence = result ? evidenceSchema.safeParse(result.evidence) : null;
  const supporting = evidence?.success ? (evidence.data.related_chart ?? evidence.data.chart) : undefined;
  function ask(question: string) {
    onClose();
    navigate("/data/ask" + queryString({ ...target.filters, question }));
  }
  return (
    <div className="explain">
      <header className="source-head">
        <div className="eyebrow">
          <Sparkles size={13} /> Explain
        </div>
        <h2>{target.title}</h2>
        {target.value && <div className="source-figure">{target.value}</div>}
        {/* Names, not codes: "Period: Year to date", a custom range as its dates. A figure with
            its own period (a twelve-month trend) carries it on the element. */}
        <ScopeChips
          parts={scopeParts(
            { pageFilters: target.filters, period: typeof target.element.period === "string" ? target.element.period : null },
            labelFor,
          )}
        />
      </header>
      <div className="source-scroll">
        {readyKnown && !modelReady && !result && (
          <ModelNotice>
            A written explanation needs a model endpoint, and none is configured here. The figure, its definition and the
            transactions behind it are in Source.
          </ModelNotice>
        )}
        <JobProgress scope={scope} />
        <ErrorNotice error={error} />
        {result && (
          <>
            <NarrativeView result={result} />
            {supporting && <FigureChart chart={supporting} pageFilters={target.filters} options={{ actions: false }} />}
            <Suggestions questions={result.narrative?.suggested_questions ?? []} onSelect={ask} />
            <Evidence result={result} />
          </>
        )}
      </div>
      <footer className="source-actions">
        {actions && target.measure && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              onClose();
              actions.source({
                measure: target.measure!,
                label: target.title,
                filters: (target.element.filters as Record<string, string>) ?? {},
                period: (target.element.period as string | null) ?? null,
                pageFilters: target.filters,
              });
            }}
          >
            <Database /> Open source
          </Button>
        )}
        <Button variant="outline" size="sm" onClick={() => ask(`Explain ${target.title}`)}>
          <MessageCircleQuestion /> Ask about this
        </Button>
      </footer>
    </div>
  );
}
