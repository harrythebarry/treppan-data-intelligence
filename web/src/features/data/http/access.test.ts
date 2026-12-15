import { describe, expect, it } from 'vitest';
import { createHttpDataRepositories } from './index';

type Call = { path: string; init: RequestInit };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
function fake(answer: (c: Call) => Response = () => json({ items: [] })) {
  const calls: Call[] = [];
  return { calls, fetcher: async (path: string, init: RequestInit = {}) => (calls.push({ path, init }), answer({ path, init })) };
}
const header = (c: Call, name: string) => (c.init.headers as Record<string, string>)[name];

describe('the HTTP access repository (admin)', () => {
  it('reads recently deleted and the audit with its filters, and restores by type and id', async () => {
    const { calls, fetcher } = fake();
    const r = createHttpDataRepositories({ fetcher });
    await r.access.deleted();
    await r.access.audit({ actor: 'rania', objectType: 'role', q: 'cash', limit: 100000 });
    await r.access.restoreDeleted('board', 'b/1');
    expect(calls[0].path).toMatch(/^\/brain\/data\/v1\/deleted(\?|$)/);
    expect(calls[1].path).toMatch(/\/audit\?actor=rania&type=role&q=cash&limit=100000$/);
    expect(`${calls[2].init.method} ${calls[2].path}`).toBe('POST /brain/data/v1/deleted/board/b%2F1:restore');
    expect(header(calls[2], 'Idempotency-Key')).toBeTruthy();
  });

  it('sends the reason with every admin change, as a write with an Idempotency-Key', async () => {
    const { calls, fetcher } = fake();
    const r = createHttpDataRepositories({ fetcher });
    await r.access.createRole({ id: 'x_y', name: 'X', preset: 'cfo' }, 'why');
    await r.access.setMapping('company', 'co-1', [{ business: 'Development' }], 'same company');
    await r.access.certifyKpi('FREE_CASH', 'reconciled');
    await r.access.activateLoad('l1', 'reread');
    await r.access.setSchedule('c1', { schedule: 'daily', scheduleTime: '06:00', enabled: true }, 'morning');
    await r.access.explainSourceChange(4, 'restated');
    expect(calls.map((c) => `${c.init.method} ${c.path}`)).toEqual([
      'POST /brain/data/v1/access/roles',
      'PUT /brain/data/v1/access/mappings/company/co-1',
      'POST /brain/data/v1/admin/kpis/FREE_CASH:certify',
      'POST /brain/data/v1/admin/loads/l1:activate',
      'PUT /brain/data/v1/admin/schedule/c1',
      'POST /brain/data/v1/admin/source-changes/4:explain',
    ]);
    const bodies = calls.map((c) => JSON.parse(String(c.init.body)) as { reason: string });
    expect(bodies.map((b) => b.reason)).toEqual(['why', 'same company', 'reconciled', 'reread', 'morning', 'restated']);
    expect(calls.every((c) => !!header(c, 'Idempotency-Key'))).toBe(true);
  });

  it('reads the suggestions, loads, controls and schedule from the admin routes', async () => {
    const { calls, fetcher } = fake();
    const r = createHttpDataRepositories({ fetcher });
    await r.access.mappingSuggestions();
    await r.access.loadControls('l/1');
    await r.access.loads();
    await r.access.schedule();
    await r.access.kpiCatalogue();
    await r.access.sourceChanges();
    expect(calls.map((c) => c.path.split('?')[0])).toEqual([
      '/brain/data/v1/admin/mappings/suggestions',
      '/brain/data/v1/admin/loads/l%2F1/controls',
      '/brain/data/v1/admin/loads',
      '/brain/data/v1/admin/schedule',
      '/brain/data/v1/admin/kpis',
      '/brain/data/v1/admin/source-changes',
    ]);
  });
});
