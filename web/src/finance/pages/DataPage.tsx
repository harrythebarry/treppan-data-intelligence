import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Database, PlugZap, Search } from "lucide-react";
import { api, jsonPost, nothing } from "../lib/api";
import { loadsSchema } from "../lib/contracts";
import { useCatalog } from "../lib/catalog";
import { formatDate, formatNumber } from "../lib/format";
import { useWorkspace } from "../lib/workspace";
import { Button } from "../components/ui/button";
import { ErrorNotice, Loading, PageHeading } from "../components/common";
import { ControlsPanel, WatchPanel } from "../components/DataPanels";
import { SignoffChip } from "../components/SignoffChip";
import { useActions } from "../components/actionsContext";
import { usePageTitle } from "../../data/layout/pageTitle";

function Loads() {
  const client = useQueryClient();
  const loads = useQuery({ queryKey: ["loads"], queryFn: () => api("/loads", loadsSchema) });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<unknown>();
  async function activate(id: string) {
    setBusy(id);
    setError(undefined);
    try {
      await api(`/loads/${id}/activate`, nothing, jsonPost({}));
      await client.invalidateQueries();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  }
  return (
    <section className="panel anchor-target" id="loads" aria-labelledby="loads-title">
      <header className="panel-head">
        <div>
          <h2 id="loads-title">
            <Database size={17} /> Loads
          </h2>
          <p>
            Each load is a full copy of the extracts, checked and published as a whole. “Make current” stands in for the
            next scheduled load arriving: every figure, pin and task is read again from it.
          </p>
        </div>
      </header>
      <ErrorNotice error={error} />
      {loads.isPending ? (
        <Loading label="Reading loads" />
      ) : loads.error ? (
        <ErrorNotice error={loads.error} />
      ) : (
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Loads">
          <table className="loads-table">
            <thead>
              <tr>
                <th scope="col">Load</th>
                <th scope="col">As of</th>
                <th scope="col" className="numeric">Ledger lines</th>
                <th scope="col">Checks</th>
                <th scope="col" className="numeric">Watch items</th>
                <th scope="col">Loaded</th>
                <th scope="col" />
              </tr>
            </thead>
            <tbody>
              {[...(loads.data?.loads ?? [])].reverse().map((l) => {
                const detail = Object.entries(l.rows)
                  .map(([k, v]) => `${k.replaceAll("_", " ")}: ${formatNumber(v)}`)
                  .join("\n");
                return (
                  <tr key={l.publication_id}>
                    <td>
                      <b>
                        {l.label}
                        {l.active && <span className="active-badge">Current</span>}
                      </b>
                      {l.sample && <small>Sample ledger</small>}
                    </td>
                    <td>{formatDate(l.as_of)}</td>
                    <td className="numeric" title={detail}>
                      {formatNumber(l.rows.gl_entries ?? null)}
                      {detail && <small>{Object.keys(l.rows).length} extract files</small>}
                    </td>
                    <td>
                      {l.controls_total ? (
                        <span className={"status " + (l.controls_passed === l.controls_total ? "good" : "bad")}>
                          {l.controls_passed} of {l.controls_total} passed
                        </span>
                      ) : (
                        "–"
                      )}
                    </td>
                    <td className="numeric">{l.watch_items ?? "–"}</td>
                    <td>{formatDate(l.loaded_at, true)}</td>
                    <td className="numeric">
                      {!l.active && (
                        <Button variant="outline" size="sm" disabled={!!busy} onClick={() => void activate(l.publication_id)}>
                          {busy === l.publication_id ? "Switching…" : "Make current"}
                        </Button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function Catalogue() {
  const catalog = useCatalog();
  const actions = useActions();
  const [search, setSearch] = useState("");
  const term = search.trim().toLowerCase();
  const measures = (catalog.data?.measures ?? []).filter(
    (m) =>
      !term ||
      [m.label, m.id, m.definition, m.owner, m.formula].some((v) => (v ?? "").toLowerCase().includes(term)),
  );
  return (
    <section className="panel anchor-target" id="catalogue" aria-labelledby="catalogue-title">
      <header className="panel-head">
        <div>
          <h2 id="catalogue-title">KPI catalogue</h2>
          <p>
            Every figure on every screen is one of these definitions, compiled to SQL by the server. Definitions are
            proposals for the finance team to correct; none is certified yet.
          </p>
        </div>
        {catalog.data && <span className="count-badge neutral">{catalog.data.measures.length} KPIs</span>}
      </header>
      <label className="catalogue-search">
        <span className="sr-only">Search the catalogue</span>
        <div className="field-row">
          <Search size={15} aria-hidden="true" />
          <input type="search" placeholder="Search KPIs, owners, formulas…" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
      </label>
      {catalog.isPending ? (
        <Loading label="Reading the catalogue" />
      ) : catalog.error ? (
        <ErrorNotice error={catalog.error} />
      ) : (
        <div className="table-scroll" tabIndex={0} role="region" aria-label="KPI catalogue">
          <table className="catalogue-table">
            <thead>
              <tr>
                <th scope="col">KPI and definition</th>
                <th scope="col">Kind · unit</th>
                <th scope="col">Owner</th>
                <th scope="col">Sign-off</th>
                <th scope="col" />
              </tr>
            </thead>
            <tbody>
              {measures.map((m) => (
                <tr key={m.id}>
                  <td>
                    <details className="kpi-detail">
                      <summary>
                        <b>{m.label}</b> <code>{m.id}</code>
                        {m.definition && <small>{m.definition}</small>}
                      </summary>
                      <dl className="facts">
                        {m.formula && (
                          <div>
                            <dt>Formula</dt>
                            <dd>{m.formula}</dd>
                          </div>
                        )}
                        {m.reconciles_to && (
                          <div>
                            <dt>Reconciles to</dt>
                            <dd>{m.reconciles_to}</dd>
                          </div>
                        )}
                        <div>
                          <dt>Source</dt>
                          <dd>
                            {m.view_label}
                            {m.grain ? ` · ${m.grain}` : ""}
                          </dd>
                        </div>
                        <div>
                          <dt>Dimensions</dt>
                          <dd>{m.dimensions.map((d) => d.label).join(", ") || "–"}</dd>
                        </div>
                        {m.drill_path.length > 0 && (
                          <div>
                            <dt>Drill path</dt>
                            <dd>{m.drill_path.map((id) => m.dimensions.find((d) => d.id === id)?.label ?? id).join(" › ")}</dd>
                          </div>
                        )}
                      </dl>
                    </details>
                  </td>
                  <td className="nowrap">
                    {m.kind ?? "–"} · {m.unit ?? "–"}
                  </td>
                  <td>{m.owner ?? "–"}</td>
                  <td>
                    <SignoffChip signoff={m.signoff} />
                  </td>
                  <td className="numeric">
                    <Button variant="outline" size="sm" onClick={() => actions.source({ measure: m.id, label: m.label, drillPath: m.drill_path })}>
                      View source
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!measures.length && <p className="table-caption">No KPI matches “{search}”.</p>}
        </div>
      )}
    </section>
  );
}

export function DataPage() {
  usePageTitle("Data and meaning");
  const { ready, status } = useWorkspace();
  const location = useLocation();
  const catalog = useCatalog();
  useEffect(() => {
    if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView({ block: "start" });
  }, [location.hash, catalog.isSuccess]);
  const configured = !!(ready?.chat_configured);
  return (
    <div className="page data-grid">
      <PageHeading
        eyebrow="Data and meaning"
        title="Where the figures come from"
        description="The loads, the KPI definitions, the reconciliation checks on this load, and what Watch noticed. Read only."
      >
        <nav className="section-nav" aria-label="Sections">
          <a href="#loads">Loads</a>
          <a href="#catalogue">KPI catalogue</a>
          <a href="#controls">Reconciliation</a>
          <a href="#watch">Watch</a>
        </nav>
      </PageHeading>
      <div className="model-line panel" role="status">
        {configured ? <CheckCircle2 size={16} className="tone-good" /> : <PlugZap size={16} className="tone-warn" />}
        <b>{configured ? "Model endpoint:" : "No model is configured"}</b>
        {configured && <code>{ready?.model_endpoint ?? "unknown"}</code>}
        <span className="small-muted">
          {configured
            ? "Ask, dashboards from a prompt, the brief and explanations are available."
            : "The finance views, sources, tasks and rooms work without one, and Ask answers questions about one figure. Lists and comparisons in Ask, the written brief and explanations need one."}
        </span>
        {status?.sample && <span className="chip">Sample ledger · {String(status.source ?? "generated")}</span>}
      </div>
      <Loads />
      <Catalogue />
      <div id="controls" className="anchor-target">
        <ControlsPanel />
      </div>
      <div id="watch" className="anchor-target">
        <WatchPanel />
      </div>
    </div>
  );
}
