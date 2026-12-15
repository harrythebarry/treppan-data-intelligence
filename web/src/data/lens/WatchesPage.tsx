import { useRef } from 'react';
import type { Watch, WatchSource } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { Button } from '../common/Button';
import { DataUnavailable } from '../common/DataUnavailable';
import { EmptyState } from '../common/EmptyState';
import { Stale } from '../common/Stale';
import { useSoftDelete } from '../common/useSoftDelete';
import { useRepos } from '../context';
import { usePageTitle } from '../layout/pageTitle';
import { usePersona } from '../persona/usePersona';
import { useSheets } from '../sheets/useSheets';
import { useDataResource } from '../useData';
import { LensPanel } from './LensPanel';
import { useLensActions } from './useLensActions';
import { isAccessError, useLenses, useLoad, useSubscriptions, useWidgets } from './useLensData';

const SOURCE_LABEL: Record<WatchSource, string> = { rooms: 'Datarooms', meetings: 'Meetings', tasks: 'Tracked tasks', mail: 'Mail threads', whatsapp: 'WhatsApp groups' };

/**
 * My watches (`/data/lens/watches`): conversations the person follows about a figure (edit, stop watching with Undo),
 * and, for people who receive signals, the lenses they subscribe to (unsubscribe with Undo).
 */
export function WatchesPage() {
  const { lens } = useRepos();
  const { can } = usePersona();
  const sheets = useSheets();
  const softDelete = useSoftDelete();
  const actions = useLensActions();
  const lensOn = can('lens');
  const watches = useDataResource('lens:watches', () => lens.watches());
  const subs = useSubscriptions(lensOn);
  const lenses = useLenses(lensOn);
  const widgets = useWidgets();
  const load = useLoad();
  const heading = useRef<HTMLHeadingElement>(null);
  const subsHeading = useRef<HTMLHeadingElement>(null);
  usePageTitle('My watches');
  const titleOf = (id: string) => widgets.data?.find((w) => w.id === id)?.title ?? 'a figure';

  /* A removed row takes its button with it: focus goes to the section's heading. */
  const stop = async (w: Watch) => {
    const done = await softDelete({
      confirm: { title: 'Stop watching?', body: `You will no longer hear what is said about “${titleOf(w.widget)}”. You can undo this, or restore it from Recently deleted for 30 days.`, lost: [`${w.sources.length} ${w.sources.length === 1 ? 'place' : 'places'} watched`], confirmLabel: 'Stop watching' },
      remove: () => lens.removeWatch(w.id, w.version),
      restore: () => lens.restoreWatch(w.id),
      done: `Stopped watching “${titleOf(w.widget)}”`,
    });
    if (done) heading.current?.focus();
  };

  const watchBody = () => {
    if (watches.error) return isAccessError(watches.error) ? <AccessLock title="Your watches are not available to this role." /> : <DataUnavailable onRetry={() => void watches.reload()} />;
    if (!watches.data) return <div className="di-skel" style={{ height: 120, margin: 12 }} aria-hidden="true" />;
    if (!watches.data.length) return <EmptyState title="You watch nothing yet.">Open any figure’s menu (⋯) and choose Watch conversations.</EmptyState>;
    return (
      <div className="di-tw">
        <table className="di-table">
          <caption className="di-sr">Conversations you watch</caption>
          <thead>
            <tr>
              <th>Figure</th>
              <th>Places</th>
              <th>About</th>
              <th>Tell me</th>
              <th>
                <span className="di-sr">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {watches.data.map((w) => (
              <tr key={w.id}>
                <td>
                  <b className="di-strong">{titleOf(w.widget)}</b>
                </td>
                <td>{w.sources.map((s) => SOURCE_LABEL[s]).join(' · ')}</td>
                <td>{w.about}</td>
                <td className="di-muted">{w.frequency === 'live' ? 'As it happens' : 'In a daily digest'}</td>
                <td className="r">
                  <div className="di-row tight end" role="group" aria-label={`Actions on watching ${titleOf(w.widget)}`}>
                    <Button size="sm" onClick={() => sheets.open({ type: 'watch', widget: w.widget, watchId: w.id })}>
                      Edit
                    </Button>
                    <Button size="sm" variant="danger" onClick={() => void stop(w)}>
                      Stop watching
                    </Button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  };

  const subBody = () => {
    if (subs.error || lenses.error) return <DataUnavailable onRetry={() => void Promise.all([subs.reload(), lenses.reload()])} />;
    if (!subs.data || !lenses.data) return <div className="di-skel" style={{ height: 80, margin: 12 }} aria-hidden="true" />;
    const byLens = [...new Set(subs.data.map((s) => s.lens))].map((id) => ({ id, lens: lenses.data?.find((l) => l.id === id), widgets: subs.data?.filter((s) => s.lens === id).map((s) => titleOf(s.widget)) ?? [] }));
    const live = byLens.filter((x) => x.lens);
    if (!live.length) return <EmptyState title="You subscribe to no lens.">On Lenses, choose Subscribe to see a lens’s signals on its KPI’s widget.</EmptyState>;
    return (
      <ul className="di-list" aria-label="Lenses you subscribe to">
        {live.map(({ id, lens: l, widgets: ws }) =>
          l ? (
            <li key={id} className="di-li">
              <span className="di-grow">
                <b className="di-strong">{l.name}</b>
                <span className="di-small di-muted"> · on {ws.join(', ')}</span>
              </span>
              <Button size="sm" variant="danger" aria-label={`Unsubscribe from ${l.name}`} onClick={() => void actions.unsubscribe(l, subs.data ?? []).then((done) => done && subsHeading.current?.focus())}>
                Unsubscribe
              </Button>
            </li>
          ) : null,
        )}
      </ul>
    );
  };

  return (
    <>
      <LensPanel page="watches" />
      <main className="di-main" id="di-main">
        <div className="di-page">
          <div className="di-row center between">
            <h1 ref={heading} tabIndex={-1}>
              My watches
            </h1>
            {load ? <Stale load={load} /> : null}
          </div>
          <p className="di-muted">Conversations you follow about a figure: rooms, meetings, tasks, mail and chats. You see only what your access lets you open.</p>
          <section className="di-card" aria-label="Conversations you watch">
            {watchBody()}
          </section>
          {lensOn ? (
            <>
              <h2 ref={subsHeading} tabIndex={-1}>
                Lenses you subscribe to
              </h2>
              <section className="di-card" aria-label="Lens subscriptions">
                {subBody()}
              </section>
            </>
          ) : null}
        </div>
      </main>
    </>
  );
}
