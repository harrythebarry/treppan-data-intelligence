import { hasFigure, withoutFigures } from '../../features/data/access';
import type { Kpi, TaskDraft, Unit } from '../../features/data/types';
import { fromInput } from '../lens/goal';

/** Brain's draft title from a figure: names and a direction, never a figure ("Raise collections vs plan on Tréppan Tower to its target"). */
export function draftTitle(kpi: Pick<Kpi, 'label' | 'up'>, slice: string): string {
  return withoutFigures(`${kpi.up ? 'Raise' : 'Bring down'} ${kpi.label.toLowerCase()} on ${slice === 'Group' ? 'the group' : slice} to its target`);
}

export interface RaiseTaskErrors {
  title?: string;
  target?: string;
  due?: string;
  what?: string;
}

/** A date as `<input type="date">` holds it, `days` from now. */
export function dateInput(days: number, now = Date.now()): string {
  const d = new Date(now + days * 86_400_000);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

/** What blocks raising the task: a title that is empty or holds a figure, no target, a day that is past, nothing to look for. */
export function validateRaiseTask(f: { title: string; target: string; due: string; what: string }, unit: Unit, today = dateInput(0)): RaiseTaskErrors {
  const e: RaiseTaskErrors = {};
  if (!f.title.trim()) e.title = 'Give the task a title.';
  else if (hasFigure(f.title)) e.title = 'A title names people and directions, never a figure.';
  if (fromInput(f.target, unit) === undefined) e.target = 'Set a target: the task closes when the figure reaches it.';
  if (!/^\d{4}-\d{2}-\d{2}$/.test(f.due)) e.due = 'Choose a due date.';
  else if (f.due < today) e.due = 'Choose a due date from today on.';
  if (!f.what.trim()) e.what = 'Say what to look for.';
  return e;
}

/** Where the task goes, as a person reads it: "Finance operations › Receivables". */
export function placeWords(draft: Pick<TaskDraft, 'projects'> | undefined, project: string, area: string): string {
  const p = draft?.projects.find((x) => x.id === project);
  const a = p?.areas.find((x) => x.id === area);
  return p ? `${p.name}${a ? ` › ${a.name}` : ''}` : '';
}

/** The people a task can go to: whoever the figure already belongs to first, then everyone else. */
export function ownerOptions(draft: Pick<TaskDraft, 'owners'> | undefined, people: readonly { id: string; name: string }[]): { value: string; label: string }[] {
  const first = (draft?.owners ?? []).flatMap((id) => people.filter((p) => p.id === id));
  return [...first, ...people.filter((p) => !first.includes(p))].map((p) => ({ value: p.id, label: p.name }));
}
