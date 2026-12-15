import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import type { MondayReview, Signal, TrackedTask } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { DataUnavailable } from '../common/DataUnavailable';
import { EmptyState } from '../common/EmptyState';
import { Stale } from '../common/Stale';
import { Tag } from '../common/Tag';
import { useRepos } from '../context';
import { usePageTitle } from '../layout/pageTitle';
import { dataPaths } from '../paths';
import { useDataResource, usePeople } from '../useData';
import { fmt } from '../widgets/format';
import { LensPanel } from './LensPanel';
import { day, movedGroups, SEVERITY, signalNumber, STATE } from './signals';
import { isAccessError, useKpis } from './useLensData';

/**
 * The week (`/data/lens/monday`), for a Monday meeting: what moved, the signals still open with the figure behind each,
 * and the tasks that are done while their figure is not. Everything is cut to the reader's access; a figure they do not
 * see is said to be outside it, never left blank.
 */
export function MondayPage() {
  const { lens } = useRepos();
  const { nameOf } = usePeople();
  const week = useDataResource('lens:monday', () => lens.monday());
  const kpis = useKpis();
  usePageTitle('The week');
  const groups = useMemo(() => movedGroups(week.data?.moved ?? []), [week.data]);
  const kpiOf = (id: string) => kpis.data?.find((k) => k.id === id);

  const now = (s: Signal) => {
    if (s.about === 'source') return <span className="di-muted">A change in a source</span>;
    if (s.clearing) return <span className="di-muted">Not found on this load</span>; // its series is the last load's that found it
    const last = s.series?.[s.series.length - 1];
    if (last === undefined) return <span className="di-muted">No trend on this load</span>;
    const f = (v: number) => signalNumber(v, kpiOf(s.kpi)?.unit, s.measure);
    return (
      <>
        <span className="di-num">{f(last)}</span>
        {s.objective !== undefined ? <span className="di-small di-muted"> against {s.measure && !s.measure.startsWith('AED') ? s.objective : f(s.objective)}</span> : null}
      </>
    );
  };
  const figure = (t: TrackedTask) => {
    const unit = kpiOf(t.kpi)?.unit;
    if (t.now === undefined || !unit) return <span className="di-muted">Outside your data access</span>;
    return (
      <>
        <span className="di-num">{fmt(t.now, unit)}</span>
        {t.target !== undefined ? <span className="di-small di-muted"> against {fmt(t.target, unit)}</span> : null}
      </>
    );
  };

  const body = (d: MondayReview) => (
    <>
      <h2>What moved</h2>
      {groups.length ? (
        <div className="di-grid di-week-moved">
          {groups.map((g) => (
            <section key={g.title} className="di-card" aria-label={g.title}>
              <h3 className="di-week-h">
                {g.title} <span className="di-small di-muted">{g.rows.length}</span>
              </h3>
              <ul className="di-list">
                {g.rows.map((m) => (
                  <li key={m.signal} className="di-li">
                    <Link to={dataPaths.signal(m.signal)} className="di-grow">
                      {m.headline}
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      ) : (
        <div className="di-card">
          <EmptyState title="Nothing moved this week.">No signal opened, escalated or recovered on the figures you see.</EmptyState>
        </div>
      )}

      <h2>Still open</h2>
      <section className="di-card" aria-label="Signals still open">
        {d.signals.length ? (
          <div className="di-tw">
            <table className="di-table">
              <caption className="di-sr">Signals still open, the most severe first</caption>
              <thead>
                <tr>
                  <th scope="col">Signal</th>
                  <th scope="col">Now</th>
                  <th scope="col">State</th>
                  <th scope="col">Since</th>
                  <th scope="col">Owner</th>
                </tr>
              </thead>
              <tbody>
                {d.signals.map((s) => (
                  <tr key={s.id}>
                    <td>
                      <span className="di-sev">
                        <i className={`di-sev-dot s${s.severity}`} aria-hidden="true" />
                        <span className="di-sr">{SEVERITY[s.severity].label} severity. </span>
                        <Link to={dataPaths.signal(s.id)}>{s.headline}</Link>
                      </span>
                    </td>
                    <td>{now(s)}</td>
                    <td>
                      <Tag tone={STATE[s.state].tone}>{STATE[s.state].label}</Tag>
                    </td>
                    <td className="di-muted di-week-day">{day(s.since)}</td>
                    <td>{nameOf(s.owner)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState title="No open signals.">Every lens’s objective holds on the figures you see.</EmptyState>
        )}
      </section>

      <h2>Done, waiting for the figure</h2>
      <section className="di-card" aria-label="Tasks waiting for their figure">
        {d.tasks.length ? (
          <div className="di-tw">
            <table className="di-table">
              <caption className="di-sr">Tasks marked done whose figure has not reached its target</caption>
              <thead>
                <tr>
                  <th scope="col">Task</th>
                  <th scope="col">Figure now</th>
                  <th scope="col">Owner</th>
                </tr>
              </thead>
              <tbody>
                {d.tasks.map((t) => (
                  <tr key={t.id}>
                    <td>
                      <Link to={dataPaths.evidenceTask(t.id)}>{t.title}</Link>
                      <div className="di-small di-muted">
                        {kpiOf(t.kpi)?.label ?? 'A figure'} · {t.slice}
                      </div>
                    </td>
                    <td>{figure(t)}</td>
                    <td>{nameOf(t.owner)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState title="No task is waiting for its figure.">A task raised from a figure closes when the figure moves, not when someone ticks it.</EmptyState>
        )}
      </section>
    </>
  );

  return (
    <>
      <LensPanel page="monday" />
      <main className="di-main" id="di-main">
        <div className="di-page">
          <div className="di-row center between">
            <h1>The week</h1>
            {week.data ? <Stale load={week.data.load} /> : null}
          </div>
          <p className="di-muted">For Monday: what moved in the last seven days, what is still open, and what is done but not yet true in the data.</p>
          {week.error ? (
            <div className="di-card pad">{isAccessError(week.error) ? <AccessLock title="Signals are outside your data access." /> : <DataUnavailable onRetry={() => void week.reload()} />}</div>
          ) : week.data ? (
            body(week.data)
          ) : (
            <div className="di-skel" style={{ height: 260 }} aria-hidden="true" />
          )}
        </div>
      </main>
    </>
  );
}
