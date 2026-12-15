/**
 * The reads the Data Lens pages share. Keys are the app's shared ones (`lens:lenses`, `kpis`, ...), so the sidebar,
 * the widgets and these pages ask once.
 */
import { isDataError } from '../../features/data/errors';
import type { Id, Widget } from '../../features/data/types';
import { useRepos } from '../context';
import { useDataResource } from '../useData';

export function useLenses(enabled = true) {
  const { lens } = useRepos();
  return useDataResource(enabled ? 'lens:lenses' : null, () => lens.lenses());
}

export function useSignals(enabled = true) {
  const { lens } = useRepos();
  return useDataResource(enabled ? 'lens:signals' : null, () => lens.signals());
}

export function useSubscriptions(enabled = true) {
  const { lens } = useRepos();
  return useDataResource(enabled ? 'lens:subscriptions' : null, () => lens.subscriptions());
}

export function useKpis() {
  const { figures } = useRepos();
  return useDataResource('kpis', () => figures.kpis());
}

export function useWidgets() {
  const { figures } = useRepos();
  return useDataResource('widgets', () => figures.widgets());
}

/** The active load (data date), from Home's summary the sidebar already reads. */
export function useLoad() {
  const { home } = useRepos();
  const s = useDataResource('home:summary', () => home.summary());
  return s.data?.load;
}

/** Whether an error means "not yours to see" (a lock) rather than "the data engine is down" (try again). */
export const isAccessError = (e: unknown): boolean => isDataError(e, 'forbidden') || isDataError(e, 'out_of_scope') || isDataError(e, 'not_owner');

/** The widget a KPI is raised, alerted or subscribed from: its KPI tile, else any widget on it. */
export const widgetFor = (widgets: readonly Widget[] | undefined, kpi: Id): Widget | undefined =>
  widgets?.find((w) => w.kpi === kpi && w.type === 'kpi') ?? widgets?.find((w) => w.kpi === kpi);
