import { describe, expect, it } from 'vitest';
import { DataError, isDataError } from '../errors';
import { breachAt, defaultGoal, goalHolds, goalProblem } from '../lens.repository';
import type { LensCreate } from '../types';
import { proposalName } from '../../../data/lens/lensForm';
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

const input = (over: Partial<LensCreate> = {}): LensCreate => ({
  name: 'Days sales outstanding watch',
  objective: 'Buyers pay within 60 days of the instalment falling due',
  kind: 'threshold',
  kpi: 'DSO',
  goal: { op: 'max', value: 60 },
  watches: { boards: [], kpis: [], tables: [] },
  rule: { kind: 'threshold', text: 'At most 60 days' },
  slice: 'company',
  audience: { groups: ['The KPI’s owner'], people: [] },
  escalateAfterDays: 7,
  owner: 'Receivables',
  ...over,
});

describe('the lens goal rules', () => {
  it('breaches a minimum below it, a maximum above it, and "no rise" on the third rise running', () => {
    expect(breachAt({ op: 'min', value: 90 }, [91, 89], 1)).toBe(true);
    expect(breachAt({ op: 'min', value: 90 }, [91, 90], 1)).toBe(false);
    expect(breachAt({ op: 'max', value: 40 }, [44, 37], 0)).toBe(true);
    expect(breachAt({ op: 'max', value: 40 }, [44, 37], 1)).toBe(false);
    expect(breachAt({ op: 'norise' }, [1, 2, 3, 4], 3)).toBe(true);
    expect(breachAt({ op: 'norise' }, [1, 2, 3, 4], 2)).toBe(false);
    expect(breachAt({ op: 'norise' }, [1, 2, 1, 4], 3)).toBe(false);
    expect(breachAt({ op: 'none' }, [1, 2, 3, 4], 3)).toBe(false);
    expect(goalHolds({ op: 'min', value: 90 }, [91, 90, 88, 87, 86.1, 82.5])).toBe(false);
  });

  it('needs a number for a line, and starts a proposal from the KPI’s target in its good direction', () => {
    expect(goalProblem({ op: 'min' })).toMatch(/number/);
    expect(goalProblem({ op: 'max', value: Number.NaN })).toMatch(/number/);
    expect(goalProblem({ op: 'norise' })).toBeNull();
    expect(defaultGoal({ target: 90, up: true })).toEqual({ op: 'min', value: 90 });
    expect(defaultGoal({ target: 45, up: false })).toEqual({ op: 'max', value: 45 });
    expect(defaultGoal({ up: false })).toEqual({ op: 'norise' });
  });
});

describe('the mock lens repository', () => {
  it('ties every seeded lens to a KPI with a goal', async () => {
    const all = await repos().lens.lenses();
    expect(all.length).toBeGreaterThan(5);
    for (const l of all) {
      expect(l.kpi).toBeTruthy();
      expect(['min', 'max', 'norise', 'none']).toContain(l.goal.op);
    }
  });

  it('creates a running lens for a manager, recomputes whether it holds, and audits it', async () => {
    const r = repos();
    const l = await r.lens.createLens(input());
    expect(l).toMatchObject({ status: 'active', kpi: 'DSO', goal: { op: 'max', value: 60 }, holds: false, version: 1 });
    expect(l.watches.kpis).toContain('DSO');
    const holding = await r.lens.updateLens(l.id, { goal: { op: 'max', value: 70 } }, l.version);
    expect(holding).toMatchObject({ holds: true, version: 2 });
    const actions = (await r.access.audit({ objectId: l.id })).items.map((e) => e.action);
    expect(actions).toEqual(['lens.updated', 'lens.created']);
  });

  it('refuses a lens without a KPI, a line without its number, a figure in the name, or a KPI out of scope', async () => {
    const r = repos();
    expect(await code(r.lens.createLens(input({ kpi: undefined, watches: { boards: [], kpis: [], tables: [] } })))).toBe('invalid');
    expect(await code(r.lens.createLens(input({ goal: { op: 'min' } })))).toBe('invalid');
    expect(await code(r.lens.createLens(input({ name: 'DSO under 60' })))).toBe('figure_in_title');
    expect(await code(r.lens.createLens(input({ audience: { groups: [], people: [] } })))).toBe('invalid');
    const ceo = repos('ceo');
    ceo.store.roles.find((x) => x.id === 'ceo')!.levels.cash = 'none';
    expect(await code(ceo.lens.createLens(input({ kpi: 'FREE_CASH', goal: { op: 'min', value: 1 } })))).toBe('out_of_scope');
  });

  it('takes the first watched KPI and its target when a widget proposal leaves them out', async () => {
    const r = repos();
    const l = await r.lens.createLens(input({ kpi: undefined, goal: undefined, watches: { boards: [], kpis: ['COLLECTIONS'], tables: [] } }));
    expect(l).toMatchObject({ kpi: 'COLLECTIONS', goal: { op: 'min', value: 90 } });
  });

  it('proposes a lens from a widget whose title carries a period (Over 90 days, Payables due in 30 days)', async () => {
    const ceo = repos('ceo');
    for (const [widget, kpi] of [['w-ar90', 'AR_90'], ['w-ap', 'AP_DUE_30']] as const) {
      const w = await ceo.figures.widget(widget);
      const name = proposalName(w.title, 'trend');
      const p = await ceo.lens.createLens(input({ name, kpi: undefined, goal: undefined, watches: { boards: [], kpis: [kpi], tables: [] } }));
      expect(p).toMatchObject({ status: 'proposed', kpi });
      expect(p.name).not.toMatch(/\d/);
    }
  });

  it('proposes a lens without the manage right, and a manager approves it, once', async () => {
    const ceo = repos('ceo');
    const p = await ceo.lens.createLens(input());
    expect(p.status).toBe('proposed');
    expect(await code(ceo.lens.approveLens(p.id, p.version))).toBe('forbidden');
    ceo.setPreviewAs('cfo');
    const ok = await ceo.lens.approveLens(p.id, p.version);
    expect(ok.status).toBe('active');
    expect(await code(ceo.lens.approveLens(ok.id, ok.version))).toBe('invalid');
  });

  it('rejects a proposal as a soft delete that can be restored as a proposal', async () => {
    const r = repos();
    const p = await r.lens.lens('dso');
    expect(p.status).toBe('proposed');
    const del = await r.lens.rejectLens(p.id, p.version);
    expect(del).toMatchObject({ type: 'lens', id: 'dso' });
    expect((await r.lens.lenses()).map((l) => l.id)).not.toContain('dso');
    expect((await r.access.deleted()).map((d) => d.id)).toContain('dso');
    const back = await r.lens.restoreLens('dso');
    expect(back.status).toBe('proposed');
    const active = await r.lens.lens('collections');
    expect(await code(r.lens.rejectLens(active.id, active.version))).toBe('invalid');
  });

  it('pauses only a running lens and resumes only a paused one, checking the version', async () => {
    const r = repos();
    const l = await r.lens.lens('recon');
    expect(await code(r.lens.resumeLens(l.id, l.version))).toBe('invalid');
    const paused = await r.lens.pauseLens(l.id, l.version);
    expect(paused.status).toBe('paused');
    expect(await code(r.lens.pauseLens(l.id, paused.version))).toBe('invalid');
    expect(await code(r.lens.resumeLens(l.id, l.version))).toBe('version_conflict');
    expect((await r.lens.resumeLens(l.id, paused.version)).status).toBe('active');
  });

  it('lets only a manager or the lens’s creator change it', async () => {
    const ceo = repos('ceo');
    const l = await ceo.lens.lens('collections');
    expect(await code(ceo.lens.updateLens(l.id, { name: 'Collections' }, l.version))).toBe('forbidden');
    expect(await code(ceo.lens.pauseLens(l.id, l.version))).toBe('forbidden');
    const mine = await ceo.lens.createLens(input());
    expect((await ceo.lens.updateLens(mine.id, { name: 'Days sales outstanding' }, mine.version)).name).toBe('Days sales outstanding');
  });

  it('closes open, acknowledged and snoozed signals as lens removed on delete, and puts them back on restore', async () => {
    const r = repos();
    await r.lens.snooze('s1', new Date(Date.now() + 7 * 86_400_000).toISOString());
    const l = await r.lens.lens('collections');
    await r.lens.removeLens(l.id, l.version);
    expect((await r.lens.signal('s1')).state).toBe('lens_removed');
    expect((await r.lens.signal('s5')).state).toBe('lens_removed');
    expect((await r.lens.lenses()).map((x) => x.id)).not.toContain('collections');
    await r.access.restoreDeleted('lens', 'collections');
    expect((await r.lens.signal('s1')).state).toBe('snoozed');
    expect((await r.lens.signal('s5')).state).toBe('acknowledged');
  });

  it('moves a signal through acknowledge, dismiss (with a reason), snooze and reopen, auditing each', async () => {
    const r = repos();
    expect((await r.lens.acknowledge('s3')).state).toBe('acknowledged');
    expect(await code(r.lens.dismiss('s3', '  '))).toBe('needs_reason');
    expect(await code(r.lens.snooze('s3', 'soon'))).toBe('invalid');
    const s = await r.lens.snooze('s3', '2099-12-03T06:00:00.000Z');
    expect(s).toMatchObject({ state: 'snoozed', snoozedUntil: '2099-12-03T06:00:00.000Z' });
    expect((await r.lens.reopen('s3')).state).toBe('new');
    const d = await r.lens.dismiss('s3', 'Known timing');
    expect(d).toMatchObject({ state: 'dismissed', dismissedReason: 'Known timing' });
    expect((await r.lens.reopen('s3')).state).toBe('new');
    const actions = (await r.access.audit({ objectId: 's3' })).items.map((e) => e.action);
    expect(actions).toEqual(['signal.reopened', 'signal.dismissed', 'signal.reopened', 'signal.snoozed', 'signal.acknowledged']);
  });

  it('refuses a move the signal lifecycle does not allow, as the server would', async () => {
    const r = repos();
    await r.lens.dismiss('s3', 'Known timing');
    expect(await code(r.lens.acknowledge('s3'))).toBe('invalid');
    expect(await code(r.lens.snooze('s3', '2099-12-03T06:00:00.000Z'))).toBe('invalid');
    expect(await code(r.lens.dismiss('s3', 'again'))).toBe('invalid');
    expect(await code(r.lens.reopen('s4'))).toBe('invalid');
    expect(await code(r.lens.snooze('s4', '2020-01-01T06:00:00Z'))).toBe('invalid');
    expect((await r.lens.signal('s4')).state).toBe('new');
    const l = await r.lens.lens('collections');
    await r.lens.removeLens(l.id, l.version);
    expect(await code(r.lens.reopen('s1'))).toBe('invalid');
    expect(await code(r.lens.acknowledge('s5'))).toBe('invalid');
    expect(await code(r.lens.dismiss('s1', 'gone'))).toBe('invalid');
    expect((await r.lens.signal('s1')).state).toBe('lens_removed');
  });

  it('keeps each signal’s history: a dismissal and its reason survive Reopen, and an escalated signal reopens escalated', async () => {
    const r = repos();
    expect((await r.lens.signal('s1')).history?.map((e) => e.action)).toEqual(['escalated']);
    await r.lens.dismiss('s1', 'Known: the broker plan covers it');
    const back = await r.lens.reopen('s1');
    expect(back.state).toBe('escalated');
    expect(back.history?.map((e) => [e.action, e.state, e.by])).toEqual([
      ['escalated', 'escalated', undefined],
      ['dismissed', 'dismissed', 'rania'],
      ['reopened', 'escalated', 'rania'],
    ]);
    expect(back.history?.[1].reason).toBe('Known: the broker plan covers it');
    const l = await r.lens.lens('collections');
    await r.lens.removeLens(l.id, l.version);
    await r.lens.restoreLens('collections');
    expect((await r.lens.signal('s1')).history?.slice(-2).map((e) => e.action)).toEqual(['lens_removed', 'lens_restored']);
  });

  it('keeps a lens with signals in hand on its KPI, and moves a lens without any to another KPI with its own goal', async () => {
    const r = repos();
    const runway = await r.lens.lens('runway');
    expect(await code(r.lens.updateLens('runway', { kpi: 'COLLECTIONS' }, runway.version))).toBe('invalid');
    const recon = await r.lens.lens('recon');
    const moved = await r.lens.updateLens('recon', { kpi: 'OPEN_PERIODS' }, recon.version);
    expect(moved).toMatchObject({ kpi: 'OPEN_PERIODS', goal: { op: 'max', value: 1 } });
    expect(moved.watches.kpis).toEqual(['OPEN_PERIODS']);
  });

  it('shows signals only to people who receive them, with figures only where their access covers', async () => {
    expect(await repos('emp').lens.signals()).toEqual([]);
    const all = await repos().lens.signals();
    expect(all.find((s) => s.id === 's1')?.series).toHaveLength(6);
    expect((await repos().lens.signals({ state: 'open' })).every((s) => ['new', 'persisting', 'escalated', 'acknowledged'].includes(s.state))).toBe(true);
  });

  it('keeps each person’s subscriptions their own: one unsubscribing leaves another’s', async () => {
    const r = repos('ceo');
    expect(await r.lens.subscriptions()).toEqual([]);
    await r.lens.unsubscribe('collections', 'w-coll-project');
    await r.lens.subscribe('runway', 'w-free-cash');
    r.setPreviewAs('cfo');
    expect(await r.lens.subscriptions()).toEqual([{ lens: 'collections', widget: 'w-coll-project' }]);
    r.setPreviewAs('ceo');
    expect(await r.lens.subscriptions()).toEqual([{ lens: 'runway', widget: 'w-free-cash' }]);
  });

  it('refuses lens reads and subscriptions to roles without Data Lens, and cuts a lens’s numbers for a KPI the reader does not see', async () => {
    expect(await code(repos('hod').lens.lenses())).toBe('forbidden');
    expect(await code(repos('emp').lens.lens('runway'))).toBe('forbidden');
    expect(await code(repos('hod').lens.subscribe('runway', 'w-free-cash'))).toBe('forbidden');
    expect(await repos('hod').lens.subscriptions()).toEqual([]);
    const ceo = repos('ceo');
    ceo.store.roles.find((x) => x.id === 'ceo')!.levels.cash = 'none';
    const runway = (await ceo.lens.lenses()).find((l) => l.id === 'runway')!;
    expect(runway.goal).toEqual({ op: 'min' });
    expect(runway.rule.threshold).toBeUndefined();
    expect((await ceo.lens.lens('runway')).goal.value).toBeUndefined();
    expect((await ceo.lens.lens('collections')).goal).toEqual({ op: 'min', value: 90 });
  });

  it('subscribes a widget to a lens and unsubscribes it', async () => {
    const r = repos();
    await r.lens.subscribe('recon', 'w-unrec');
    expect(await r.lens.subscriptions()).toContainEqual({ lens: 'recon', widget: 'w-unrec' });
    await r.lens.unsubscribe('recon', 'w-unrec');
    expect(await r.lens.subscriptions()).not.toContainEqual({ lens: 'recon', widget: 'w-unrec' });
  });

  it('edits, pauses, deletes and restores an alert, and only its owner may', async () => {
    const r = repos();
    const a = (await r.lens.alerts())[0];
    const e = await r.lens.updateAlert(a.id, { value: 80, channels: ['app'] }, a.version);
    expect(e).toMatchObject({ value: 80, channels: ['app'], version: 2 });
    expect(await code(r.lens.updateAlert(a.id, { value: Number.NaN }, e.version))).toBe('invalid');
    const p = await r.lens.updateAlert(a.id, { status: 'paused' }, e.version);
    expect(p.status).toBe('paused');
    expect(await code(repos('ceo').lens.updateAlert(a.id, { status: 'on' }, 1))).toBe('not_owner');
    await r.lens.removeAlert(a.id, p.version);
    expect(await r.lens.alerts()).toHaveLength(0);
    await r.lens.restoreAlert(a.id);
    expect((await r.lens.alerts()).map((x) => x.id)).toEqual([a.id]);
  });

  it('tells only people whose access covers the alert’s figure, and refuses anyone else', async () => {
    const r = repos();
    const who = await r.lens.alertRecipients('w-coll-project', 'Any project');
    expect(who).toContain('hana');
    expect(who).not.toContain('yousef');
    expect(who).not.toContain('rania');
    const a = (await r.lens.alerts())[0];
    expect(await code(r.lens.updateAlert(a.id, { alsoTell: ['yousef'] }, a.version))).toBe('out_of_scope');
    expect(await code(r.lens.createAlert({ widget: 'w-coll-project', slice: 'Any project', op: 'below', value: 80, frequency: 'first_load', alsoTell: ['yousef'], channels: ['app'] }))).toBe('out_of_scope');
    /* Karim watches the Tréppan Tower task: he may be told about that slice only. */
    expect(await r.lens.alertRecipients('w-coll-project', 'Tréppan Tower')).toContain('karim');
    expect(await r.lens.alertRecipients('w-coll-project', 'Any project')).not.toContain('karim');
  });

  it('checks an alert’s own slice: a tracked figure’s slice is allowed, moving to another slice is refused', async () => {
    const hod = repos('hod');
    const a = await hod.lens.createAlert({ widget: 'w-budget', slice: 'Tréppan Serenique', op: 'above', value: 75, frequency: 'first_load', alsoTell: [], channels: ['app'] });
    expect(a.slice).toBe('Tréppan Serenique');
    expect(await code(hod.lens.createAlert({ widget: 'w-budget', slice: 'Any project', op: 'above', value: 75, frequency: 'first_load', alsoTell: [], channels: ['app'] }))).toBe('out_of_scope');
    const emp = repos('emp');
    const mine = await emp.lens.createAlert({ widget: 'w-budget', slice: 'Tréppan Serenique', op: 'above', value: 75, frequency: 'first_load', alsoTell: [], channels: ['app'] });
    expect(await code(emp.lens.updateAlert(mine.id, { slice: 'Maimoon Gardens' }, mine.version))).toBe('out_of_scope');
    expect((await emp.lens.alerts())[0].slice).toBe('Tréppan Serenique');
  });

  it('edits a watch, refuses one with no place, and stops and restores it', async () => {
    const r = repos();
    const w = (await r.lens.watches())[0];
    expect(await code(r.lens.updateWatch(w.id, { sources: [] }, w.version))).toBe('invalid');
    const e = await r.lens.updateWatch(w.id, { frequency: 'live' }, w.version);
    expect(e.frequency).toBe('live');
    const del = await r.lens.removeWatch(w.id, e.version);
    expect(del.type).toBe('watch');
    expect(await r.lens.watches()).toHaveLength(0);
    await r.lens.restoreWatch(w.id);
    expect(await r.lens.watches()).toHaveLength(1);
    try {
      await r.lens.updateWatch(w.id, { about: 'Group' }, w.version);
    } catch (err) {
      expect(isDataError(err, 'version_conflict')).toBe(true);
    }
  });
});
