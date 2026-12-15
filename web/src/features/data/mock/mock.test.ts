import { describe, expect, it } from 'vitest';
import { DataError, isDataError } from '../errors';
import { createMockDataRepositories } from './index';

const repos = (persona: 'cfo' | 'ceo' | 'hod' | 'emp' = 'cfo') => createMockDataRepositories({ fresh: true, latency: 0, persona });

async function code(p: Promise<unknown>): Promise<string> {
  try {
    await p;
  } catch (e) {
    if (e instanceof DataError) return e.code;
    throw e;
  }
  return 'resolved';
}

describe('the mock repositories', () => {
  it('soft-deletes a board, lists it in Recently deleted, and restores it, auditing each step', async () => {
    const r = repos();
    const b = await r.boards.create({ title: 'Tréppan collections', widgets: ['w-collections'] });
    const del = await r.boards.remove(b.id, b.version);
    expect(del).toMatchObject({ type: 'board', id: b.id });
    expect(Date.parse(del.restoreUntil) - Date.now()).toBeGreaterThan(29 * 86_400_000);
    expect((await r.boards.list()).some((x) => x.id === b.id)).toBe(false);
    expect((await r.access.deleted()).map((d) => d.id)).toContain(b.id);
    const back = await r.boards.restore(b.id);
    expect(back.deletedAt).toBeUndefined();
    const actions = (await r.access.audit({ objectId: b.id })).items.map((e) => e.action);
    expect(actions).toEqual(['board.restored', 'board.deleted', 'board.created']);
  });

  it('refuses a stale version with the current object', async () => {
    const r = repos();
    const b = await r.boards.get('group');
    await r.boards.update(b.id, { title: 'Group by company' }, b.version);
    try {
      await r.boards.update(b.id, { title: 'Again' }, b.version);
      throw new Error('should have refused');
    } catch (e) {
      expect(isDataError(e, 'version_conflict')).toBe(true);
      expect((e as DataError).current).toMatchObject({ title: 'Group by company', version: b.version + 1 });
    }
  });

  it('keeps a board’s last page and lets only the owner delete', async () => {
    const r = repos();
    const b = await r.boards.get('group');
    expect(await code(r.boards.removePage(b.id, b.pages[0].id, b.version))).toBe('last_page');
    const cash = await r.boards.get('cash');
    expect(await code(r.boards.remove(cash.id, cash.version))).toBe('not_owner');
  });

  it('refuses a figure in a board title', async () => {
    expect(await code(repos().boards.create({ title: 'Collections at 82%' }))).toBe('figure_in_title');
  });

  it('removes a widget from a board and puts it back where it was', async () => {
    const r = repos();
    const b = await r.boards.get('group');
    const p = b.pages[0];
    const target = p.widgets[1];
    await r.boards.removeWidget(b.id, p.id, target.id, b.version);
    expect((await r.boards.get(b.id)).pages[0].widgets.map((w) => w.id)).not.toContain(target.id);
    const back = await r.boards.restoreWidget(b.id, target.id);
    expect(back.pages[0].widgets[1].id).toBe(target.id);
  });

  it('keeps records: a room with a proposed decision, then closed, is never deleted', async () => {
    const r = repos();
    const tt = await r.rooms.get('tt');
    expect(await code(r.rooms.remove(tt.id, tt.version))).toBe('has_decision');
    const closed = await r.rooms.close(tt.id, 'decision', tt.version);
    expect(closed.decision?.recordedAt).toBeDefined();
    expect(await code(r.rooms.remove(closed.id, closed.version))).toBe('is_record');
  });

  it('refuses to invite someone whose access does not cover the room', async () => {
    const r = repos();
    expect(await code(r.rooms.addMember('tt', 'yousef'))).toBe('out_of_scope');
    const room = await r.rooms.addMember('tt', 'omar');
    expect(room.members.map((m) => m.person)).toContain('omar');
  });

  it('keeps a decided case as a record and needs a reason to accept anyway', async () => {
    const r = repos();
    expect(await code(r.evidence.decide('fin41', 'override'))).toBe('needs_reason');
    const c = await r.evidence.decide('fin41', 'override', 'Board approved the extension');
    expect(c.decision).toMatchObject({ what: 'override', reason: 'Board approved the extension' });
    expect(await code(r.evidence.decide('fin41', 'accept'))).toBe('is_record');
  });

  it('raises a task only with a title free of figures and a target', async () => {
    const r = repos();
    const base = { kpi: 'COLLECTIONS', slice: 'Tréppan Tower', where: 'Tréppan Tower › Sales', owner: 'hana', due: '12 Dec', evidence: { what: 'Collections reach target', where: [], draftedFrom: 'figure' as const } };
    expect(await code(r.evidence.raiseTask({ ...base, title: 'Collect 90%', target: 90 }))).toBe('figure_in_title');
    expect(await code(r.evidence.raiseTask({ ...base, title: 'Collect the overdue instalments', target: Number.NaN }))).toBe('needs_target');
    const t = await r.evidence.raiseTask({ ...base, title: 'Collect the overdue instalments', target: 90 });
    expect(t).toMatchObject({ raiser: 'rania', target: 90 });
    expect(await r.evidence.evidenceDescription(t.id)).toMatchObject({ what: 'Collections reach target' });
  });

  it('dismisses a signal only with a reason, and deleting a lens closes its open signals', async () => {
    const r = repos();
    expect(await code(r.lens.dismiss('s3', ' '))).toBe('needs_reason');
    expect((await r.lens.dismiss('s3', 'Known timing')).state).toBe('dismissed');
    const l = await r.lens.lens('collections');
    expect(await code(repos('ceo').lens.removeLens(l.id, l.version))).toBe('forbidden');
    await r.lens.removeLens(l.id, l.version);
    expect((await r.lens.signal('s1')).state).toBe('lens_removed');
    await r.lens.restoreLens(l.id);
    expect((await r.lens.signal('s1')).state).toBe('escalated');
  });

  it('creates, edits, deletes and restores an alert', async () => {
    const r = repos();
    const a = await r.lens.createAlert({ widget: 'w-dso', slice: 'Group', op: 'above', value: 60, frequency: 'every_load', alsoTell: [], channels: ['app'] });
    const paused = await r.lens.updateAlert(a.id, { status: 'paused' }, a.version);
    expect(paused).toMatchObject({ status: 'paused', version: 2 });
    await r.lens.removeAlert(a.id, paused.version);
    expect((await r.lens.alerts()).map((x) => x.id)).not.toContain(a.id);
    await r.access.restoreDeleted('alert', a.id);
    expect((await r.lens.alerts()).map((x) => x.id)).toContain(a.id);
  });

  it('cuts figures to the previewed persona', async () => {
    const r = repos('emp');
    expect(await code(r.figures.widgetData('w-free-cash'))).toBe('out_of_scope');
    expect(await code(r.figures.figure('BUDGET_USED'))).toBe('out_of_scope');
    expect((await r.figures.figure('BUDGET_USED', 'Tréppan Serenique')).value).toBe(71.4);
    expect(await r.home.followed()).toContain('w-tracked-TS-112');
    const tasks = await r.evidence.trackedTasks();
    expect(tasks.map((t) => t.id)).toEqual(['TS-112']);
    r.setPreviewAs('cfo');
    expect((await r.figures.widgetData('w-free-cash')).kind).toBe('kpi');
  });

  it('hides another persona’s figures on a shared task', async () => {
    const r = repos('hod');
    const tasks = await r.evidence.trackedTasks();
    const fin37 = tasks.find((t) => t.id === 'FIN-37');
    expect(fin37).toBeUndefined();
    const fin41 = tasks.find((t) => t.id === 'FIN-41');
    expect(fin41?.now).toBe(78.4);
  });

  it('exports only with export access, watermarked', async () => {
    expect(await code(repos('ceo').figures.exportWidget('w-free-cash'))).toBe('out_of_scope');
    const file = await repos('cfo').figures.exportWidget('w-free-cash');
    expect(file.content.split('\n')[0]).toMatch(/^# Exported by Rania Aziz on \d{4}-\d{2}-\d{2}/);
  });

  it('answers copies, so a screen cannot change the store', async () => {
    const r = repos();
    const b = await r.boards.get('group');
    b.title = 'changed locally';
    expect((await r.boards.get('group')).title).toBe('Group position by company');
  });

  it('tells listeners after a write and after a preview change', async () => {
    const r = repos();
    let told = 0;
    const off = r.onChange(() => (told += 1));
    await r.boards.follow('group');
    r.setPreviewAs('ceo');
    off();
    expect(told).toBe(2);
  });

  it('keeps the daily bundle to five and gates Admin', async () => {
    expect((await repos('cfo').home.daily()).length).toBeLessThanOrEqual(5);
    expect(await code(repos('ceo').access.roles())).toBe('forbidden');
  });
});
