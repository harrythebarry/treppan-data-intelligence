import { ChartLine, Lock, Plus, X } from 'lucide-react';
import { relation } from '../../../features/data/evidence.gate';
import type { BrainTask } from '../../../features/data/evidence.repository';
import { inBrain } from '../../../features/data/http/evidence';
import { Button } from '../../common/Button';
import { useSoftDelete } from '../../common/useSoftDelete';
import { useRepos } from '../../context';
import { Sparkline } from '../../widgets/charts/Sparkline';
import { fmt } from '../../widgets/format';

const day = (iso: string) => new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });

/**
 * The KPI property of a task: a compact live chip (when raised, now, target, trend), a lock for a reader whose access
 * does not cover the figure, or "Tag a KPI". The owner and raiser change or remove it (remove asks first, Undo puts it back).
 */
export function KpiRow({ task, onEdit }: { task: BrainTask; onEdit: () => void }) {
  const { evidence } = useRepos();
  const softDelete = useSoftDelete();
  const k = task.kpi;
  const may = task.may.edit;
  if (!k) {
    return may ? (
      <button type="button" className="di-prop pl blank" onClick={onEdit}>
        <Plus size={14} aria-hidden="true" />
        <span>Tag a KPI</span>
      </button>
    ) : (
      <span className="di-dpr-n">None</span>
    );
  }
  if (k.visible && k.label && k.now === undefined) {
    return (
      <span className="di-dpr-n">
        {k.label}, {k.slice}: no value on this load
      </span>
    );
  }
  if (!k.visible || !k.unit || k.now === undefined || k.target === undefined) {
    return (
      <span className="di-prop di-kc-lock">
        <Lock size={13} aria-hidden="true" />
        <span>Outside your data access</span>
      </span>
    );
  }
  const unit = k.unit;
  const good = k.direction === 'down' ? k.now <= k.target : k.now >= k.target;
  const remove = () =>
    softDelete({
      confirm: {
        title: 'Remove the KPI tag?',
        body: 'The figure no longer shows on the task, and the gate’s figure part cannot be met until a KPI is tagged again.',
        lost: [`${k.label ?? 'The KPI'} on ${k.slice}, its target and direction`],
        confirmLabel: 'Remove KPI tag',
      },
      remove: () => evidence.untagKpi(task.id, task.version),
      /* Puts back the same tag (when raised, now, its room), not a new one read from today's figure. */
      restore: () => evidence.restoreKpiTag(task.id),
      done: 'KPI tag removed',
    });
  const summary = `${k.label}, ${k.slice}${k.period ? `, ${k.period}` : ''}: when raised ${k.atRaise !== undefined ? fmt(k.atRaise, unit) : 'not recorded'}, now ${fmt(k.now, unit)}, target ${relation(k.direction)} ${fmt(k.target, unit)}${good ? ', on target' : ', short of target'}.`;
  return (
    <div className="di-kc-wrap">
      <div className="di-kc" role="group" aria-label={summary}>
        <div className="di-kc-h">
          <ChartLine size={13} aria-hidden="true" />
          <span className="di-kc-l">{k.label}</span>
          <span className="di-kc-s">
            {k.slice}
            {k.period ? ` · ${k.period}` : ''}
          </span>
          <span className={`di-kc-live${k.load?.stale ? ' stale' : ''}`}>
            <i aria-hidden="true" />
            {k.load?.stale ? 'Stale load' : 'Live'} · {!k.load ? 'latest load' : inBrain(task) ? k.load.label : day(k.load.at)}
          </span>
        </div>
        <div className="di-kc-b">
          <span>
            <small>When raised</small>
            <b className="di-num">{k.atRaise !== undefined ? fmt(k.atRaise, unit) : '–'}</b>
          </span>
          <span>
            <small>Now</small>
            <b className={`di-num ${good ? 'di-up' : 'di-down'}`}>{fmt(k.now, unit)}</b>
          </span>
          <span>
            <small>Target</small>
            <b className="di-num">
              {relation(k.direction)} {fmt(k.target, unit)}
            </b>
          </span>
          {k.trend && k.trend.length > 1 ? (
            <span className="di-kc-sp">
              <Sparkline values={k.trend} good={good} />
            </span>
          ) : null}
        </div>
      </div>
      {may ? (
        <span className="di-row tight center">
          <Button size="sm" variant="ghost" onClick={onEdit}>
            Change
          </Button>
          <button type="button" className="di-iconbtn sm" aria-label="Remove the KPI tag" title="Remove the KPI tag" onClick={() => void remove()}>
            <X size={14} aria-hidden="true" />
          </button>
        </span>
      ) : null}
    </div>
  );
}
