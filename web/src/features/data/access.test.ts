import { describe, expect, it } from 'vitest';
import { can, canExport, hasFigure, isPersonalPath, levelOf, mayUseModule, sees, tracksFigure, withoutFigures } from './access';
import { PEOPLE, ROLES, TASKS } from './mock/seed';
import type { Kpi, MyAccess, Role } from './types';

const role = (id: string) => ROLES.find((r) => r.id === id) as Role;
const person = (id: string) => PEOPLE.find((p) => p.id === id) as MyAccess['person'];
const tracked = TASKS.map(({ id, kpi, slice, owner, raiser, watchers }) => ({ id, kpi, slice, owner, raiser, watchers }));
const who = (r: string, p: string) => ({ role: role(r), person: person(p), tracked });

const COLLECTIONS: Pick<Kpi, 'id' | 'domain'> = { id: 'COLLECTIONS', domain: 'receivables' };
const BUDGET: Pick<Kpi, 'id' | 'domain'> = { id: 'BUDGET_USED', domain: 'projects' };
const FREE_CASH: Pick<Kpi, 'id' | 'domain'> = { id: 'FREE_CASH', domain: 'cash' };
const WORK: Pick<Kpi, 'id' | 'domain'> = { id: 'WORK_OPEN', domain: 'work' };

describe('who sees a figure', () => {
  it('reads the level a role holds on each domain', () => {
    expect(levelOf(role('cfo'), 'cash')).toBe('export');
    expect(levelOf(role('ceo'), 'cash')).toBe('view');
    expect(levelOf(role('hod'), 'receivables')).toBe('tracked');
    expect(levelOf(role('emp'), 'cash')).toBe('none');
  });

  it('opens every finance figure to the CFO and the CEO, and none to a team member', () => {
    expect(sees(who('cfo', 'rania'), FREE_CASH)).toBe(true);
    expect(sees(who('ceo', 'yusuf'), COLLECTIONS, 'Tréppan Tower')).toBe(true);
    expect(sees(who('emp', 'yousef'), FREE_CASH)).toBe(false);
  });

  it('opens a tracked figure only to the owner, raiser or a watcher of the task, and only on its slice', () => {
    /* Yousef owns TS-112, tracked to budget used on Tréppan Serenique. */
    expect(sees(who('emp', 'yousef'), BUDGET, 'Tréppan Serenique')).toBe(true);
    expect(sees(who('emp', 'yousef'), BUDGET, 'Tréppan Tower')).toBe(false);
    expect(sees(who('emp', 'yousef'), BUDGET, 'Group')).toBe(false);
    /* Karim watches FIN-41 (collections, Tréppan Tower). */
    expect(sees(who('hod', 'karim'), COLLECTIONS, 'Tréppan Tower')).toBe(true);
    expect(sees(who('hod', 'karim'), COLLECTIONS, 'Maimoon Gardens')).toBe(false);
    /* Daniel holds the same role but no task. */
    expect(sees(who('emp', 'daniel'), BUDGET, 'Tréppan Serenique')).toBe(false);
  });

  it('answers whether any tracked task exists when no slice is asked', () => {
    expect(tracksFigure(tracked, 'yousef', 'BUDGET_USED')).toBe(true);
    expect(tracksFigure(tracked, 'yousef', 'COLLECTIONS')).toBe(false);
  });

  it('lets everyone see work figures', () => {
    for (const r of ['cfo', 'ceo', 'hod', 'emp']) expect(sees(who(r, 'yousef'), WORK)).toBe(true);
  });
});

describe('what a role may do', () => {
  it('exports only with View and export on the domain, never through a tracked figure', () => {
    expect(canExport(who('cfo', 'rania'), FREE_CASH)).toBe(true);
    expect(canExport(who('ceo', 'yusuf'), FREE_CASH)).toBe(false);
    expect(canExport(who('emp', 'yousef'), BUDGET)).toBe(false);
  });

  it('reads parts and module rights', () => {
    expect(can(who('cfo', 'rania'), 'admin')).toBe(true);
    expect(can(who('ceo', 'yusuf'), 'admin')).toBe(false);
    expect(mayUseModule(who('hod', 'karim'), 'lens')).toBe(false);
    expect(mayUseModule(who('hod', 'karim'), 'rooms')).toBe(true);
    expect(mayUseModule(who('emp', 'yousef'), 'boards')).toBe(true);
    expect(mayUseModule(who('emp', 'yousef'), 'evidence')).toBe(false);
  });

  it('keeps My alerts and My watches open without the Data Lens right', () => {
    expect(isPersonalPath('lens', 'alerts')).toBe(true);
    expect(isPersonalPath('lens', 'watches/wt1')).toBe(true);
    expect(isPersonalPath('lens', 's1')).toBe(false);
    expect(isPersonalPath('rooms', 'alerts')).toBe(false);
  });

  it('opens a task and the tracked tasks to a watcher without Evidence, and nothing else of Evidence', () => {
    for (const rest of ['tasks/FIN-41', 'tasks/FIN-41/', 'tracked', 'tracked/']) expect(isPersonalPath('evidence', rest)).toBe(true);
    for (const rest of ['', 'fin41', 'playbooks', 'tasks', 'tracked/fin41', 'trackedly', 'tasks/FIN-41/edit']) expect(isPersonalPath('evidence', rest)).toBe(false);
    for (const module of ['boards', 'lens', 'rooms', 'admin'] as const) expect(isPersonalPath(module, 'tracked')).toBe(false);
  });
});

describe('no figure in a title', () => {
  it('finds digits, percentages and amounts', () => {
    expect(hasFigure('Raise collections on Tréppan Tower to 90%')).toBe(true);
    expect(hasFigure('Raise collections on Tréppan Tower to its target')).toBe(false);
  });

  it('takes figures out of a draft', () => {
    expect(withoutFigures('Collect AED 1.2M from 14 buyers')).toBe('Collect from buyers');
    expect(hasFigure(withoutFigures('Reach 90% by 5 Dec'))).toBe(false);
  });
});
