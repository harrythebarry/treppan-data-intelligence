/**
 * Test-only: mounts the Data app (or any Data screen) in jsdom on a fresh mock store with no latency.
 * jsdom lacks layout observers (Radix popovers use them): they are stubbed.
 */
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { vi } from 'vitest';
import { createMockDataRepositories } from '../../features/data/mock';
import { SEED_NOW } from '../../features/data/mock/seed';
import { resourceCache } from '../../features/data/useResource';
import type { PersonaId } from '../../features/data/types';
import DataApp from '../DataApp';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

class NoObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}

let mounted: { root: Root; host: HTMLElement }[] = [];

export function stubLayout(): void {
  vi.stubGlobal('ResizeObserver', NoObserver);
  if (!window.matchMedia) {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: false, media: query, onchange: null, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false }));
  }
  Element.prototype.scrollIntoView ??= () => undefined;
  Element.prototype.hasPointerCapture ??= () => false;
}

/** Lets promises, lazy chunks and effects settle. */
export async function settle(rounds = 6): Promise<void> {
  for (let i = 0; i < rounds; i += 1) {
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });
  }
}

/** Waits (up to `ms`) until `ok()` holds, letting React work in between. */
export async function waitFor(ok: () => boolean, ms = 3_000): Promise<void> {
  const until = Date.now() + ms;
  while (!ok() && Date.now() < until) {
    await act(async () => {
      await new Promise((r) => setTimeout(r, 15));
    });
  }
}

export function mountNode(node: ReactNode): HTMLElement {
  stubLayout();
  const host = document.createElement('div');
  document.body.appendChild(host);
  const root = createRoot(host);
  act(() => root.render(node));
  mounted.push({ root, host });
  return host;
}

/** The whole Data app at `path`, previewed as `persona`, on its own fresh store. */
export async function mountDataApp(path = '/data', persona: PersonaId = 'cfo', given?: ReturnType<typeof createMockDataRepositories>) {
  try {
    localStorage.setItem('di-preview', JSON.stringify({ user: '', persona }));
  } catch {
    /* jsdom has storage */
  }
  /* The sample data is dated around SEED_NOW: pin the clock there (evening of the data day, after the last sample message) (only `Date`, still ticking; timers stay real) so a rule such as
     "reopen within 30 days of closing" reads the same on every day the tests run. */
  vi.useFakeTimers({ toFake: ['Date'], shouldAdvanceTime: true, now: Date.parse(SEED_NOW) + 12 * 3_600_000 });
  const repos = given ?? createMockDataRepositories({ fresh: true, latency: 0, persona });
  const host = mountNode(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/data/*" element={<DataApp repositories={repos} />} />
      </Routes>
    </MemoryRouter>,
  );
  await settle();
  /* A module's page is a lazy chunk: wait until the page is drawn (no loading skeleton left). */
  await waitFor(() => !!host.querySelector('.di-main:not([aria-busy="true"])'));
  return { host, repos, app: host.querySelector('.di-app') as HTMLElement };
}

export function unmountAll(): void {
  for (const m of mounted) {
    act(() => m.root.unmount());
    m.host.remove();
  }
  mounted = [];
  vi.useRealTimers();
  resourceCache.clear();
  document.body.innerHTML = '';
  try {
    localStorage.clear();
  } catch {
    /* ignore */
  }
}

export const click = async (el: Element | null | undefined): Promise<void> => {
  if (!el) throw new Error('nothing to click');
  await act(async () => {
    (el as HTMLElement).click();
  });
  await settle(3);
};

export const byText = (root: ParentNode, selector: string, text: string | RegExp): HTMLElement | undefined =>
  [...root.querySelectorAll<HTMLElement>(selector)].find((e) => (typeof text === 'string' ? e.textContent?.trim() === text : text.test(e.textContent ?? '')));

export async function type(el: HTMLInputElement | HTMLTextAreaElement, value: string): Promise<void> {
  const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto, 'value')?.set?.call(el, value);
    el.dispatchEvent(new Event('input', { bubbles: true }));
  });
}

export async function press(key: string, target: EventTarget = window): Promise<void> {
  await act(async () => {
    target.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }));
  });
}
