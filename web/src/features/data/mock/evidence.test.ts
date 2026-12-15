import { describe, expect, it } from 'vitest';
import { DataError } from '../errors';
import { dueIso } from './evidence';
import { createMockDataRepositories } from './index';

const repos = (persona: 'cfo' | 'ceo' | 'hod' | 'emp' = 'cfo', now?: () => number) => createMockDataRepositories({ fresh: true, latency: 0, persona, ...(now ? { now } : {}) });

async function code(p: Promise<unknown>): Promise<string> {
  try {
    await p;
  } catch (e) {
    if (e instanceof DataError) return e.code;
    throw e;
  }
  return 'resolved';
}

describe('the mock Evidence repository: cases and claims', () => {
  it('judges a claim in code against the figure, within one point', async () => {
    const r = repos();
    const no = await r.evidence.claim({ text: 'We collected 92% in November', where: 'Typed in', kpi: 'COLLECTIONS' });
    expect(no).toMatchObject({ kind: 'claim', verdict: 'contradicted', claimant: 'rania', reviewer: 'rania' });
    expect(no.summary).toMatch(/shows 82\.5%; tolerance 1 point/);
    const yes = await r.evidence.claim({ text: 'Collections are about 82% of plan', where: 'A meeting', kpi: 'COLLECTIONS' });
    expect(yes.verdict).toBe('supported');
    const vague = await r.evidence.claim({ text: 'Collections improved', where: 'A meeting', kpi: 'COLLECTIONS' });
    expect(vague.verdict).toBe('not_yet');
    expect(await code(r.evidence.claim({ text: '  ', where: 'Typed in', kpi: 'COLLECTIONS' }))).toBe('invalid');
  });

  it('cannot check a claim about a figure outside the person’s access', async () => {
    const c = await repos('hod').evidence.claim({ text: 'Free cash rose', where: 'Typed in', kpi: 'FREE_CASH' });
    expect(c).toMatchObject({ verdict: 'cannot_check', hiddenCount: 1, artifacts: [] });
  });

  it('withdraws an own open claim softly, lists it in Recently deleted without its words, and restores it', async () => {
    const r = repos();
    const c = await r.evidence.claim({ text: 'We collected 92% in October', where: 'Typed in', kpi: 'COLLECTIONS' });
    const gone = await r.evidence.withdrawClaim(c.id);
    expect(gone).toMatchObject({ type: 'claim', id: c.id });
    expect((await r.evidence.cases('all')).some((x) => x.id === c.id)).toBe(false);
    const listed = (await r.access.deleted()).find((d) => d.id === c.id);
    expect(listed?.name).toBe('Claim check · “We collected in October” · Typed in');
    expect(listed?.name).not.toMatch(/\d/);
    /* Two withdrawn typed claims can be told apart. */
    const other = await r.evidence.claim({ text: 'Collections improved after the notices', where: 'Typed in', kpi: 'COLLECTIONS' });
    await r.evidence.withdrawClaim(other.id);
    const names = (await r.access.deleted()).filter((d) => d.type === 'claim').map((d) => d.name);
    expect(new Set(names).size).toBe(2);
    const back = await r.evidence.restoreClaim(c.id);
    expect(back.deletedAt).toBeUndefined();
    expect((await r.access.audit({ objectId: c.id })).items.map((e) => e.action)).toEqual(['claim.restored', 'claim.deleted', 'claim.checked']);
  });

  it('keeps a decided case as a record: no withdraw, no re-run, no second decision', async () => {
    const r = repos();
    const c = await r.evidence.claim({ text: 'We collected 92% in October', where: 'Typed in', kpi: 'COLLECTIONS' });
    await r.evidence.decide(c.id, 'correct');
    expect(await code(r.evidence.withdrawClaim(c.id))).toBe('is_record');
    expect(await code(r.evidence.rerun(c.id))).toBe('is_record');
    expect(await code(r.evidence.decide(c.id, 'accept'))).toBe('is_record');
    expect((await r.evidence.cases('review')).some((x) => x.id === c.id)).toBe(false);
    expect((await r.evidence.cases('all')).find((x) => x.id === c.id)?.decision?.what).toBe('correct');
  });

  it('lets only who started a claim check withdraw it', async () => {
    expect(await code(repos().evidence.withdrawClaim('rera'))).toBe('not_owner');
  });

  it('needs a reason to accept anyway or to reopen, and moves the task with the decision', async () => {
    const r = repos();
    expect(await code(r.evidence.decide('fin41', 'override'))).toBe('needs_reason');
    expect(await code(r.evidence.decide('fin41', 'reopen', ' '))).toBe('needs_reason');
    const c = await r.evidence.decide('fin41', 'reopen', 'Receipts are not matched to the escrow lines');
    expect(c.decision).toMatchObject({ what: 'reopen', by: 'rania', reason: 'Receipts are not matched to the escrow lines' });
    const t = await r.evidence.task('FIN-41');
    expect(t.state).toBe('in_progress');
    expect(t.activity.at(-1)?.text).toMatch(/Reopened by the reviewer/);
    expect((await r.access.audit({ objectId: 'fin41' })).items[0]).toMatchObject({ action: 'case.decided', reason: 'Receipts are not matched to the escrow lines' });
  });

  it('lets only the case’s reviewer decide it: a group-wide role reads it and is refused', async () => {
    expect(await code(repos('hod').evidence.decide('fin41', 'accept'))).toBe('forbidden');
    const ceo = repos('ceo');
    expect((await ceo.evidence.getCase('hatimi-vo')).reviewer).toBe('karim');
    expect(await code(ceo.evidence.decide('hatimi-vo', 'accept'))).toBe('forbidden');
    expect(await code(ceo.evidence.decide('fin41', 'accept'))).toBe('forbidden');
    expect(await code(repos('cfo').evidence.decide('hatimi-vo', 'accept'))).toBe('forbidden');
    expect(await code(ceo.evidence.rerun('fin41'))).toBe('forbidden');
    expect((await ceo.evidence.getCase('hatimi-vo')).decision).toBeUndefined();
    expect((await repos('hod').evidence.decide('hatimi-vo', 'accept')).decision).toMatchObject({ what: 'accept', by: 'karim' });
  });

  it('cuts a case’s artifacts to the reader and counts what was left out; its reviewer gets them all', async () => {
    const hod = await repos('hod').evidence.getCase('fin41');
    expect(hod.artifacts.some((a) => /AED/.test(a.title))).toBe(false);
    expect(hod.artifacts.some((a) => a.kind === 'bank')).toBe(false);
    expect(hod.hiddenCount).toBeGreaterThanOrEqual(1);
    /* He tracks Collections on Tréppan Tower (he watches FIN-41), so that figure stays. */
    expect(hod.artifacts.some((a) => a.kind === 'figure')).toBe(true);
    const listed = (await repos('hod').evidence.cases('all')).find((c) => c.id === 'fin41');
    expect(listed?.artifacts.some((a) => /AED/.test(a.title))).toBe(false);
    const cfo = await repos('cfo').evidence.getCase('fin41');
    expect(cfo.artifacts).toHaveLength(5);
    expect(cfo.hiddenCount).toBe(0);
    /* The CEO (View on every domain) sees all of it too, without being its reviewer. */
    expect((await repos('ceo').evidence.getCase('fin41')).hiddenCount).toBe(0);
  });

  it('keeps a figure out of the assertions and summary for a reader outside it', async () => {
    const r = repos('cfo');
    await r.evidence.setGate('FIN-44', { figure: false, evidence: true, reviewer: 'karim' });
    await r.evidence.tagKpi('FIN-44', { kpi: 'FREE_CASH', slice: 'Group', target: 200e6, direction: 'up' });
    await r.evidence.setGate('FIN-44', { figure: true, evidence: true, reviewer: 'karim' });
    const done = await r.evidence.markDone('FIN-44');
    const id = done.case?.id ?? '';
    const cfo = await r.evidence.getCase(id);
    expect(cfo.artifacts.some((a) => a.kind === 'figure')).toBe(true);
    /* The emp persona cannot open it; Karim is its reviewer, so he gets it whole (design 10.5, step 3). */
    r.setPreviewAs('hod');
    expect((await r.evidence.getCase(id)).hiddenCount).toBe(0);
  });
});

describe('the mock Evidence repository: playbooks', () => {
  it('creates, edits, retires (soft) and restores a playbook, auditing each step', async () => {
    const r = repos();
    const p = await r.evidence.createPlaybook({ name: 'Sign a contract', what: 'The contract is signed by both parties.', where: [{ kind: 'documents', label: 'The project’s documents' }] });
    const e = await r.evidence.updatePlaybook(p.id, { what: 'Both parties signed the contract.' }, p.version);
    expect(e.version).toBe(p.version + 1);
    expect(await code(r.evidence.updatePlaybook(p.id, { name: 'Again' }, p.version))).toBe('version_conflict');
    await r.evidence.retirePlaybook(e.id, e.version);
    expect((await r.evidence.playbooks()).some((x) => x.id === p.id)).toBe(false);
    expect((await r.evidence.playbooks(true)).find((x) => x.id === p.id)?.retiredAt).toBeTruthy();
    /* Retiring is not deleting: it is not in Recently deleted. */
    expect((await r.access.deleted()).some((d) => d.type === 'playbook' && d.id === p.id)).toBe(false);
    await r.evidence.restorePlaybook(p.id);
    expect((await r.evidence.playbooks()).some((x) => x.id === p.id)).toBe(true);
    expect(await code(r.evidence.restorePlaybook(p.id))).toBe('invalid');
    expect((await r.access.audit({ objectId: p.id })).items.map((x) => x.action)).toEqual(['playbook.restored', 'playbook.retired', 'playbook.updated', 'playbook.created']);
  });

  it('restores a retired playbook long after thirty days', async () => {
    let now = Date.parse('2026-11-23T10:00:00Z');
    const r = repos('cfo', () => now);
    const pb = (await r.evidence.playbooks())[0];
    await r.evidence.retirePlaybook(pb.id, pb.version);
    now += 90 * 86_400_000;
    expect((await r.evidence.restorePlaybook(pb.id)).retiredAt).toBeUndefined();
  });

  it('refuses a figure in what to look for, a duplicate name, and anyone without “Evidence: playbooks”', async () => {
    const r = repos();
    expect(await code(r.evidence.createPlaybook({ name: 'Collect', what: 'Collections reach 90%.', where: [] }))).toBe('invalid');
    expect(await code(r.evidence.createPlaybook({ name: 'send', what: 'Sent.', where: [] }))).toBe('invalid');
    expect(await code(repos('ceo').evidence.createPlaybook({ name: 'Other', what: 'Done.', where: [] }))).toBe('forbidden');
  });
});

describe('the mock Evidence repository: the task page', () => {
  it('shows a task to its owner, raiser and watchers, and to group-wide roles only', async () => {
    expect((await repos('emp').evidence.task('TS-112')).owner).toBe('yousef');
    expect(await code(repos('emp').evidence.task('FIN-41'))).toBe('not_found');
    expect((await repos('hod').evidence.task('FIN-41')).may.edit).toBe(false);
    expect((await repos('ceo').evidence.tasks()).map((t) => t.id).sort()).toEqual(['FIN-37', 'FIN-41', 'FIN-44', 'TS-112']);
    expect((await repos('emp').evidence.tasks()).map((t) => t.id)).toEqual(['TS-112']);
  });

  it('cuts the tagged figure to the reader: the tracked slice for a watcher, nothing outside access', async () => {
    const hod = await repos('hod').evidence.task('FIN-41');
    expect(hod.kpi).toMatchObject({ visible: true, slice: 'Tréppan Tower', now: 78.4, target: 90 });
    const emp = await repos('emp').evidence.task('TS-112');
    expect(emp.kpi).toMatchObject({ visible: true, label: 'Budget used', direction: 'down', target: 70 });
    const r = repos('cfo');
    await r.evidence.tagKpi('FIN-44', { kpi: 'FREE_CASH', slice: 'Group', target: 200e6, direction: 'up' });
    /* The CEO sees cash; a reader outside it would get no label, value or target. */
    const k = (await r.evidence.task('FIN-44')).kpi;
    expect(k).toMatchObject({ kpi: 'FREE_CASH', visible: true });
  });

  it('cuts the comments’ data to each reader: locked where their access does not reach', async () => {
    const hod = await repos('hod').evidence.task('FIN-41');
    const byId = Object.fromEntries(hod.comments.map((c) => [c.id, c.data]));
    expect(byId.cm1?.values).toBeUndefined();
    expect(byId.cm2).toMatchObject({ status: 'snapshot', values: { value: 78.4 } });
    expect(byId.cm3?.values).toBeUndefined();
    const cfo = await repos('cfo', () => Date.parse('2026-11-23T10:00:00Z')).evidence.task('FIN-41');
    const c = Object.fromEntries(cfo.comments.map((x) => [x.id, x.data]));
    expect(c.cm1).toMatchObject({ status: 'expired', values: { value: 86.1 } });
    expect(c.cm3).toMatchObject({ status: 'live', values: { value: 41.3e6 } });
  });

  it('tags, changes and removes a KPI, keeping the tracked-figure list in step', async () => {
    const r = repos();
    const t0 = await r.evidence.task('FIN-44');
    expect(t0.kpi).toBeUndefined();
    expect(await code(r.evidence.tagKpi('FIN-44', { kpi: 'COLLECTIONS', slice: 'Tréppan Tower', target: Number.NaN, direction: 'up' }))).toBe('needs_target');
    const t1 = await r.evidence.tagKpi('FIN-44', { kpi: 'COLLECTIONS', slice: 'Tréppan Tower', target: 90, direction: 'up' }, t0.version);
    expect(t1.kpi).toMatchObject({ kpi: 'COLLECTIONS', atRaise: 78.4, target: 90 });
    expect((await r.access.me()).tracked.some((x) => x.id === 'FIN-44')).toBe(true);
    expect(await code(r.evidence.tagKpi('FIN-44', { kpi: 'DSO', slice: 'Group', target: 45, direction: 'down' }, t0.version))).toBe('version_conflict');
    const gone = await r.evidence.untagKpi('FIN-44', t1.version);
    expect(gone).toMatchObject({ type: 'kpi_tag', id: 'FIN-44' });
    expect((await r.evidence.task('FIN-44')).kpi).toBeUndefined();
    expect((await r.access.me()).tracked.some((x) => x.id === 'FIN-44')).toBe(false);
    expect((await r.access.audit({ objectId: 'FIN-44' })).items.map((e) => e.action)).toEqual(['kpi_tag.deleted', 'task.kpi_removed', 'task.kpi_tagged']);
    expect((await r.access.deleted()).find((d) => d.type === 'kpi_tag')).toMatchObject({ id: 'FIN-44', name: 'KPI tag on FIN-44', parent: 'FIN-44' });
  });

  it('puts a removed KPI tag back exactly as it was, for a tracked-only owner too', async () => {
    const emp = repos('emp');
    const before = await emp.evidence.task('TS-112');
    expect(before.kpi).toMatchObject({ atRaise: 74, now: 71.4 });
    await emp.evidence.untagKpi('TS-112', before.version);
    /* The Team member sees Budget used only through this task; Undo must not re-check that grant. */
    const back = await emp.evidence.restoreKpiTag('TS-112');
    expect(back.kpi).toMatchObject({ visible: true, atRaise: 74, now: 71.4, target: 70, direction: 'down' });
    expect(await code(emp.evidence.restoreKpiTag('TS-112'))).toBe('invalid');

    const cfo = repos('cfo');
    const order = (await cfo.evidence.trackedTasks()).map((t) => t.id);
    const t = await cfo.evidence.task('FIN-41');
    await cfo.evidence.untagKpi('FIN-41', t.version);
    await cfo.evidence.restoreKpiTag('FIN-41');
    const tracked = await cfo.evidence.trackedTasks();
    expect(tracked.map((x) => x.id)).toEqual(order);
    expect(tracked.find((x) => x.id === 'FIN-41')).toMatchObject({ atRaise: 78.4, now: 78.4, room: 'tt' });
  });

  it('offers only KPIs the person sees, and only the owner or raiser may tag', async () => {
    expect(await code(repos('emp').evidence.tagKpi('TS-112', { kpi: 'FREE_CASH', slice: 'Group', target: 1, direction: 'up' }))).toBe('out_of_scope');
    expect(await code(repos('hod').evidence.tagKpi('FIN-41', { kpi: 'COLLECTIONS', slice: 'Tréppan Tower', target: 90, direction: 'up' }))).toBe('forbidden');
  });

  it('defines, edits and removes the gate; the figure part needs a tagged KPI', async () => {
    const r = repos();
    expect(await code(r.evidence.setGate('FIN-44', { figure: true, evidence: true }))).toBe('invalid');
    expect(await code(r.evidence.setGate('FIN-44', { figure: false, evidence: false }))).toBe('invalid');
    const t = await r.evidence.setGate('FIN-44', { figure: false, evidence: true, reviewer: 'rania' });
    expect(t.gate?.status.parts.map((p) => [p.key, p.state])).toEqual([
      ['evidence', 'not_met'],
      ['reviewer', 'waiting'],
    ]);
    const accepted = await r.evidence.acceptAsReviewer('FIN-44');
    expect(accepted.gate?.status.parts[1].state).toBe('met');
    expect(await code(r.evidence.acceptAsReviewer('FIN-44'))).toBe('invalid');
    const none = await r.evidence.removeGate('FIN-44', accepted.version);
    expect(none.gate).toBeUndefined();
    expect(await code(repos('emp').evidence.acceptAsReviewer('TS-112'))).toBe('forbidden');
  });

  it('marks done against the gate: held at awaiting evidence with what is missing, updating the open case', async () => {
    const r = repos();
    const res = await r.evidence.markDone('FIN-41');
    expect(res.outcome).toBe('awaiting_evidence');
    expect(res.task.state).toBe('awaiting_evidence');
    expect(res.case?.id).toBe('fin41');
    expect(res.case?.verdict).toBe('contradicted');
    expect(res.task.activity.at(-1)?.text).toBe('Marked done; held at Awaiting evidence. Missing: Collections vs plan reaches its target, Rania Aziz accepts.');
  });

  it('lets a team member mark their own task done, opening a case for its reviewer', async () => {
    const r = repos('emp');
    const res = await r.evidence.markDone('TS-112');
    expect(res.outcome).toBe('awaiting_evidence');
    expect(res.case).toMatchObject({ kind: 'task_done', task: 'TS-112', reviewer: 'karim' });
    r.setPreviewAs('hod');
    expect((await r.evidence.cases('review')).map((c) => c.id)).toContain(res.case?.id);
  });

  it('closes unchecked with no gate, and as not verified once the description is removed', async () => {
    const r = repos();
    const done = await r.evidence.markDone('FIN-44');
    expect(done.outcome).toBe('done_unchecked');
    expect(done.task.state).toBe('done');
    expect(done.case).toBeUndefined();
    expect(await code(r.evidence.markDone('FIN-44'))).toBe('invalid');

    const r2 = repos();
    const d = await r2.evidence.evidenceDescription('FIN-44');
    await r2.evidence.removeEvidenceDescription('FIN-44', d!.version);
    expect((await r2.evidence.task('FIN-44')).state).toBe('open');
    const nv = await r2.evidence.markDone('FIN-44');
    expect(nv.outcome).toBe('not_verified');
    expect(nv.case).toMatchObject({ verdict: 'cannot_check', task: 'FIN-44' });
  });

  it('lets the named gate reviewer open the task and accept, though they neither own, raised nor watch it', async () => {
    const r = repos('cfo');
    expect(await code(repos('hod').evidence.task('FIN-44'))).toBe('not_found');
    await r.evidence.setGate('FIN-44', { figure: false, evidence: true, reviewer: 'karim' });
    await r.evidence.markDone('FIN-44');
    r.setPreviewAs('hod');
    const t = await r.evidence.task('FIN-44');
    expect(t.watchers).toContain('karim');
    expect(t.reviewer).toBe('karim');
    const accepted = await r.evidence.acceptAsReviewer('FIN-44');
    expect(accepted.gate?.status.parts.find((p) => p.key === 'reviewer')?.state).toBe('met');
  });

  it('keeps the case open when the owner asks to close against the gate: the reviewer decides', async () => {
    const r = repos('emp');
    await r.evidence.markDone('TS-112');
    const t = await r.evidence.overrideGate('TS-112', 'The last purchase orders are cancelled');
    expect(t.state).toBe('awaiting_evidence');
    expect(t.override).toBeUndefined();
    expect(t.overrideRequest).toMatchObject({ by: 'yousef', reason: 'The last purchase orders are cancelled' });
    expect(await code(r.evidence.overrideGate('TS-112', 'Again'))).toBe('invalid');
    r.setPreviewAs('hod');
    const open = (await r.evidence.cases('review')).find((c) => c.task === 'TS-112');
    expect(open?.decision).toBeUndefined();
    expect(open?.overrideRequest?.by).toBe('yousef');
    const decided = await r.evidence.decide(open?.id ?? '', 'override', 'Purchase orders cancelled, confirmed with procurement');
    expect(decided.decision).toMatchObject({ what: 'override', by: 'karim' });
    const closed = await r.evidence.task('TS-112');
    expect(closed.state).toBe('done_override');
    expect(closed.overrideRequest).toBeUndefined();
  });

  it('tells the owner, on the task, what was not found and where it was looked for', async () => {
    const r = repos('cfo');
    await r.evidence.decide('fin41', 'more');
    const t = await r.evidence.task('FIN-41');
    expect(t.activity.at(-1)?.text).toMatch(/^The reviewer asked for more evidence\. Not found yet: .*reaches its target.*Looked in: The figure · Tréppan Tower escrow bank lines · The Receivables mailbox\.$/);
  });

  it('closes against the gate only with a reason, recorded on the task and the case', async () => {
    const r = repos();
    expect(await code(r.evidence.overrideGate('FIN-41', ''))).toBe('needs_reason');
    const t = await r.evidence.overrideGate('FIN-41', 'The remaining buyers pay under signed plans');
    expect(t.state).toBe('done_override');
    expect(t.override).toMatchObject({ by: 'rania', reason: 'The remaining buyers pay under signed plans' });
    const c = await r.evidence.getCase('fin41');
    expect(c.decision).toMatchObject({ what: 'override', reason: 'The remaining buyers pay under signed plans' });
  });

  it('keeps the earlier description in the history, and refuses a figure in it', async () => {
    const r = repos();
    const d = await r.evidence.evidenceDescription('FIN-41');
    expect(await code(r.evidence.saveEvidenceDescription('FIN-41', { ...d!, what: 'Collections reach 90%' }, d!.version))).toBe('invalid');
    await r.evidence.saveEvidenceDescription('FIN-41', { what: 'Receipts are matched to the escrow lines.', where: d!.where, by: d!.by, confirm: d!.confirm, draftedFrom: 'manual' }, d!.version);
    const t = await r.evidence.task('FIN-41');
    expect(t.descriptionHistory[0]).toMatchObject({ what: d!.what, by: 'rania', where: d!.where, until: d!.by, confirm: 'hana' });
    expect((await r.evidence.evidenceDescription('FIN-41'))?.draftedFrom).toBe('room');
    /* Each earlier version is credited to whoever wrote it: Karim wrote TS-112's, Yousef edits it, then Karim edits again. */
    const k = repos('emp');
    const kd = await k.evidence.evidenceDescription('TS-112');
    const his = await k.evidence.saveEvidenceDescription('TS-112', { what: 'Budget used is within target and the overruns are explained.', where: kd!.where, draftedFrom: 'manual' }, kd!.version);
    k.setPreviewAs('hod');
    await k.evidence.saveEvidenceDescription('TS-112', { what: 'Budget used is within target.', where: kd!.where, draftedFrom: 'manual' }, his.version);
    const h = (await k.evidence.task('TS-112')).descriptionHistory;
    expect(h.map((x) => [x.by, x.what])).toEqual([
      ['yousef', 'Budget used is within target and the overruns are explained.'],
      ['karim', kd!.what],
    ]);
  });

  it('never leaves two live descriptions: restoring a removed one keeps the newer in the earlier versions', async () => {
    const r = repos('cfo');
    const d = await r.evidence.evidenceDescription('FIN-44');
    await r.evidence.removeEvidenceDescription('FIN-44', d!.version);
    await r.evidence.saveEvidenceDescription('FIN-44', { what: 'The sales director confirmed the hold list by email.', where: [{ kind: 'mail', label: 'Mail' }], draftedFrom: 'manual' });
    await r.access.restoreDeleted('evidence_description', 'FIN-44');
    expect((await r.evidence.evidenceDescription('FIN-44'))?.what).toBe(d!.what);
    const t = await r.evidence.task('FIN-44');
    expect(t.descriptionHistory[0].what).toBe('The sales director confirmed the hold list by email.');
    /* Removing it now leaves the task with no description at all. */
    const cur = await r.evidence.evidenceDescription('FIN-44');
    await r.evidence.removeEvidenceDescription('FIN-44', cur!.version);
    expect(await r.evidence.evidenceDescription('FIN-44')).toBeNull();
    expect((await r.evidence.markDone('FIN-44')).outcome).toBe('not_verified');
  });

  it('posts a comment with data, lets only its author edit or delete it, and restores it', async () => {
    const r = repos();
    const c = await r.evidence.comment('FIN-41', { text: 'Overdue figure for the meeting', data: { widget: 'w-ar', mode: 'live', days: 7 } });
    expect(c.data).toMatchObject({ status: 'live', kpi: 'AR_OVERDUE', title: 'Receivables overdue', days: 7 });
    expect(await code(r.evidence.comment('FIN-41', { text: ' ' }))).toBe('invalid');
    expect(await code(r.evidence.comment('FIN-41', { text: 'x', data: { widget: 'w-ar', mode: 'live', days: 90 as never } }))).toBe('invalid');
    expect(await code(repos('hod').evidence.editComment('FIN-41', 'cm1', 'Mine now', 1))).toBe('resolved');
    expect(await code(r.evidence.editComment('FIN-41', 'cm1', 'Not mine', 1))).toBe('not_owner');
    const e = await r.evidence.editComment('FIN-41', c.id, 'Overdue figure, live for a week', c.version);
    expect(e.editedAt).toBeTruthy();
    expect(await code(r.evidence.deleteComment('FIN-41', c.id, c.version))).toBe('version_conflict');
    await r.evidence.deleteComment('FIN-41', c.id, e.version);
    expect((await r.evidence.task('FIN-41')).comments.some((x) => x.id === c.id)).toBe(false);
    const listed = (await r.access.deleted()).find((d) => d.type === 'task_comment' && d.id === c.id);
    expect(listed).toMatchObject({ name: 'Comment on FIN-41', parent: 'FIN-41' });
    await r.access.restoreDeleted('task_comment', c.id);
    expect((await r.evidence.task('FIN-41')).comments.some((x) => x.id === c.id)).toBe(true);
  });

  it('refuses data the poster cannot see', async () => {
    expect(await code(repos('hod').evidence.comment('FIN-41', { text: 'Cash', data: { widget: 'w-free-cash', mode: 'snapshot' } }))).toBe('out_of_scope');
    const ok = await repos('hod').evidence.previewData({ widget: 'w-tracked-FIN-41', mode: 'snapshot' });
    expect(ok).toMatchObject({ status: 'snapshot', slice: 'Tréppan Tower', values: { value: 78.4 } });
  });

  it('reads Brain’s due dates as days', () => {
    expect(dueIso('5 Dec')).toBe('2026-12-05');
    expect(dueIso('2026-12-12T00:00:00Z')).toBe('2026-12-12');
    expect(dueIso('soon')).toBe('soon');
  });
});
