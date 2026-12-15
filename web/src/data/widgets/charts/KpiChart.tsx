import type { Kpi, WidgetDataOf } from '../../../features/data/types';
import { deltaOf, fmt, known } from '../format';
import { Sparkline } from './Sparkline';

/**
 * A KPI tile: the value, its change on the last load (in words and colour), the target, and the trend. A figure cut
 * to part of the group says which part; a figure with nothing to compare with shows no change.
 */
export function KpiChart({ data, kpi }: { data: WidgetDataOf<'kpi'>; kpi: Pick<Kpi, 'up'> }) {
  const { figure, unit } = data;
  const compared = known(figure.value) && (known(figure.change) || known(figure.prev));
  const d = deltaOf(figure, unit, kpi.up);
  const against = figure.compareLabel ? `vs ${figure.compareLabel}` : 'vs last load';
  return (
    <>
      <div className="di-kv">{fmt(figure.value, unit)}</div>
      <div>
        {compared ? (
          <>
            <span className={`di-kd ${d.good ? 'di-up' : 'di-down'}`}>
              <span aria-hidden="true">{d.rising ? '▲' : '▼'} </span>
              <span className="di-sr">{d.rising ? 'Up' : 'Down'} </span>
              {d.text}
            </span>{' '}
          </>
        ) : null}
        <span className="di-small di-muted">{figure.target !== undefined ? `target ${fmt(figure.target, unit)}` : compared ? against : known(figure.value) ? '' : 'No figure in the records'}</span>
      </div>
      {figure.within?.length ? <div className="di-small di-muted">{`${figure.within.join(', ')} only`}</div> : null}
      <Sparkline values={figure.trend} good={d.good} />
    </>
  );
}
