import { useState } from 'react';
import { isDataError } from '../../features/data/errors';
import { extendedRooms } from '../../features/data/http/rooms';
import type { EvidenceRef, Room } from '../../features/data/types';
import { Button } from '../common/Button';
import { Checkbox, TextArea } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { TaskRows } from './DecisionTasks';
import { useRoom } from './roomContext';
import { evidenceKey } from './rules';
import { taskInput, taskRowErrors, type TaskRow, type TaskRowErrors } from './taskRows';

/**
 * Propose a decision. It needs evidence attached: the shared chart, an answer card, a transaction set or a document.
 * It may name the tasks it raises, so members agree to the work with the words (the data engine; not in the mocks).
 */
export function ProposeSheet({ room, choices, initialText, onClose, onProposed }: { room: Room; choices: EvidenceRef[]; initialText: string; onClose: () => void; onProposed: () => void }) {
  const { rooms } = useRepos();
  const { kpi } = useRoom();
  const extended = extendedRooms(rooms);
  const toast = useToast();
  const [text, setText] = useState(initialText);
  const [picked, setPicked] = useState<Set<string>>(() => new Set());
  const [errors, setErrors] = useState<{ text?: string; evidence?: string }>({});
  const [tasks, setTasks] = useState<TaskRow[]>([]);
  const [taskErrors, setTaskErrors] = useState<Record<number, TaskRowErrors>>({});
  const [busy, setBusy] = useState(false);

  const toggle = (k: string) => {
    setErrors((e) => ({ ...e, evidence: undefined }));
    setPicked((s) => {
      const n = new Set(s);
      if (n.has(k)) n.delete(k);
      else n.add(k);
      return n;
    });
  };

  const propose = async () => {
    const evidence = choices.filter((c) => picked.has(evidenceKey(c)));
    const errs = { ...(text.trim() ? {} : { text: 'Write the decision.' }), ...(evidence.length ? {} : { evidence: 'Attach evidence first: a decision rests on the data.' }) };
    setErrors(errs);
    const wrong = kpi ? Object.fromEntries(tasks.map((t) => [t.key, taskRowErrors(t, kpi.unit)] as const).filter(([, e]) => Object.keys(e).length)) : {};
    setTaskErrors(wrong);
    if (errs.text || errs.evidence || Object.keys(wrong).length) return;
    setBusy(true);
    try {
      if (extended && kpi) await extended.proposeDecision(room.id, text.trim(), evidence, tasks.map((t) => taskInput(t, kpi)));
      else await rooms.proposeDecision(room.id, text.trim(), evidence);
      toast.show('Decision proposed. Members are asked to agree or disagree');
      onProposed();
      onClose();
    } catch (e) {
      if (isDataError(e, 'needs_evidence')) setErrors({ evidence: 'Attach evidence first: a decision rests on the data.' });
      else toast.error(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Propose a decision"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={busy} onClick={() => void propose()}>
            Propose
          </Button>
        </>
      }
    >
      <TextArea label="The decision" value={text} onChange={(e) => setText(e.target.value)} rows={3} error={errors.text} placeholder="For example: hold the broker incentive while collections are below plan" autoFocus />
      <fieldset className="di-fieldset" aria-invalid={errors.evidence ? true : undefined} aria-describedby={errors.evidence ? 'room-propose-ev' : undefined}>
        <legend>Evidence it rests on (needed)</legend>
        {choices.map((c) => (
          <Checkbox key={evidenceKey(c)} label={c.label} checked={picked.has(evidenceKey(c))} onChange={() => toggle(evidenceKey(c))} />
        ))}
        {errors.evidence ? (
          <p className="di-alert" id="room-propose-ev">
            {errors.evidence}
          </p>
        ) : null}
      </fieldset>
      {extended && kpi ? <TaskRows room={room} kpi={kpi} rows={tasks} errors={taskErrors} onChange={setTasks} /> : null}
      <p className="di-note">Members agree or disagree; a disagreement needs a reason. You can withdraw the proposal until the room closes.</p>
    </Sheet>
  );
}
