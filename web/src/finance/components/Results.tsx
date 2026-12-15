/* oxlint-disable react/only-export-components -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { useNavigate } from "react-router-dom";
import { BadgeCheck, Compass, Layers } from "lucide-react";
import { queryString } from "../lib/api";
import type { AnalysisResult, PageFilters } from "../lib/contracts";
import { AnswerData, isSingleMetric } from "./AnswerData";
import { ReplyChoices } from "./ReplyChoices";
import { DataTable, NarrativeView, Suggestions } from "./common";
import { Evidence } from "./Evidence";
import { SignoffChip } from "./SignoffChip";
import { ClaimAssertions, ClaimBanner, claimOf } from "./ClaimView";
import { FigureChart, FigureTile, tileGridStyle } from "./DashboardView";

const ROUTES: Record<string, { icon: typeof BadgeCheck; text: string }> = {
  certified: { icon: BadgeCheck, text: "Certified KPI" },
  composed: { icon: Layers, text: "Composed from catalogue measures" },
  exploratory: { icon: Compass, text: "Exploratory, not certified" },
};

/** How an answer was produced, shown before the answer itself. */
export function RouteBadge({ result }: { result: AnalysisResult }) {
  if (!result.route && !result.route_label) return null;
  const route = ROUTES[result.route ?? ""];
  const Icon = route?.icon ?? Layers;
  return (
    <div className="route-line">
      <span className={"route-badge route-" + (result.route ?? "unknown")}>
        <Icon size={13} />
        {result.route_label ?? route?.text}
      </span>
      <SignoffChip signoff={result.signoff} />
      {result.route === "exploratory" && <span className="route-note">The model wrote this query. It is shown below.</span>}
    </div>
  );
}

/** The datasets not already on screen. A chart draws its own rows, and a headline query's one
 * row is its tiles. Both stay in the evidence under "How this was calculated". */
export function looseDatasets(result: AnalysisResult) {
  const charted = new Set(result.charts.map((c) => c.data.query_id).filter(Boolean));
  const tiled = new Set(result.cards.map((card) => card.id));
  const asTiles = (request: AnalysisResult["datasets"][number]["request"]) =>
    !!request && !request.group_by.length && request.measures.length > 0 && request.measures.every((m) => tiled.has(m));
  return result.datasets.filter((d) => !(d.query_id && charted.has(d.query_id)) && !asTiles(d.request));
}

export function Results({
  result,
  pageFilters = {},
  suggestions = true,
  conversational = false,
  onReply,
  actions = true,
}: {
  result: AnalysisResult;
  pageFilters?: PageFilters;
  suggestions?: boolean;
  conversational?: boolean;
  onReply?: (reply: string, filters?: Record<string, string>) => void;
  actions?: boolean;
}) {
  const navigate = useNavigate();
  const loose = looseDatasets(result);
  const filters = (result.provenance?.filters as PageFilters | undefined) ?? pageFilters;
  const claim = claimOf(result);
  return (
    <div className="analysis-result">
      <RouteBadge result={result} />
      {claim && <ClaimBanner result={result} claim={claim} filters={filters} />}
      <NarrativeView result={result} />
      {claim && <ClaimAssertions claim={claim} />}
      {onReply && <ReplyChoices result={result} onReply={onReply} />}
      {result.cards.length > 0 && (
        <div className="tile-grid answer-tiles" style={tileGridStyle(result.cards.length)}>
          {result.cards.map((card, i) => (
            <FigureTile key={card.id + i} tile={card} pageFilters={filters} options={{ actions }} />
          ))}
        </div>
      )}
      {result.charts.length > 0 && (
        <div className="result-charts">
          {result.charts.map((chart, i) =>
            conversational && !chart.spec && (chart.kind === "table" || isSingleMetric(chart.data)) ? (
              <AnswerData key={chart.id + i} dataset={chart.data} />
            ) : (
              <FigureChart
                key={chart.id + i}
                chart={chart}
                pageFilters={filters}
                options={{ actions: actions && !!(chart.spec || chart.request), canPin: !!chart.spec }}
              />
            ),
          )}
        </div>
      )}
      {!result.charts.length &&
        !claim &&
        loose.map((dataset, i) =>
          conversational ? <AnswerData key={i} dataset={dataset} /> : <DataTable key={i} dataset={dataset} />,
        )}
      {suggestions && (
        <Suggestions
          questions={result.narrative?.suggested_questions ?? []}
          onSelect={(question) =>
            onReply ? onReply(question) : navigate("/data/ask" + queryString({ ...filters, question }))
          }
        />
      )}
      <Evidence result={result} />
    </div>
  );
}
