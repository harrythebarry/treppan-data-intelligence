import { describe, expect, it } from 'vitest';
import type { Message, Room } from '../../features/data/types';
import { closeOptions, dataBadge, deleteBlock, dueLabel, evidenceChoices, monthLabels, openRoomPath, openStartOf, parseFiled, filedValue, progressOf, reopenBlock, scopeLabel, stepOf, titleHasFigure, toAnswer, wouldBeHeld } from './rules';

const room = (o: Partial<Room> = {}): Room => ({
  id: 'r',
  title: 'Room',
  subject: { kind: 'figure', ref: 'COLLECTIONS' },
  kpi: 'COLLECTIONS',
  slice: 'Group',
  scope: [],
  owner: 'rania',
  members: [
    { person: 'rania', role: 'CFO' },
    { person: 'yusuf', role: 'CEO' },
    { person: 'hana', role: 'Receivables' },
  ],
  state: 'discussing',
  tasks: [],
  unread: 0,
  createdBy: 'rania',
  createdAt: '2026-11-01T00:00:00Z',
  updatedAt: '2026-11-01T00:00:00Z',
  version: 1,
  ...o,
});
const decision = { text: 'Hold the incentive', by: 'rania', evidence: [{ kind: 'figure' as const, ref: 'COLLECTIONS', label: 'The shared chart' }], agreed: ['yusuf'], disagreed: [] };

describe('the Datarooms rules', () => {
  it('maps each state to its step: Opened, Discussing, Decision proposed, Closed', () => {
    expect(['opened', 'discussing', 'decision_proposed', 'closed', 'archived'].map((s) => stepOf(s as Room['state']))).toEqual([0, 1, 2, 3, 3]);
  });

  it('lets only the owner delete, and never a record or a room with a proposed decision', () => {
    expect(deleteBlock(room(), 'rania', 'Rania Aziz')).toBeNull();
    expect(deleteBlock(room(), 'yusuf', 'Rania Aziz')).toBe('Only the room’s owner, Rania Aziz, can delete it');
    expect(deleteBlock(room({ state: 'closed' }), 'rania', 'Rania Aziz')).toBe('Closed rooms are kept as the record');
    expect(deleteBlock(room({ state: 'archived' }), 'rania', 'Rania Aziz')).toBe('Closed rooms are kept as the record');
    expect(deleteBlock(room({ decision: { ...decision, recordedAt: '2026-11-02T00:00:00Z' } }), 'rania', 'Rania Aziz')).toBe('Its recorded decision is kept as the record');
    /* Reopened, a new decision proposed and withdrawn: the one recorded earlier still keeps the room. */
    expect(deleteBlock(room({ recorded: [{ ...decision, recordedAt: '2026-11-02T00:00:00Z' }] }), 'rania', 'Rania Aziz')).toBe('Its recorded decision is kept as the record');
    expect(deleteBlock(room({ decision, state: 'decision_proposed' }), 'rania', 'Rania Aziz')).toBe('A decision is proposed: withdraw it first');
  });

  it('reopens within 30 days of closing, by the owner, never an archived room', () => {
    const now = Date.parse('2026-11-23T00:00:00Z');
    expect(reopenBlock(room({ state: 'closed', closedAt: '2026-11-12T00:00:00Z' }), 'rania', 'Rania Aziz', now)).toBeNull();
    expect(reopenBlock(room({ state: 'closed', closedAt: '2026-10-05T00:00:00Z' }), 'rania', 'Rania Aziz', now)).toBe('Closed more than 30 days ago: kept as the record');
    expect(reopenBlock(room({ state: 'closed', closedAt: '2026-11-12T00:00:00Z' }), 'hana', 'Rania Aziz', now)).toBe('Only the room’s owner, Rania Aziz, can do this');
    expect(reopenBlock(room({ state: 'archived' }), 'rania', 'Rania Aziz', now)).toBe('Archived rooms are kept as the record');
  });

  it('offers the outcomes a room can close with, and says why one is not available', () => {
    const none = closeOptions(room());
    expect(none.map((o) => [o.outcome, o.disabled, o.hint])).toEqual([
      ['decision', true, 'Propose a decision first'],
      ['tasks', true, 'Raise a task from the room first'],
      ['none', false, 'Nothing changes; the discussion is kept'],
    ]);
    const both = closeOptions(room({ decision, tasks: ['FIN-41'] }));
    expect(both.every((o) => !o.disabled)).toBe(true);
    expect(both[1].hint).toBe('1 task raised from the room');
  });

  it('names who has yet to answer a proposed decision', () => {
    expect(toAnswer(room({ decision }))).toEqual(['hana']);
    expect(toAnswer(room({ decision: { ...decision, disagreed: [{ who: 'hana', reason: 'No' }] } }))).toEqual([]);
  });

  it('offers the room’s figure, its transactions, and the answer cards and figures posted in it as evidence', () => {
    const msgs = [
      { id: 'm1', room: 'r', author: 'rania', at: '', text: 'Hi', evidence: [] },
      { id: 'm2', room: 'r', author: 'yusuf', at: '', card: { route: 'certified', title: 'Overdue buyers', value: '14', note: '' }, evidence: [] },
      { id: 'm3', room: 'r', author: 'yusuf', at: '', card: { route: 'certified', title: 'Gone', value: '1', note: '' }, evidence: [], deletedAt: 'x' },
    ] as Message[];
    expect(evidenceChoices(room(), msgs, 'Collections vs plan', true).map((e) => e.label)).toEqual(['The shared chart', 'Transactions behind collections vs plan', 'Answer card: Overdue buyers']);
    /* A member who cannot see the room's figure is not offered it (nor its transactions) as evidence. */
    expect(evidenceChoices(room(), msgs, 'Collections vs plan', false).map((e) => e.label)).toEqual(['Answer card: Overdue buyers']);
  });

  it('marks “Decision proposed” skipped on a room closed without a decision', () => {
    expect(progressOf(room({ state: 'closed' }))).toEqual(['done', 'done', 'skipped', 'now']);
    expect(progressOf(room({ state: 'closed', decision: { ...decision, recordedAt: 'x' } }))).toEqual(['done', 'done', 'done', 'now']);
    expect(progressOf(room({ state: 'discussing' }))).toEqual(['done', 'now', 'todo', 'todo']);
  });

  it('writes a data scope and a due date in words, never raw ids or ISO dates', () => {
    expect(scopeLabel([{ domain: 'receivables', ref: 'Tréppan Developments' }])).toBe('Receivables, Tréppan Developments');
    expect(scopeLabel([{ domain: 'cash', ref: 'Group' }])).toBe('Cash and treasury, the group');
    expect(dueLabel('2026-12-15')).toBe('15 Dec');
    expect(dueLabel('5 Dec')).toBe('5 Dec');
  });

  it('holds a reply that states a figure without evidence or data', () => {
    expect(wouldBeHeld('We collected 92%', 0, false)).toBe(true);
    expect(wouldBeHeld('We collected 92%', 1, false)).toBe(false);
    expect(wouldBeHeld('We collected 92%', 0, true)).toBe(false);
    expect(wouldBeHeld('Who is overdue?', 0, false)).toBe(false);
  });

  it('tells a figure in a title from a KPI name that carries digits', () => {
    const labels = ['Payables due in 30 days', 'Over 90 days'];
    expect(titleHasFigure('Payables due in 30 days, Tréppan Tower', labels)).toBe(false);
    expect(titleHasFigure('Maimoon Gardens arrears over 90 days rising', labels)).toBe(false);
    expect(titleHasFigure('Collect 90% by Friday', labels)).toBe(true);
  });

  it('writes month labels that end on the load’s month, and badges for figures in messages', () => {
    expect(monthLabels('2026-11-21T06:10:00Z', 6)).toEqual(['Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov']);
    const load = { id: 'l', at: '2026-11-21T06:10:00Z', label: '21 Nov 2026, 06:10', stale: false };
    expect(dataBadge({ status: 'snapshot', load })).toBe('Snapshot · load of 21 Nov 2026, 06:10');
    expect(dataBadge({ status: 'live', load, until: '2026-11-28T12:00:00Z' })).toBe('Live until 28 Nov');
    expect(dataBadge({ status: 'expired', load, until: '2026-11-19T12:00:00Z' })).toBe('Was live until 19 Nov');
  });

  it('reads and writes “Open a room” addresses and filing choices', () => {
    const path = openRoomPath({ from: 'signal', signal: 's1' });
    expect(path).toBe('/data/rooms?open=signal&signal=s1');
    expect(openStartOf(new URLSearchParams(path.split('?')[1]))).toEqual({ from: 'signal', signal: 's1' });
    expect(openStartOf(new URLSearchParams('open=nonsense'))).toBeNull();
    const fromCase = openRoomPath({ from: 'case', case: 'fin41' });
    expect(fromCase).toBe('/data/rooms?open=case&case=fin41');
    expect(openStartOf(new URLSearchParams(fromCase.split('?')[1]))).toEqual({ from: 'case', case: 'fin41' });
    expect(parseFiled(filedValue({ kind: 'project', ref: 'Tréppan Tower' }))).toEqual({ kind: 'project', ref: 'Tréppan Tower' });
    expect(parseFiled('')).toBeUndefined();
  });
});
