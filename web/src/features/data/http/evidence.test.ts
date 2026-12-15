import { describe, expect, it } from 'vitest';
import { liveEvidence, PACK_WAIT, type EvidenceLive } from './evidence';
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
  it('calls the engine’s routes for cases, tasks and playbooks, with If-Match where it updates', async () => {
    const { calls, fetcher } = fake({ items: [], next: null });
    const r = createHttpDataRepositories({ fetcher });
    const live = liveEvidence(r.evidence) as EvidenceLive;
    await r.evidence.task('FIN/41');
    await r.evidence.trackedTasks();
    await r.evidence.overrideGate('FIN-41', 'Signed plans');
    await live.checkTask('FIN-41');
    await live.draftDescription('FIN-41');
    await r.evidence.saveEvidenceDescription('FIN-41', { what: 'Sent', where: [{ kind: 'mail', label: 'Mail' }], draftedFrom: 'manual' }, 2);
    await live.context('COLLECTIONS', 'Tréppan Tower');
    await r.evidence.restoreClaim('c1');
    await r.evidence.retirePlaybook('pb-send', 2);
    await r.access.audit({ q: 'broker', limit: 50 });
    expect(calls.map((c) => `${c.init.method} ${c.path}`)).toEqual([
      'GET /brain/data/v1/tasks/FIN%2F41',
      'GET /brain/data/v1/evidence/tracked?limit=100',
      'POST /brain/data/v1/tasks/FIN-41:override',
      'GET /brain/data/v1/tasks/FIN-41',
      'POST /brain/data/v1/tasks/FIN-41:check',
      'GET /brain/data/v1/tasks/FIN-41/evidence-description:draft',
      'PUT /brain/data/v1/tasks/FIN-41/evidence-description',
      'GET /brain/data/v1/evidence/context?kpi=COLLECTIONS&slice=Tr%C3%A9ppan%20Tower',
      'POST /brain/data/v1/claims/c1:restore',
      'POST /brain/data/v1/playbooks/pb-send:retire',
      expect.stringMatching(/^GET \/brain\/data\/v1\/audit\?.*q=broker/),
    ]);
    expect(JSON.parse(String(calls[2].init.body))).toEqual({ reason: 'Signed plans' });
    expect(header(calls[4], 'Idempotency-Key')).toBeTruthy();
    expect(header(calls[6], 'If-Match')).toBe('2');
    expect(header(calls[9], 'If-Match')).toBe('2');
  });

  it('refuses what is changed on the task in Brain, without calling anything', async () => {
    const { calls, fetcher } = fake();
    const { evidence } = createHttpDataRepositories({ fetcher });
    await expect(evidence.markDone('FIN-41')).rejects.toThrow('in Brain');
    await expect(evidence.comment('FIN-41', { text: 'Hi' })).rejects.toThrow('in Brain');
    await expect(evidence.untagKpi('FIN-41', 1)).rejects.toThrow('in Brain');
    expect(calls).toEqual([]);
  });

  it('follows a pack until it is ready, and throws the engine’s words when it fails', async () => {
    PACK_WAIT.every = 0;
    const answers = [{ id: 'p1', status: 'working' }, { id: 'p1', status: 'working' }, { id: 'p1', status: 'ready' }, { id: 'p2', status: 'working' }, { id: 'p2', status: 'failed', detail: 'The case is gone.' }];
    const paths: string[] = [];
    const fetcher = async (path: string) => {
      paths.push(path);
      return new Response(JSON.stringify(answers.shift()), { status: 200 });
    };
    const live = liveEvidence(createHttpDataRepositories({ fetcher }).evidence) as EvidenceLive;
    const pack = await live.pack({ type: 'case', id: 'c1' });
    expect(live.packPath(pack)).toBe('/brain/data/v1/evidence-packs/p1/download');
    expect(paths).toEqual(['/brain/data/v1/evidence-packs', '/brain/data/v1/evidence-packs/p1', '/brain/data/v1/evidence-packs/p1']);
    await expect(live.pack({ type: 'case', id: 'c2' })).rejects.toThrow('The case is gone.');
  });

  it('sends Admin’s finance controls with the grants and their reason', async () => {
    const { calls, fetcher } = fake();
    const r = createHttpDataRepositories({ fetcher });
    await r.access.updateGrants('hod', { levels: { cash: 'view' }, controls: { certify: true } }, 'Why');
    expect(calls[0].path).toBe('/brain/data/v1/access/roles/hod/grants');
    expect(JSON.parse(String(calls[0].init.body))).toEqual({ levels: { cash: 'view' }, controls: { certify: true }, reason: 'Why' });
  });
});
