import { describe, expect, it } from 'vitest';
import { draftTitle, validateRaiseTask } from './raiseTask';

describe('raising a task from a figure', () => {
  it('drafts a title with names and a direction, and no figure', () => {
    expect(draftTitle({ label: 'Collections vs plan', up: true }, 'Tréppan Tower')).toBe('Raise collections vs plan on Tréppan Tower to its target');
    expect(draftTitle({ label: 'Over 90 days', up: false }, 'Group')).toBe('Bring down over days on the group to its target');
  });

  it('refuses a figure in the title and requires a target', () => {
    expect(validateRaiseTask({ title: 'Collect 90%', target: '', what: 'x' })).toEqual({
      title: 'A title names people and directions, never a figure.',
      target: 'Set a target: the task closes when the figure reaches it.',
    });
    expect(validateRaiseTask({ title: 'Collect the overdue instalments', target: '90%', what: 'Collections reach target' })).toEqual({});
  });
});
