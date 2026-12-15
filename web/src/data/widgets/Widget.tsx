import { Pin, ShieldCheck } from 'lucide-react';
import type { ReactNode } from 'react';
import { isDataError } from '../../features/data/errors';
import type { Filters, Id, Kpi, Widget as WidgetDef, WidgetData } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { DataUnavailable } from '../common/DataUnavailable';
import type { MenuItem } from '../common/Menu';
import { Tag } from '../common/Tag';
import { useRepos } from '../context';
import { usePersona } from '../persona/usePersona';
import { useSheets } from '../sheets/useSheets';
import { useDataResource, usePeople } from '../useData';
import { BarChart } from './charts/BarChart';
import { Checklist } from './charts/Checklist';
import { ColumnsChart } from './charts/ColumnsChart';
import { DataTable } from './charts/DataTable';
import { EntitiesList } from './charts/EntitiesList';
import { KpiChart } from './charts/KpiChart';
import { LineChart } from './charts/LineChart';
import { summarize } from './format';
import { WidgetMenu } from './WidgetMenu';

export interface WidgetProps {
  widgetId: Id;
  /** The page's filters (slicers and cross-filter). */
  filters?: Filters;
  /** Board items for the menu (Move earlier/later, Remove from this board). */
  extraItems?: MenuItem[];
  /** Selecting a bar or a row cross-filters the page; null clears it. */
  onCross?: (label: string | null) => void;
  /** Opens a table row (its ledger and bank lines). */
  onRow?: (key: string) => void;
  /** Draw across the whole grid. */
  wide?: boolean;
}

const filterKey = (f?: Filters) => JSON.stringify(f ?? {});
const sliceOf = (w: WidgetDef) => (w.request.groupBy ? 'Group' : (w.request.slice ?? 'Group'));

/**
 * A figure, chart or table with Brain's widget header: title, status pills (Alert on · Lens · Watching n), the pin
 * (Add to a dashboard), Evidence, and the widget menu. It loads its own definition and data, shows a lock when the
 * persona's access does not cover it, and "Data unavailable" on itself only when the data engine is down.
 */
export function Widget({ widgetId, filters, extraItems, onCross, onRow, wide }: WidgetProps) {
  const repos = useRepos();
  const sheets = useSheets();
  const { sees, access, me } = usePersona();
  const def = useDataResource(`widget:${widgetId}`, () => repos.figures.widget(widgetId), { maxAge: 5 * 60_000 });
  const kpis = useDataResource('kpis', () => repos.figures.kpis(), { maxAge: 5 * 60_000 });
  const w = def.data;
  const kpi: Kpi | undefined = kpis.data?.find((k) => k.id === w?.kpi);
  const visible = !!w && sees({ id: w.kpi, domain: w.domain }, sliceOf(w));
  const data = useDataResource<WidgetData>(w && visible ? `widget-data:${widgetId}:${filterKey(filters)}` : null, () => repos.figures.widgetData(widgetId, filters));
  const alerts = useDataResource('lens:alerts', () => repos.lens.alerts());
  const watches = useDataResource('lens:watches', () => repos.lens.watches());
  const subs = useDataResource('lens:subscriptions', () => repos.lens.subscriptions());
  const { nameOf } = usePeople();

  const cls = `di-w${w?.type === 'kpi' ? ' kpi' : wide || w?.wide ? ' wide' : ''}`;
  if (def.error) {
    return (
      <section className={cls} aria-label="Widget">
        {isDataError(def.error, 'forbidden') || isDataError(def.error, 'out_of_scope') || isDataError(def.error, 'not_found') ? <AccessLock title="This widget is not available" /> : <DataUnavailable onRetry={() => void def.reload()} />}
      </section>
    );
  }
  if (!w || !access) {
    return (
      <section className={cls} aria-busy="true" aria-label="Loading widget">
        <div className="di-skel" style={{ width: '60%' }} />
        <div className="di-skel" style={{ height: 40 }} />
      </section>
    );
  }
  if (!visible) {
    return (
      <section className={cls} aria-label={w.title}>
        <div className="di-whead">
          <h2>{w.title}</h2>
        </div>
        <AccessLock />
      </section>
    );
  }

  const alert = alerts.data?.find((a) => a.widget === w.id);
  const watch = watches.data?.find((x) => x.widget === w.id);
  const lens = subs.data?.some((s) => s.widget === w.id);
  const pills: ReactNode[] = [];
  if (alert) pills.push(<Tag key="alert" tone={alert.status === 'on' ? 'amber' : 'gray'}>{alert.status === 'on' ? 'Alert on' : 'Alert paused'}</Tag>);
  if (lens) pills.push(<Tag key="lens" tone="purple">Lens</Tag>);
  if (watch) pills.push(<Tag key="watch" tone="blue">{`Watching · ${watch.sources.length}`}</Tag>);
  /* The engine tells a figure flagged on this load from one whose definition only waits for finance. */
  if (kpi?.cert === 'review') {
    const waiting = kpi.signoffState !== undefined && kpi.signoffState !== 'under_review';
    pills.push(<Tag key="review" tone={waiting ? 'gray' : 'amber'}>{waiting ? 'Awaiting sign-off' : 'Under review'}</Tag>);
  }
  if (w.route === 'composed') pills.push(<Tag key="route" tone="gray">Composed</Tag>);
  if (w.route === 'exploratory') pills.push(<Tag key="route" tone="red">Exploratory</Tag>);

  let body: ReactNode;
  if (data.error) {
    body = isDataError(data.error, 'data_unavailable') || isDataError(data.error, 'network') ? <DataUnavailable onRetry={() => void data.reload()} /> : isDataError(data.error, 'out_of_scope') || isDataError(data.error, 'forbidden') ? <AccessLock /> : <DataUnavailable onRetry={() => void data.reload()} />;
  } else if (!data.data) {
    body = <div className="di-skel" style={{ height: w.type === 'kpi' ? 56 : 120 }} aria-hidden="true" />;
  } else {
    const d = data.data;
    const summary = summarize(w.title, d);
    switch (d.kind) {
      case 'kpi':
        body = <KpiChart data={d} kpi={kpi ?? { up: true }} />;
        break;
      case 'bar':
        body = <BarChart data={d} summary={summary} selected={filters?.cross ?? null} onSelect={onCross} />;
        break;
      case 'line':
        body = <LineChart data={d} summary={summary} />;
        break;
      case 'columns':
        body = <ColumnsChart data={d} summary={summary} />;
        break;
      case 'table':
        body = <DataTable data={d} caption={summary} onRow={onRow} />;
        break;
      case 'list':
        body = <EntitiesList data={d} summary={summary} />;
        break;
      case 'checklist':
        body = <Checklist data={d} me={me?.id} nameOf={nameOf} />;
        break;
    }
  }

  return (
    <section className={cls} aria-label={w.title} aria-busy={data.loading || undefined}>
      <div className="di-whead">
        <h2>{w.title}</h2>
        <button type="button" className="di-wbtn" aria-label={`Add ${w.title} to a dashboard`} title="Add to a dashboard" onClick={() => sheets.open({ type: 'addToDashboard', widget: w.id })}>
          <Pin size={15} aria-hidden="true" />
        </button>
        <button type="button" className="di-wbtn" aria-label={`Evidence for ${w.title}`} title="Evidence" onClick={() => sheets.open({ type: 'evidence', kpi: w.kpi, slice: sliceOf(w), widget: w.id })}>
          <ShieldCheck size={15} aria-hidden="true" />
        </button>
        <WidgetMenu widget={w} slice={filters?.cross ?? sliceOf(w)} filters={filters} extraItems={extraItems} />
      </div>
      {pills.length ? <div className="di-chips">{pills}</div> : null}
      {body}
    </section>
  );
}
