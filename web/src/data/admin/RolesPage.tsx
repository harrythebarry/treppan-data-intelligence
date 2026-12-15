import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { DOMAINS } from '../../features/data/types';
import { Button } from '../common/Button';
import { TextField } from '../common/Field';
import { Tag } from '../common/Tag';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { LoadError } from '../evidence/LoadError';
import { whenLabel } from '../evidence/labels';
import { usePageTitle } from '../layout/pageTitle';
import { dataPaths } from '../paths';
import { useDataResource, usePeople } from '../useData';
import { changesByRole, cycleCell, describeAccessChange, describePending, DOMAIN_NAME, EMPTY_PENDING, LEVEL, LEVEL_ORDER, levelShown, pendingCount, SCOPE_NAME, setControl, setPart, withoutRole, type Pending } from './access';
import { AddRole } from './AddRole';
import { AdminPanel } from './AdminPanel';
import { RolePanel } from './RolePanel';

/**
 * Roles and access: the matrix of roles × data domains (select a cell to move its level on), a role's parts and finance
 * controls beside it, and a pending-changes bar: every change needs a reason, is saved or discarded together, applies on
 * the next request and goes in the change log below.
 */
export function RolesPage() {
  usePageTitle('Roles and access');
  const { access } = useRepos();
  const toast = useToast();
  const { nameOf } = usePeople();
  const roles = useDataResource('access:roles', () => access.roles());
  const personas = useDataResource('access:personas', () => access.personas());
  const log = useDataResource('access:audit:role', () => access.audit({ objectType: 'role', limit: 20 }));
  const [pending, setPending] = useState<Pending>(EMPTY_PENDING);
  const [selected, setSelected] = useState<string | null>(null);
  const [reason, setReason] = useState('');
  const [reasonError, setReasonError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const list = roles.data ?? [];
  const role = list.find((r) => r.id === selected) ?? list[0];
  const n = pendingCount(pending);

  /* Unsaved changes are not lost to a reload or a closed tab without the browser asking first. */
  useEffect(() => {
    if (!n) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [n]);

  const save = async () => {
    if (!reason.trim()) {
      setReasonError('Every change needs a reason.');
      return;
    }
    setBusy(true);
    let left = pending;
    try {
      for (const { role: id, change } of changesByRole(pending)) {
        await access.updateGrants(id, change, reason.trim());
        left = withoutRole(left, id);
      }
      toast.show(`Saved ${n === 1 ? 'one change' : `${n} changes`}. It applies on the next request`);
      setReason('');
    } catch (e) {
      toast.error(e);
    } finally {
      setPending(left);
      setBusy(false);
    }
  };

  return (
    <>
      <AdminPanel current="roles" />
      <main className="di-main" id="di-main">
        <div className="di-page">
          <h1>Roles and access</h1>
          <p className="di-muted">
            Roles come from People &amp; access. Here you set what each role may see and do in Data Intelligence. A grant never reaches past the role’s own company or department. Select a cell to change its level.
          </p>
          <div className="di-row center tight di-small di-muted" aria-label="Levels">
            Levels:
            {LEVEL_ORDER.slice()
              .reverse()
              .map((l) => (
                <Tag key={l} tone={LEVEL[l].tone}>
                  {LEVEL[l].label}
                </Tag>
              ))}
            · Tracked only: just the figure on a task the person owns, raised or watches
          </div>

          {n ? (
            <section className="di-ad-pending" aria-label="Unsaved changes" role="region">
              <div className="di-grow di-stack" style={{ gap: 2 }}>
                <b>{n === 1 ? '1 unsaved change' : `${n} unsaved changes`}</b>
                <ul className="di-small di-muted">
                  {describePending(pending, list).map((d) => (
                    <li key={d}>{d}</li>
                  ))}
                </ul>
                <span className="di-note">Every change needs a reason. It applies on the next request and goes in the change log.</span>
              </div>
              <form
                className="di-row tight di-ad-pending-f"
                onSubmit={(e) => {
                  e.preventDefault();
                  void save();
                }}
              >
                <TextField
                  label="Reason"
                  value={reason}
                  error={reasonError}
                  placeholder="For example: board pack needs the payables run"
                  onChange={(e) => {
                    setReason(e.target.value);
                    setReasonError(null);
                  }}
                />
                <Button type="submit" variant="primary" disabled={busy}>
                  Save
                </Button>
                <Button
                  onClick={() => {
                    setPending(EMPTY_PENDING);
                    setReasonError(null);
                  }}
                  disabled={busy}
                >
                  Discard
                </Button>
              </form>
            </section>
          ) : null}

          {roles.error ? (
            <div className="di-card pad">
              <LoadError error={roles.error} onRetry={() => void roles.reload()} what="Roles" />
            </div>
          ) : !roles.data ? (
            <div className="di-skel" style={{ height: 280 }} aria-hidden="true" />
          ) : (
            <div className="di-row di-ad-split">
              <section className="di-card di-tw di-ad-matrix" aria-label="Roles and data domains">
                <table className="di-table">
                  <caption className="di-sr">Each role’s level on each data domain. Select a cell to change it.</caption>
                  <thead>
                    <tr>
                      <th scope="col">Role</th>
                      {DOMAINS.map((d) => (
                        <th scope="col" key={d}>
                          {DOMAIN_NAME[d]}
                        </th>
                      ))}
                      <th scope="col">Scope</th>
                    </tr>
                  </thead>
                  <tbody>
                    {list.map((r) => (
                      <tr key={r.id} className={r.id === role?.id ? 'sel' : undefined}>
                        <th scope="row">
                          <button type="button" className="di-ad-rolebtn" aria-pressed={r.id === role?.id} onClick={() => setSelected(r.id)}>
                            <b>{r.name}</b>
                            <span className="di-small di-muted">{r.people.map(nameOf).join(', ') || 'Nobody yet'}</span>
                          </button>
                        </th>
                        {DOMAINS.map((d) => {
                          const lv = levelShown(pending, r, d);
                          const changed = pending.levels[r.id]?.[d] !== undefined;
                          return (
                            <td key={d} className={`di-ad-cell${changed ? ' changed' : ''}`}>
                              <button
                                type="button"
                                aria-label={`${r.name}, ${DOMAIN_NAME[d]}: ${LEVEL[lv].label}${changed ? ', unsaved' : ''}. Select to change.`}
                                onClick={() => {
                                  setSelected(r.id);
                                  setPending((p) => cycleCell(p, r, d));
                                }}
                              >
                                <Tag tone={LEVEL[lv].tone}>{LEVEL[lv].label}</Tag>
                              </button>
                            </td>
                          );
                        })}
                        <td className="di-muted">{SCOPE_NAME[r.scope]}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
              {role ? (
                <RolePanel
                  role={role}
                  pending={pending}
                  personas={personas.data ?? []}
                  onPart={(part, v) => setPending((p) => setPart(p, role, part, v))}
                  onControl={(c, v) => setPending((p) => setControl(p, role, c, v))}
                />
              ) : null}
            </div>
          )}

          <AddRole onAdded={() => void roles.reload()} />

          <section className="di-card" aria-label="Change log">
            <div className="di-cardhead">
              <h2 className="di-grow">Change log</h2>
              <Link className="di-small" to={dataPaths.adminAudit}>
                Full audit
              </Link>
            </div>
            {log.error ? (
              <div className="di-ev-qpad">
                <LoadError error={log.error} what="The change log" />
              </div>
            ) : !log.data ? (
              <div className="di-skel" style={{ height: 80, margin: 12 }} aria-hidden="true" />
            ) : log.data.items.length ? (
              <ul className="di-list">
                {log.data.items.map((e) => (
                  <li key={e.id} className="di-li">
                    <span className="di-grow">
                      {describeAccessChange(e, list)}
                    </span>
                    <span className="di-small di-muted">
                      {nameOf(e.actor)} · {whenLabel(e.at)}
                      {e.reason ? ` · “${e.reason}”` : ''}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <div className="di-empty">No access changes yet.</div>
            )}
          </section>
        </div>
      </main>
    </>
  );
}
