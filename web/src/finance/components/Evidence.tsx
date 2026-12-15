import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Code2, ShieldCheck } from "lucide-react";
import { api } from "../lib/api";
import { querySchema, type AnalysisResult, type Dataset } from "../lib/contracts";
import { formatDate } from "../lib/format";
import { DataTable, ErrorNotice, Loading } from "./common";

/** The saved SQL, parameters and rows of one executed query. */
export function QueryEvidence({ id, open: initiallyOpen = false }: { id: string; open?: boolean }) {
  const [open, setOpen] = useState(initiallyOpen);
  const query = useQuery({
    queryKey: ["query-evidence", id],
    queryFn: () => api("/queries/" + id, querySchema),
    enabled: open,
    staleTime: Infinity,
  });
  const sql = query.data?.sql_query ?? query.data?.sql;
  return (
    <details className="query-evidence" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        <Code2 size={14} />
        SQL and rows <small>Query {id.slice(0, 8)}</small>
      </summary>
      {query.isFetching ? (
        <Loading label="Reading the saved query" />
      ) : query.error ? (
        <ErrorNotice error={query.error} />
      ) : (
        query.data && (
          <>
            {sql && <pre>{sql}</pre>}
            {query.data.parameters && Object.keys(query.data.parameters).length > 0 && (
              <pre className="params">{JSON.stringify(query.data.parameters, null, 2)}</pre>
            )}
            {query.data.result && query.data.result.columns && <DataTable dataset={query.data.result} pageSize={10} />}
          </>
        )
      )}
    </details>
  );
}

/** How a result was calculated: its load, its route and the queries behind it. */
export function Evidence({ result, datasets = [] }: { result: AnalysisResult; datasets?: Dataset[] }) {
  const ids = [
    ...new Set(
      [...result.datasets, ...datasets, ...result.charts.map((c) => c.data)]
        .flatMap((d) => [d.query_id, ...(d.query_ids ?? [])])
        .filter((id): id is string => !!id),
    ),
  ];
  const p = result.provenance;
  if (!ids.length && !p) return null;
  return (
    <details className="evidence">
      <summary>
        <ShieldCheck size={15} />
        How this was calculated
      </summary>
      <div className="evidence-body">
        {p && (
          <p className="small-muted">
            {p.load_label ? `Load: ${p.load_label}` : ""}
            {p.as_of ? ` · As of ${formatDate(p.as_of)}` : ""}
            {p.sample ? " · Sample data" : ""}
          </p>
        )}
        {ids.map((id) => (
          <QueryEvidence key={id} id={id} open={result.route === "exploratory" && ids.length === 1} />
        ))}
      </div>
    </details>
  );
}
