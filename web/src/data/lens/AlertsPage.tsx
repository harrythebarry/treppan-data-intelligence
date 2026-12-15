import { useRef } from 'react';
import { useRepos } from '../context';
import { AccessLock } from '../common/AccessLock';
import { DataUnavailable } from '../common/DataUnavailable';
import { EmptyState } from '../common/EmptyState';
import { Stale } from '../common/Stale';
import { usePageTitle } from '../layout/pageTitle';
import { useDataResource, usePeople } from '../useData';
import { AlertRow } from './AlertRow';
import { LensPanel } from './LensPanel';
import { isAccessError, useKpis, useLoad, useWidgets } from './useLensData';

/**
 * My alerts (`/data/lens/alerts`): the person's own conditions on figures, open to everyone (they are theirs).
 * Edit in place, pause or resume, delete with Undo.
 */
export function AlertsPage() {
  const { lens, figures } = useRepos();
  const { people, nameOf } = usePeople();
  const alerts = useDataResource('lens:alerts', () => lens.alerts());
  const kpis = useKpis();
  const widgets = useWidgets();
  const dims = useDataResource('dimensions', () => figures.dimensions());
  const load = useLoad();
  const heading = useRef<HTMLHeadingElement>(null);
  usePageTitle('My alerts');
  const slices = ['Any project', 'Group', ...(dims.data?.projects.map((p) => p.name) ?? [])];

  const body = () => {
    if (alerts.error) {
      return isAccessError(alerts.error) ? <AccessLock title="Your alerts are not available to this role." /> : <DataUnavailable onRetry={() => void alerts.reload()} />;
    }
    if (!alerts.data) return <div className="di-skel" style={{ height: 140, margin: 12 }} aria-hidden="true" />;
    if (!alerts.data.length) return <EmptyState title="No alerts yet.">Open any figure’s menu (⋯) and choose Set an alert.</EmptyState>;
    return (
      <div className="di-tw">
        <table className="di-table">
          <caption className="di-sr">My alerts</caption>
          <thead>
            <tr>
              <th>Figure</th>
              <th>Condition</th>
              <th>Check</th>
              <th>Tells</th>
              <th>Channels</th>
              <th>Status</th>
              <th>
                <span className="di-sr">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {alerts.data.map((a) => (
              <AlertRow key={a.id} alert={a} kpi={kpis.data?.find((k) => k.id === a.kpi)} widget={widgets.data?.find((w) => w.id === a.widget)} slices={slices} people={people} nameOf={nameOf} onRemoved={() => heading.current?.focus()} />
            ))}
          </tbody>
        </table>
      </div>
    );
  };

  return (
    <>
      <LensPanel page="alerts" />
      <main className="di-main" id="di-main">
        <div className="di-page">
          <div className="di-row center between">
            <h1 ref={heading} tabIndex={-1}>
              My alerts
            </h1>
            {load ? <Stale load={load} /> : null}
          </div>
          <p className="di-muted">Your own conditions on figures. Each counts toward the five data items a day. Set one from any figure’s menu (⋯ › Set an alert).</p>
          <section className="di-card" aria-label="Your alerts">
            {body()}
          </section>
        </div>
      </main>
    </>
  );
}
