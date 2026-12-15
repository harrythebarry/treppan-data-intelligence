import { describe, expect, it } from 'vitest';
import { createHttpDataRepositories } from './index';

type Call = { path: string; init: RequestInit };

function fake(answer: (c: Call) => Response) {
  const calls: Call[] = [];
  const fetcher = async (path: string, init: RequestInit = {}) => {
    const c = { path, init };
    calls.push(c);
    return answer(c);
  };
  return { calls, fetcher };
}
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

describe('the HTTP lens repository', () => {
  it('asks Brain who may be told about an alert’s figure, by widget and slice', async () => {
    const { calls, fetcher } = fake(() => json(['hana', 'omar']));
    const r = createHttpDataRepositories({ fetcher });
    expect(await r.lens.alertRecipients('w-coll-project', 'Any project')).toEqual(['hana', 'omar']);
    expect(calls[0].init.method).toBe('GET');
    expect(calls[0].path).toBe('/brain/data/v1/me/alerts/recipients?widget=w-coll-project&slice=Any%20project');
  });

  it('asks what a new task on a figure starts from, and for the week', async () => {
    const { calls, fetcher } = fake(() => json({}));
    const r = createHttpDataRepositories({ fetcher });
    await r.lens.taskDraft('COLLECTIONS_VS_PLAN', 'Treppan Tower', 's1');
    await r.lens.taskDraft('FREE_CASH', 'Group');
    await r.lens.monday();
    expect(calls.map((c) => c.path)).toEqual([
      '/brain/data/v1/tracked-tasks/suggest?kpi=COLLECTIONS_VS_PLAN&slice=Treppan%20Tower&signal=s1',
      '/brain/data/v1/tracked-tasks/suggest?kpi=FREE_CASH&slice=Group',
      '/brain/data/v1/signals/monday',
    ]);
  });

  it('reads and writes the person’s own lens subscriptions under /me', async () => {
    const { calls, fetcher } = fake(() => json({ items: [] }));
    const r = createHttpDataRepositories({ fetcher });
    await r.lens.subscriptions();
    expect(calls[0].path.split('?')[0]).toBe('/brain/data/v1/me/lens-subscriptions');
  });
});
