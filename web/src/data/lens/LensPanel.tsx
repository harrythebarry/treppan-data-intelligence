import { Link } from 'react-router-dom';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { useDataResource } from '../useData';
import { FILTER_LABEL, matchesFilter, SIGNAL_FILTERS, type SignalFilterId } from './signals';
import { useLenses, useSignals } from './useLensData';

/** The week's page. Here, not in `dataPaths`: the shared list belongs to the app. */
export const LENS_MONDAY = `${dataPaths.lens}/monday`;

export type LensPage = 'monday' | 'signals' | 'lenses' | 'alerts' | 'watches';

/**
 * The Data Lens panel: the signal filters with their counts, all lenses, and the person's own alerts and watches.
 * Without "Data Lens: receive signals" only the person's own pages show.
 */
export function LensPanel({ page, filter }: { page: LensPage; filter?: SignalFilterId }) {
  const { home } = useRepos();
  const { can, me } = usePersona();
  const lensOn = can('lens');
  const signals = useSignals(lensOn);
  const lenses = useLenses(lensOn);
  const summary = useDataResource('home:summary', () => home.summary());
  const count = (f: SignalFilterId) => signals.data?.filter((s) => matchesFilter(s, f, me?.id)).length;
  const item = (to: string, label: string, on: boolean, n?: number) => (
    <Link key={to} to={to} className={`di-navitem${on ? ' on' : ''}`} aria-current={on ? 'page' : undefined}>
      <span>{label}</span>
      {n !== undefined ? <span className="di-n">{n}</span> : null}
    </Link>
  );
  return (
    <nav className="di-panel" aria-label="Data Lens">
      {lensOn ? (
        <>
          <h4>Signals</h4>
          {item(LENS_MONDAY, 'The week', page === 'monday')}
          {SIGNAL_FILTERS.filter((f) => f !== 'removed' || (count(f) ?? 0) > 0 || filter === f).map((f) =>
            item(f === 'open' ? dataPaths.lens : `${dataPaths.lens}?show=${f}`, FILTER_LABEL[f], page === 'signals' && filter === f, count(f)),
          )}
          <h4>Lenses</h4>
          {item(dataPaths.lenses, 'All lenses', page === 'lenses', lenses.data?.length)}
        </>
      ) : null}
      <h4>Yours</h4>
      {item(dataPaths.alerts, 'My alerts', page === 'alerts', summary.data?.alerts)}
      {item(dataPaths.watches, 'My watches', page === 'watches', summary.data?.watches)}
    </nav>
  );
}
