import type { WidgetDataOf } from '../../../features/data/types';
import { fmt } from '../format';
import { VIZ } from './colors';

/** Lines over the months, with a dashed target, drawn in SVG from tokens. */
export function LineChart({ data, summary }: { data: WidgetDataOf<'line'>; summary: string }) {
  const all = [...data.series.flatMap((s) => s.values), ...(data.target !== undefined ? [data.target] : [])];
  const lo = Math.floor(Math.min(...all) - 2);
  const hi = Math.ceil(Math.max(...all) + 2);
  const span = hi - lo || 1;
  const x0 = 44;
  const x1 = 400;
  const step = data.labels.length > 1 ? (x1 - x0) / (data.labels.length - 1) : 0;
  const y = (v: number) => 20 + ((hi - v) / span) * 120;
  const ticks = [hi, (hi + lo) / 2, lo];
  return (
    <>
      <svg viewBox="0 0 420 170" width="100%" role="img" aria-label={summary}>
        {ticks.map((t, i) => (
          <g key={t}>
            <line className={i === 2 ? 'di-gb' : 'di-gl'} x1={36} x2={410} y1={y(t)} y2={y(t)} />
            <text className="di-ax" x={30} y={y(t) + 4} textAnchor="end">
              {fmt(t, data.unit)}
            </text>
          </g>
        ))}
        {data.target !== undefined ? (
          <>
            <line className="di-tl" x1={36} x2={410} y1={y(data.target)} y2={y(data.target)} strokeDasharray="4 4" />
            <text className="di-tt" x={408} y={y(data.target) - 5} textAnchor="end">
              Target {fmt(data.target, data.unit)}
            </text>
          </>
        ) : null}
        {data.series.map((s) => (
          <polyline key={s.name} points={s.values.map((v, i) => `${x0 + i * step},${y(v).toFixed(1)}`).join(' ')} fill="none" style={{ stroke: VIZ[s.tone] }} strokeWidth={2.2} />
        ))}
        {data.labels.map((l, i) => (
          <text key={l} className="di-ax" x={x0 + i * step} y={160} textAnchor="middle">
            {l}
          </text>
        ))}
      </svg>
      <div className="di-legend" aria-hidden="true">
        {data.series.map((s) => (
          <span key={s.name}>
            <i style={{ background: VIZ[s.tone] }} />
            {s.name}
          </span>
        ))}
      </div>
    </>
  );
}
