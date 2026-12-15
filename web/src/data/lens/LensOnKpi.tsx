import type { Figure, Kpi, LensGoal } from '../../features/data/types';
import { Tag } from '../common/Tag';
import { against, deltaOf, fmt } from '../widgets/format';
import { breachCount, goalHasLine, goalMark, goalText, lensSummary, monthLabels, VERDICT, type Verdict } from './goal';
import { LensChart } from './LensChart';

export interface LensOnKpiProps {
  kpi: Kpi;
  figure: Figure;
  goal: LensGoal;
  /** Holds, Breached or Not running; left out in a preview of a goal alone. */
  verdict?: Verdict | null;
  /** What the lens slices by, under the chart ("By project"). */
  slice?: string;
  /** `card` on the Lenses grid, `detail` on a signal, `preview` in the lens sheet. */
  variant?: 'card' | 'detail' | 'preview';
  /** Words in place of the goal under the chart ("Lens removed: no objective drawn"). */
  caption?: string;
}

/**
 * The KPI widget with its lens drawn on it: label, value, change on the last load, the six-month trend with the
 * objective as a dashed labelled line, the breach zone shaded, breached months marked, and whether the lens holds.
 * Pure: give it a figure the person may see (the caller checks access and loads it; see `LensKpi`).
 */
export function LensOnKpi({ kpi, figure, goal, verdict, slice, variant = 'card', caption }: LensOnKpiProps) {
  const d = deltaOf(figure, kpi.unit, kpi.up);
  const compared = against(figure);
  const months = monthLabels(figure.trend.length, figure.load.asOf ?? figure.load.at);
  const n = breachCount(goal, figure.trend);
  return (
    <figure className={`di-lz ${variant}`} data-kpi={kpi.id} data-verdict={verdict ?? undefined}>
      <div className="di-lz-h">
        <span className="di-lz-l">{kpi.label}</span>
        {verdict ? <Tag tone={VERDICT[verdict].tone}>{VERDICT[verdict].label}</Tag> : null}
      </div>
      <div className="di-lz-v">
        <span className="di-kv">{fmt(figure.value, kpi.unit)}</span>
        {compared ? (
          <span className={`di-kd ${d.good ? 'di-up' : 'di-down'}`}>
            <span aria-hidden="true">{d.rising ? '▲' : '▼'} </span>
            <span className="di-sr">{d.rising ? 'Up' : 'Down'} </span>
            {d.text}
          </span>
        ) : null}
        <span className="di-small di-muted">{[figure.period, compared].filter(Boolean).join(' · ')}</span>
      </div>
      <LensChart values={figure.trend} labels={months} goal={goal} mark={goalHasLine(goal) ? goalMark(goal, kpi.unit) : undefined} summary={lensSummary(kpi, figure.trend, months, goal, verdict)} />
      <figcaption className="di-lz-cap">
        {caption ?? goalText(goal, kpi.unit)}
        {slice ? ` · ${slice}` : ''}
        {n ? ` · ${n} ${n === 1 ? 'month' : 'months'} in breach` : ''}
      </figcaption>
    </figure>
  );
}
