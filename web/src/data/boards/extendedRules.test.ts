import { describe, expect, it } from 'vitest';
import type { Board } from '../../features/data/types';
import { canEditBoard, canTransferBoard, deleteRule, editBlockedReason, groupBoards, scopeName, withFilters } from './boardRules';
import { actionWords, audienceWords, isWorkTile, layoutWords, placeLabel, sendingWords } from './extendedRules';

const audience = (members: number, noFinance: number) => audienceWords({ members, noFinance, withoutBoards: 0, basis: '' });

describe('publishing, in words', () => {
  it('says how many see a board, and how many of them see none of its figures', () => {
    expect(audience(0, 0)).toContain('Nobody there has opened the app yet');
    expect(audience(6, 0)).toBe('6 people there have Databoards. Each of them sees at least one of its figures.');
    expect(audience(6, 1)).toContain('1 of them sees no finance figures');
    expect(audience(6, 4)).toContain('4 of them see no finance figures');
    expect(audience(3, 3)).toContain('All of them see no finance figures');
    expect(audience(1, 1)).toBe('1 person there has Databoards. They see no finance figures on it: every tile is locked for them.');
  });

  it('names a place by its level', () => {
    expect(placeLabel({ scope: 'group', name: 'The group' })).toContain('everyone');
    expect(placeLabel({ scope: 'department', ref: 'd', name: 'Group Finance' })).toBe('Department: Group Finance');
  });

  it('keeps a published copy with the place it is for, not among the person’s own boards, and not editable', () => {
    const b = (id: string, over: Partial<Board>) => ({ id, owner: 'rania', scope: 'mine', pages: [], ...over }) as unknown as Board;
    const copy = b('copy', { scope: 'department', publishedFrom: 'own', place: 'Group Finance' });
    const g = groupBoards([b('own', {}), copy, b('late', { scope: 'department', owner: 'karim' }), b('first', { scope: 'department', owner: 'karim', isDefault: true })], 'rania');
    expect(g.mine.map((x) => x.id)).toEqual(['own']);
    expect(g.department.map((x) => x.id)).toEqual(['first', 'copy', 'late']);
    expect(canEditBoard(copy, 'rania')).toBe(false);
    expect(canTransferBoard(copy, 'rania', true)).toBe(false);
    expect(editBlockedReason(copy, 'rania', 'Rania')).toContain('Change the original');
    expect(deleteRule(copy, 'rania', 'Rania')).toMatchObject({ allowed: false });
    expect(scopeName(copy)).toBe('Group Finance');
  });

  it('leaves a finance view to Finance: opened and followed, never changed or deleted', () => {
    const view = { id: 'view-cash', owner: 'rania', scope: 'group', standard: true, pages: [] } as unknown as Board;
    expect(groupBoards([view], 'rania').finance).toHaveLength(1);
    expect(canEditBoard(view, 'rania')).toBe(false);
    expect(deleteRule(view, 'rania', 'x').allowed).toBe(false);
  });
});

describe('sending and history, in words', () => {
  it('says when and how a board is sent', () => {
    expect(sendingWords({ cadence: 'weekly', weekday: 3, hour: 8, channels: ['app', 'email'] })).toBe('Every Thursday at 08:00, Dubai time, in the app and by email');
    expect(sendingWords({ cadence: 'monthly', hour: 18, channels: ['whatsapp'] })).toBe('The first of every month at 18:00, Dubai time, by WhatsApp');
  });

  it('names what happened to a layout, and an action it does not know as a change', () => {
    expect(actionWords({ action: 'widget.added' })).toBe('Tile added');
    expect(actionWords({ action: 'something.new' })).toBe('Changed');
    expect(layoutWords({ pages: [{ name: 'A', tiles: ['x', 'y'] }, { name: 'B', tiles: [] }] })).toBe('2 pages, 2 tiles');
  });

  it('puts saved filters in the address in place of the slicers, keeping the page', () => {
    expect(withFilters(new URLSearchParams('page=p2&company=Trading'), { project: 'Treppan Tower' }).toString()).toBe('page=p2&project=Treppan+Tower');
  });

  it('knows a work tile from a figure', () => {
    expect([isWorkTile('wk-project-x'), isWorkTile('w-ar-open')]).toEqual([true, false]);
  });
});
