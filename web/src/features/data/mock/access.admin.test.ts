import { describe, expect, it } from 'vitest';
import { DataError } from '../errors';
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

describe('the mock access repository (Admin)', () => {
  it('changes a role’s levels, parts and finance controls with a reason, before and after in the audit', async () => {
    const r = repos();
    const role = await r.access.updateGrants('hod', { levels: { receivables: 'view' }, parts: { lens: true }, controls: { certify: true } }, 'Department heads chase collections');
    expect(role).toMatchObject({ levels: { receivables: 'view' }, parts: { lens: true }, certify: true });
    const e = (await r.access.audit({ objectType: 'role', objectId: 'hod' })).items[0];
    expect(e).toMatchObject({ action: 'access.changed', reason: 'Department heads chase collections', actor: 'rania' });
    expect(e.before).toMatchObject({ levels: { receivables: 'tracked' }, certify: false });
  });

  it('applies a change on the next request: the previewed role sees it', async () => {
    const r = repos();
    await r.access.updateGrants('hod', { levels: { cash: 'view' } }, 'Cash for heads');
    r.setPreviewAs('hod');
    expect((await r.access.me()).role.levels.cash).toBe('view');
  });

  it('refuses a change without a reason, an empty change, an unknown level, and taking Admin from one’s own role', async () => {
    const r = repos();
    expect(await code(r.access.updateGrants('hod', { levels: { cash: 'view' } }, '  '))).toBe('needs_reason');
    expect(await code(r.access.updateGrants('hod', {}, 'Nothing'))).toBe('invalid');
    expect(await code(r.access.updateGrants('hod', { levels: { cash: 'all' as never } }, 'Bad'))).toBe('invalid');
    expect(await code(r.access.updateGrants('cfo', { parts: { admin: false } }, 'Oops'))).toBe('forbidden');
    expect(await code(r.access.updateGrants('nobody', { levels: { cash: 'view' } }, 'x'))).toBe('not_found');
  });

  it('keeps the Data admin page to holders of data.access:manage', async () => {
    const r = repos('ceo');
    expect(await code(r.access.roles())).toBe('forbidden');
    expect(await code(r.access.updateGrants('emp', { levels: { cash: 'view' } }, 'x'))).toBe('forbidden');
    expect(await code(r.access.audit())).toBe('forbidden');
  });

  it('works out effective access from every role a person holds, and who can see a domain', async () => {
    const r = repos();
    const e = await r.access.effective('karim');
    expect(e).toMatchObject({ roles: ['hod'], scope: 'department', levels: { receivables: 'tracked', work: 'view', cash: 'none' } });
    const who = await r.access.whoCanSee('receivables');
    expect(who.entries.map((x) => [x.role, x.level])).toEqual([
      ['cfo', 'export'],
      ['ceo', 'view'],
      ['fc', 'view'],
      ['recv', 'export'],
      ['hod', 'tracked'],
      ['lead', 'tracked'],
      ['emp', 'tracked'],
    ]);
  });

  it('lists soft-deleted objects of every module in Recently deleted and restores each', async () => {
    const r = repos();
    const b = await r.boards.create({ title: 'Scratch board' });
    await r.boards.remove(b.id, b.version);
    const t = await r.evidence.task('FIN-41');
    await r.evidence.untagKpi('FIN-41', t.version);
    const c = await r.evidence.comment('FIN-41', { text: 'To delete' });
    await r.evidence.deleteComment('FIN-41', c.id, c.version);
    const a = (await r.lens.alerts())[0];
    await r.lens.removeAlert(a.id, a.version);
    const types = (await r.access.deleted()).map((d) => d.type).sort();
    expect(types).toEqual(['alert', 'board', 'kpi_tag', 'task_comment']);
    for (const d of await r.access.deleted()) await r.access.restoreDeleted(d.type, d.id);
    expect(await r.access.deleted()).toEqual([]);
    expect((await r.boards.list()).some((x) => x.id === b.id)).toBe(true);
    expect((await r.evidence.task('FIN-41')).kpi).toMatchObject({ kpi: 'COLLECTIONS', atRaise: 78.4 });
    expect(await code(r.access.restoreDeleted('board', b.id))).toBe('not_found');
  });

  it('filters the audit by person and kind of object', async () => {
    const r = repos();
    await r.evidence.claim({ text: 'Collections improved', where: 'Typed in', kpi: 'COLLECTIONS' });
    const cases = await r.access.audit({ objectType: 'case' });
    expect(cases.items.every((e) => e.object.type === 'case')).toBe(true);
    expect((await r.access.audit({ actor: 'nobody' })).items).toEqual([]);
    expect((await r.access.audit({ limit: 1 })).items).toHaveLength(1);
  });

  it('searches the whole audit log on the server, not only the entries already loaded', async () => {
    const r = repos();
    for (let i = 0; i < 60; i += 1) await r.evidence.comment('FIN-44', { text: `Note ${i}` });
    /* The seeded access change is older than the newest 50 entries. */
    expect((await r.access.audit({ limit: 50 })).items.some((e) => e.reason === 'Broker statements for collections')).toBe(false);
    const found = await r.access.audit({ q: 'broker', limit: 50 });
    expect(found.items.map((e) => e.reason)).toEqual(['Broker statements for collections']);
    expect((await r.access.audit({ q: 'Rania Aziz', objectType: 'role' })).items).toHaveLength(3);
  });
});
