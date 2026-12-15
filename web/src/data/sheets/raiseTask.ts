import { hasFigure, withoutFigures } from '../../features/data/access';
import type { Kpi } from '../../features/data/types';

/** Brain's draft title from a figure: names and a direction, never a figure ("Raise collections vs plan on Tréppan Tower to its target"). */
export function draftTitle(kpi: Pick<Kpi, 'label' | 'up'>, slice: string): string {
  return withoutFigures(`${kpi.up ? 'Raise' : 'Bring down'} ${kpi.label.toLowerCase()} on ${slice === 'Group' ? 'the group' : slice} to its target`);
}

export interface RaiseTaskErrors {
  title?: string;
  target?: string;
  what?: string;
}

/** What blocks raising the task: an empty title or one with a figure, no target, nothing to look for. */
export function validateRaiseTask(f: { title: string; target: string; what: string }): RaiseTaskErrors {
  const e: RaiseTaskErrors = {};
  if (!f.title.trim()) e.title = 'Give the task a title.';
  else if (hasFigure(f.title)) e.title = 'A title names people and directions, never a figure.';
  if (!f.target.trim() || !Number.isFinite(Number(f.target.replace(/[%,\s]/g, '')))) e.target = 'Set a target: the task closes when the figure reaches it.';
  if (!f.what.trim()) e.what = 'Say what to look for.';
  return e;
}
