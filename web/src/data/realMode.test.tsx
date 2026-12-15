/**
 * The Data app on the HTTP repositories (a hand-written fetch, no live backend): what each status draws.
 * 503 and network failures say "Data unavailable" where the read failed; 403 shows the access lock; 409 offers Reload.
 */
import { afterEach, describe, expect, it } from 'vitest';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { act } from 'react';
import { DataError } from '../features/data/errors';
import { createHttpDataRepositories } from '../features/data/http';
import { resourceCache, useResource } from '../features/data/useResource';
import { createMockDataRepositories } from '../features/data/mock';
import DataApp from './DataApp';
import { DataContext } from './context';
import { ToastProvider } from './common/Toaster';
import { useToast } from './common/toast';
import { mountDataApp, mountNode, settle, unmountAll, waitFor } from './test/renderData';

afterEach(() => unmountAll());

function mountHttp(status: number, path = '/data') {
  const calls: string[] = [];
  const repos = createHttpDataRepositories({
    fetcher: async (p) => {
      calls.push(p);
      return status === 0 ? Promise.reject(new TypeError('offline')) : new Response(JSON.stringify({ code: status === 403 ? 'forbidden' : undefined }), { status, headers: { 'Content-Type': 'application/problem+json' } });
    },
  });
  const host = mountNode(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/data/*" element={<DataApp repositories={repos} />} />
      </Routes>
    </MemoryRouter>,
  );
  return { host, calls };
}

describe('the Data app on the real API', () => {
  it('asks the product API under /brain/data/v1 and draws no sample figures when everything is down (503)', async () => {
    const { host, calls } = mountHttp(503);
    await settle(10);
    expect(calls.length).toBeGreaterThan(0);
    expect(calls.every((c) => c.startsWith('/brain/data/v1/'))).toBe(true);
    expect(host.textContent).not.toContain('Sample data');
    expect(host.textContent).not.toMatch(/AED/);
  });

  it('says the data is unavailable on a module page when the person’s access cannot be read (503), with a way to try again', async () => {
    const { host } = mountHttp(503, '/data/boards');
    await waitFor(() => /Data unavailable/.test(host.textContent ?? ''));
    expect(host.textContent).toContain('Data unavailable');
    expect([...host.querySelectorAll('button')].some((b) => b.textContent === 'Try again')).toBe(true);
  });

  it('says so on a network failure too, and shows the lock on a 403', async () => {
    const down = mountHttp(0, '/data/boards');
    await waitFor(() => /Data unavailable/.test(down.host.textContent ?? ''));
    unmountAll();
    resourceCache.clear();
    const denied = mountHttp(403, '/data/boards');
    await waitFor(() => /Outside your access/.test(denied.host.textContent ?? ''));
    expect(denied.host.textContent).toContain('Outside your access');
  });

  it('does not say "Sample data" on the real API, and does on the mocks, in the top bar', async () => {
    const { host } = mountHttp(503);
    await settle(10);
    expect(host.querySelector('.di-sample-flag')).toBeNull();
    unmountAll();
    const { app } = await mountDataApp('/data');
    expect(app.querySelector('.di-top .di-sample-flag')?.textContent).toBe('Sample data, not connected');
  });

  it('offers Reload on a 409 conflict, and Reload asks every read on screen again', async () => {
    let reads = 0;
    function Probe() {
      const toast = useToast();
      useResource('probe', async () => (reads += 1));
      return (
        <button type="button" id="boom" onClick={() => toast.error(new DataError('version_conflict', undefined, { current: { version: 7 } }))}>
          boom
        </button>
      );
    }
    const repos = createMockDataRepositories({ fresh: true, latency: 0 });
    const host = mountNode(
      <MemoryRouter>
        <DataContext.Provider value={{ repos, root: null }}>
          <ToastProvider>
            <Probe />
          </ToastProvider>
        </DataContext.Provider>
      </MemoryRouter>,
    );
    await settle();
    expect(reads).toBe(1);
    await act(async () => (host.querySelector('#boom') as HTMLButtonElement).click());
    const reload = [...document.querySelectorAll('.di-toast button')].find((b) => b.textContent === 'Reload') as HTMLButtonElement | undefined;
    expect(document.body.textContent).toContain('Reload and reapply your change');
    expect(reload).toBeDefined();
    await act(async () => reload?.click());
    await settle();
    expect(document.querySelector('.di-toast')).toBeNull();
    expect(reads).toBe(2);
  });
});
