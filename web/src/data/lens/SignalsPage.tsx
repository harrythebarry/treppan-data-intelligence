import { useMemo, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import type { Signal } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { DataUnavailable } from '../common/DataUnavailable';
import { EmptyState } from '../common/EmptyState';
import { SelectField } from '../common/Field';
import { Stale } from '../common/Stale';
import { useRepos } from '../context';
import { usePageTitle } from '../layout/pageTitle';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { useDataResource, usePeople } from '../useData';
import { LensPanel } from './LensPanel';
import { SignalDetail } from './SignalDetail';
import { FILTER_LABEL, isFilter, isSort, querySignals, SEVERITY, sortSignals, type SignalSort } from './signals';
import { SignalsTable } from './SignalsTable';
import { isAccessError, useKpis, useLenses, useLoad, useSignals, useWidgets, widgetFor } from './useLensData';

const EMPTY_TEXT: Record<string, string> = {
  open: 'No open signals. Every lens’s objective holds on this load.',
  mine: 'Nothing is assigned to you. Signals on figures you own show here.',
  escalated: 'Nothing is escalated.',
  snoozed: 'Nothing is snoozed.',
  dismissed: 'Nothing has been dismissed.',
  removed: 'No signal was closed by a lens being removed.',
};

/**
 * Signals (`/data/lens`) and one signal (`/data/lens/:signalId`): the list with its filters (state in the panel;
 * severity, lens and company above the list) and sort, beside the selected signal. Filters live in the address
 * (`?show=escalated&sev=3`), which carries names and ids only.
 */
export function SignalsPage() {
  const { signalId } = useParams();
  const [params, setParams] = useSearchParams();
  const { figures } = useRepos();
  const { me } = usePersona();
  const { nameOf } = usePeople();
  const signals = useSignals();
  const lenses = useLenses();
  const kpis = useKpis();
  const widgets = useWidgets();
  const dims = useDataResource('dimensions', () => figures.dimensions());
  const load = useLoad();

  const show = params.get('show');
  const filter = isFilter(show) ? show : 'open';
  const sortParam = params.get('sort');
  const sort: SignalSort = isSort(sortParam) ? sortParam : 'severity';
  const sev = Number(params.get('sev')) as Signal['severity'];
  const severity = sev === 1 || sev === 2 || sev === 3 ? sev : undefined;
  const lensId = params.get('lens') ?? undefined;
  const company = params.get('company') ?? undefined;
  const search = params.toString() ? `?${params.toString()}` : '';

  const companyOf = useMemo(() => {
    const m = new Map(dims.data?.projects.map((p) => [p.name, p.company]) ?? []);
    return (slice: string) => m.get(slice);
  }, [dims.data]);
  const rows = useMemo(
    () => sortSignals(querySignals(signals.data ?? [], { filter, severity, lens: lensId, company }, me?.id, companyOf), sort),
    [signals.data, filter, severity, lensId, company, me, companyOf, sort],
  );
  const selected = signalId ? signals.data?.find((s) => s.id === signalId) : rows[0];
  /* After an action, the signal may leave the list and the next one shows: focus follows to its heading. */
  const [acted, setActed] = useState<string | null>(null);
  const refocus = !!selected && acted !== null && acted !== selected.id;
  usePageTitle(signalId ? (selected?.headline ?? 'Signal') : 'Signals');

  const set = (key: string, value: string | undefined) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
  };

  const body = () => {
    if (signals.error) {
      return isAccessError(signals.error) ? (
        <div className="di-card pad">
          <AccessLock title="Signals are outside your data access." />
        </div>
      ) : (
        <div className="di-card pad">
          <DataUnavailable onRetry={() => void signals.reload()} />
        </div>
      );
    }
    if (!signals.data) {
      return (
        <div className="di-row" aria-hidden="true">
          <div className="di-skel" style={{ flex: '999 1 460px', height: 260 }} />
          <div className="di-skel" style={{ flex: '1 1 340px', height: 260 }} />
        </div>
      );
    }
    const filtered = !!(severity || lensId || company);
    return (
      <div className="di-row di-sig-row">
        <section className="di-card di-sig-list" aria-label={`${FILTER_LABEL[filter]} signals`}>
          {rows.length ? (
            <SignalsTable rows={rows} lenses={lenses.data ?? []} selected={selected?.id} sort={sort} onSort={(s) => set('sort', s === 'severity' ? undefined : s)} search={search} nameOf={nameOf} />
          ) : (
            <EmptyState
              title={filtered ? 'No signals match these filters.' : EMPTY_TEXT[filter]}
              action={
                filtered ? (
                  <Link to={filter === 'open' ? dataPaths.lens : `${dataPaths.lens}?show=${filter}`} className="di-small">
                    Clear the filters
                  </Link>
                ) : null
              }
            />
          )}
        </section>
        <div className="di-sig-side">
          {selected ? (
            <SignalDetail
              key={selected.id}
              signal={selected}
              lens={lenses.data?.find((l) => l.id === selected.lens)}
              kpi={kpis.data?.find((k) => k.id === selected.kpi)}
              kpis={kpis.data}
              autoFocus={refocus}
              onFocused={() => setActed(null)}
              onActed={() => setActed(selected.id)}
              widget={widgetFor(widgets.data, selected.kpi)}
              load={load}
              nameOf={nameOf}
            />
          ) : signalId ? (
            <div className="di-card pad">
              <EmptyState title="This signal is not here.">It may be outside your data access, or its lens was deleted more than 30 days ago.</EmptyState>
            </div>
          ) : null}
        </div>
      </div>
    );
  };

  return (
    <>
      <LensPanel page="signals" filter={filter} />
      <main className="di-main" id="di-main">
        <div className="di-page">
          <div className="di-row center between">
            <h1>Signals</h1>
            {load ? <Stale load={load} /> : null}
          </div>
          <p className="di-muted di-small">Checked on every load · told from the day’s first load · a change counts when two loads agree</p>
          <div className="di-row di-sig-filters" role="group" aria-label="Filter signals">
            <SelectField
              label="Severity"
              value={severity ? String(severity) : ''}
              onChange={(e) => set('sev', e.target.value || undefined)}
              options={[{ value: '', label: 'Any severity' }, ...([3, 2, 1] as const).map((n) => ({ value: String(n), label: SEVERITY[n].label }))]}
            />
            <SelectField label="Lens" value={lensId ?? ''} onChange={(e) => set('lens', e.target.value || undefined)} options={[{ value: '', label: 'Any lens' }, ...(lenses.data ?? []).map((l) => ({ value: l.id, label: l.name }))]} />
            <SelectField
              label="Company"
              value={company ?? ''}
              onChange={(e) => set('company', e.target.value || undefined)}
              options={[{ value: '', label: 'Any company' }, ...(dims.data?.companies ?? []).map((c) => ({ value: c, label: c }))]}
            />
            <SelectField
              label="Sort by"
              value={sort}
              onChange={(e) => set('sort', e.target.value === 'severity' ? undefined : e.target.value)}
              options={[
                { value: 'severity', label: 'Severity, highest first' },
                { value: 'severity_asc', label: 'Severity, lowest first' },
                { value: 'newest', label: 'Newest first' },
                { value: 'oldest', label: 'Longest running first' },
                { value: 'name', label: 'Headline, A to Z' },
              ]}
            />
          </div>
          {body()}
        </div>
      </main>
    </>
  );
}
