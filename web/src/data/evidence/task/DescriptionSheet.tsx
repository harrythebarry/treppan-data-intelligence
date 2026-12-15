import { useState } from 'react';
import { hasFigure } from '../../../features/data/access';
import type { BrainTask } from '../../../features/data/evidence.repository';
import { inBrain, liveEvidence } from '../../../features/data/http/evidence';
import type { EvidenceDescription, Source } from '../../../features/data/types';
import { Button } from '../../common/Button';
import { SelectField, TextArea, TextField } from '../../common/Field';
import { Sheet } from '../../common/Sheet';
import { useToast } from '../../common/toast';
import { useRepos } from '../../context';
import { useDataResource, usePeople } from '../../useData';
import { SourcesField } from '../SourcesField';

/**
 * Mounted when it opens. Add or edit "How we will know it is done": what to look for (in words, never a figure), where to look, by when, and
 * who can confirm. It can start from a playbook. Editing keeps the earlier version in the task's history.
 */
export function DescriptionSheet({ open, onOpenChange, task, description }: { open: boolean; onOpenChange: (open: boolean) => void; task: BrainTask; description: EvidenceDescription | null }) {
  const { evidence } = useRepos();
  const toast = useToast();
  const { people } = usePeople();
  const playbooks = useDataResource('evidence:playbooks', () => evidence.playbooks());
  const [playbook, setPlaybook] = useState('');
  const [what, setWhat] = useState(description?.what ?? '');
  const [where, setWhere] = useState<Source[]>(() => description?.where ?? (task.kpi ? [{ kind: 'figure', label: 'The figure' }] : []));
  const [by, setBy] = useState(description?.by?.slice(0, 10) ?? task.due.slice(0, 10));
  const [confirm, setConfirm] = useState(description?.confirm ?? task.owner);
  const [errors, setErrors] = useState<{ what?: string; where?: string }>({});
  const [busy, setBusy] = useState(false);
  const live = liveEvidence(evidence);

  const draft = async () => {
    if (!live) return;
    setBusy(true);
    try {
      const d = await live.draftDescription(task.id);
      setWhat(d.what);
      setWhere(d.where);
      if (d.by) setBy(d.by.slice(0, 10));
      if (d.confirm) setConfirm(d.confirm);
      setPlaybook(d.playbook ?? '');
      toast.show('Drafted from the task: read it, then save');
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };

  const applyPlaybook = (id: string) => {
    setPlaybook(id);
    const p = playbooks.data?.find((x) => x.id === id);
    if (p) {
      setWhat(p.what);
      setWhere(p.where);
    }
  };
  const save = async () => {
    const errs = {
      ...(!what.trim() ? { what: 'Say what to look for.' } : hasFigure(what) ? { what: 'Name the fact in words, never a figure: the target sits on the task’s KPI.' } : {}),
      ...(where.length ? {} : { where: 'Choose at least one place to look.' }),
    };
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setBusy(true);
    try {
      await evidence.saveEvidenceDescription(
        task.id,
        { what: what.trim(), where, ...(by ? { by } : {}), ...(confirm ? { confirm } : {}), draftedFrom: playbook ? 'playbook' : (description?.draftedFrom ?? 'manual') },
        description?.version,
      );
      toast.show(description ? 'Description saved; the earlier version is kept' : 'Description added: the task can now be checked');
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
      title={description ? 'Edit how we will know it is done' : 'Add how we will know it is done'}
      description={`${inBrain(task) ? '' : `${task.id} · `}${task.title}. ${description ? 'The earlier version is kept in the task’s history.' : inBrain(task) ? 'It says what is looked for, and where, when the task is marked done.' : 'Without a description, the task closes as not verified.'}`}
      footer={
        <>
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="primary" onClick={() => void save()} disabled={busy}>
            Save
          </Button>
        </>
      }
    >
      <SelectField
        label="Start from a playbook"
        value={playbook}
        onChange={(e) => applyPlaybook(e.target.value)}
        options={[{ value: '', label: 'Keep what is written' }, ...(playbooks.data ?? []).map((p) => ({ value: p.id, label: p.name }))]}
      />
      {live ? (
        <Button size="sm" onClick={() => void draft()} disabled={busy} style={{ alignSelf: 'flex-start' }}>
          Draft it from the task
        </Button>
      ) : null}
      <TextArea label="What to look for" value={what} error={errors.what} hint="The fact that proves it done, in names and directions, never a figure." onChange={(e) => setWhat(e.target.value)} />
      <SourcesField value={where} onChange={setWhere} error={errors.where} disableFigure={!task.kpi} />
      <div className="di-grid di-g-2">
        <TextField label="By when" type="date" value={by} onChange={(e) => setBy(e.target.value)} />
        <SelectField label="Who can confirm" value={confirm} onChange={(e) => setConfirm(e.target.value)} options={[{ value: '', label: 'Nobody named' }, ...people.map((p) => ({ value: p.id, label: p.name }))]} />
      </div>
    </Sheet>
  );
}
