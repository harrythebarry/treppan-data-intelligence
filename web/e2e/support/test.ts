import { test as base, expect, type BrowserContext, type Page, type TestInfo } from '@playwright/test';

export { expect };

/** devbrain's seeded people, by what they are at Fakhruddin. */
export type Person = 'rania' | 'yusuf' | 'omar' | 'hana' | 'karim' | 'layla' | 'yousef' | 'daniel' | 'nadia';

export const DATA = '/brain/data/v1';
export const ENGINE = '/brain/data/engine/v1';

type Api = {
  get: <T = Record<string, unknown>>(path: string, headers?: Record<string, string>) => Promise<{ status: number; body: T }>;
  send: <T = Record<string, unknown>>(method: 'POST' | 'PUT' | 'PATCH' | 'DELETE', path: string, body?: unknown, version?: number, headers?: Record<string, string>) => Promise<{ status: number; body: T }>;
};

type Fixtures = {
  /** A signed-in browser of one person. The same person in one test is the same browser. */
  as: (person: Person, options?: { width?: number; theme?: 'light' | 'dark' }) => Promise<Page>;
  /** The same API the app calls, through Brain's forwarder, as one person: for checking, and for what Brain does. */
  api: (person: Person) => Promise<Api>;
};

/* A refused figure or page is what several points are about, so a 403 or 404 is not a fault by itself. Anything the
   page throws, and any answer of 500, is. */
const quiet = /Failed to load resource/;
const faults = new WeakMap<BrowserContext, string[]>();

export const test = base.extend<Fixtures>({
  as: async ({ browser, baseURL }, use, info) => {
    const held = new Map<string, Page>();
    await use(async (person, options = {}) => {
      const key = JSON.stringify([person, options]);
      const open = held.get(key);
      if (open) return open;
      const context = await browser.newContext({ baseURL, acceptDownloads: true, viewport: { width: options.width ?? 1440, height: options.width && options.width < 600 ? 844 : 900 } });
      await context.addInitScript((theme) => localStorage.setItem('di-theme', theme), options.theme ?? 'light');
      const signed = await context.request.post('/brain/dev/sign-in', { data: { person } });
      expect(signed.status(), `${person} signs in`).toBe(200);
      const page = await context.newPage();
      const found: string[] = [];
      faults.set(context, found);
      page.on('console', (m) => m.type() === 'error' && !quiet.test(m.text()) && found.push(`${person}: ${m.text().slice(0, 300)}`));
      page.on('pageerror', (e) => found.push(`${person}: ${String(e).slice(0, 300)}`));
      page.on('response', (r) => r.status() >= 500 && found.push(`${person}: ${r.status()} ${new URL(r.url()).pathname}`));
      held.set(key, page);
      return page;
    });
    const all = [...held.values()].flatMap((p) => faults.get(p.context()) ?? []);
    for (const [key, page] of held) {
      if (info.status !== info.expectedStatus) await info.attach(key, { body: await page.screenshot({ fullPage: true }).catch(() => Buffer.from('')), contentType: 'image/png' });
      await page.context().close();
    }
    expect(all, 'nothing was thrown and no call answered 5xx').toEqual([]);
  },
  api: async ({ playwright, baseURL }, use) => {
    const made: { dispose: () => Promise<void> }[] = [];
    await use(async (person) => {
      const http = await playwright.request.newContext({ baseURL });
      made.push(http);
      const { access_token } = (await (await http.post('/brain/dev/sign-in', { data: { person } })).json()) as { access_token: string };
      const auth = { Authorization: `Bearer ${access_token}` };
      type Answer = Awaited<ReturnType<typeof http.get>>;
      /* The proxy lets a person make 600 calls a minute. Past that it refuses before anything is done, and says how long to wait. */
      const read = async <T>(ask: () => Promise<Answer>) => {
        let r = await ask();
        for (let again = 0; again < 2 && r.status() === 429; again += 1) {
          await new Promise((done) => setTimeout(done, Number(r.headers()['retry-after'] ?? 5) * 1000));
          r = await ask();
        }
        return { status: r.status(), body: (await r.json().catch(() => ({}))) as T };
      };
      return {
        get: async (path, headers) => read(() => http.get(path, { headers: { ...auth, ...headers } })),
        send: async (method, path, body, version, headers) => {
          const key = crypto.randomUUID();
          return read(() => http.fetch(path, { method, data: body ?? {}, headers: { ...auth, ...headers, 'Idempotency-Key': key, ...(version === undefined ? {} : { 'If-Match': String(version) }) } }));
        },
      };
    });
    for (const http of made) await http.dispose();
  },
});

/** Names a test's acceptance point. Call `saw` with what was on screen; it goes into the acceptance table. */
export const point = (id: string, options: { needs?: string } = {}) => ({
  annotation: [{ type: 'point', description: id }, ...(options.needs ? [{ type: 'needs', description: options.needs }] : [])],
});
export const saw = (info: TestInfo, words: string) => info.annotations.push({ type: 'saw', description: words });

/** A word that no other run used. Letters only: the app refuses a digit in a title, because it might be a figure. */
export const tag = () => Array.from(crypto.getRandomValues(new Uint8Array(6)), (n) => String.fromCharCode(97 + (n % 26))).join('');
/** Opens a page of the app and waits until it has read what it shows. */
export async function open(page: Page, path: string): Promise<void> {
  await page.goto(path);
  await expect(page.locator('main').first()).toBeVisible();
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0);
}
/** The first amount or rate in a text: "AED 274.6M", "81.2%". */
export const figureIn = (text: string): string => /(?:AED\s*)?-?\d[\d,]*(?:\.\d+)?\s?(?:%|[KMB]n?\b)?/.exec(text)?.[0].replace(/\s+/g, ' ').trim() ?? '';
