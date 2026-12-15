import type { Id, Lens, LensGoal } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { DataUnavailable } from '../common/DataUnavailable';
import { useRepos } from '../context';
import { usePersona } from '../persona/usePersona';
import { useDataResource } from '../useData';
import { draftVerdict, lensVerdict, sliceLabel, type Verdict } from './goal';
import { LensOnKpi, type LensOnKpiProps } from './LensOnKpi';
import { isAccessError, useKpis } from './useLensData';

/**
 * `LensOnKpi` with its reads: the KPI's definition and its group figure, asked only when the person's access covers
 * the KPI (otherwise a lock, and no figure ever reaches the page). A lens gives the goal, verdict and slice; a draft
 * (the lens sheet's preview, `draft`) gives `kpi` and `goal` and is drawn as if it were running, with no verdict until
 * its line has a number. A KPI with no lens running on it (`kpi` without `draft`) takes `verdict` and `caption` as
 * given: a signal whose lens was removed is "Not running", never "Holds".
 */
export function LensKpi({
  lens,
  kpi: kpiId,
  goal,
  draft,
  verdict: given,
  caption,
  variant = 'card',
  empty,
}: {
  lens?: Pick<Lens, 'kpi' | 'goal' | 'status' | 'holds' | 'slice' | 'deletedAt' | 'checked'> & { kind?: Lens['kind'] };
  kpi?: Id;
  goal?: LensGoal;
  draft?: boolean;
  verdict?: Verdict | null;
  caption?: string;
  variant?: LensOnKpiProps['variant'];
  empty?: string;
}) {
  const { figures } = useRepos();
  const { sees } = usePersona();
  const kpis = useKpis();
  const id = kpiId ?? lens?.kpi ?? '';
  const def = kpis.data?.find((k) => k.id === id);
  const visible = !!def && sees(def);
  const fig = useDataResource(visible ? `figure:${id}:Group` : null, () => figures.figure(id));
  const g = goal ?? lens?.goal ?? { op: 'none' };

  if (!id) return <div className={`di-lz ${variant} di-lz-empty`}>{empty ?? 'Choose a KPI to see it here with the objective drawn on it.'}</div>;
  if (kpis.error) return <div className={`di-lz ${variant} di-lz-empty`}><DataUnavailable onRetry={() => void kpis.reload()} /></div>;
  if (!def) return <div className={`di-lz ${variant} di-lz-empty`}><div className="di-skel" style={{ height: 96 }} aria-hidden="true" /></div>;
  if (!visible || isAccessError(fig.error)) {
    return (
      <div className={`di-lz ${variant} di-lz-empty`} data-kpi={id}>
        <span className="di-lz-l">{def.label}</span>
        <AccessLock>the figure and the objective are not shown</AccessLock>
      </div>
    );
  }
  if (fig.error) return <div className={`di-lz ${variant} di-lz-empty`}><span className="di-lz-l">{def.label}</span><DataUnavailable onRetry={() => void fig.reload()} /></div>;
  if (!fig.data) return <div className={`di-lz ${variant} di-lz-empty`} aria-busy="true"><span className="di-lz-l">{def.label}</span><div className="di-skel" style={{ height: 96 }} aria-hidden="true" /></div>;
  const verdict = given !== undefined ? given : draft ? draftVerdict(g, fig.data) : lens ? lensVerdict({ ...lens, goal: g }, fig.data) : null;
  return <LensOnKpi kpi={def} figure={fig.data} goal={g} verdict={verdict} slice={lens ? sliceLabel(lens.slice) : undefined} variant={variant} caption={caption} />;
}
