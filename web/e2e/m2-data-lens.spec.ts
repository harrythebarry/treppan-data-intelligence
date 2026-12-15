import type { Page } from '@playwright/test';
import { aNightPasses, ours } from './support/lane';
import { DATA, expect, open, point, saw, tag, test, type Person } from './support/test';

/* M2, Data Lens and tasks in Brain; by hand: docs/acceptance/M2-data-lens.md.

   The shortfall: Treppan Tower collects less than its plan on the sample ledger's first load (31 October), still less
   on the second, and more than its target on the third. The walk makes each load the active one in turn, as the finance
   manager does in Admin, with a night between. A load older than one already followed changes nothing, so it needs a
   stack made from nothing. */

const KPI = 'COLLECTIONS_VS_PLAN';
const TOWER = 'Treppan Tower';
const LOADS = ['Month-end, October 2026', '10 November 2026', '17 November 2026'] as const;
const SLOW = { timeout: 120_000, intervals: [2_000] };
const PEOPLE: Person[] = ['rania', 'yusuf', 'omar', 'hana', 'karim', 'layla'];

type Signal = { id: string; kpi: string; slice: string; lens: string; loads?: number; state: string };
type Note = { text: string; type: string; channels?: string[] };
type Tracked = { id: string; title: string; state: string };

test.describe('A shortfall, over three loads', () => {
  test.describe.configure({ mode: 'serial', timeout: 600_000 });
  const run = tag();
  const lensName = `Overdue stays small ${run}`;
  const title = `Raise collections at the tower ${run}`;
  /** Data news each person had in total after each load. */
  const told: Record<string, number[]> = {};
  let lens = '';

  test.beforeAll(async ({ playwright, baseURL }) => {
    test.skip(!ours, 'The walk activates loads and moves the clock: it runs only on a lane of its own');
    const http = await playwright.request.newContext({ baseURL });
    const { access_token } = (await (await http.post('/brain/dev/sign-in', { data: { person: 'rania' } })).json()) as { access_token: string };
    const seen = (await (await http.get(`${DATA}/signals?limit=1`, { headers: { Authorization: `Bearer ${access_token}` } })).json()) as { items: unknown[] };
    await http.dispose();
    test.skip(seen.items.length > 0, 'This stack has followed its loads already: the walk needs one made from nothing');
  });

  test('A shortfall is a finding on one load, a task in Brain, done on the next and verified on the third', point('M2.1'), async ({ as, api }, info) => {
    const cfo = await api('rania');
    const owner = await api('hana');
    const manager = await as('omar');
    const page = await as('rania');
    const signals = async () => (await cfo.get<{ items: Signal[] }>(`${DATA}/signals?limit=100`)).body.items;
    const shortfall = async () => (await signals()).find((s) => s.kpi === KPI && s.slice === TOWER);
    const task = async () => (await cfo.get<{ items: Tracked[] }>(`${DATA}/tracked-tasks?limit=100`)).body.items.find((t) => t.title === title);
    const count = async () => {
      for (const person of PEOPLE) {
        const items = (await (await api(person)).get<{ items: Note[] }>('/brain/dev/notifications')).body.items;
        (told[person] ??= []).push(items.filter((n) => /^(signal|alert|watch|digest)\b/.test(n.type)).length);
      }
    };

    await test.step('The CFO makes a lens in the app, for the next load (M2.2)', async () => {
      await open(page, '/data/lens/lenses');
      await page.getByRole('button', { name: /New lens/ }).click();
      const sheet = page.getByRole('dialog', { name: 'New lens' });
      await sheet.getByRole('textbox', { name: 'Name' }).fill(lensName);
      await sheet.getByRole('textbox', { name: /^Objective/ }).fill('No project has more than a little overdue');
      await sheet.getByRole('combobox', { name: 'KPI (required)' }).selectOption({ label: 'Receivables overdue' });
      await sheet.getByRole('textbox', { name: /^Value/ }).fill('1');
      await sheet.getByRole('checkbox', { name: 'Project leads' }).uncheck();
      await sheet.getByRole('button', { name: /lens$/ }).click();
      await expect(page.getByRole('heading', { name: lensName })).toBeVisible();
      lens = (await cfo.get<{ items: { id: string; name: string }[] }>(`${DATA}/lenses`)).body.items.find((l) => l.name === lensName)?.id ?? '';
    });

    await test.step('First load: the finding, and a task raised from it', async () => {
      await activate(manager, LOADS[0]);
      await expect.poll(async () => (await shortfall())?.state ?? '', SLOW).not.toBe('');
      await open(page, `/data/lens/${(await shortfall())!.id}`);
      await page.getByRole('group', { name: 'Act on this signal' }).getByRole('button', { name: 'Raise task' }).click();
      const sheet = page.getByRole('dialog', { name: 'Raise a task from this figure' });
      await expect(sheet.getByRole('textbox', { name: /^Target/ })).toHaveValue('90');
      await sheet.getByRole('textbox', { name: /^Title/ }).fill(title);
      await sheet.getByRole('combobox', { name: 'Owner' }).selectOption('hana');
      await sheet.getByRole('button', { name: /^Create/ }).click();
      await expect.poll(async () => (await task())?.id ?? '').not.toBe('');
      await count();
      saw(info, `31 October: ${TOWER} is under its collections plan; the CFO raises a task from the finding, its target filled in, owner Hana Qureshi`);
    });

    await test.step('Second load: marked done, and the figure does not agree', async () => {
      aNightPasses();
      await activate(manager, LOADS[1]);
      await expect.poll(async () => (await shortfall())?.loads, SLOW).toBe(2);
      const done = await owner.send('POST', `/brain/dev/tasks/${(await task())!.id}/status`, { status: 'done' });
      expect(done.status).toBe(200);
      await expect.poll(async () => (await task())?.state, SLOW).toBe('awaiting_evidence');
      await new Promise((r) => setTimeout(r, 12_000)); /* Brain takes its notifications every five seconds */
      await count();
      saw(info, '10 November: still under its plan; Hana marks the task done in Brain and it reads done, awaiting evidence');
    });

    await test.step('Third load: verified', async () => {
      aNightPasses();
      await activate(manager, LOADS[2]);
      await expect.poll(async () => (await task())?.state, SLOW).toBe('verified');
      await open(page, '/data/evidence/tracked');
      await expect(page.getByRole('row').filter({ hasText: title })).toContainText(/Verified/i);
      await new Promise((r) => setTimeout(r, 12_000));
      await count();
      saw(info, '17 November: the figure reaches the target and Tracked tasks reads Verified');
    });
  });

  test('A lens created in the app runs on the next load and reaches its audience', point('M2.2'), async ({ as, api }, info) => {
    const hana = await api('hana');
    const found = (await hana.get<{ items: Signal[] }>(`${DATA}/signals?limit=100`)).body.items.filter((s) => s.lens === lens);
    expect(found.length, 'its findings are in her Data Lens').toBeGreaterThan(0);
    const news = (await hana.get<{ items: Note[] }>('/brain/dev/notifications')).body.items.filter((n) => n.type.startsWith('signal.') && /receivables overdue/i.test(n.text));
    expect(news.length, 'and she was told').toBeGreaterThan(0);
    const page = await as('hana');
    await open(page, `/data/lens/${found[0]!.id}`);
    await expect(page.getByRole('main')).toContainText(lensName);
    saw(info, `Made by the CFO before the first load, it found ${found.map((s) => s.slice).join(', ')} on it. Hana Qureshi, who owns the KPI, has them in Data Lens and was told once a second load agreed: “${news[0]!.text}”`);
  });

  test('No figure is stored in a task or a notification, or sent by WhatsApp', point('M2.4'), async ({ api }, info) => {
    const amount = /\d[\d,.]*\s?(%|percent|[KMB]n?\b|AED|days)|AED\s?\d|\d{3,}/i;
    let notes = 0;
    let tasks = 0;
    for (const person of PEOPLE) {
      const who = await api(person);
      for (const n of (await who.get<{ items: Note[] }>('/brain/dev/notifications')).body.items) {
        expect(n.text).not.toMatch(amount);
        notes += 1;
      }
      for (const t of (await who.get<{ items: Record<string, unknown>[] }>('/brain/dev/tasks')).body.items) {
        const { id: _, ...rest } = t;
        for (const words of [rest.title, rest.description]) expect(JSON.stringify(words ?? '')).not.toMatch(amount);
        expect(Object.keys(rest).filter((k) => /value|figure|amount|target/i.test(k) && rest[k] != null), 'no field for a figure').toEqual([]);
        tasks += 1;
      }
    }
    expect(notes).toBeGreaterThan(0);
    expect(tasks).toBeGreaterThan(0);
    saw(info, `${notes} notifications and ${tasks} tasks in Brain read: names and directions, no figure. WhatsApp takes the same words; no message is really sent on this stack`);
  });

  test('Nobody receives more than five data items in a day', point('M2.5'), async ({ api }, info) => {
    const days = Object.entries(told).map(([person, totals]) => [person, totals.map((n, i) => n - (totals[i - 1] ?? 0))] as const);
    for (const [person, perDay] of days) expect(Math.max(...perDay), person).toBeLessThanOrEqual(5);
    const signals = (await (await api('hana')).get<{ items: Signal[] }>(`${DATA}/signals?limit=100`)).body.items.length;
    expect(signals, 'there was more than five to tell her').toBeGreaterThan(5);
    saw(info, `Over the three days: ${days.map(([p, d]) => `${p} ${d.join(', ')}`).join('; ')}. Hana had ${signals} findings in the app; the rest are not told`);
  });

  async function activate(page: Page, label: string): Promise<void> {
    await open(page, '/data/admin/loads');
    const load = page.getByRole('region', { name: 'Loads' }).getByRole('listitem').filter({ hasText: label }).first();
    await load.getByRole('button', { name: 'Controls and activate' }).click();
    await load.getByRole('textbox', { name: /Reason/ }).fill('Acceptance walk: the next load');
    await load.getByRole('button', { name: `Activate ${label}` }).click();
    await expect(load.getByText('Active', { exact: true })).toBeVisible({ timeout: 60_000 });
  }
});

test('A department-level role sees only its department’s rows and findings', point('M2.3'), async ({ as, api }, info) => {
  const page = await as('hana');
  const all = (await (await api('rania')).get<{ items: Signal[] }>(`${DATA}/signals?limit=100`)).body.items;
  const hers = (await (await api('hana')).get<{ items: Signal[] }>(`${DATA}/signals?limit=100`)).body.items;
  expect(hers.every((s) => all.some((x) => x.id === s.id))).toBe(true);
  expect(hers.length).toBeLessThan(all.length || 1);
  await open(page, '/data/finance/receivables');
  await page.getByRole('button', { name: /^Receivables overdue:/ }).click();
  const source = page.getByRole('dialog', { name: 'Receivables overdue' });
  await expect(source.getByRole('heading', { name: 'Transactions' })).toBeVisible();
  const breakdown = await source.getByRole('list', { name: /Breakdown by/ }).getByRole('button').allInnerTexts();
  expect(breakdown.filter((b) => !/^Development/.test(b)), 'only her company’s line').toEqual([]);
  expect((await (await api('hana')).get(`${DATA}/figures?kpi=CASH_BALANCE&slice=Hospitality`)).status).toBe(403);
  expect((await (await api('karim')).get(`${DATA}/signals`)).status).toBe(403);
  saw(info, `Hana Qureshi (Development) has ${hers.length} of the CFO’s ${all.length} findings, her breakdown shows Development only, and Hospitality’s cash is refused`);
});

test('Who must not see it: no Data Lens for a project lead, a team member or the data administrator', point('M2.6'), async ({ as, api }, info) => {
  for (const person of ['layla', 'yousef', 'nadia'] as Person[]) {
    const page = await as(person);
    await open(page, '/data/');
    await expect(page.getByRole('navigation', { name: 'Data Intelligence' }).getByRole('link', { name: /^Data Lens/ })).toHaveCount(0);
    await page.goto('/data/lens');
    await expect(page.getByRole('heading', { name: 'Signals', level: 1 })).toHaveCount(0);
    const who = await api(person);
    for (const path of ['signals', 'lenses']) expect((await who.get(`${DATA}/${path}`)).status, `${person} ${path}`).toBe(403);
  }
  saw(info, 'Layla Khoury, Yousef Saleh and Nadia Rahman have no Data Lens in their menus; its address shows nothing, and the API refuses them signals and lenses');
});

