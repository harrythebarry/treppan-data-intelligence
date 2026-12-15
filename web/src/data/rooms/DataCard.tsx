import type { DataAttachment } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { useRepos } from '../context';
import { useDataResource } from '../useData';
import { Sparkline } from '../widgets/charts/Sparkline';
import { deltaOf, fmt } from '../widgets/format';
import { dataBadge } from './rules';

/**
 * A figure put in a message: a snapshot (values of the load it was posted on), live for some days (current values),
 * or a live one that has expired (its last values, "Was live until ..."). A reader whose access does not cover the
 * figure sees the access lock instead.
 */
export function DataCard({ data }: { data: DataAttachment }) {
  const { figures } = useRepos();
  const kpis = useDataResource('kpis', () => figures.kpis(), { maxAge: 5 * 60_000 });
  const up = kpis.data?.find((k) => k.id === data.kpi)?.up ?? true;
  const v = data.values;
  if (!v) {
    return (
      <div className="di-room-data" data-mode="locked" role="group" aria-label="A figure in this message">
        <span className="di-small di-muted">A figure posted here</span>
        <AccessLock />
      </div>
    );
  }
  const d = deltaOf(v, v.unit, up);
  const badge = dataBadge(data);
  return (
    <div className="di-room-data" data-mode={data.status} role="group" aria-label={`${data.title}: ${badge}`}>
      <div className="di-row center tight between">
        <span className="di-room-data-t">{data.title}</span>
        <span className={`di-room-badge ${data.status}`}>
          {data.status === 'live' ? <i aria-hidden="true" /> : null}
          {badge}
        </span>
      </div>
      <div className="di-row center tight">
        <span className="di-kv di-num">{fmt(v.value, v.unit)}</span>
        <span className={`di-kd ${d.good ? 'di-up' : 'di-down'}`}>
          <span aria-hidden="true">{d.rising ? '▲' : '▼'} </span>
          <span className="di-sr">{d.rising ? 'Up' : 'Down'} </span>
          {d.text}
        </span>
        <span className="di-small di-muted">{v.target !== undefined ? `target ${fmt(v.target, v.unit)}` : 'vs the load before'}</span>
      </div>
      <Sparkline values={v.trend} good={d.good} />
      <span className="di-note">
        {data.status === 'expired' ? `Frozen at its last live values, load of ${v.load.label}` : data.status === 'live' ? `Current values, load of ${v.load.label} · posted on the load of ${data.load.label}` : 'Values frozen when it was posted'}
      </span>
    </div>
  );
}
