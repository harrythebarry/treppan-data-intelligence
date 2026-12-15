import { useMemo, useState } from 'react';
import type { Lens, LensGoalOp, LensKind, Slice } from '../../features/data/types';
import { Button } from '../common/Button';
import { Checkbox, SelectField, TextArea, TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { usePersona } from '../persona/usePersona';
import { AUDIENCE_GROUPS, ESCALATE_DAYS, GOAL_OPS, LENS_KINDS, SLICES, unitWord } from './goal';
import { draftOf, goalForKpi, goalOf, inputOf, resetsGoal, validateLens, type LensDraft, type LensErrors } from './lensForm';
import { LensKpi } from './LensKpi';
import { isInHand } from './signals';
import { useKpis, useSignals } from './useLensData';

/**
 * Create or edit a lens. Every lens is tied to a KPI and holds it to a goal; the preview draws the KPI's widget with
 * the lens on it and follows the KPI, the rule and the value as they change. Without "Data Lens: manage lenses" a new
 * lens is proposed to the KPI's owner and runs once approved.
 *
 * Choosing another KPI resets the goal to that KPI's (its target, or an empty value to type) when editing, when the
 * unit changes, or while the goal is untouched; a lens with signals in hand keeps its KPI. Changing a field clears its
 * error.
 */
export function LensEditSheet({ lens, onClose }: { lens?: Lens; onClose: () => void }) {
  const repos = useRepos();
  const toast = useToast();
  const { can, sees, me } = usePersona();
  const kpis = useKpis();
  const signals = useSignals();
  const visible = useMemo(() => (kpis.data ?? []).filter((k) => sees(k)), [kpis.data, sees]);
  const [edits, setEdits] = useState<Partial<LensDraft>>({});
  const [goalTouched, setGoalTouched] = useState(!!lens);
  const [errors, setErrors] = useState<LensErrors>({});
  const [busy, setBusy] = useState(false);
  const base = useMemo(() => draftOf(lens, kpis.data ?? [], me?.name ?? 'Data administrator'), [lens, kpis.data, me]);
  const d: LensDraft = { ...base, ...edits };
  const kpi = kpis.data?.find((k) => k.id === d.kpi);
  const goal = goalOf(d, kpi);
  const numeric = d.op === 'min' || d.op === 'max';
  const owners = [...new Set([...(kpis.data ?? []).map((k) => k.owner), 'Data administrator', ...(me ? [me.name] : []), d.owner].filter(Boolean))];
  /** Signals still in hand keep the lens on its KPI (the repository refuses the change too). */
  /** A lens that came with the product: what it checks is fixed; its name, audience and escalation can change. */
  const shipped = !!lens?.shipped;
  const kpiLocked = !!lens && (signals.data ?? []).some((s) => s.lens === lens.id && isInHand(s));
  const set = (patch: Partial<LensDraft>) => {
    setEdits((e) => ({ ...e, ...patch }));
    const cleared = Object.keys(patch).flatMap((k) => (k === 'op' ? ['value'] : k === 'groups' ? ['audience'] : [k]));
    if (cleared.some((k) => k in errors)) setErrors((e) => Object.fromEntries(Object.entries(e).filter(([k]) => !cleared.includes(k))) as LensErrors);
  };

  const chooseKpi = (id: string) => {
    const k = kpis.data?.find((x) => x.id === id);
    const reset = !!k && resetsGoal(kpi, k, !!lens, goalTouched);
    set({ kpi: id, ...(k && reset ? goalForKpi(k) : {}), ...(k && !edits.owner && !lens ? { owner: k.owner } : {}) });
  };

  const save = async () => {
    const errs = validateLens(d, kpi);
    if (shipped) for (const k of ['kpi', 'value', 'objective'] as const) delete errs[k];
    setErrors(errs);
    if (Object.keys(errs).length || (!kpi && !shipped)) {
      const first = Object.keys(errs)[0];
      document.querySelector<HTMLElement>(`[data-field="${first}"] input, [data-field="${first}"] select, [data-field="${first}"] textarea`)?.focus();
      return;
    }
    setBusy(true);
    try {
      if (lens) {
        const patch = shipped || !kpi ? { name: d.name.trim(), audience: { groups: d.groups, people: lens.audience.people }, escalateAfterDays: Number(d.days) } : inputOf(d, kpi, lens);
        await repos.lens.updateLens(lens.id, patch, lens.version);
        toast.show(`Lens “${d.name.trim()}” saved. Changes apply from the next load`);
      } else if (kpi) {
        const l = await repos.lens.createLens(inputOf(d, kpi));
        toast.show(l.status === 'proposed' ? `Lens “${l.name}” proposed. It runs once ${l.owner} approves` : `Lens “${l.name}” created. It runs from the next load`);
      }
      onClose();
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };

  const verb = lens ? 'Save changes' : can('lensManage') ? 'Create lens' : 'Propose lens';
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={lens ? 'Edit lens' : 'New lens'}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={busy || !kpis.data} onClick={() => void save()}>
            {verb}
          </Button>
        </>
      }
    >
      <p className="di-muted">
        Every lens is tied to a KPI and holds it to an objective, drawn on the KPI’s widget wherever it shows. It tells its audience when the objective stops holding.{' '}
        {lens ? 'Changes apply from the next load.' : can('lensManage') ? 'It runs from the next load.' : 'It is proposed to the KPI’s owner and runs once they approve.'}
      </p>
      {shipped ? <p className="di-note">This lens came with the product: what it checks is fixed. Change its name, who it tells and when it escalates, or make a lens of your own to hold the KPI to another line.</p> : null}
      <form
        className="di-stack"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <div data-field="name">
          <TextField label="Name" value={d.name} onChange={(e) => set({ name: e.target.value })} placeholder="For example: Collections against plan" error={errors.name} required aria-required="true" />
        </div>
        <div data-field="objective">
          <TextArea label="Objective, as a sentence that should hold" rows={2} value={d.objective} onChange={(e) => set({ objective: e.target.value })} placeholder="Every project collects at least 90% of the instalments due each month" error={errors.objective} disabled={shipped} required aria-required="true" />
        </div>
        <div className="di-grid di-g-2">
          <div data-field="kpi">
            <SelectField
              label="KPI (required)"
              value={d.kpi}
              onChange={(e) => chooseKpi(e.target.value)}
              options={[{ value: '', label: 'Choose a KPI' }, ...visible.map((k) => ({ value: k.id, label: k.label })), ...(lens && !visible.some((k) => k.id === lens.kpi) ? [{ value: lens.kpi, label: `${kpis.data?.find((k) => k.id === lens.kpi)?.label ?? lens.kpi} (outside your access)`, disabled: true }] : [])]}
              error={errors.kpi}
              aria-required="true"
              disabled={shipped || kpiLocked}
              hint={shipped ? undefined : kpiLocked ? 'It has signals in hand on this KPI: close them, or make a new lens for another KPI.' : 'Only KPIs your access covers.'}
            />
          </div>
          <SelectField label="Kind" value={d.kind} disabled={shipped} onChange={(e) => set({ kind: e.target.value as LensKind })} options={LENS_KINDS} />
          <SelectField
            label="Holds when the KPI is"
            value={d.op}
            disabled={shipped}
            onChange={(e) => {
              setGoalTouched(true);
              set({ op: e.target.value as LensGoalOp });
            }}
            options={GOAL_OPS}
          />
          <div data-field="value">
            <TextField
              label={`Value${kpi && numeric ? ` (${unitWord(kpi.unit)})` : ''}`}
              inputMode="decimal"
              value={numeric ? d.value : ''}
              disabled={!numeric || shipped}
              onChange={(e) => {
                setGoalTouched(true);
                set({ value: e.target.value });
              }}
              placeholder={numeric ? 'For example: 90' : 'No number needed'}
              error={errors.value}
              hint={!shipped && kpi && numeric && kpi.target === undefined ? 'This KPI has no target: type the line you hold it to.' : undefined}
            />
          </div>
        </div>
        <div className="di-lens-prev" aria-live="polite">
          <span className="di-small di-muted">Preview: the KPI’s widget with this lens on it</span>
          <LensKpi key={d.kpi} lens={kpi ? { kpi: kpi.id, goal, status: 'active', holds: true, slice: d.slice } : undefined} draft variant="preview" empty="Choose a KPI to see it here with the objective drawn on it." />
        </div>
        <div className="di-grid di-g-2">
          <SelectField label="Slice: what a signal is about" value={d.slice} disabled={shipped} onChange={(e) => set({ slice: e.target.value as Slice })} options={SLICES} />
          <SelectField label="Escalate" value={d.days} onChange={(e) => set({ days: e.target.value })} options={[...new Set<number>([...ESCALATE_DAYS, Number(d.days)])].sort((a, b) => a - b).map((n) => ({ value: String(n), label: n === 0 ? 'Immediately' : `After ${n} days` }))} />
        </div>
        <fieldset className="di-fieldset inline" data-field="audience" aria-describedby={errors.audience ? 'di-lens-aud-e' : undefined}>
          <legend>Tells</legend>
          {AUDIENCE_GROUPS.map((g) => (
            <Checkbox key={g} label={g} checked={d.groups.includes(g)} onChange={(e) => set({ groups: e.target.checked ? [...d.groups, g] : d.groups.filter((x) => x !== g) })} />
          ))}
          {errors.audience ? (
            <span className="di-err di-small" id="di-lens-aud-e" role="alert">
              {errors.audience}
            </span>
          ) : null}
        </fieldset>
        <div className="di-grid di-g-2">
          <TextField label="Rule, in words (optional)" value={d.rule} disabled={shipped} onChange={(e) => set({ rule: e.target.value })} placeholder="Plan against actual, by project" />
          <TextField label="Also watches raw tables (optional)" value={d.tables} disabled={shipped} onChange={(e) => set({ tables: e.target.value })} placeholder="instalment_schedule, bank" />
        </div>
        <SelectField label="Owner" value={d.owner} disabled={shipped} onChange={(e) => set({ owner: e.target.value })} options={owners.map((o) => ({ value: o, label: o }))} hint="The team that keeps the lens. A new lens is reviewed by the KPI’s owner." />
      </form>
    </Sheet>
  );
}
