import { Plus, X } from 'lucide-react';
import type { DecisionTask, Kpi, Room, Tone } from '../../features/data/types';
import { Button } from '../common/Button';
import { SelectField, TextField } from '../common/Field';
import { Tag } from '../common/Tag';
import { unitWord } from '../lens/goal';
import { dateInput } from '../sheets/raiseTask';
import { usePeople } from '../useData';
import { fmt } from '../widgets/format';
import { dueLabel } from './rules';
import { MAX_TASKS, newTaskRow, taskOwners, type TaskRow, type TaskRowErrors } from './taskRows';

/** The tasks a decision will raise, written with it. */
export function TaskRows({ room, kpi, rows, errors, onChange }: { room: Room; kpi: Kpi; rows: TaskRow[]; errors: Record<number, TaskRowErrors>; onChange: (rows: TaskRow[]) => void }) {
  const { people } = usePeople();
  const set = (key: number, patch: Partial<TaskRow>) => onChange(rows.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  const add = () => onChange([...rows, newTaskRow(Math.max(0, ...rows.map((r) => r.key)) + 1, room.owner)]);
  return (
    <fieldset className="di-fieldset di-room-tasks">
      <legend>Tasks it raises (optional)</legend>
      <p className="di-note">Raised in Brain when the room closes with this decision. Each is tracked on the room’s figure and is verified when that figure reaches its target.</p>
      {rows.map((t, i) => (
        <div key={t.key} className="di-room-task" role="group" aria-label={`Task ${i + 1}`}>
          <TextField label="What has to be done" value={t.title} onChange={(e) => set(t.key, { title: e.target.value })} error={errors[t.key]?.title} />
          <div className="di-grid di-room-task-more">
            <SelectField label="Owner" value={t.owner} onChange={(e) => set(t.key, { owner: e.target.value })} options={taskOwners(room, people)} />
            <TextField label="Due" type="date" min={dateInput(0)} value={t.due} onChange={(e) => set(t.key, { due: e.target.value })} error={errors[t.key]?.due} />
            <TextField label={`Target: ${kpi.up ? 'at least' : 'at most'} (${unitWord(kpi.unit)})`} inputMode="decimal" value={t.target} onChange={(e) => set(t.key, { target: e.target.value })} error={errors[t.key]?.target} />
          </div>
          <button type="button" className="di-btn ghost sm" onClick={() => onChange(rows.filter((r) => r.key !== t.key))} aria-label={`Take out task ${i + 1}`}>
            <X size={14} aria-hidden="true" />
            Take out
          </button>
        </div>
      ))}
      {rows.length < MAX_TASKS ? (
        <Button size="sm" icon={<Plus size={14} aria-hidden="true" />} onClick={add} style={{ alignSelf: 'flex-start' }}>
          {rows.length ? 'Add another task' : 'Add a task'}
        </Button>
      ) : null}
    </fieldset>
  );
}

const STATE: Record<DecisionTask['state'], { label: string; tone: Tone }> = {
  proposed: { label: 'Raised on closing', tone: 'gray' },
  raising: { label: 'Being raised', tone: 'blue' },
  raised: { label: 'Raised', tone: 'green' },
  refused: { label: 'Not raised', tone: 'red' },
};

/** A decision's tasks and how far each has come. */
export function DecisionTaskList({ tasks, kpi }: { tasks: DecisionTask[]; kpi?: Kpi }) {
  const { nameOf } = usePeople();
  return (
    <div className="di-room-dtasks">
      <span className="di-small di-muted">{tasks.some((t) => t.state !== 'proposed') ? 'Tasks from this decision' : 'Tasks it raises when the room closes with it'}</span>
      <ul className="di-room-dis">
        {tasks.map((t) => (
          <li key={t.id} className="di-small">
            <span className="di-room-dtask">
              <span className="di-grow">
                {t.title}
                <span className="di-muted di-room-sub">
                  {nameOf(t.owner)} · due {dueLabel(t.due)}
                  {kpi ? ` · target ${(t.direction ?? (kpi.up ? 'min' : 'max')) === 'min' ? 'at least' : 'at most'} ${fmt(t.target, kpi.unit)}` : ''}
                </span>
                {t.problem ? <span className="di-room-sub">{t.problem}</span> : null}
              </span>
              <Tag tone={STATE[t.state].tone}>{STATE[t.state].label}</Tag>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
