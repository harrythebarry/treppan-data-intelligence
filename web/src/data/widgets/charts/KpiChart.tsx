import type { Kpi, WidgetDataOf } from '../../../features/data/types';
import { deltaOf, fmt } from '../format';
import { Sparkline } from './Sparkline';

/** A KPI tile: the value, its change on the last load (in words and colour), the target, and the trend. */
export function KpiChart({ data, kpi }: { data: WidgetDataOf<'kpi'>; kpi: Pick<Kpi, 'up'> }) {
  const { figure, unit } = data;
  const d = deltaOf(figure, unit, kpi.up);
  return (
    <>
      <div className="di-kv">{fmt(figure.value, unit)}</div>
      <div>
        <span className={`di-kd ${d.good ? 'di-up' : 'di-down'}`}>
          <span aria-hidden="true">{d.rising ? '▲' : '▼'} </span>
          <span className="di-sr">{d.rising ? 'Up' : 'Down'} </span>
          {d.text}
        </span>{' '}
        <span className="di-small di-muted">{figure.target !== undefined ? `target ${fmt(figure.target, unit)}` : 'vs last load'}</span>
      </div>
      <Sparkline values={figure.trend} good={d.good} />
    </>
  );
}
