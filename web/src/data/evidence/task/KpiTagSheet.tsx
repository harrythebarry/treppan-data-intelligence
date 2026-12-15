import { useMemo, useState } from 'react';
import { trackedSlices } from '../../../features/data/access';
import { reaches, relation } from '../../../features/data/evidence.gate';
import type { BrainTask, KpiDirection } from '../../../features/data/evidence.repository';
import { Button } from '../../common/Button';
import { SelectField, TextField } from '../../common/Field';
import { Sheet } from '../../common/Sheet';
import { useToast } from '../../common/toast';
import { useRepos } from '../../context';
import { usePersona } from '../../persona/usePersona';
import { useDataResource } from '../../useData';
import { fmt } from '../../widgets/format';
import { fromInput, toInput, unitWord } from './target';

/**
 * Mounted when it opens. Tag or change the KPI on a task: a KPI the person sees, its slice, the direction and a target (required). Only KPIs
 * and slices the person's access covers are offered; colleagues whose access does not cover it see a lock on the task.
 */
export function KpiTagSheet({ open, onOpenChange, task }: { open: boolean; onOpenChange: (open: boolean) => void; task: BrainTask }) {
  const repos = useRepos();
  const toast = useToast();
  const { sees, access } = usePersona();
  const kpis = useDataResource('kpis', () => repos.figures.kpis());
  const dims = useDataResource('dimensions', () => repos.figures.dimensions());
  const cur = task.kpi?.visible ? task.kpi : undefined;
  const [kpi, setKpi] = useState(cur?.kpi ?? '');
  const [slice, setSlice] = useState(cur?.slice ?? 'Group');
  const [direction, setDirection] = useState<KpiDirection>(cur?.direction ?? 'up');
  const [target, setTarget] = useState(cur?.unit ? toInput(cur.target, cur.unit) : '');
  const [errors, setErrors] = useState<{ kpi?: string; target?: string }>({});
  const [busy, setBusy] = useState(false);

  const me = access?.person.id ?? '';
  const choices = useMemo(() => (kpis.data ?? []).filter((k) => sees(k, 'Group') || trackedSlices(access?.tracked ?? [], me, k.id).length > 0), [kpis.data, sees, access, me]);
  const k = choices.find((x) => x.id === kpi);
  const slices = useMemo(() => {
    if (!k) return ['Group'];
    if (sees(k, 'Group')) return ['Group', ...(dims.data?.projects.map((p) => p.name) ?? [])];
    return trackedSlices(access?.tracked ?? [], me, k.id);
  }, [k, sees, dims.data, access, me]);

  const fig = useDataResource(k && slices.includes(slice) ? `figure:${k.id}:${slice}` : null, () => repos.figures.figure(kpi, slice));
  const value = k ? fromInput(target, k.unit) : Number.NaN;

  const choose = (id: string) => {
    setKpi(id);
    const next = choices.find((x) => x.id === id);
    if (!next) return;
    setDirection(next.up ? 'up' : 'down');
    if (next.target !== undefined) setTarget(toInput(next.target, next.unit));
    const allowed = sees(next, 'Group') ? null : trackedSlices(access?.tracked ?? [], me, next.id);
    if (allowed && !allowed.includes(slice)) setSlice(allowed[0] ?? 'Group');
    setErrors({});
  };

  const save = async () => {
    const errs = { ...(k ? {} : { kpi: 'Choose a KPI.' }), ...(k && !Number.isFinite(value) ? { target: 'Set a target: the gate waits for the figure to reach it.' } : {}) };
    setErrors(errs);
    if (Object.keys(errs).length || !k) return;
    setBusy(true);
    try {
      await repos.evidence.tagKpi(task.id, { kpi: k.id, slice, target: value, direction }, task.version);
      toast.show(cur ? 'KPI tag changed' : `${k.label} tagged on ${task.id}`);
      onOpenChange(false);
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet
      open={open}
      onOpenChange={onOpenChange}
      title={task.kpi ? 'Change the tagged KPI' : 'Tag a KPI'}
      description={`${task.id} · ${task.title}. The KPI shows live on the task to people whose access covers it, and the evidence gate can wait for it to reach its target.`}
      footer={
        <>
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="primary" onClick={() => void save()} disabled={busy}>
            {task.kpi ? 'Save' : 'Tag KPI'}
          </Button>
        </>
      }
    >
      <SelectField label="KPI" value={kpi} error={errors.kpi} onChange={(e) => choose(e.target.value)} options={[{ value: '', label: 'Choose a KPI' }, ...choices.map((x) => ({ value: x.id, label: x.label }))]} />
      <div className="di-grid di-g-2">
        <SelectField label="Slice" value={slice} onChange={(e) => setSlice(e.target.value)} options={slices.map((s) => ({ value: s, label: s }))} disabled={!k} />
        <SelectField
          label="Direction"
          value={direction}
          onChange={(e) => setDirection(e.target.value === 'down' ? 'down' : 'up')}
          options={[
            { value: 'up', label: 'Raise it to at least' },
            { value: 'down', label: 'Bring it down to at most' },
          ]}
        />
        <TextField label={`Target${k ? ` (${unitWord(k.unit)})` : ''}`} inputMode="decimal" value={target} error={errors.target} placeholder="Required" onChange={(e) => setTarget(e.target.value)} />
      </div>
      <div className="di-stack">
        <span className="di-small di-muted">How it will show on the task</span>
        {!k ? (
          <div className="di-empty">Choose a KPI to see it here with its target.</div>
        ) : fig.error ? (
          <p className="di-alert">This figure is outside your access on {slice}.</p>
        ) : fig.data ? (
          <div className="di-kc">
            <div className="di-kc-h">
              <span className="di-kc-l">{k.label}</span>
              <span className="di-kc-s">{slice}</span>
            </div>
            <div className="di-kc-b">
              <span>
                <small>Now</small>
                <b className="di-num">{fmt(fig.data.value, k.unit)}</b>
              </span>
              <span>
                <small>Target</small>
                <b className="di-num">{Number.isFinite(value) ? `${relation(direction)} ${fmt(value, k.unit)}` : '–'}</b>
              </span>
              <span>
                <small>Today</small>
                <b>{Number.isFinite(value) ? (reaches(fig.data.value, value, direction) ? 'Reaches it' : 'Short of it') : '–'}</b>
              </span>
            </div>
          </div>
        ) : (
          <div className="di-skel" style={{ height: 64 }} aria-hidden="true" />
        )}
      </div>
      <span className="di-note">Only KPIs your access covers are offered. Colleagues whose access does not cover it see “Outside your data access” on the task.</span>
    </Sheet>
  );
}
