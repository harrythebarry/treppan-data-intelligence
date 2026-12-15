/* oxlint-disable react/only-export-components -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CircleX, Eye, ShieldCheck } from "lucide-react";
import { api, jsonPost, nothing } from "../lib/api";
import { controlsSchema, watchSchema } from "../lib/contracts";
import { useCatalog } from "../lib/catalog";
import { formatDate, formatMoneyFull } from "../lib/format";
import { Button } from "./ui/button";
import { ErrorNotice, Loading } from "./common";

export function useControls() {
  return useQuery({ queryKey: ["controls"], queryFn: () => api("/controls", controlsSchema) });
}
export function useWatch() {
  return useQuery({ queryKey: ["watch"], queryFn: () => api("/watch", watchSchema) });
}

function MeasureNames({ ids }: { ids: string[] }) {
  const catalog = useCatalog();
  if (!ids.length) return <span className="small-muted">No KPI affected</span>;
  const names = ids.map((id) => catalog.data?.measures.find((m) => m.id === id)?.label ?? id);
  return (
    <span className="kpi-list">
      {names.map((n) => (
        <span className="chip quiet" key={n}>
          {n}
        </span>
      ))}
    </span>
  );
}

export function ControlsPanel() {
  const controls = useControls();
  const d = controls.data;
  return (
    <section className="panel" aria-labelledby="controls-title">
      <header className="panel-head">
        <div>
          <h2 id="controls-title">
            <ShieldCheck size={17} /> Reconciliation checks
          </h2>
          <p>
            Each load is checked against the source system's own reports. Tolerance is zero; a failed check puts its KPIs
            under review until it passes.{d?.as_of ? ` As of ${formatDate(d.as_of)}.` : ""}
          </p>
        </div>
        {d && (
          <span className={"count-badge " + (d.passed === d.total ? "good" : "bad")}>
            {d.passed} of {d.total} passed
          </span>
        )}
      </header>
      {controls.isPending ? (
        <Loading label="Reading the checks" />
      ) : controls.error ? (
        <ErrorNotice error={controls.error} />
      ) : (
        d && (
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Reconciliation checks">
            <table className="controls-table">
              <thead>
                <tr>
                  <th scope="col">Check</th>
                  <th scope="col" className="numeric">Expected (AED)</th>
                  <th scope="col" className="numeric">Actual (AED)</th>
                  <th scope="col" className="numeric">Difference (AED)</th>
                  <th scope="col">Result</th>
                </tr>
              </thead>
              <tbody>
                {d.controls.map((c) => (
                  <tr key={c.control_id} className={c.status === "pass" ? "" : "row-fail"}>
                    <td>
                      <b>{c.label}</b>
                      {c.closed && <small>Amounts are outside your data access</small>}
                      {c.source_report && <small>{c.source_report}</small>}
                    </td>
                    <td className="numeric">{c.closed ? <span className="small-muted">Hidden</span> : formatMoneyFull(c.expected_aed)}</td>
                    <td className="numeric">{c.closed ? <span className="small-muted">Hidden</span> : formatMoneyFull(c.actual_aed)}</td>
                    <td className={"numeric" + (Number(c.difference_aed) !== 0 ? " negative" : "")}>
                      {c.closed ? <span className="small-muted">Hidden</span> : formatMoneyFull(c.difference_aed)}
                    </td>
                    <td>
                      {c.status === "pass" ? (
                        <span className="status good">
                          <CheckCircle2 size={14} /> Pass
                        </span>
                      ) : (
                        <span className="status bad">
                          <CircleX size={14} /> Fail
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      )}
    </section>
  );
}

const KIND: Record<string, string> = {
  new_column: "New column",
  removed_column: "Column removed",
  new_value: "New value",
  unmapped_account: "Unmapped account",
  missing_rate: "Missing rate",
};

export function WatchPanel() {
  const watch = useWatch();
  const client = useQueryClient();
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState<string | number | null>(null);
  async function explain(id: string | number) {
    setBusy(id);
    setError(undefined);
    try {
      await api(`/watch/${id}/explain`, nothing, jsonPost({}));
      await client.invalidateQueries();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  }
  const d = watch.data;
  return (
    <section className="panel" aria-labelledby="watch-title">
      <header className="panel-head">
        <div>
          <h2 id="watch-title">
            <Eye size={17} /> Watch
          </h2>
          <p>What changed in the extracts since the last load. Affected KPIs stay under review until the item is explained.</p>
        </div>
        {d && <span className={"count-badge " + (d.open ? "warn" : "good")}>{d.open ? `${d.open} open` : "Nothing open"}</span>}
      </header>
      <ErrorNotice error={error} />
      {watch.isPending ? (
        <Loading label="Reading Watch" />
      ) : watch.error ? (
        <ErrorNotice error={watch.error} />
      ) : d && !d.items.length ? (
        <p className="small-muted">Nothing has changed in the extracts since the last load.</p>
      ) : (
        <ul className="watch-list">
          {d?.items.map((item) => (
            <li key={item.id} className={item.status === "open" ? "open" : "explained"}>
              <div className="watch-main">
                <div className="watch-title">
                  <span className="chip kind">{KIND[item.kind] ?? item.kind.replaceAll("_", " ")}</span>
                  <code>{item.subject}</code>
                </div>
                <p>{item.detail}</p>
                <MeasureNames ids={item.measures} />
              </div>
              {item.status === "open" ? (
                <Button variant="outline" size="sm" onClick={() => void explain(item.id)} disabled={busy === item.id}>
                  Mark as explained
                </Button>
              ) : (
                <span className="status good">
                  <CheckCircle2 size={14} /> Explained
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
