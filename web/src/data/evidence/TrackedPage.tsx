import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { isClosed } from '../../features/data/evidence.gate';
import { liveEvidence } from '../../features/data/http/evidence';
import type { TrackedTask } from '../../features/data/types';
import { EmptyState } from '../common/EmptyState';
import { Stale } from '../common/Stale';
import { Tag } from '../common/Tag';
import { useRepos } from '../context';
import { usePageTitle } from '../layout/pageTitle';
import { dataPaths } from '../paths';
import { useDataResource, usePeople } from '../useData';
import { fmt } from '../widgets/format';
import { EvidencePanel } from './EvidencePanel';
import { TASK_STATE } from './labels';
import { LoadError } from './LoadError';

type Filter = 'all' | 'open' | 'awaiting' | 'closed';
const FILTERS: { id: Filter; label: string; keep: (t: TrackedTask) => boolean }[] = [
  { id: 'all', label: 'All', keep: () => true },
  { id: 'open', label: 'In progress', keep: (t) => !isClosed(t.state) && t.state !== 'awaiting_evidence' },
  { id: 'awaiting', label: 'Awaiting evidence', keep: (t) => t.state === 'awaiting_evidence' },
  { id: 'closed', label: 'Closed', keep: (t) => isClosed(t.state) },
];

/**
 * Tasks tracked to a figure: when raised, now, target and state. A task raised from a figure closes when the figure
 * moves, not when someone ticks it. Its figures show only to people whose access covers them.
 */
export function TrackedPage() {
  usePageTitle('Tracked tasks');
  const { evidence, figures, home } = useRepos();
  const navigate = useNavigate();
  const { nameOf } = usePeople();
  const tasks = useDataResource('evidence:tracked', () => evidence.trackedTasks());
  const kpis = useDataResource('kpis', () => figures.kpis());
  const summary = useDataResource('home:summary', () => home.summary());
  /* The data engine's tasks are Brain's: their ids are not words, and Brain closes them. */
  const live = !!liveEvidence(evidence);
  const [filter, setFilter] = useState<Filter>('all');
  const rows = (tasks.data ?? []).filter(FILTERS.find((f) => f.id === filter)?.keep ?? (() => true));
  const kpiOf = (id: string) => kpis.data?.find((k) => k.id === id);

  return (
    <>
      <EvidencePanel current="tracked" />
      <main className="di-main" id="di-main">
        <div className="di-page">
          <div className="di-row center between">
            <h1>Tasks tracked to a figure</h1>
            {summary.data ? <Stale load={summary.data.load} /> : null}
          </div>
          <p className="di-muted">{live ? 'When a task is marked done in Brain, its figure and its evidence are checked, and its reviewer decides. ' : 'A task raised from a figure closes when the figure moves, not when someone ticks it. '}
            Its figure shows only to people who may see it.</p>
          <div className="di-chips" role="group" aria-label="Show tasks">
            {FILTERS.map((f) => (
              <button key={f.id} type="button" className="di-chip" aria-pressed={filter === f.id} onClick={() => setFilter(f.id)}>
                {f.label}
                {tasks.data ? <span className="di-small">{tasks.data.filter(f.keep).length}</span> : null}
              </button>
            ))}
          </div>
          <section className="di-card">
            {tasks.error ? (
              <div className="di-ev-qpad">
                <LoadError error={tasks.error} onRetry={() => void tasks.reload()} what="Tracked tasks" />
              </div>
            ) : !tasks.data ? (
              <div className="di-skel" style={{ height: 160, margin: 12 }} aria-hidden="true" />
            ) : rows.length ? (
              <div className="di-tw">
                <table className="di-table">
                  <caption className="di-sr">Tasks tracked to a figure</caption>
                  <thead>
                    <tr>
                      <th scope="col">Task</th>
                      <th scope="col">Figure</th>
                      <th scope="col" className="r">
                        When raised
                      </th>
                      <th scope="col" className="r">
                        Now
                      </th>
                      <th scope="col" className="r">
                        Target
                      </th>
                      <th scope="col">State</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((t) => {
                      const k = kpiOf(t.kpi);
                      const shown = t.now !== undefined && k;
                      return (
                        <tr key={t.id} className="click" onClick={() => navigate(dataPaths.evidenceTask(t.id))}>
                          <td>
                            {live ? null : <span className="di-small di-muted">{t.id} </span>}
                            <Link to={dataPaths.evidenceTask(t.id)} onClick={(e) => e.stopPropagation()}>
                              {t.title}
                            </Link>
                            <div className="di-small di-muted">
                              {nameOf(t.owner)} · {t.project}
                            </div>
                          </td>
                          <td>
                            {k?.label ?? t.kpi}
                            <div className="di-small di-muted">
                              {t.slice}
                              {t.period ? ` · ${t.period}` : ''}
                            </div>
                          </td>
                          {shown ? (
                            <>
                              <td className="r di-num">{t.atRaise !== undefined ? fmt(t.atRaise, k.unit) : '–'}</td>
                              <td className="r di-num">{fmt(t.now as number, k.unit)}</td>
                              <td className="r di-num">{t.target !== undefined ? fmt(t.target, k.unit) : '–'}</td>
                            </>
                          ) : (
                            <td colSpan={3} className="r di-muted">
                              Outside your data access
                            </td>
                          )}
                          <td>
                            <Tag tone={TASK_STATE[t.state].tone}>{TASK_STATE[t.state].label}</Tag>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState title={filter === 'all' ? 'No tasks tracked to a figure' : 'No tasks in this state'}>Raise a task from any figure; it is tracked here until the figure reaches its target.</EmptyState>
            )}
          </section>
        </div>
      </main>
    </>
  );
}
