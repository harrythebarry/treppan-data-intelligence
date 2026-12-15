import { describe, expect, it } from 'vitest';
import { DataError } from '../errors';
import type { PersonaId } from '../types';
import { createMockDataRepositories } from './index';

const NOW = Date.parse('2026-11-23T12:00:00.000Z');
const DAY = 86_400_000;

function repos(persona: PersonaId = 'cfo', now: () => number = () => NOW) {
  return createMockDataRepositories({ fresh: true, latency: 0, persona, now });
}

async function code(p: Promise<unknown>): Promise<string> {
  try {
    await p;
  } catch (e) {
    if (e instanceof DataError) return e.code;
    throw e;
  }
  return 'resolved';
}

const blank = { title: 'Escrow release timing', subject: { kind: 'blank' as const, ref: '' }, kpi: 'ESCROW', slice: 'Group' };

describe('the mock Datarooms repository: rooms', () => {
  it('opens a room, edits it, soft-deletes it, restores it, and audits each step', async () => {
    const r = repos();
    const room = await r.rooms.create(blank);
    expect(room).toMatchObject({ state: 'opened', owner: 'rania', subject: { kind: 'blank' }, scope: [{ domain: 'cash', ref: 'Group' }] });
    const edited = await r.rooms.update(room.id, { title: 'Escrow release, Hatimi', filedUnder: { kind: 'project', ref: 'Hatimi Residences' } }, room.version);
    expect(edited.title).toBe('Escrow release, Hatimi');
    expect(edited.version).toBe(room.version + 1);
    const del = await r.rooms.remove(edited.id, edited.version);
    expect(del).toMatchObject({ type: 'room', id: room.id });
    expect(Date.parse(del.restoreUntil) - NOW).toBe(30 * DAY);
    expect((await r.rooms.list()).some((x) => x.id === room.id)).toBe(false);
    expect((await r.access.deleted()).map((d) => d.id)).toContain(room.id);
    expect(await code(r.rooms.get(room.id))).toBe('not_found');
    const back = await r.rooms.restore(room.id);
    expect(back.deletedAt).toBeUndefined();
    const actions = (await r.access.audit({ objectId: room.id })).items.map((e) => e.action);
    expect(actions).toEqual(['room.restored', 'room.deleted', 'room.updated', 'room.opened']);
  });

  it('refuses a figure in a title but keeps KPI names that carry digits', async () => {
    const r = repos();
    expect(await code(r.rooms.create({ ...blank, title: 'Collect 90% by Friday' }))).toBe('figure_in_title');
    const ok = await r.rooms.create({ ...blank, title: 'Payables due in 30 days, the group', kpi: 'AP_DUE_30' });
    expect(ok.title).toBe('Payables due in 30 days, the group');
    expect(await code(r.rooms.update(ok.id, { title: 'Pay AED 4M first' }, ok.version))).toBe('figure_in_title');
  });

  it('needs “Datarooms: open” and access to the figure to open a room', async () => {
    expect(await code(repos('emp').rooms.create({ ...blank, kpi: 'WORK_OPEN' }))).toBe('forbidden');
    expect(await code(repos('hod').rooms.create(blank))).toBe('out_of_scope');
  });

  it('refuses a stale version with the room as it is now', async () => {
    const r = repos();
    const room = await r.rooms.get('hatimi');
    expect(await code(r.rooms.update('hatimi', { title: 'Anything' }, room.version))).toBe('not_owner');
    const mine = await r.rooms.create(blank);
    await r.rooms.update(mine.id, { description: 'First' }, mine.version);
    try {
      await r.rooms.update(mine.id, { description: 'Second' }, mine.version);
      throw new Error('should have refused');
    } catch (e) {
      expect(e).toBeInstanceOf(DataError);
      expect((e as DataError).code).toBe('version_conflict');
      expect((e as DataError).current).toMatchObject({ description: 'First' });
    }
  });

  it('lists my open rooms, my departments’ rooms (member or not) and my closed rooms', async () => {
    const r = repos();
    expect((await r.rooms.list('mine')).map((x) => x.id)).toEqual(['tt', 'hatimi']);
    expect((await r.rooms.list('closed')).map((x) => x.id)).toEqual(['close-q3', 'vat-timing']);
    const dept = (await r.rooms.list('department')).map((x) => x.id);
    expect(dept).toContain('broker-units');
    expect(dept).not.toContain('hatimi');
    expect(await code(r.rooms.get('broker-units'))).toBe('forbidden');
    expect((await r.rooms.filingOptions()).departments).toContain('Finance');
  });

  it('keeps records: a proposed decision blocks delete, a closed room is never deleted', async () => {
    const r = repos();
    const tt = await r.rooms.get('tt');
    expect(await code(r.rooms.remove(tt.id, tt.version))).toBe('has_decision');
    const closed = await r.rooms.get('close-q3');
    expect(await code(r.rooms.remove(closed.id, closed.version))).toBe('is_record');
    expect(await code(r.rooms.post(closed.id, { text: 'Late note' }))).toBe('is_record');
    expect(await code(r.rooms.editMessage(closed.id, 'm8', 'Changed'))).toBe('is_record');
  });
});

describe('the mock Datarooms repository: members', () => {
  it('refuses an invite outside the room’s scope and adds one inside it', async () => {
    const r = repos();
    expect(await code(r.rooms.addMember('tt', 'yousef'))).toBe('out_of_scope');
    expect(await code(r.rooms.addMember('tt', 'daniel'))).toBe('out_of_scope');
    const room = await r.rooms.addMember('tt', 'omar');
    expect(room.members.map((m) => m.person)).toContain('omar');
    expect(await code(r.rooms.addMember('tt', 'omar'))).toBe('invalid');
  });

  it('removes a member but never the owner, and hands the room over to a member only', async () => {
    const r = repos();
    expect(await code(r.rooms.removeMember('tt', 'rania'))).toBe('invalid');
    const after = await r.rooms.removeMember('tt', 'layla');
    expect(after.members.map((m) => m.person)).not.toContain('layla');
    expect(await code(r.rooms.handover('tt', 'omar', after.version))).toBe('invalid');
    const handed = await r.rooms.handover('tt', 'yusuf', after.version);
    expect(handed.owner).toBe('yusuf');
    expect(await code(r.rooms.removeMember('tt', 'hana'))).toBe('not_owner');
  });
});

describe('the mock Datarooms repository: the thread', () => {
  it('holds a message stating a figure without evidence, shows its text only to its author, and releases it with evidence', async () => {
    const r = repos();
    const room = await r.rooms.create(blank);
    const m = await r.rooms.post(room.id, { text: 'Escrow went up by 4M this month' });
    expect(m.held).toBe(true);
    expect((await r.rooms.get(room.id)).state).toBe('discussing');
    const plain = await r.rooms.post(room.id, { text: 'Who signs the release?' });
    expect(plain.held).toBeUndefined();
    const released = await r.rooms.attachEvidence(room.id, m.id, [{ kind: 'figure', ref: 'ESCROW', label: 'The shared chart' }]);
    expect(released.held).toBeUndefined();
    expect(released.evidence).toHaveLength(1);
    expect(await code(r.rooms.attachEvidence(room.id, m.id, []))).toBe('needs_evidence');
  });

  it('hides a held message’s text from other members', async () => {
    const r = repos();
    const msgs = await r.rooms.messages('tt');
    const held = msgs.find((m) => m.id === 'm5');
    expect(held?.held).toBe(true);
    expect(held?.text).toBeUndefined();
  });

  it('releases a held message by checking the claim, which opens an Evidence case', async () => {
    const r = repos();
    const room = await r.rooms.create(blank);
    const m = await r.rooms.post(room.id, { text: 'We released 12M last quarter' });
    const checked = await r.rooms.checkClaim(room.id, m.id);
    expect(checked.held).toBeUndefined();
    expect(checked.claim).toBeTruthy();
    const c = await r.evidence.getCase(checked.claim as string);
    expect(c).toMatchObject({ kind: 'claim', subject: '“We released 12M last quarter”' });
  });

  it('lets only the author edit or delete a message; a deleted message keeps its place and can be restored', async () => {
    const r = repos();
    expect(await code(r.rooms.editMessage('tt', 'm2', 'Not mine'))).toBe('not_owner');
    expect(await code(r.rooms.deleteMessage('tt', 'm2'))).toBe('not_owner');
    const edited = await r.rooms.editMessage('tt', 'm1', 'Fourth load below 85 now');
    expect(edited).toMatchObject({ text: 'Fourth load below 85 now', held: true });
    expect(edited.editedAt).toBeTruthy();
    const del = await r.rooms.deleteMessage('tt', 'm1');
    expect(del).toMatchObject({ type: 'message', id: 'm1' });
    const gone = (await r.rooms.messages('tt')).find((m) => m.id === 'm1');
    expect(gone?.deletedAt).toBeTruthy();
    expect(gone?.text).toBeUndefined();
    expect((await r.access.deleted()).some((d) => d.type === 'message' && d.id === 'm1' && d.parent === 'tt')).toBe(true);
    const back = await r.rooms.restoreMessage('tt', 'm1');
    expect(back.deletedAt).toBeUndefined();
    expect(back.text).toBe('Fourth load below 85 now');
  });

  it('adds data as a snapshot stamped with its load, or live for some days', async () => {
    const r = repos();
    const snap = await r.rooms.post('tt', { text: 'For the record', data: { widget: 'w-collections', slice: 'Tréppan Tower', mode: 'snapshot' } });
    expect(snap.data).toMatchObject({ status: 'snapshot', title: 'Collections vs plan, Tréppan Tower', load: { label: '21 Nov 2026, 06:10' }, values: { value: 78.4, unit: 'pct' } });
    expect(snap.held).toBeUndefined();
    const live = await r.rooms.post('tt', { data: { widget: 'w-free-cash', mode: 'live', days: 14 } });
    expect(live.data).toMatchObject({ status: 'live', days: 14, until: new Date(NOW + 14 * DAY).toISOString() });
    expect(await code(r.rooms.post('tt', { data: { widget: 'w-free-cash', mode: 'live' } }))).toBe('invalid');
  });

  it('freezes a live figure after it expires, and locks it for readers without access', async () => {
    const later = repos('cfo', () => NOW + 10 * DAY);
    const m4 = (await later.rooms.messages('tt')).find((m) => m.id === 'm4');
    expect(m4?.data?.status).toBe('expired');
    const m6 = (await repos().rooms.messages('hatimi')).find((m) => m.id === 'm6');
    expect(m6?.data).toMatchObject({ status: 'expired', values: { value: 186e6 } });
    const hod = (await repos('hod').rooms.messages('hatimi')).filter((m) => m.data);
    expect(hod.length).toBe(2);
    expect(hod.every((m) => m.data && m.data.values === undefined)).toBe(true);
    expect(await code(repos('hod').rooms.post('hatimi', { data: { widget: 'w-escrow', mode: 'snapshot' } }))).toBe('out_of_scope');
  });

  it('hides an answer card from a reader whose access does not cover it', async () => {
    const r = repos();
    await r.rooms.post('hatimi', { card: { route: 'certified', title: 'Free cash', value: 'AED 184.6M', note: 'Down on the last load', widget: 'w-free-cash' } });
    const cfo = (await r.rooms.messages('hatimi')).at(-1);
    expect(cfo?.card?.value).toBe('AED 184.6M');
    r.setPreviewAs('hod');
    const hod = (await r.rooms.messages('hatimi')).at(-1);
    expect(hod?.card).toBeUndefined();
    expect(hod?.cardHidden).toBe(true);
  });
});

describe('the mock Datarooms repository: decisions and closing', () => {
  it('needs evidence to propose, a reason to disagree, and only the proposer withdraws', async () => {
    const r = repos();
    const room = await r.rooms.create(blank);
    expect(await code(r.rooms.proposeDecision(room.id, 'Release on the BCC', []))).toBe('needs_evidence');
    const proposed = await r.rooms.proposeDecision(room.id, 'Release on the BCC', [{ kind: 'figure', ref: 'ESCROW', label: 'The shared chart' }]);
    expect(proposed.state).toBe('decision_proposed');
    expect(await code(r.rooms.proposeDecision(room.id, 'Another', [{ kind: 'figure', ref: 'ESCROW', label: 'x' }]))).toBe('has_decision');
    expect(await code(r.rooms.remove(room.id, proposed.version))).toBe('has_decision');
    /* Who proposed it does not answer it: they withdraw it. */
    expect(await code(r.rooms.agree(room.id))).toBe('invalid');
    expect(await code(r.rooms.disagree(room.id, 'On reflection, no'))).toBe('invalid');
    const ceo = createMockDataRepositories({ fresh: true, latency: 0, persona: 'ceo' });
    expect(await code(ceo.rooms.disagree('tt', ' '))).toBe('needs_reason');
    const dis = await ceo.rooms.disagree('tt', 'Brokers pay on signed plans');
    expect(dis.decision?.disagreed).toEqual([{ who: 'yusuf', reason: 'Brokers pay on signed plans' }]);
    expect(dis.decision?.agreed).not.toContain('yusuf');
    const agreed = await ceo.rooms.agree('tt');
    expect(agreed.decision?.agreed).toContain('yusuf');
    expect(agreed.decision?.disagreed).toEqual([]);
    expect(await code(ceo.rooms.withdraw('tt'))).toBe('not_owner');
    const withdrawn = await r.rooms.withdraw(room.id);
    expect(withdrawn.decision).toBeUndefined();
    /* Nothing was said in the room, so it goes back to Opened. */
    expect(withdrawn.state).toBe('opened');
  });

  it('closes with an outcome, records the decision, reopens within 30 days and archives', async () => {
    const r = repos();
    const tt = await r.rooms.get('tt');
    expect(await code(r.rooms.close('hatimi', 'none', 1))).toBe('not_owner');
    const fresh = await r.rooms.create(blank);
    expect(await code(r.rooms.close(fresh.id, 'decision', fresh.version))).toBe('invalid');
    expect(await code(r.rooms.close(fresh.id, 'tasks', fresh.version))).toBe('invalid');
    const closed = await r.rooms.close(tt.id, 'decision', tt.version);
    expect(closed).toMatchObject({ state: 'closed', outcome: 'decision' });
    expect(closed.decision?.recordedAt).toBeTruthy();
    expect(await code(r.rooms.remove(closed.id, closed.version))).toBe('is_record');
    expect(await code(r.rooms.agree(closed.id))).toBe('is_record');
    const reopened = await r.rooms.reopen(closed.id, closed.version);
    /* Reopening never takes the decision off the record. */
    expect(reopened.state).toBe('discussing');
    expect(reopened.decision?.recordedAt).toBe(closed.decision?.recordedAt);
    expect(await code(r.rooms.remove(reopened.id, reopened.version))).toBe('is_record');
    const old = await r.rooms.get('vat-timing');
    expect(await code(r.rooms.reopen(old.id, old.version))).toBe('is_record');
    const archived = await r.rooms.archive(old.id, old.version);
    expect(archived.state).toBe('archived');
    const actions = (await r.access.audit({ objectId: 'tt' })).items.map((e) => e.action);
    expect(actions.slice(0, 2)).toEqual(['room.reopened', 'room.closed']);
  });

  it('lists the tasks raised from a room, without figures', async () => {
    const r = repos();
    const tasks = await r.rooms.tasks('tt');
    expect(tasks).toEqual([{ id: 'FIN-41', title: 'Collect the overdue Tréppan Tower instalments', state: 'awaiting_evidence', owner: 'hana', due: '5 Dec' }]);
  });
});

describe('the mock Datarooms repository: review findings', () => {
  const shared = { kind: 'figure' as const, ref: 'ESCROW', label: 'The shared chart' };

  it('cuts figures written in messages, decisions and disagreements for a member whose access does not cover the room', async () => {
    const r = repos();
    expect(r.store.sees('ESCROW', 'Hatimi Residences')).toBe(true);
    await r.rooms.post('hatimi', { text: 'Escrow stands at AED 12.4M and free cash at AED 184.6M', evidence: [shared] });
    await r.rooms.post('hatimi', { text: 'Who signs the release?' });
    await r.rooms.proposeDecision('hatimi', 'Release AED 3.1M of the retention now', [shared]);
    r.setPreviewAs('hod');
    expect(r.store.sees('ESCROW', 'Hatimi Residences')).toBe(false);
    const msgs = await r.rooms.messages('hatimi');
    const figure = msgs.find((m) => m.textHidden);
    expect(figure?.text).toBeUndefined();
    expect(msgs.some((m) => m.text === 'Who signs the release?')).toBe(true);
    expect(JSON.stringify(msgs)).not.toMatch(/12\.4M|184\.6M/);
    const room = await r.rooms.get('hatimi');
    expect(room.decision?.textHidden).toBe(true);
    expect(JSON.stringify(room)).not.toContain('3.1M');
    expect(JSON.stringify(await r.rooms.list())).not.toContain('3.1M');
    await r.rooms.disagree('hatimi', 'Not before the BCC');
    r.setPreviewAs('cfo');
    expect((await r.rooms.get('hatimi')).decision?.text).toBe('Release AED 3.1M of the retention now');
  });

  it('does not make an owner outside the figure the reviewer of a claim on it, nor show them its text', async () => {
    const r = repos();
    const m = await r.rooms.post('hatimi', { text: 'Retention is AED 3.1M' });
    const checked = await r.rooms.checkClaim('hatimi', m.id);
    const c = await r.evidence.getCase(checked.claim as string);
    expect(c.reviewer).not.toBe('karim');
    r.setPreviewAs('hod');
    expect(JSON.stringify(await r.rooms.messages('hatimi'))).not.toContain('3.1M');
    expect(await code(r.evidence.getCase(checked.claim as string))).toBe('not_found');
  });

  it('keeps a recorded decision through reopen: it cannot be withdrawn, and the room cannot be deleted', async () => {
    const r = repos();
    const closed = await r.rooms.get('close-q3');
    const reopened = await r.rooms.reopen(closed.id, closed.version);
    expect(reopened.decision?.recordedAt).toBeTruthy();
    expect(reopened.state).toBe('discussing');
    expect(await code(r.rooms.withdraw(closed.id))).toBe('is_record');
    expect(await code(r.rooms.agree(closed.id))).toBe('is_record');
    expect(await code(r.rooms.remove(closed.id, reopened.version))).toBe('is_record');
    /* A new proposal supersedes it; the recorded one stays on the record and the room still refuses deletion. */
    const next = await r.rooms.proposeDecision(closed.id, 'Clear Mashreq too', [{ kind: 'figure', ref: 'UNRECONCILED', label: 'The shared chart' }]);
    expect(next.recorded?.map((d) => d.text)).toEqual(['Clear every Emirates NBD line before the close; exceptions go to the finance controller']);
    const withdrawn = await r.rooms.withdraw(closed.id);
    expect(await code(r.rooms.remove(closed.id, withdrawn.version))).toBe('is_record');
  });

  it('holds an edited message again when its figures change after the claim was checked', async () => {
    const r = repos();
    const m = await r.rooms.post('tt', { text: 'Broker units are about 6 of 14' });
    const checked = await r.rooms.checkClaim('tt', m.id);
    expect(checked.held).toBeUndefined();
    const same = await r.rooms.editMessage('tt', m.id, 'Broker units are about 6 of 14, give or take');
    expect(same.held).toBeUndefined();
    const edited = await r.rooms.editMessage('tt', m.id, 'Free cash is AED 999M');
    expect(edited.held).toBe(true);
    expect(edited.claim).toBeUndefined();
    r.setPreviewAs('ceo');
    expect((await r.rooms.messages('tt')).find((x) => x.id === m.id)?.text).toBeUndefined();
  });

  it('lets only its author check the claim of a message', async () => {
    const r = repos();
    expect(await code(r.rooms.checkClaim('tt', 'm5'))).toBe('not_owner');
    expect((await r.rooms.messages('tt')).find((m) => m.id === 'm5')?.text).toBeUndefined();
  });

  it('withdraws a decision softly, and restoring it brings back its agreements', async () => {
    const r = repos();
    const withdrawn = await r.rooms.withdraw('tt');
    expect(withdrawn.decision).toBeUndefined();
    expect(withdrawn.state).toBe('discussing');
    const back = await r.rooms.restoreDecision('tt');
    expect(back.state).toBe('decision_proposed');
    expect(back.decision).toMatchObject({ text: 'Hold the broker incentive while collections are below plan', agreed: ['yusuf'] });
    await r.rooms.withdraw('tt');
    await r.rooms.proposeDecision('tt', 'Another', [{ kind: 'figure', ref: 'COLLECTIONS', label: 'The shared chart' }]);
    expect(await code(r.rooms.restoreDecision('tt'))).toBe('has_decision');
  });

  it('puts a removed member back with their role and place', async () => {
    const r = repos();
    const before = (await r.rooms.get('tt')).members;
    await r.rooms.removeMember('tt', 'hana');
    const back = await r.rooms.restoreMember('tt', 'hana');
    expect(back.members).toEqual(before);
    expect(await code(r.rooms.restoreMember('tt', 'omar'))).toBe('not_found');
    /* Their access no longer covers the room: they do not come back through an undo. */
    await r.rooms.removeMember('tt', 'hana');
    const role = (await r.access.roles()).find((x) => x.people.includes('hana'));
    if (!role) throw new Error('hana holds no role');
    await r.access.updateGrants(role.id, { parts: { rooms: false } }, 'Collections leaves the rooms');
    expect(await code(r.rooms.restoreMember('tt', 'hana'))).toBe('out_of_scope');
  });

  it('files and closes in one write, and a refused close leaves the filing as it was', async () => {
    const r = repos();
    const tt = await r.rooms.get('tt');
    expect(await code(r.rooms.close('tt', 'none', tt.version - 1, { kind: 'department', ref: 'Treasury' }))).toBe('version_conflict');
    expect((await r.rooms.get('tt')).filedUnder).toEqual({ kind: 'department', ref: 'Receivables' });
    const closed = await r.rooms.close('tt', 'none', tt.version, { kind: 'department', ref: 'Treasury' });
    expect(closed.filedUnder).toEqual({ kind: 'department', ref: 'Treasury' });
  });

  it('answers only a summary of a department room the reader is not in', async () => {
    const r = repos();
    const broker = (await r.rooms.list('department')).find((x) => x.id === 'broker-units');
    expect(broker).toMatchObject({ id: 'broker-units', title: 'Broker-sold units falling overdue', owner: 'hana', members: [], memberCount: 2 });
    expect(broker?.description).toBeUndefined();
    expect(broker?.decision).toBeUndefined();
  });

  it('tells the other members of new messages, proposed decisions and closing', async () => {
    const r = repos();
    await r.rooms.post('tt', { text: 'Who chases the broker?' });
    await r.rooms.post('tt', { text: 'And by when?' });
    r.setPreviewAs('ceo');
    const daily = await r.home.daily();
    expect(daily.some((d) => d.to === '/data/rooms/tt' && /2 new messages/.test(d.text))).toBe(true);
    expect(daily.every((d) => !/\d+(\.\d+)?[MK%]/.test(d.text))).toBe(true);
    r.setPreviewAs('cfo');
    expect((await r.home.daily()).some((d) => /new messages/.test(d.text))).toBe(false);
    const tt = await r.rooms.get('tt');
    await r.rooms.close('tt', 'none', tt.version);
    r.setPreviewAs('ceo');
    expect((await r.home.daily()).some((d) => d.to === '/data/rooms/tt' && /closed/.test(d.text))).toBe(true);
  });

  it('counts unread messages per reader and clears them when the reader opens the room', async () => {
    const r = repos();
    expect((await r.rooms.get('tt')).unread).toBe(2);
    await r.rooms.markRead('tt');
    expect((await r.rooms.get('tt')).unread).toBe(0);
    r.setPreviewAs('ceo');
    await r.rooms.post('tt', { text: 'Who chases the broker?' });
    r.setPreviewAs('cfo');
    expect((await r.rooms.list()).find((x) => x.id === 'tt')?.unread).toBe(1);
  });

  it('reopens a room without messages as Opened, and answers the thread in time order', async () => {
    const r = repos();
    const fresh = await r.rooms.create(blank);
    const closed = await r.rooms.close(fresh.id, 'none', fresh.version);
    expect((await r.rooms.reopen(fresh.id, closed.version)).state).toBe('opened');
    const at = (await r.rooms.messages('hatimi')).map((m) => m.at);
    expect(at).toEqual([...at].sort());
  });
});
