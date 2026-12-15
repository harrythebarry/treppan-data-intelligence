import { describe, expect, it } from 'vitest';
import { createHttpDataRepositories } from './index';

type Call = { path: string; init: RequestInit };
function fake(body: unknown = {}) {
  const calls: Call[] = [];
  const fetcher = async (path: string, init: RequestInit = {}) => {
    calls.push({ path, init });
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
  };
  return { calls, fetcher };
}
const header = (c: Call, name: string) => (c.init.headers as Record<string, string>)[name];

describe('the HTTP Evidence repository', () => {
  it('calls Brain’s task routes for the KPI tag, the gate, closing and comments, with If-Match where it updates', async () => {
    const { calls, fetcher } = fake();
    const r = createHttpDataRepositories({ fetcher });
    await r.evidence.task('FIN/41');
    await r.evidence.tagKpi('FIN-41', { kpi: 'COLLECTIONS', slice: 'Tréppan Tower', target: 90, direction: 'up' }, 3);
    await r.evidence.untagKpi('FIN-41', 4);
    await r.evidence.setGate('FIN-41', { figure: true, evidence: true, reviewer: 'rania' }, 5);
    await r.evidence.removeGate('FIN-41', 6);
    await r.evidence.markDone('FIN-41');
    await r.evidence.overrideGate('FIN-41', 'Signed plans');
    await r.evidence.acceptAsReviewer('FIN-41');
    await r.evidence.comment('FIN-41', { text: 'Hi', data: { widget: 'w-ar', mode: 'live', days: 7 } });
    await r.evidence.editComment('FIN-41', 'cm1', 'Edited', 2);
    await r.evidence.deleteComment('FIN-41', 'cm1', 3);
    await r.evidence.restoreComment('FIN-41', 'cm1');
    await r.evidence.restoreClaim('c1');
    await r.evidence.previewData({ widget: 'w-ar', mode: 'snapshot' });
    await r.evidence.restoreKpiTag('FIN-41');
    await r.evidence.retirePlaybook('pb-send', 2);
    await r.access.audit({ q: 'broker', limit: 50 });
    expect(calls.map((c) => `${c.init.method} ${c.path}`)).toEqual([
      'GET /brain/data/v1/tasks/FIN%2F41',
      'PUT /brain/data/v1/tasks/FIN-41/kpi',
      'DELETE /brain/data/v1/tasks/FIN-41/kpi',
      'PUT /brain/data/v1/tasks/FIN-41/gate',
      'DELETE /brain/data/v1/tasks/FIN-41/gate',
      'POST /brain/data/v1/tasks/FIN-41:done',
      'POST /brain/data/v1/tasks/FIN-41:override',
      'POST /brain/data/v1/tasks/FIN-41/gate:accept',
      'POST /brain/data/v1/tasks/FIN-41/comments',
      'PATCH /brain/data/v1/tasks/FIN-41/comments/cm1',
      'DELETE /brain/data/v1/tasks/FIN-41/comments/cm1',
      'POST /brain/data/v1/tasks/FIN-41/comments/cm1:restore',
      'POST /brain/data/v1/claims/c1:restore',
      'POST /brain/data/v1/embeds:preview',
      'POST /brain/data/v1/tasks/FIN-41/kpi:restore',
      'POST /brain/data/v1/playbooks/pb-send:retire',
      expect.stringMatching(/^GET \/brain\/data\/v1\/audit\?.*q=broker/),
    ]);
    expect(header(calls[1], 'If-Match')).toBe('3');
    expect(header(calls[3], 'If-Match')).toBe('5');
    expect(header(calls[9], 'If-Match')).toBe('2');
    expect(JSON.parse(String(calls[6].init.body))).toEqual({ reason: 'Signed plans' });
    expect(header(calls[5], 'Idempotency-Key')).toBeTruthy();
  });

  it('sends Admin’s finance controls with the grants and their reason', async () => {
    const { calls, fetcher } = fake();
    const r = createHttpDataRepositories({ fetcher });
    await r.access.updateGrants('hod', { levels: { cash: 'view' }, controls: { certify: true } }, 'Why');
    expect(calls[0].path).toBe('/brain/data/v1/access/roles/hod/grants');
    expect(JSON.parse(String(calls[0].init.body))).toEqual({ levels: { cash: 'view' }, controls: { certify: true }, reason: 'Why' });
  });
});
