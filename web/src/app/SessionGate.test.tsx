import { act } from 'react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { mountNode, settle, unmountAll, waitFor } from '../data/test/renderData';
import { getSessionSnapshot, resetSession, setSessionFetcher } from '../shared/session';
import { SessionGate } from './SessionGate';

const realFetch = globalThis.fetch;
const jwt = `h.${btoa(JSON.stringify({ sub: 'p1', name: 'Rania Aziz' }))}.s`;
const refresh = (answer: () => Response) => {
  const urls: string[] = [];
  setSessionFetcher(async (url) => {
    urls.push(url);
    return answer();
  });
  return urls;
};

describe('the session gate', () => {
  beforeEach(() => resetSession());
  afterEach(() => {
    unmountAll();
    setSessionFetcher(null);
    globalThis.fetch = realFetch;
    resetSession();
  });

  it('shows the app at once on the mocks, which need no sign-in, and asks Brain for nothing', async () => {
    const urls = refresh(() => new Response('{}', { status: 401 }));
    const host = mountNode(<SessionGate mocks>the app</SessionGate>);
    await settle();
    expect(host.textContent).toBe('the app');
    expect(urls).toHaveLength(0);
  });

  it('holds the app back until Brain’s cookie has been traded for a token, then shows it', async () => {
    const urls = refresh(() => new Response(JSON.stringify({ access_token: jwt, expires_in: 600 })));
    const host = mountNode(<SessionGate mocks={false}>the app</SessionGate>);
    expect(host.textContent).not.toContain('the app');
    await waitFor(() => host.textContent === 'the app');
    expect(urls).toEqual(['/api/v1/auth/refresh']);
    expect(getSessionSnapshot().user?.name).toBe('Rania Aziz');
  });

  it('lists devbrain’s seeded people in development when there is no session, and signs in as the one chosen', async () => {
    refresh(() => new Response('{}', { status: 401 }));
    const calls: string[] = [];
    globalThis.fetch = (async (url: string, init: RequestInit = {}) => {
      calls.push(`${init.method ?? 'GET'} ${url}`);
      if (url === '/brain/dev/people') return new Response(JSON.stringify([{ id: 'p1', name: 'Rania Aziz', title: 'CFO' }]));
      return new Response(JSON.stringify({ access_token: jwt, expires_in: 600 }));
    }) as typeof fetch;
    const host = mountNode(<SessionGate mocks={false}>the app</SessionGate>);
    await waitFor(() => !!host.querySelector('.di-devsign button'));
    expect(host.textContent).toContain('Rania Aziz');
    await act(async () => {
      (host.querySelector('.di-devsign button') as HTMLButtonElement).click();
    });
    await waitFor(() => host.textContent === 'the app');
    expect(calls).toEqual(['GET /brain/dev/people', 'POST /brain/dev/sign-in']);
  });
});
