import { Plus } from 'lucide-react';
import { useState } from 'react';
import type { Playbook } from '../../features/data/types';
import { Button } from '../common/Button';
import { EmptyState } from '../common/EmptyState';
import { Tag } from '../common/Tag';
import { useToast } from '../common/toast';
import { useSoftDelete } from '../common/useSoftDelete';
import { useRepos } from '../context';
import { usePageTitle } from '../layout/pageTitle';
import { usePersona } from '../persona/usePersona';
import { useDataResource } from '../useData';
import { EvidencePanel } from './EvidencePanel';
import { whenLabel } from './labels';
import { LoadError } from './LoadError';
import { PlaybookSheet } from './PlaybookSheet';
import { useReturnFocus } from './useReturnFocus';

/**
 * Evidence playbooks: reusable descriptions of how we will know a kind of task is done. People with
 * "Evidence: playbooks" create, edit, retire (asks first, Undo) and restore them at any time: retiring is not deleting,
 * so a retired playbook never expires from the Retired list. A task that uses one keeps its own copy.
 */
export function PlaybooksPage() {
  usePageTitle('Playbooks');
  const { evidence } = useRepos();
  const { can } = usePersona();
  const toast = useToast();
  const softDelete = useSoftDelete();
  const may = can('playbooks');
  const all = useDataResource('evidence:playbooks:all', () => evidence.playbooks(true));
  const [editing, setEditingState] = useState<{ open: boolean; playbook: Playbook | null }>({ open: false, playbook: null });
  const sheetFocus = useReturnFocus();
  const setEditing = (next: { open: boolean; playbook: Playbook | null }) => {
    if (next.open) sheetFocus.remember();
    else sheetFocus.restore();
    setEditingState(next);
  };
  const [showRetired, setShowRetired] = useState(false);
  const active = (all.data ?? []).filter((p) => !p.retiredAt);
  const retired = (all.data ?? []).filter((p) => p.retiredAt);

  const retire = (p: Playbook) =>
    softDelete({
      confirm: {
        title: `Retire “${p.name}”?`,
        body: 'It is no longer offered for new tasks. Tasks already using it keep their own copy. Retiring is not deleting: you can undo this now, or restore it from Retired below at any time.',
        lost: p.uses ? [`Offered to new tasks (${p.uses === 1 ? 'one task uses' : `${p.uses} tasks use`} it today and keep their copy)`] : ['Offered to new tasks'],
        confirmLabel: 'Retire playbook',
      },
      remove: () => evidence.retirePlaybook(p.id, p.version),
      restore: () => evidence.restorePlaybook(p.id),
      done: `Playbook “${p.name}” retired`,
    });
  const restore = async (p: Playbook) => {
    try {
      await evidence.restorePlaybook(p.id);
      toast.show(`Playbook “${p.name}” restored`);
    } catch (e) {
      toast.error(e);
    }
  };

  return (
    <>
      <EvidencePanel current="playbooks" />
      <main className="di-main" id="di-main">
        <div className="di-page">
          <div className="di-row center">
            <h1 className="di-grow">Evidence playbooks</h1>
            {may ? (
              <Button variant="primary" icon={<Plus size={15} aria-hidden="true" />} onClick={() => setEditing({ open: true, playbook: null })}>
                New playbook
              </Button>
            ) : null}
          </div>
          <p className="di-muted">A playbook is a reusable description of how we will know a kind of task is done. A task that uses one keeps its own copy, so editing or retiring a playbook never changes it.</p>
          <section className="di-card">
            {all.error ? (
              <div className="di-ev-qpad">
                <LoadError error={all.error} onRetry={() => void all.reload()} what="Playbooks" />
              </div>
            ) : !all.data ? (
              <div className="di-skel" style={{ height: 160, margin: 12 }} aria-hidden="true" />
            ) : active.length ? (
              <div className="di-tw">
                <table className="di-table">
                  <caption className="di-sr">Evidence playbooks</caption>
                  <thead>
                    <tr>
                      <th scope="col">Kind of task</th>
                      <th scope="col">What to look for</th>
                      <th scope="col">Where to look</th>
                      <th scope="col" className="r">
                        Used by
                      </th>
                      {may ? (
                        <th scope="col">
                          <span className="di-sr">Actions</span>
                        </th>
                      ) : null}
                    </tr>
                  </thead>
                  <tbody>
                    {active.map((p) => (
                      <tr key={p.id}>
                        <td>
                          <b style={{ fontWeight: 560 }}>{p.name}</b>
                        </td>
                        <td>{p.what}</td>
                        <td className="di-muted">{p.where.map((w) => w.label).join(' · ')}</td>
                        <td className="r di-num">{p.uses === 1 ? '1 task' : `${p.uses} tasks`}</td>
                        {may ? (
                          <td className="r">
                            <div className="di-row tight end" style={{ flexWrap: 'nowrap' }}>
                              <Button size="sm" onClick={() => setEditing({ open: true, playbook: p })} aria-label={`Edit ${p.name}`}>
                                Edit
                              </Button>
                              <Button size="sm" variant="danger" onClick={() => void retire(p)} aria-label={`Retire ${p.name}`}>
                                Retire
                              </Button>
                            </div>
                          </td>
                        ) : null}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState title="No playbooks" action={may ? <Button onClick={() => setEditing({ open: true, playbook: null })}>New playbook</Button> : undefined}>
                Create one for a kind of task your team does often.
              </EmptyState>
            )}
          </section>
          {may ? null : <p className="di-note">Finance owners and department heads create, edit and retire playbooks.</p>}
          {retired.length ? (
            <section className="di-card" aria-label="Retired playbooks">
              <div className="di-cardhead">
                <h2 className="di-grow">Retired · {retired.length}</h2>
                <Button size="sm" variant="ghost" aria-expanded={showRetired} onClick={() => setShowRetired((v) => !v)}>
                  {showRetired ? 'Hide' : 'Show'}
                </Button>
              </div>
              {showRetired ? (
                <ul className="di-list">
                  {retired.map((p) => (
                    <li key={p.id} className="di-li">
                      <Tag>Retired</Tag>
                      <span className="di-grow">
                        {p.name}
                        <span className="di-small di-muted" style={{ display: 'block' }}>
                          Retired {p.retiredAt ? whenLabel(p.retiredAt) : ''}; can be restored at any time
                        </span>
                      </span>
                      {may ? (
                        <Button size="sm" onClick={() => void restore(p)} aria-label={`Restore ${p.name}`}>
                          Restore
                        </Button>
                      ) : null}
                    </li>
                  ))}
                </ul>
              ) : null}
            </section>
          ) : null}
        </div>
      </main>
      {editing.open ? <PlaybookSheet open playbook={editing.playbook} onOpenChange={(open) => setEditing({ ...editing, open })} /> : null}
    </>
  );
}
