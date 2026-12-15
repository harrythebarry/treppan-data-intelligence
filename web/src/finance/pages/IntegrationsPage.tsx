import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Cable, Check, KeyRound, PencilLine, Play, Plus, RefreshCw, ShieldCheck, Trash2 } from "lucide-react";
import { api, ApiError, jsonPatch, jsonPost, nothing } from "../lib/api";
import {
  connectionListSchema,
  connectionSchema,
  connectionTestSchema,
  connectorCatalogueSchema,
  type Connection,
  type Connector,
  type ContractDataset,
  type Mapping,
} from "../lib/contracts";
import { formatDate } from "../lib/format";
import { useJobs, terminal } from "../lib/jobs";
import { useCanManageSources } from "../lib/access";
import { Button } from "../components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "../components/ui/dialog";
import { EmptyState, ErrorNotice, JobProgress, Loading, PageHeading } from "../components/common";
import { usePageTitle } from "../../data/layout/pageTitle";

const STATUS: Record<string, { text: string; tone: string }> = {
  new: { text: "Not tested", tone: "neutral" },
  ok: { text: "Healthy", tone: "good" },
  attention: { text: "Needs attention", tone: "warn" },
  failed: { text: "Failed", tone: "bad" },
  unreachable: { text: "Unreachable", tone: "bad" },
};
const SCHEDULES: Record<string, string> = { manual: "Manual", hourly: "Every hour", daily: "Daily", weekly: "Weekly, Mondays" };

function StatusChip({ status }: { status: string }) {
  const s = STATUS[status] ?? { text: status, tone: "neutral" };
  return <span className={"count-badge " + s.tone}>{s.text}</span>;
}

function scheduleText(c: Pick<Connection, "schedule" | "schedule_time">) {
  return c.schedule === "daily" || c.schedule === "weekly" ? `${SCHEDULES[c.schedule]} at ${c.schedule_time}` : SCHEDULES[c.schedule] ?? c.schedule;
}

function useCatalogue(enabled = true) {
  return useQuery({
    queryKey: ["integration-catalogue"],
    queryFn: () => api("/integrations/connectors", connectorCatalogueSchema),
    staleTime: 300000,
    enabled,
  });
}

/** Only a person who holds the `sources` part manages connections; everyone else is told so. */
function AdminOnly() {
  return (
    <EmptyState icon={ShieldCheck} title="For the Data Administrator">
      Connections to source systems are managed by the Data Administrator. Ask yours if you need one; the loads they bring in are on Data and
      meaning for everyone.
    </EmptyState>
  );
}

const isForbidden = (e: unknown) => e instanceof ApiError && e.status === 403;

export function IntegrationsPage() {
  usePageTitle("Integrations");
  const admin = useCanManageSources();
  const list = useQuery({
    queryKey: ["connections"],
    queryFn: () => api("/integrations/connections", connectionListSchema),
    enabled: admin,
  });
  const catalogue = useCatalogue(admin);
  const [adding, setAdding] = useState<Connector | null>(null);
  if (!admin || isForbidden(list.error))
    return (
      <div className="page">
        <PageHeading eyebrow="Data" title="Data integrations" />
        <AdminOnly />
      </div>
    );
  const summary = list.data?.summary;
  const connections = list.data?.connections ?? [];
  const groups = catalogue.data?.groups ?? [];
  return (
    <div className="page">
      <PageHeading
        eyebrow="Data"
        title="Data integrations"
        description="Connect the systems that feed the finance store. Extract folders and SFTP drops import for real through the checked pipeline; ERP, banking, property, CRM, hotel, database and API connections are configured, mapped to the extract contract and tested here."
      />
      {catalogue.data && !catalogue.data.secrets_ready && (
        <p className="notice notice-model" role="note">
          INTEGRATION_SECRET_KEY is not set, so passwords and keys cannot be stored. Add it to .env (setup_local.py makes one) and restart the API.
        </p>
      )}
      <div className="integration-stats">
        <div className="stat-card">
          <span>Connections</span>
          <b>{summary?.total ?? "–"}</b>
        </div>
        <div className="stat-card">
          <span>Healthy</span>
          <b>{summary?.healthy ?? "–"}</b>
        </div>
        <div className="stat-card">
          <span>Need attention</span>
          <b className={summary?.attention ? "tone-bad" : undefined}>{summary?.attention ?? "–"}</b>
        </div>
        <div className="stat-card">
          <span>Next scheduled sync</span>
          <b className="stat-small">{summary?.next_run_at ? formatDate(summary.next_run_at, true) : "None scheduled"}</b>
        </div>
      </div>
      <div className="section-title">
        <h2>Connections</h2>
        <span>{connections.length ? `${connections.length} configured` : ""}</span>
      </div>
      <ErrorNotice error={list.error ?? catalogue.error} />
      {list.isPending ? (
        <Loading label="Reading connections" />
      ) : !connections.length ? (
        <EmptyState icon={Cable} title="No connections yet">
          Add one from the catalogue below. To try it now, add an Extract folder pointing at data/input, where the sample loads are.
        </EmptyState>
      ) : (
        <div className="table-scroll">
          <table className="data-table connections-table">
            <thead>
              <tr>
                <th>Connection</th>
                <th>Supplies</th>
                <th>Schedule</th>
                <th>Status</th>
                <th>Last run</th>
              </tr>
            </thead>
            <tbody>
              {connections.map((c) => (
                <tr key={c.id}>
                  <td>
                    <Link to={"/data/admin/integrations/" + c.id}>
                      <b>{c.name}</b>
                    </Link>
                    <small className="cell-sub">
                      {c.connector_name} · {c.vendor}
                    </small>
                  </td>
                  <td>{c.syncs && !c.datasets.length ? "Load folders in the contract" : `${c.datasets.length} dataset${c.datasets.length === 1 ? "" : "s"}`}</td>
                  <td>{c.enabled ? scheduleText(c) : "Paused"}</td>
                  <td>
                    <StatusChip status={c.status} />
                  </td>
                  <td>
                    {c.last_run ? (
                      <>
                        <span className="cell-clamp">{c.last_run.summary}</span>
                        <small className="cell-sub">
                          {c.last_run.kind === "test" ? "Test" : "Sync"} · {formatDate(c.last_run.started_at, true)}
                        </small>
                      </>
                    ) : (
                      <span className="small-muted">Never</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="section-title">
        <h2>Connector catalogue</h2>
        <span>Choose a source system to connect</span>
      </div>
      {groups.map((group) => (
        <section key={group} className="connector-group" aria-label={group}>
          <h3>{group}</h3>
          <div className="template-grid">
            {catalogue.data!.connectors
              .filter((c) => c.group === group)
              .map((c) => (
                <article key={c.id} className="template-card connector-card" aria-label={c.name}>
                  <span className="card-kicker">
                    <span className="card-icon">
                      <Cable size={15} />
                    </span>
                    {c.vendor}
                  </span>
                  <h3>{c.name}</h3>
                  <p>{c.description}</p>
                  <span className={"count-badge " + (c.syncs ? "good" : "neutral")}>{c.syncs ? "Imports for real" : "Configure, map and test"}</span>
                  <div className="template-actions">
                    <Button size="sm" onClick={() => setAdding(c)} aria-label={`Add a ${c.name} connection`}>
                      <Plus /> Add
                    </Button>
                  </div>
                </article>
              ))}
          </div>
        </section>
      ))}
      {adding && <ConnectionForm connector={adding} onClose={() => setAdding(null)} />}
    </div>
  );
}

/** Create or edit a connection. Secrets are sent once and never shown again. */
function ConnectionForm({ connector, connection, onClose }: { connector: Connector; connection?: Connection; onClose: () => void }) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const initial = Object.fromEntries(
    connector.fields
      .filter((f) => !f.secret)
      .map((f) => [f.name, String(connection?.settings[f.name] ?? (connection ? "" : (f.default ?? "")))]),
  );
  const [name, setName] = useState(connection?.name ?? connector.name);
  const [values, setValues] = useState<Record<string, string>>(initial);
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  const [schedule, setSchedule] = useState(connection?.schedule ?? "manual");
  const [at, setAt] = useState(connection?.schedule_time ?? "06:00");
  const [enabled, setEnabled] = useState(connection?.enabled ?? true);
  const [error, setError] = useState<unknown>();
  const [saving, setSaving] = useState(false);
  async function save() {
    setSaving(true);
    setError(undefined);
    const settings = Object.fromEntries(Object.entries(values).filter(([, v]) => v !== ""));
    const given = Object.fromEntries(Object.entries(secrets).filter(([, v]) => v));
    try {
      const body = { name: name.trim(), settings, secrets: given, schedule, schedule_time: at, enabled };
      const saved = connection
        ? await api("/integrations/connections/" + connection.id, connectionSchema, jsonPatch(body))
        : await api("/integrations/connections", connectionSchema, jsonPost({ ...body, connector: connector.id }));
      void client.invalidateQueries({ queryKey: ["connections"] });
      void client.invalidateQueries({ queryKey: ["connection", saved.id] });
      onClose();
      if (!connection) navigate("/data/admin/integrations/" + saved.id);
    } catch (e) {
      setError(e);
    } finally {
      setSaving(false);
    }
  }
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="form-dialog connection-dialog">
        <DialogTitle>
          <Cable size={16} /> {connection ? "Edit" : "Add"} {connector.name}
        </DialogTitle>
        <DialogDescription>{connector.description}</DialogDescription>
        <form
          className="form"
          onSubmit={(e) => {
            e.preventDefault();
            void save();
          }}
        >
          <label>
            Name
            <input value={name} maxLength={80} required onChange={(e) => setName(e.target.value)} />
          </label>
          {connector.fields.map((f) => {
            const stored = connection?.secret_fields.includes(f.name);
            const label = (
              <>
                {f.label}
                {f.required && !stored ? " *" : ""}
                {f.secret && (
                  <small className="secret-note">
                    <KeyRound size={11} /> {stored ? "Stored encrypted. Leave blank to keep it." : "Stored encrypted; never shown again."}
                  </small>
                )}
              </>
            );
            if (f.secret)
              return (
                <label key={f.name}>
                  {label}
                  {f.kind === "textarea" ? (
                    <textarea rows={3} value={secrets[f.name] ?? ""} onChange={(e) => setSecrets({ ...secrets, [f.name]: e.target.value })} autoComplete="off" />
                  ) : (
                    <input
                      type="password"
                      autoComplete="new-password"
                      value={secrets[f.name] ?? ""}
                      placeholder={stored ? "••••••••" : undefined}
                      onChange={(e) => setSecrets({ ...secrets, [f.name]: e.target.value })}
                    />
                  )}
                  {f.help && <small className="field-help">{f.help}</small>}
                </label>
              );
            return (
              <label key={f.name}>
                {label}
                {f.kind === "select" ? (
                  <select value={values[f.name] ?? ""} onChange={(e) => setValues({ ...values, [f.name]: e.target.value })}>
                    {f.options?.map((o) => (
                      <option key={o} value={o}>
                        {o}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    type={f.kind === "number" ? "number" : f.kind === "url" ? "url" : "text"}
                    value={values[f.name] ?? ""}
                    placeholder={f.placeholder ?? undefined}
                    onChange={(e) => setValues({ ...values, [f.name]: e.target.value })}
                  />
                )}
                {f.help && <small className="field-help">{f.help}</small>}
              </label>
            );
          })}
          <div className="editor-scope">
            <label>
              Schedule
              <select value={schedule} onChange={(e) => setSchedule(e.target.value)}>
                {Object.entries(SCHEDULES).map(([value, text]) => (
                  <option key={value} value={value}>
                    {text}
                  </option>
                ))}
              </select>
            </label>
            {(schedule === "daily" || schedule === "weekly") && (
              <label>
                At (Dubai time)
                <input type="time" value={at} onChange={(e) => setAt(e.target.value)} />
              </label>
            )}
            <label className="checkbox-label">
              <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} /> Enabled
            </label>
          </div>
          {!connector.syncs && schedule !== "manual" && (
            <p className="small-muted">The schedule is kept; syncs start once this connector can sync from the server.</p>
          )}
          <ErrorNotice error={error} />
          <div className="form-actions">
            <Button type="button" variant="ghost" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={saving || !name.trim()}>
              {saving ? "Saving…" : connection ? "Save" : "Add connection"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** Which contract datasets a connection supplies, from what, and how its columns map. */
function MappingEditor({ connection, connector, contract }: { connection: Connection; connector: Connector; contract: ContractDataset[] }) {
  const client = useQueryClient();
  const [rows, setRows] = useState<Record<string, Mapping>>(() => Object.fromEntries(connection.datasets.map((d) => [d.dataset, d])));
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState<unknown>();
  const [saved, setSaved] = useState(false);
  const fileBased = connector.transport === "folder" || (connector.transport === "sftp" && !connector.statements);
  if (fileBased)
    return (
      <p className="small-muted">
        Load folders follow the extract contract as they are: a load.yaml with its as-of date and one CSV file per dataset ({contract.length} datasets),
        with the columns listed on Data and meaning. Nothing to map.
      </p>
    );
  const toggle = (name: string) => {
    const next = { ...rows };
    if (next[name]) delete next[name];
    else next[name] = { dataset: name, source: connector.suggested[name] ?? "", columns: {} };
    setRows(next);
    setSaved(false);
  };
  async function save() {
    setError(undefined);
    try {
      await api(
        "/integrations/connections/" + connection.id,
        nothing,
        jsonPatch({ datasets: Object.values(rows).map((r) => ({ dataset: r.dataset, source: r.source || null, columns: r.columns })) }),
      );
      setSaved(true);
      void client.invalidateQueries({ queryKey: ["connection", connection.id] });
      void client.invalidateQueries({ queryKey: ["connections"] });
    } catch (e) {
      setError(e);
    }
  }
  return (
    <div className="mapping">
      <p className="small-muted">
        Tick what this system supplies and name its source table, view or endpoint. Suggested sources are starting points to confirm with the system's
        owner. Map columns where the source names differ from the contract.
      </p>
      <div className="table-scroll">
        <table className="data-table mapping-table">
          <thead>
            <tr>
              <th>Supplies</th>
              <th>Dataset</th>
              <th>Source</th>
              <th>Columns</th>
            </tr>
          </thead>
          <tbody>
            {contract.map((d) => {
              const row = rows[d.name];
              const mapped = row ? Object.keys(row.columns).length : 0;
              return [
                <tr key={d.name}>
                  <td>
                    <input type="checkbox" aria-label={`Supplies ${d.label}`} checked={!!row} onChange={() => toggle(d.name)} />
                  </td>
                  <td>
                    <b>{d.label}</b>
                    <small className="cell-sub">{d.name}.csv</small>
                  </td>
                  <td>
                    <input
                      aria-label={`Source for ${d.label}`}
                      disabled={!row}
                      value={row?.source ?? ""}
                      placeholder={connector.suggested[d.name] ?? "Table, view or endpoint"}
                      onChange={(e) => {
                        setRows({ ...rows, [d.name]: { ...row!, source: e.target.value } });
                        setSaved(false);
                      }}
                    />
                  </td>
                  <td>
                    <button type="button" className="link-button" disabled={!row} onClick={() => setOpen(open === d.name ? null : d.name)}>
                      {mapped ? `${mapped} of ${d.columns.length} mapped` : "As the contract"}
                    </button>
                  </td>
                </tr>,
                open === d.name && row ? (
                  <tr key={d.name + "-columns"} className="mapping-columns">
                    <td />
                    <td colSpan={3}>
                      <div className="column-grid">
                        {d.columns.map((column) => (
                          <label key={column}>
                            <code>{column}</code>
                            <input
                              value={row.columns[column] ?? ""}
                              placeholder="same name"
                              onChange={(e) => {
                                const columns = { ...row.columns, [column]: e.target.value };
                                if (!e.target.value) delete columns[column];
                                setRows({ ...rows, [d.name]: { ...row, columns } });
                                setSaved(false);
                              }}
                            />
                          </label>
                        ))}
                      </div>
                    </td>
                  </tr>
                ) : null,
              ];
            })}
          </tbody>
        </table>
      </div>
      <ErrorNotice error={error} />
      <div className="form-actions">
        {saved && (
          <span className="tone-good saved-note">
            <Check size={13} /> Mapping saved
          </span>
        )}
        <Button size="sm" onClick={() => void save()}>
          Save mapping
        </Button>
      </div>
    </div>
  );
}

export function ConnectionPage() {
  usePageTitle("Integrations");
  const { connectionId = "" } = useParams();
  const admin = useCanManageSources();
  const navigate = useNavigate();
  const client = useQueryClient();
  const { submit, jobs } = useJobs();
  const catalogue = useCatalogue(admin);
  const connection = useQuery({
    queryKey: ["connection", connectionId],
    queryFn: () => api("/integrations/connections/" + connectionId, connectionSchema),
    enabled: admin,
  });
  const [editing, setEditing] = useState(false);
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState<{ status: string; summary: string } | null>(null);
  const [error, setError] = useState<unknown>();
  const scope = "sync:" + connectionId;
  const syncing = !!jobs[scope] && !terminal(jobs[scope].job?.status);
  if (!admin || isForbidden(connection.error))
    return (
      <div className="page">
        <PageHeading eyebrow="Data" title="Data integrations" />
        <AdminOnly />
      </div>
    );
  const c = connection.data;
  const connector = catalogue.data?.connectors.find((x) => x.id === c?.connector);
  function refresh() {
    void client.invalidateQueries({ queryKey: ["connection", connectionId] });
    void client.invalidateQueries({ queryKey: ["connections"] });
  }
  async function test() {
    setTesting(true);
    setError(undefined);
    try {
      setResult(await api(`/integrations/connections/${connectionId}/test`, connectionTestSchema, jsonPost({})));
      refresh();
    } catch (e) {
      setError(e);
    } finally {
      setTesting(false);
    }
  }
  async function sync() {
    setError(undefined);
    try {
      await submit(`/integrations/connections/${connectionId}/sync`, {}, scope);
    } catch (e) {
      setError(e);
    }
  }
  async function remove() {
    if (!c || !window.confirm(`Delete the connection “${c.name}” and its run history? Loads it imported stay.`)) return;
    try {
      await api("/integrations/connections/" + connectionId, nothing, { method: "DELETE" });
      void client.invalidateQueries({ queryKey: ["connections"] });
      navigate("/data/admin/integrations");
    } catch (e) {
      setError(e);
    }
  }
  return (
    <div className="page">
      <Link to="/data/admin/integrations" className="link-button">
        <ArrowLeft size={14} /> Data integrations
      </Link>
      {connection.isPending ? (
        <Loading label="Reading the connection" />
      ) : !c ? (
        <ErrorNotice error={connection.error} />
      ) : (
        <>
          <PageHeading
            eyebrow={`${c.connector_name ?? c.connector} · ${c.vendor ?? ""}`}
            title={c.name}
            actions={
              <>
                <Button size="sm" variant="outline" onClick={() => void test()} disabled={testing}>
                  <RefreshCw className={testing ? "spin" : undefined} /> {testing ? "Testing…" : "Test connection"}
                </Button>
                {c.syncs && (
                  <Button size="sm" onClick={() => void sync()} disabled={syncing || !c.enabled}>
                    <Play /> {syncing ? "Syncing…" : "Sync now"}
                  </Button>
                )}
                <Button size="sm" variant="ghost" onClick={() => setEditing(true)} disabled={!connector}>
                  <PencilLine /> Edit
                </Button>
                <Button size="icon-sm" variant="ghost" aria-label="Delete connection" onClick={() => void remove()}>
                  <Trash2 />
                </Button>
              </>
            }
          />
          <div className="connection-status">
            <StatusChip status={result?.status ?? c.status} />
            <span>{result?.summary ?? c.status_detail ?? "Not tested yet. Test the connection before its first sync."}</span>
          </div>
          <JobProgress scope={scope} onComplete={refresh} />
          <ErrorNotice error={error} />
          <div className="connection-grid">
            <section className="panel" aria-label="Settings">
              <h2>Settings</h2>
              <dl className="settings-list">
                {connector?.fields.map((f) => (
                  <div key={f.name}>
                    <dt>{f.label}</dt>
                    <dd>
                      {f.secret ? (
                        c.secret_fields.includes(f.name) ? (
                          <span className="secret-note">
                            <KeyRound size={12} /> Stored, encrypted
                          </span>
                        ) : (
                          <span className="small-muted">Not set</span>
                        )
                      ) : (
                        String(c.settings[f.name] ?? "") || <span className="small-muted">Not set</span>
                      )}
                    </dd>
                  </div>
                ))}
                <div>
                  <dt>Schedule</dt>
                  <dd>
                    {c.enabled ? scheduleText(c) : "Paused"}
                    {c.next_run_at && c.enabled && <small className="cell-sub">Next: {formatDate(c.next_run_at, true)}</small>}
                  </dd>
                </div>
              </dl>
              {!c.syncs && (
                <p className="small-muted">
                  Syncs from {c.connector_name} need network access from this server and a mapping its owner has signed off. Test and map it here; the
                  extract runs once both are in place.
                </p>
              )}
            </section>
            <section className="panel" aria-label="Mapping to the extract contract">
              <h2>Mapping to the extract contract</h2>
              {connector && catalogue.data && <MappingEditor key={c.id} connection={c} connector={connector} contract={catalogue.data.contract} />}
            </section>
          </div>
          <div className="section-title">
            <h2>Runs</h2>
            <span>Tests and syncs, newest first</span>
          </div>
          {!c.runs?.length ? (
            <p className="small-muted">No run yet.</p>
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Started</th>
                    <th>Run</th>
                    <th>Outcome</th>
                    <th>Summary</th>
                    <th>Loads</th>
                  </tr>
                </thead>
                <tbody>
                  {c.runs.map((r) => (
                    <tr key={r.id}>
                      <td>{formatDate(r.started_at, true)}</td>
                      <td>
                        {r.kind === "test" ? "Test" : "Sync"}
                        <small className="cell-sub">{r.trigger === "schedule" ? "On schedule" : `By ${r.started_by.replace("_", " ")}`}</small>
                      </td>
                      <td>
                        <span className={"count-badge " + (r.status === "succeeded" ? "good" : r.status === "failed" ? "bad" : "neutral")}>
                          {r.status === "succeeded" ? "Succeeded" : r.status === "failed" ? "Failed" : "Running"}
                        </span>
                      </td>
                      <td className="cell-wrap">{r.summary}</td>
                      <td>{r.batch_ids.length || "–"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {editing && connector && <ConnectionForm connector={connector} connection={c} onClose={() => setEditing(false)} />}
        </>
      )}
    </div>
  );
}
