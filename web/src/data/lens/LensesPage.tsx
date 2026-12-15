import { useEffect, useRef, useState } from 'react';
import { useParams } from 'react-router-dom';
import type { Lens } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { Button } from '../common/Button';
import { DataUnavailable } from '../common/DataUnavailable';
import { EmptyState } from '../common/EmptyState';
import { Stale } from '../common/Stale';
import { usePageTitle } from '../layout/pageTitle';
import { usePersona } from '../persona/usePersona';
import { LensCard } from './LensCard';
import { LensEditSheet } from './LensEditSheet';
import { LensPanel } from './LensPanel';
import { LensTable } from './LensTable';
import { isAccessError, useKpis, useLenses, useLoad, useSignals, useSubscriptions, useWidgets, widgetFor } from './useLensData';
import { useLensView } from './viewPref';

/**
 * Lenses (`/data/lens/lenses`, and `/data/lens/lenses/:lensId` to point at one): every lens drawn on its KPI, as cards
 * or a table; create, edit, pause and resume, approve or reject a proposal, delete (Undo), subscribe.
 */
export function LensesPage() {
  const { lensId } = useParams();
  const { can } = usePersona();
  const lenses = useLenses();
  const signals = useSignals();
  const subs = useSubscriptions();
  const kpis = useKpis();
  const widgets = useWidgets();
  const load = useLoad();
  const [view, setView] = useLensView();
  const [editing, setEditing] = useState<{ lens?: Lens } | null>(null);
  /* The sheet is unmounted when it closes, so Radix cannot return focus: the page does, to the button that opened it. */
  const opener = useRef<HTMLElement | null>(null);
  const newBtn = useRef<HTMLButtonElement>(null);
  const openSheet = (next: { lens?: Lens }) => {
    opener.current = document.activeElement instanceof HTMLElement && document.activeElement !== document.body ? document.activeElement : null;
    setEditing(next);
  };
  const closeSheet = () => {
    setEditing(null);
    const back = opener.current;
    opener.current = null;
    requestAnimationFrame(() => (back?.isConnected ? back : newBtn.current)?.focus());
  };
  usePageTitle('Lenses');

  /* Pointed at one lens: bring it into view once the list is drawn. */
  const ready = !!lenses.data;
  useEffect(() => {
    if (!lensId || !ready) return;
    const el = document.getElementById(`lens-${lensId}`);
    el?.scrollIntoView?.({ block: 'center' });
    if (el?.tabIndex === -1) el.focus({ preventScroll: true });
  }, [lensId, ready, view]);

  const list = lenses.data ?? [];
  const body = () => {
    if (lenses.error) {
      return isAccessError(lenses.error) ? (
        <div className="di-card pad">
          <AccessLock title="Lenses are outside your data access." />
        </div>
      ) : (
        <div className="di-card pad">
          <DataUnavailable onRetry={() => void lenses.reload()} />
        </div>
      );
    }
    if (!lenses.data) {
      return (
        <div className="di-lgrid" aria-hidden="true">
          {[0, 1, 2].map((i) => (
            <div key={i} className="di-skel" style={{ height: 300 }} />
          ))}
        </div>
      );
    }
    if (!list.length) {
      return (
        <div className="di-card">
          <EmptyState
            title="No lenses yet."
            action={
              <Button variant="primary" size="sm" onClick={() => openSheet({})}>
                New lens
              </Button>
            }
          >
            Create one, or restore a deleted one from Admin › Recently deleted.
          </EmptyState>
        </div>
      );
    }
    return view === 'table' ? (
      <LensTable lenses={list} kpis={kpis.data ?? []} signals={signals.data ?? []} subs={subs.data ?? []} widgetOf={(k) => widgetFor(widgets.data, k)} focus={lensId} onEdit={(l) => openSheet({ lens: l })} onGone={() => newBtn.current?.focus()} />
    ) : (
      <div className="di-lgrid">
        {list.map((l) => (
          <LensCard key={l.id} lens={l} signals={signals.data ?? []} subs={subs.data ?? []} widget={widgetFor(widgets.data, l.kpi)} focused={l.id === lensId} onEdit={(x) => openSheet({ lens: x })} onGone={() => newBtn.current?.focus()} />
        ))}
      </div>
    );
  };

  return (
    <>
      <LensPanel page="lenses" />
      <main className="di-main" id="di-main">
        <div className="di-page">
          <div className="di-row center between">
            <h1>Lenses</h1>
            <div className="di-row center tight">
              {load ? <Stale load={load} /> : null}
              <Button ref={newBtn} variant="primary" onClick={() => openSheet({})}>
                + New lens
              </Button>
            </div>
          </div>
          <div className="di-row center between">
            <p className="di-muted di-grow" style={{ flexBasis: 320 }}>
              Every lens is tied to a KPI and holds it to an objective, drawn on the KPI’s widget. It has an owner and an audience.{' '}
              {can('lensManage') ? 'Lenses you create run from the next load.' : 'Lenses you create are proposed to the KPI’s owner and run once approved.'}
            </p>
            <div className="di-vt" role="group" aria-label="Show lenses as">
              {(['cards', 'table'] as const).map((v) => (
                <button key={v} type="button" className={view === v ? 'on' : undefined} aria-pressed={view === v} onClick={() => setView(v)}>
                  {v === 'cards' ? 'Cards' : 'Table'}
                </button>
              ))}
            </div>
          </div>
          {body()}
          {can('lensManage') ? null : <p className="di-note">Editing, pausing and deleting lenses you did not create needs “Data Lens: manage lenses” in Admin.</p>}
        </div>
      </main>
      {editing ? <LensEditSheet lens={editing.lens} onClose={closeSheet} /> : null}
    </>
  );
}
