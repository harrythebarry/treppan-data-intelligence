import { useState } from 'react';
import type { LensGoalOp, LensKind, Slice } from '../../features/data/types';
import { Button } from '../common/Button';
import { SelectField, TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { useDataResource } from '../useData';
import { hasFigure } from '../../features/data/access';
import { GOAL_OPS, unitWord } from '../lens/goal';
import { goalOf, objectiveFor, proposalName, startGoal } from '../lens/lensForm';
import type { SheetRequest } from './useSheets';

type Req = Extract<SheetRequest, { type: 'lens' }>;

/** The kind of lens a rule makes: the name starts with it. */
const kindOf = (op: LensGoalOp): LensKind => (op === 'norise' ? 'trend' : op === 'none' ? 'quality' : 'threshold');
const KIND_WORD: Partial<Record<LensKind, string>> = { trend: 'trend', quality: 'records', threshold: 'threshold' };

/**
 * Watch a figure with a lens: subscribe to the lens already on it, or propose a new one (the KPI's owner approves).
 * The objective's sentence starts from what the lens checks, so the two do not disagree.
 */
export function LensSheet({ request, onClose }: { request: Req; onClose: () => void }) {
  const repos = useRepos();
  const toast = useToast();
  const { can } = usePersona();
  const w = useDataResource(`widget:${request.widget}`, () => repos.figures.widget(request.widget));
  const kpis = useDataResource('kpis', () => repos.figures.kpis());
  const lenses = useDataResource('lens:lenses', () => repos.lens.lenses());
  const subs = useDataResource('lens:subscriptions', () => repos.lens.subscriptions());
  const kpi = kpis.data?.find((k) => k.id === w.data?.kpi);
  const existing = lenses.data?.find((l) => l.status === 'active' && !!w.data && l.watches.kpis.includes(w.data.kpi));
  const subscribed = !!existing && !!subs.data?.some((s) => s.lens === existing.id && s.widget === request.widget);
  const [objective, setObjective] = useState<string | null>(null);
  const [rule, setRule] = useState<{ op: LensGoalOp; value: string } | null>(null);
  const [slice, setSlice] = useState<Slice>('project');
  const [days, setDays] = useState('7');
  const [busy, setBusy] = useState(false);
  const { op, value } = rule ?? (kpi ? startGoal(kpi) : { op: 'none' as const, value: '' });
  const kind = kindOf(op);
  const goal = goalOf({ op, value }, kpi);
  const line = op === 'min' || op === 'max';
  const valueError = line && rule && goal.value === undefined ? 'Give the line as a number.' : null;
  const obj = objective ?? (kpi ? objectiveFor(kpi.label, op, slice) : '');
  /* A lens's name carries no figure (the repository refuses one): the suggestion writes a period in words. */
  const [nameEdit, setNameEdit] = useState<string | null>(null);
  const name = nameEdit ?? (w.data ? proposalName(w.data.title, KIND_WORD[kind] ?? kind) : '');
  const nameError = hasFigure(name) ? 'A lens’s name carries names and directions, never a figure.' : null;

  const subscribe = async () => {
    if (!existing) return;
    try {
      await repos.lens.subscribe(existing.id, request.widget);
      toast.show(`Subscribed to the lens “${existing.name}”`, { link: { label: 'Open Data Lens', to: dataPaths.lens } });
      onClose();
    } catch (e) {
      toast.error(e);
    }
  };
  const propose = async () => {
    if (!w.data || !kpi || !obj.trim() || !name.trim() || nameError) return;
    if (line && goal.value === undefined) return setRule({ op, value });
    setBusy(true);
    try {
      const l = await repos.lens.createLens({
        name: name.trim(),
        objective: obj.trim(),
        kind,
        kpi: kpi.id,
        goal,
        watches: { boards: [], kpis: [kpi.id], tables: [] },
        rule: { kind, text: obj.trim(), ...(goal.value !== undefined ? { threshold: goal.value } : {}) },
        slice,
        audience: { groups: ['The KPI’s owner', 'Project leads', 'Board followers'], people: [] },
        escalateAfterDays: Number(days),
        owner: kpi?.owner ?? 'The KPI’s owner',
      });
      toast.show(l.status === 'proposed' ? `Proposed to ${l.owner}: it runs once they approve` : `Lens “${l.name}” created`);
      onClose();
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Watch with a lens"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={busy || !kpi || !obj.trim() || !name.trim() || !!nameError} onClick={() => void propose()}>
            {can('lensManage') ? 'Create lens' : `Propose to ${kpi?.owner ?? 'the owner'}`}
          </Button>
        </>
      }
    >
      <p className="di-muted">A lens is shared: it holds an objective for everyone, has an owner, and tells the right people. Use one that already watches this figure, or propose a new one.</p>
      {existing ? (
        <div className="di-hint">
          <span className="di-small" style={{ color: 'var(--primary)', fontWeight: 500 }}>
            Already watching this figure
          </span>
          <b style={{ fontWeight: 500 }}>{existing.name}</b>
          <span className="di-small di-muted">
            {existing.objective} · owner {existing.owner}
          </span>
          <Button size="sm" variant={subscribed ? 'default' : 'primary'} disabled={subscribed} onClick={() => void subscribe()} style={{ alignSelf: 'flex-start' }}>
            {subscribed ? 'Subscribed' : 'Subscribe to its signals'}
          </Button>
        </div>
      ) : null}
      <h3>Or propose a new lens</h3>
      <TextField label="Name" value={name} onChange={(e) => setNameEdit(e.target.value)} error={nameError} />
      <TextField label="Objective, as a sentence that should hold" value={obj} onChange={(e) => setObjective(e.target.value)} />
      <div className="di-grid di-g-3">
        <SelectField label="Holds when it is" value={op} onChange={(e) => setRule({ op: e.target.value as LensGoalOp, value })} options={GOAL_OPS} />
        {line ? <TextField label={`Line${kpi ? ` (${unitWord(kpi.unit)})` : ''}`} inputMode="decimal" value={value} onChange={(e) => setRule({ op, value: e.target.value })} placeholder="Required" error={valueError} /> : null}
        <SelectField label="By" value={slice} onChange={(e) => setSlice(e.target.value as Slice)} options={[{ value: 'project', label: 'Project' }, { value: 'company', label: 'Company' }]} />
        <SelectField label="Escalate after" value={days} onChange={(e) => setDays(e.target.value)} options={['3', '7', '14'].map((d) => ({ value: d, label: `${d} days` }))} />
      </div>
      <span className="di-small di-muted">Tells the KPI’s owner, each project’s lead and the board’s followers. {can('lensManage') ? 'It runs from the next load.' : `${kpi?.owner ?? 'The owner'} reviews a new lens before it runs.`}</span>
    </Sheet>
  );
}
