/** The tasks a decision raises, as they are written: rules and shapes (drawn by `DecisionTasks.tsx`). */
import type { DecisionTaskInput, Kpi, Person, Room } from '../../features/data/types';
import { hasFigure } from '../../features/data/access';
import { fromInput } from '../lens/goal';
import { dateInput } from '../sheets/raiseTask';

/** A task being written: the target as it is typed. */
export interface TaskRow {
  key: number;
  title: string;
  owner: string;
  due: string;
  target: string;
}
export type TaskRowErrors = Partial<Record<'title' | 'due' | 'target', string>>;
/** As many as a decision takes. */
export const MAX_TASKS = 10;

export const newTaskRow = (key: number, owner: string): TaskRow => ({ key, title: '', owner, due: dateInput(14), target: '' });

/** What stops a task being proposed, as the engine would refuse it. */
export function taskRowErrors(t: TaskRow, unit: Kpi['unit'], today = dateInput(0)): TaskRowErrors {
  const e: TaskRowErrors = {};
  if (!t.title.trim()) e.title = 'Give the task a title.';
  else if (hasFigure(t.title)) e.title = 'A title names people and directions, never a figure.';
  if (!/^\d{4}-\d{2}-\d{2}$/.test(t.due)) e.due = 'Choose a due date.';
  else if (t.due < today) e.due = 'Choose a due date from today on.';
  if (fromInput(t.target, unit) === undefined) e.target = 'Set a target.';
  return e;
}

export const taskInput = (t: TaskRow, kpi: Kpi): DecisionTaskInput => ({ title: t.title.trim(), owner: t.owner, due: t.due, target: fromInput(t.target, kpi.unit) ?? 0, direction: kpi.up ? 'min' : 'max' });

/** People for a task: the room's members first, then everyone else. */
export function taskOwners(room: Pick<Room, 'members'>, people: readonly Person[]): { value: string; label: string }[] {
  const inRoom = (p: Person) => room.members.some((m) => m.person === p.id);
  return [...people.filter(inRoom), ...people.filter((p) => !inRoom(p))].map((p) => ({ value: p.id, label: inRoom(p) ? p.name : `${p.name} (not in the room)` }));
}
