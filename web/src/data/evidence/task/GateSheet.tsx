import { useState } from 'react';
import { hasFigure } from '../../../features/data/access';
import { relation } from '../../../features/data/evidence.gate';
import type { BrainTask, EvidenceGate } from '../../../features/data/evidence.repository';
import type { EvidenceDescription, Source } from '../../../features/data/types';
import { Button } from '../../common/Button';
import { SelectField, TextArea } from '../../common/Field';
import { Sheet } from '../../common/Sheet';
import { useToast } from '../../common/toast';
import { useSoftDelete } from '../../common/useSoftDelete';
import { useRepos } from '../../context';
import { usePeople } from '../../useData';
import { fmt } from '../../widgets/format';
import { SourcesField } from '../SourcesField';

/**
 * Mounted when it opens. Define or edit a task's evidence gate: any of three parts, every part chosen must pass before the task closes.
 * The figure part needs a tagged KPI; the evidence part needs a description (written here when there is none).
 * Removing the gate asks first and offers Undo.
 */
export function GateSheet({ open, onOpenChange, task, description }: { open: boolean; onOpenChange: (open: boolean) => void; task: BrainTask; description: EvidenceDescription | null }) {
  const { evidence } = useRepos();
  const toast = useToast();
  const softDelete = useSoftDelete();
  const { people, nameOf } = usePeople();
  const def = task.gate?.definition;
  const k = task.kpi;
  const [figure, setFigure] = useState(def?.figure ?? !!k);
  const [ev, setEv] = useState(def?.evidence ?? true);
  const [rv, setRv] = useState(!!def?.reviewer);
  const [reviewer, setReviewer] = useState(def?.reviewer ?? task.raiser);
  const [what, setWhat] = useState('');
  const [where, setWhere] = useState<Source[]>([{ kind: 'figure', label: 'The figure' }]);
  const [errors, setErrors] = useState<{ parts?: string; what?: string; where?: string }>({});
  const [busy, setBusy] = useState(false);

  const save = async () => {
    const needDesc = ev && !description;
    const errs = {
      ...(!figure && !ev && !rv ? { parts: 'Choose at least one part, or remove the gate.' } : {}),
      ...(needDesc && !what.trim() ? { what: 'Say what to look for: “Evidence found” needs it.' } : needDesc && hasFigure(what) ? { what: 'Name the fact in words, never a figure.' } : {}),
      ...(needDesc && !where.length ? { where: 'Choose where to look.' } : {}),
    };
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setBusy(true);
    try {
      if (needDesc) await evidence.saveEvidenceDescription(task.id, { what: what.trim(), where, by: task.due, confirm: task.owner, draftedFrom: 'manual' });
      const gate: EvidenceGate = { figure: figure && !!k, evidence: ev, ...(rv && reviewer ? { reviewer } : {}) };
      await evidence.setGate(task.id, gate);
      toast.show(def ? 'Evidence gate saved' : 'Evidence gate set: Mark done now checks it');
      onOpenChange(false);
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    if (!def) return;
    const prev = { ...def };
    onOpenChange(false);
    await softDelete({
      confirm: { title: 'Remove the evidence gate?', body: 'Marking the task done will no longer check anything before it closes. You can undo this now.', lost: ['The parts of the gate and any reviewer’s acceptance'], confirmLabel: 'Remove gate' },
      remove: () => evidence.removeGate(task.id, task.version),
      restore: () => evidence.setGate(task.id, prev),
      done: 'Evidence gate removed',
    });
  };

  const figureText = k
    ? k.visible && k.unit && k.target !== undefined
      ? `${k.label} (${k.slice}) reaches ${relation(k.direction)} ${fmt(k.target, k.unit)}`
      : `the tagged KPI (${k.slice}) reaches its target`
    : 'the tagged KPI reaches its target';
  return (
    <Sheet
      open={open}
      onOpenChange={onOpenChange}
      title={def ? 'Edit the evidence gate' : 'Define the evidence gate'}
      description={`${task.id} · ${task.title}. The gate is what must be true before the task can close. Every part you choose must pass. Mark done checks it; closing against it needs a reason.`}
      footer={
        <>
          {def ? (
            <Button variant="danger" onClick={() => void remove()} style={{ marginInlineEnd: 'auto' }}>
              Remove gate
            </Button>
          ) : null}
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="primary" onClick={() => void save()} disabled={busy}>
            Save gate
          </Button>
        </>
      }
    >
      <fieldset className="di-fieldset di-box" style={{ padding: 0, gap: 0 }} aria-describedby={errors.parts ? 'di-gate-err' : undefined}>
        <legend className="di-sr">Parts of the gate</legend>
        <label className={`di-opt${k ? '' : ' dis'}`}>
          <input type="checkbox" checked={figure && !!k} disabled={!k} onChange={(e) => setFigure(e.target.checked)} />
          <span className="di-grow">
            <b>1 · Figure</b>: {figureText}
            <span className="di-note" style={{ display: 'block' }}>
              {k ? 'Met when the task is done and a load after it was raised reaches the target.' : 'Tag a KPI on the task first.'}
            </span>
          </span>
        </label>
        <label className="di-opt">
          <input type="checkbox" checked={ev} onChange={(e) => setEv(e.target.checked)} />
          <span className="di-grow">
            <b>2 · Evidence found</b>: {description ? description.what : 'what to look for, and where'}
            <span className="di-note" style={{ display: 'block' }}>
              {description ? `Where to look: ${description.where.map((w) => w.label).join(' · ')}` : 'No description yet: write it below'}
            </span>
          </span>
        </label>
        <label className="di-opt">
          <input type="checkbox" checked={rv} onChange={(e) => setRv(e.target.checked)} />
          <span className="di-grow">
            <b>3 · Reviewer accepts</b>
            <span className="di-note" style={{ display: 'block' }}>
              A named person accepts the work{rv && reviewer ? `: ${nameOf(reviewer)}` : ''}
            </span>
          </span>
        </label>
      </fieldset>
      {errors.parts ? (
        <p className="di-alert" id="di-gate-err" role="alert">
          {errors.parts}
        </p>
      ) : null}
      {rv ? <SelectField label="Reviewer" value={reviewer} onChange={(e) => setReviewer(e.target.value)} options={people.map((p) => ({ value: p.id, label: `${p.name} · ${p.title}` }))} /> : null}
      {ev && !description ? (
        <>
          <TextArea label="What to look for (needed for “Evidence found”)" rows={2} value={what} error={errors.what} onChange={(e) => setWhat(e.target.value)} />
          <SourcesField value={where} onChange={setWhere} error={errors.where} disableFigure={!k} />
        </>
      ) : null}
    </Sheet>
  );
}
