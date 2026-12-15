import type { WidgetDataOf } from '../../../features/data/types';
import { fmt, known } from '../format';
import { VIZ } from './colors';

/** The points of a line, broken where the records give no figure (a week with nothing due). */
function runs(values: (number | null)[]): [number, number][][] {
  const out: [number, number][][] = [[]];
  values.forEach((v, i) => (known(v) ? out[out.length - 1].push([i, v]) : out.push([])));
  return out.filter((r) => r.length);
}

/** How many labels fit under the axis without touching: short ones ("Nov"), and ones with a year. */
const fits = (labels: string[]) => (labels.some((l) => l.length > 6) ? 5 : 6);

/** Lines over the months, with a dashed target, drawn in SVG from tokens. */
export function LineChart({ data, summary }: { data: WidgetDataOf<'line'>; summary: string }) {
  const all = [...data.series.flatMap((s) => s.values), ...(data.target !== undefined ? [data.target] : [])].filter(known);
  if (!all.length) return <div className="di-empty">No figures for this period.</div>;
  const lo = Math.floor(Math.min(...all) - 2);
  const hi = Math.ceil(Math.max(...all) + 2);
  const span = hi - lo || 1;
  /* The widest figure beside the axis ("AED 142.9M", "−AED 1,204.5M") decides its room: about 6 units a letter. */
  const ticks = [hi, (hi + lo) / 2, lo];
  const left = Math.max(8, Math.max(...ticks.map((t) => fmt(t, data.unit).length)) * 6 - 30);
  const x0 = 44 + left;
  const x1 = 400;
  const step = data.labels.length > 1 ? (x1 - x0) / (data.labels.length - 1) : 0;
  const y = (v: number) => 20 + ((hi - v) / span) * 120;
  const every = Math.ceil(data.labels.length / fits(data.labels));
  return (
    <>
      <svg viewBox="0 0 420 170" width="100%" role="img" aria-label={summary}>
        {ticks.map((t, i) => (
          <g key={t}>
            <line className={i === 2 ? 'di-gb' : 'di-gl'} x1={36 + left} x2={410} y1={y(t)} y2={y(t)} />
            <text className="di-ax" x={30 + left} y={y(t) + 4} textAnchor="end">
              {fmt(t, data.unit)}
            </text>
          </g>
        ))}
        {data.target !== undefined ? (
          <>
            <line className="di-tl" x1={36 + left} x2={410} y1={y(data.target)} y2={y(data.target)} strokeDasharray="4 4" />
            <text className="di-tt" x={408} y={y(data.target) - 5} textAnchor="end">
              Target {fmt(data.target, data.unit)}
            </text>
          </>
        ) : null}
        {data.series.flatMap((s) =>
          runs(s.values).map((run) =>
            run.length > 1 ? (
              <polyline key={`${s.name}:${run[0][0]}`} points={run.map(([i, v]) => `${x0 + i * step},${y(v).toFixed(1)}`).join(' ')} fill="none" style={{ stroke: VIZ[s.tone] }} strokeWidth={2.2} />
            ) : (
              <circle key={`${s.name}:${run[0][0]}`} cx={x0 + run[0][0] * step} cy={y(run[0][1])} r={3} style={{ fill: VIZ[s.tone] }} />
            ),
          ),
        )}
        {data.labels.map((l, i) => (data.labels.length - 1 - i) % every ? null : (
          <text key={l} className="di-ax" x={x0 + i * step} y={160} textAnchor={i === data.labels.length - 1 && data.labels.length > 1 && l.length > 6 ? 'end' : 'middle'}>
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
