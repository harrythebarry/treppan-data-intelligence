import { RotateCcw } from 'lucide-react';
import { useState } from 'react';
import type { Deleted } from '../../features/data/types';
import { Button } from '../common/Button';
import { EmptyState } from '../common/EmptyState';
import { Tag } from '../common/Tag';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { LoadError } from '../evidence/LoadError';
import { dayLabel, whenLabel } from '../evidence/labels';
import { usePageTitle } from '../layout/pageTitle';
import { useDataResource, usePeople } from '../useData';
import { DELETED_TYPE } from './access';
import { AdminPanel } from './AdminPanel';

/**
 * Recently deleted: every soft-deleted object of every module (boards, pages, widgets, lenses, alerts, watches, rooms,
 * messages, claim checks, evidence descriptions, playbooks, task comments), restorable for 30 days, then purged.
 * Records are never here: they are never deleted.
 */
export function DeletedPage() {
  usePageTitle('Recently deleted');
  const { access } = useRepos();
  const toast = useToast();
  const { nameOf } = usePeople();
  const list = useDataResource('access:deleted', () => access.deleted());
  const [busy, setBusy] = useState<string | null>(null);
  const [type, setType] = useState<string>('all');
  const rows = (list.data ?? []).filter((d) => type === 'all' || d.type === type);
  const types = [...new Set((list.data ?? []).map((d) => d.type))];

  const restore = async (d: Deleted) => {
    setBusy(`${d.type}:${d.id}`);
    try {
      await access.restoreDeleted(d.type, d.id);
      toast.show(`${DELETED_TYPE[d.type]} “${d.name}” restored`);
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <AdminPanel current="deleted" />
      <main className="di-main" id="di-main">
        <div className="di-page">
          <h1>Recently deleted</h1>
          <p className="di-muted">
            Deleted items can be restored for 30 days, then they are purged. Records are never deleted: a closed Dataroom, a recorded decision, a decided evidence case and an audit entry can only be archived.
          </p>
          {types.length > 1 ? (
            <div className="di-chips" role="group" aria-label="Show deleted items of this type">
              <button type="button" className="di-chip" aria-pressed={type === 'all'} onClick={() => setType('all')}>
                All <span className="di-small">{list.data?.length}</span>
              </button>
              {types.map((t) => (
                <button key={t} type="button" className="di-chip" aria-pressed={type === t} onClick={() => setType(t)}>
                  {DELETED_TYPE[t]}
                </button>
              ))}
            </div>
          ) : null}
          <section className="di-card">
            {list.error ? (
              <div className="di-ev-qpad">
                <LoadError error={list.error} onRetry={() => void list.reload()} what="Recently deleted" />
              </div>
            ) : !list.data ? (
              <div className="di-skel" style={{ height: 160, margin: 12 }} aria-hidden="true" />
            ) : rows.length ? (
              <div className="di-tw">
                <table className="di-table">
                  <caption className="di-sr">Items deleted in the last 30 days</caption>
                  <thead>
                    <tr>
                      <th scope="col">Type</th>
                      <th scope="col">Name</th>
                      <th scope="col">Deleted by</th>
                      <th scope="col">When</th>
                      <th scope="col">Restorable until</th>
                      <th scope="col">
                        <span className="di-sr">Restore</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((d) => (
                      <tr key={`${d.type}:${d.id}`}>
                        <td>
                          <Tag>{DELETED_TYPE[d.type]}</Tag>
                        </td>
                        <td>
                          {d.name}
                          {d.parent && !d.name.includes(d.parent) ? <span className="di-small di-muted"> · in {d.parent}</span> : null}
                        </td>
                        <td>{nameOf(d.deletedBy)}</td>
                        <td className="di-muted">{whenLabel(d.deletedAt)}</td>
                        <td className="di-muted">{dayLabel(d.restoreUntil)}</td>
                        <td className="r">
                          <Button size="sm" icon={<RotateCcw size={13} aria-hidden="true" />} disabled={busy === `${d.type}:${d.id}`} onClick={() => void restore(d)} aria-label={`Restore ${DELETED_TYPE[d.type]} ${d.name}`}>
                            Restore
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState title="Nothing was deleted in the last 30 days">When someone deletes a board, a lens, a room or any other item, it waits here for 30 days.</EmptyState>
            )}
          </section>
        </div>
      </main>
    </>
  );
}
