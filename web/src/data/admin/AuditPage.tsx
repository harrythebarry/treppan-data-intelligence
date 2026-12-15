import { Download } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { Button } from '../common/Button';
import { useToast } from '../common/toast';
import { EmptyState } from '../common/EmptyState';
import { SelectField, TextField } from '../common/Field';
import { useRepos } from '../context';
import { LoadError } from '../evidence/LoadError';
import { whenLabel } from '../evidence/labels';
import { usePageTitle } from '../layout/pageTitle';
import { download, useDataResource, usePeople } from '../useData';
import { actionLabel, csvCell, describeAccessChange } from './access';
import { AdminPanel } from './AdminPanel';

const PAGE = 50;
const EXPORT_LIMIT = 100_000;

/**
 * Change log and audit: every create, change, delete, restore, verdict, decision, override and access change, with
 * who, when, what and why. Filter by person, by kind of object and by words; export what is shown as CSV.
 */
export function AuditPage() {
  usePageTitle('Change log and audit');
  const { access } = useRepos();
  const toast = useToast();
  const { people, nameOf } = usePeople();
  const [actor, setActor] = useState('');
  const [type, setType] = useState('');
  const [q, setQ] = useState('');
  /* The search runs on the server over the whole log, not over the page already loaded; typed words settle first. */
  const [needle, setNeedle] = useState('');
  useEffect(() => {
    const t = setTimeout(() => setNeedle(q.trim()), 250);
    return () => clearTimeout(t);
  }, [q]);
  const [limit, setLimit] = useState(PAGE);
  const filter = { ...(actor ? { actor } : {}), ...(type ? { objectType: type } : {}), ...(needle ? { q: needle } : {}) };
  const roles = useDataResource('access:roles', () => access.roles());
  const log = useDataResource(`access:audit:${actor}:${type}:${needle}:${limit}`, () => access.audit({ ...filter, limit }));
  const all = useDataResource('access:audit:types', () => access.audit({ limit: 500 }));
  const types = useMemo(() => [...new Set((all.data?.items ?? []).map((e) => e.object.type))].sort(), [all.data]);
  const describe = (e: NonNullable<typeof log.data>['items'][number]) => (e.object.type === 'role' ? describeAccessChange(e, roles.data ?? []) : `${actionLabel(e.action)} · ${e.object.type.replace(/_/g, ' ')} ${e.object.id}`);
  const rows = log.data?.items ?? [];

  /* Export everything that matches the filters, not only the entries loaded on screen. */
  const exportCsv = async () => {
    try {
      const all = await access.audit({ ...filter, limit: EXPORT_LIMIT });
      const head = ['when', 'who', 'action', 'object type', 'object id', 'what', 'reason', 'scope', 'load'];
      const lines = all.items.map((e) => [e.at, nameOf(e.actor), e.action, e.object.type, e.object.id, describe(e), e.reason ?? '', e.scope, e.load ?? ''].map(csvCell).join(','));
      download(`data-audit-${new Date().toISOString().slice(0, 10)}.csv`, 'text/csv', [head.join(','), ...lines].join('\n'));
    } catch (e) {
      toast.error(e);
    }
  };

  return (
    <>
      <AdminPanel current="audit" />
      <main className="di-main" id="di-main">
        <div className="di-page">
          <div className="di-row center">
            <h1 className="di-grow">Change log and audit</h1>
            <Button icon={<Download size={14} aria-hidden="true" />} onClick={() => void exportCsv()} disabled={!rows.length}>
              Export CSV
            </Button>
          </div>
          <p className="di-muted">Every change in Data Intelligence, with who, when and why. Audit entries are records: they are never deleted.</p>
          <div className="di-grid di-g-3">
            <SelectField label="Who" value={actor} onChange={(e) => setActor(e.target.value)} options={[{ value: '', label: 'Anyone' }, ...people.map((p) => ({ value: p.id, label: p.name }))]} />
            <SelectField label="Kind of object" value={type} onChange={(e) => setType(e.target.value)} options={[{ value: '', label: 'Any' }, ...types.map((t) => ({ value: t, label: t.replace(/_/g, ' ') }))]} />
            <TextField label="Search" type="search" value={q} placeholder="Action, object or reason" onChange={(e) => setQ(e.target.value)} />
          </div>
          <section className="di-card">
            {log.error ? (
              <div className="di-ev-qpad">
                <LoadError error={log.error} onRetry={() => void log.reload()} what="The audit" />
              </div>
            ) : !log.data ? (
              <div className="di-skel" style={{ height: 200, margin: 12 }} aria-hidden="true" />
            ) : rows.length ? (
              <div className="di-tw">
                <table className="di-table">
                  <caption className="di-sr">Audit entries, newest first</caption>
                  <thead>
                    <tr>
                      <th scope="col">When</th>
                      <th scope="col">Who</th>
                      <th scope="col">What</th>
                      <th scope="col">Reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((e) => (
                      <tr key={e.id}>
                        <td className="di-muted" style={{ whiteSpace: 'nowrap' }}>
                          {whenLabel(e.at)}
                        </td>
                        <td>{nameOf(e.actor)}</td>
                        <td>
                          {describe(e)}
                          <div className="di-small di-muted">
                            {e.action} · scope {e.scope}
                          </div>
                        </td>
                        <td>{e.reason ? `“${e.reason}”` : <span className="di-muted">–</span>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState title="No entries match">Change the filters, or clear the search.</EmptyState>
            )}
          </section>
          {log.data && log.data.items.length >= limit ? (
            <Button onClick={() => setLimit((l) => l + PAGE)} style={{ alignSelf: 'center' }}>
              Show more
            </Button>
          ) : null}
        </div>
      </main>
    </>
  );
}
