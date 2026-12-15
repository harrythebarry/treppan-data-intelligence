import type { LensGoal } from '../../features/data/types';
import { breaches, goalHasLine } from './goal';
import { labelSpot, labelWidth } from './lensChartLayout';

const W = 300;
const H = 104;
const L = 8;
const R = 8;
const T = 14;
const B = 18;

/**
 * A trend with a lens drawn on it: the objective as a dashed, labelled line, the breach side shaded, breached points
 * marked. Every colour is a class on the theme's tokens, so it follows light and dark. `summary` is what a screen
 * reader hears (role="img").
 */
export function LensChart({ values, labels, goal, mark, summary }: { values: readonly number[]; labels: readonly string[]; goal?: LensGoal; mark?: string; summary: string }) {
  if (values.length < 2) return null;
  const line = goalHasLine(goal) ? goal : null;
  let lo = Math.min(...values, line ? line.value : Infinity);
  let hi = Math.max(...values, line ? line.value : -Infinity);
  const pad = (hi - lo || Math.abs(hi) || 1) * 0.14;
  lo -= pad;
  hi += pad;
  const x = (i: number) => L + (i * (W - L - R)) / (values.length - 1);
  const y = (v: number) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const bad = breaches(goal, values);
  const gy = line ? y(line.value) : 0;
  const spot = line && mark ? labelSpot(values.map((v, i) => ({ x: x(i), y: y(v) })), gy, labelWidth(mark), { left: L, right: W - R, top: T, bottom: H - B }) : null;
  return (
    <svg className="di-lz-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={summary}>
      {line ? (
        <>
          {line.op === 'min' ? (
            <rect className="di-lz-zone" x={L} y={gy} width={W - L - R} height={Math.max(0, H - B - gy)} />
          ) : (
            <rect className="di-lz-zone" x={L} y={T} width={W - L - R} height={Math.max(0, gy - T)} />
          )}
          <line className="di-lz-goal" x1={L} x2={W - R} y1={gy} y2={gy} />
          {mark && spot ? (
            <text className="di-lz-gt" x={spot.x} y={spot.y} textAnchor={spot.anchor}>
              {mark}
            </text>
          ) : null}
        </>
      ) : null}
      <polyline className="di-lz-line" points={values.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ')} />
      {values.map((v, i) => (
        <circle key={i} className={bad[i] ? 'di-lz-pt bad' : 'di-lz-pt'} data-breach={bad[i] ? 'true' : undefined} cx={x(i)} cy={y(v)} r={bad[i] ? 3.3 : 2.3} />
      ))}
      {labels.map((m, i) => (
        <text key={`${m}-${i}`} className="di-ax" x={x(i)} y={H - 4} textAnchor={i === 0 ? 'start' : i === labels.length - 1 ? 'end' : 'middle'}>
          {m}
        </text>
      ))}
    </svg>
  );
}
