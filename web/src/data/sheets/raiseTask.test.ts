import { describe, expect, it } from 'vitest';
import { draftTitle, ownerOptions, placeWords, validateRaiseTask } from './raiseTask';

describe('raising a task from a figure', () => {
  it('drafts a title with names and a direction, and no figure', () => {
    expect(draftTitle({ label: 'Collections vs plan', up: true }, 'Tréppan Tower')).toBe('Raise collections vs plan on Tréppan Tower to its target');
    expect(draftTitle({ label: 'Over 90 days', up: false }, 'Group')).toBe('Bring down over days on the group to its target');
  });

  it('refuses a figure in the title and requires a target', () => {
    expect(validateRaiseTask({ title: 'Collect 90%', target: '', due: '2026-12-31', what: 'x' }, 'pct', '2026-12-15')).toEqual({
      title: 'A title names people and directions, never a figure.',
      target: 'Set a target: the task closes when the figure reaches it.',
    });
    expect(validateRaiseTask({ title: 'Collect the overdue instalments', target: '90%', due: '2026-12-31', what: 'Collections reach target' }, 'pct', '2026-12-15')).toEqual({});
  });

  it('requires a due date from today on', () => {
    const f = { title: 'Collect the overdue instalments', target: '90', what: 'x' };
    expect(validateRaiseTask({ ...f, due: '' }, 'pct', '2026-12-15').due).toBe('Choose a due date.');
    expect(validateRaiseTask({ ...f, due: '2026-12-14' }, 'pct', '2026-12-15').due).toBe('Choose a due date from today on.');
    expect(validateRaiseTask({ ...f, due: '2026-12-15' }, 'pct', '2026-12-15')).toEqual({});
  });

  it('offers the people the figure belongs to first, and says where the task goes', () => {
    const people = [{ id: 'a', name: 'A' }, { id: 'b', name: 'B' }, { id: 'c', name: 'C' }];
    expect(ownerOptions({ owners: ['c', 'gone'] }, people).map((o) => o.value)).toEqual(['c', 'a', 'b']);
    const draft = { projects: [{ id: 'p', name: 'Finance operations', areas: [{ id: 'r', name: 'Receivables' }] }] };
    expect(placeWords(draft, 'p', 'r')).toBe('Finance operations › Receivables');
    expect(placeWords(draft, 'p', '')).toBe('Finance operations');
    expect(placeWords(undefined, 'p', 'r')).toBe('');
  });
});
