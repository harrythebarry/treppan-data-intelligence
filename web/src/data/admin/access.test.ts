import { describe, expect, it } from 'vitest';
import { ROLES } from '../../features/data/mock/seed';
import { actionLabel, changesByRole, csvCell, cycleCell, describeAccessChange, describePending, EMPTY_PENDING, levelShown, nextLevel, pendingCount, setControl, setPart, withoutRole } from './access';

const hod = ROLES.find((r) => r.id === 'hod')!;
const cfo = ROLES.find((r) => r.id === 'cfo')!;

describe('Admin’s pending changes', () => {
  it('cycles a cell None → Tracked only → View → View and export → None', () => {
    expect(['none', 'tracked', 'view', 'export'].map((l) => nextLevel(l as never))).toEqual(['tracked', 'view', 'export', 'none']);
  });

  it('keeps a change only while it differs from the saved level', () => {
    let p = cycleCell(EMPTY_PENDING, hod, 'cash');
    expect(levelShown(p, hod, 'cash')).toBe('tracked');
    expect(pendingCount(p)).toBe(1);
    for (let i = 0; i < 3; i += 1) p = cycleCell(p, hod, 'cash');
    expect(levelShown(p, hod, 'cash')).toBe('none');
    expect(pendingCount(p)).toBe(0);
    expect(p.levels).toEqual({});
  });

  it('collects one change per role, in words, and drops a role once it is saved', () => {
    let p = cycleCell(EMPTY_PENDING, hod, 'receivables');
    p = setPart(p, hod, 'lens', true);
    p = setControl(p, cfo, 'sources', true);
    p = setPart(p, cfo, 'boards', true);
    expect(pendingCount(p)).toBe(3);
    expect(changesByRole(p)).toEqual([
      { role: 'hod', change: { levels: { receivables: 'view' }, parts: { lens: true } } },
      { role: 'cfo', change: { controls: { sources: true } } },
    ]);
    expect(describePending(p, ROLES)).toEqual(['CFO: Manage sources and loads on', 'Head of department: Receivables, Tracked only → View', 'Head of department: Data Lens: receive signals on']);
    expect(pendingCount(withoutRole(p, 'hod'))).toBe(1);
  });

  it('writes an access change from the audit in words', () => {
    expect(describeAccessChange({ action: 'access.changed', object: { id: 'hod' }, before: { levels: { cash: 'none' } }, after: { levels: { cash: 'view' }, controls: { certify: true } } }, ROLES)).toBe('Head of department: Cash and treasury, None → View; Sign off KPIs on');
    expect(describeAccessChange({ action: 'access.changed', object: { id: 'cfo' }, after: 'CFO: Payables changed from View to Export' }, ROLES)).toBe('CFO: Payables changed from View to Export');
    /* The engine's entries: a role as first set up lists its parts; a change holds the whole role before and after. */
    const seeded = describeAccessChange({ action: 'role.seeded', object: { id: 'hod' }, after: { levels: { cash: 'none' }, parts: ['boards', 'certify'] } }, ROLES);
    expect(seeded).toBe('Head of department: Cash and treasury, None; Databoards: view and create on; Sign off KPIs on');
    const held = { levels: { cash: 'none', sales: 'view' }, parts: { boards: true, rooms: false }, certify: false, sources: false };
    expect(describeAccessChange({ action: 'access.changed', object: { id: 'hod' }, before: held, after: { ...held, parts: { boards: true, rooms: true } } }, ROLES)).toBe('Head of department: Datarooms: open and join on');
    expect(actionLabel('task_comment.edited')).toBe('Task comment edited');
  });

  it('quotes CSV cells that need it', () => {
    expect(csvCell('plain')).toBe('plain');
    expect(csvCell('a, b')).toBe('"a, b"');
    expect(csvCell('say "hi"')).toBe('"say ""hi"""');
    expect(csvCell({ a: 1 })).toBe('"{""a"":1}"');
    expect(csvCell(undefined)).toBe('');
  });
});
