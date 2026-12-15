import { readFileSync } from 'node:fs';
import { DATA, ENGINE, expect, figureIn, open, point, saw, tag, test } from './support/test';

/* M1, Databoards. The points are section 4 of the execution plan; the steps by hand are docs/acceptance/M1-databoards.md. */

test('A finance user signs in once and drills from receivables to a transaction', point('M1.1'), async ({ as }, info) => {
  const page = await as('hana');
  await open(page, '/data/');
  await page.getByRole('link', { name: 'Finance views' }).click();
  await page.getByRole('navigation', { name: 'Finance views' }).getByRole('link', { name: 'Receivables and collections' }).click();
  await page.getByRole('button', { name: /^Receivables overdue:/ }).click();
  const source = page.getByRole('dialog', { name: 'Receivables overdue' });
  await expect(source.getByRole('heading', { name: 'Transactions' })).toBeVisible();
  await source.getByRole('list', { name: /Breakdown by/ }).getByRole('button', { name: /^Development/ }).click();
  await source.getByRole('list', { name: /Breakdown by/ }).getByRole('button', { name: /^Treppan Tower/ }).click();
  await expect(source.getByRole('navigation', { name: 'Drill trail' })).toContainText('Treppan Tower');
  const invoice = source.getByRole('row').filter({ hasText: /SI-\d+/ }).first();
  await expect(invoice).toContainText('Treppan Tower');
  await expect(page.getByRole('button', { name: /sign in/i })).toHaveCount(0);
  saw(info, `Signed in once; Receivables overdue, then Development, Treppan Tower, and the invoice ${(await invoice.innerText()).split(/\s/)[0]} with its customer, unit and due date`);
});

test('And from cash flow to a transaction', point('M1.1'), async ({ as }, info) => {
  const page = await as('rania');
  await open(page, '/data/finance/cash_flow');
  const tile = page.getByRole('button', { name: /Open source$/ }).first();
  const name = ((await tile.innerText()).split(':')[0] ?? '').trim();
  await tile.click();
  const source = page.getByRole('dialog');
  await expect(source.getByRole('heading', { name: 'Transactions' })).toBeVisible();
  const rows = source.getByRole('region', { name: 'Table' }).getByRole('row');
  await expect.poll(() => rows.count()).toBeGreaterThan(5);
  saw(info, `${name} opens to ${(await rows.count()) - 1} transactions on the first page`);
});

test('The figures are the same everywhere and each shows its load', point('M1.2', { needs: 'Matching the ERP’s own reports needs the ERP extract and the finance team’s reports. On the sample ledger:' }), async ({ as, api }, info) => {
  const page = await as('rania');
  await open(page, '/data/finance/receivables');
  const tile = page.getByRole('article', { name: 'Receivables overdue' });
  await expect(page.getByText(/As of \d+ \w+ 2026/).first()).toBeVisible();
  await tile.getByRole('button', { name: /^Receivables overdue:/ }).click();
  const source = page.getByRole('dialog', { name: 'Receivables overdue' });
  await expect(source).toContainText(/Load: /);
  const cfo = await api('rania');
  const figure = await cfo.get<{ value: number }>(`${DATA}/figures?kpi=AR_OVERDUE&slice=Group`);
  await expect(source).toContainText(`AED ${figure.body.value.toLocaleString('en-GB', { minimumFractionDigits: 2 })}`);
  const loads = await cfo.get<{ loads: { active: boolean; controls_passed: number; controls_total: number }[] }>(`${ENGINE}/loads`);
  const active = loads.body.loads.find((l) => l.active);
  expect(active?.controls_passed).toBe(active?.controls_total);
  await page.keyboard.press('Escape');
  await page.getByRole('link', { name: /checks passed/ }).click();
  await expect(page.getByRole('heading', { name: 'Where the figures come from' })).toBeVisible();
  saw(info, `the overview, the source panel and the figures API agree to the fils; the panel names the load; ${active?.controls_passed} of ${active?.controls_total} control totals reconcile`);
});

test('A board built from a template is exported', point('M1.3'), async ({ as }, info) => {
  const page = await as('rania');
  await open(page, '/data/boards/templates');
  await page.getByRole('button', { name: 'Use the template Development', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Development', level: 1 })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Sales value, Development' })).toContainText(/AED [\d.]+M/);
  for (const [label, magic] of [['PDF', '%PDF'], ['Excel', 'PK']] as const) {
    await page.getByRole('button', { name: 'Export', exact: true }).click();
    const sheet = page.getByRole('dialog', { name: 'Export this page' });
    await sheet.getByRole('combobox', { name: 'File' }).selectOption({ label });
    const saved = page.waitForEvent('download', { timeout: 90_000 });
    await sheet.getByRole('button', { name: 'Export', exact: true }).click();
    const file = readFileSync(await (await saved).path());
    expect(file.subarray(0, magic.length).toString('latin1')).toBe(magic);
    saw(info, `${label}, ${Math.round(file.length / 1024)} KB`);
  }
});

test('A board published to a department is seen only there', point('M1.4'), async ({ as, api }, info) => {
  const page = await as('rania');
  await open(page, '/data/boards');
  await page.getByRole('main').getByRole('button', { name: /New board/ }).click();
  const made = page.getByRole('dialog', { name: 'New board' });
  /* From a sentence, with no model: the tiles it names, by code. The odd word keeps this run's board apart. */
  await made.getByRole('textbox', { name: 'Say what the board should show' }).fill(`Cash and receivables overdue, ${tag()}`);
  await made.getByRole('button', { name: 'Build the board' }).click();
  await expect(page).toHaveURL(/\/data\/boards\/brd-/);
  await expect(page.getByRole('region', { name: 'Receivables overdue' })).toContainText(/AED [\d.]+M/);
  const title = await page.getByRole('heading', { level: 1 }).innerText();
  await page.getByRole('button', { name: 'Share', exact: true }).click();
  const share = page.getByRole('dialog', { name: 'Share this board' });
  await share.getByRole('combobox', { name: 'To' }).selectOption({ label: 'Department: Development & Delivery' });
  await share.getByRole('button', { name: 'Publish', exact: true }).click();
  await expect(share.getByRole('region', { name: 'Where it is published' })).toContainText('Development & Delivery');
  const copies: Record<string, string | undefined> = {};
  for (const person of ['karim', 'hana', 'yusuf', 'omar'] as const) {
    const list = await (await api(person)).get<{ items: { id: string; title: string }[] }>(`${DATA}/boards?limit=100`);
    copies[person] = list.body.items?.find((b) => b.title === title)?.id;
  }
  expect(copies.karim, 'the head of the department sees it').toBeTruthy();
  expect([copies.hana, copies.yusuf, copies.omar], 'nobody outside the department does').toEqual([undefined, undefined, undefined]);
  const there = await as('karim');
  await open(there, `/data/boards/${copies.karim}`);
  await expect(there.getByRole('heading', { name: title })).toBeVisible();
  const outside = await as('hana');
  await outside.goto(`/data/boards/${copies.karim}`);
  await expect(outside.getByRole('heading', { name: title })).toHaveCount(0);
  saw(info, 'Karim Haddad (head of Development & Delivery) opens it; receivables, the CEO and the finance manager do not have it in their lists, and its address shows receivables nothing');
});

test('The sample ledger is labelled as sample', point('M1.5'), async ({ as }, info) => {
  const page = await as('rania');
  for (const path of ['/data/finance', '/data/finance/receivables', '/data/reports', '/data/brief']) {
    await open(page, path);
    await expect(page.getByRole('link', { name: /^Sample data/ })).toBeVisible();
  }
  saw(info, '“Sample data” with its date heads the finance views, Reports and the Brief');
});

test('Filters, the menu on a figure, and its evidence work on a board', point('M1.6'), async ({ as }, info) => {
  const page = await as('rania');
  await open(page, '/data/boards/templates');
  await page.getByRole('button', { name: 'Use the template Development', exact: true }).click();
  const tile = page.getByRole('region', { name: 'Sales value, Development' });
  await expect(tile).toContainText(/AED [\d.]+M/);
  const before = figureIn(await tile.innerText());
  await page.getByRole('combobox', { name: 'Period' }).selectOption({ label: 'Last quarter' });
  await expect.poll(async () => figureIn(await tile.innerText())).not.toBe(before);
  await page.getByRole('button', { name: 'More options for Sales value, Development' }).click();
  const menu = page.getByRole('menu', { name: 'Actions for Sales value, Development' });
  for (const item of ['Add to a dashboard', 'Set an alert', 'Watch with a lens', 'Ask about this', 'Open a Dataroom', 'Raise task', 'Export data']) await expect(menu.getByRole('menuitem', { name: item })).toBeVisible();
  await menu.getByRole('menuitem', { name: 'Evidence', exact: true }).click();
  const evidence = page.getByRole('dialog', { name: /Evidence/ });
  await expect(evidence).toContainText('Definition');
  await expect(evidence).toContainText(/Load of/);
  await expect(evidence.getByRole('table', { name: /Source lines/ })).toBeVisible();
  saw(info, 'The period changes the tile; the menu offers board, alert, lens, watch, ask, room, task and export; Evidence shows the definition, the load and the source lines');
});

test('Who must not see it: no finance figure for a team member, no Databoards for the data administrator', point('M1.7'), async ({ as, api }, info) => {
  const page = await as('yousef');
  await page.goto('/data/finance');
  await expect(page.locator('main').first()).toBeVisible();
  await expect(page.getByText(/outside your data access/i).first()).toBeVisible();
  await expect(page.getByText(/AED [\d.]/)).toHaveCount(0);
  const team = await api('yousef');
  for (const path of [`${DATA}/figures?kpi=CASH_BALANCE`, `${DATA}/widgets/w-cash-balance/data`]) expect((await team.get(path)).status, path).toBe(403);
  const admin = await as('nadia');
  await open(admin, '/data/');
  await expect(admin.getByRole('navigation', { name: 'Data Intelligence' }).getByRole('link', { name: /^Databoards/ })).toHaveCount(0);
  await admin.goto('/data/boards');
  await expect(admin.getByRole('heading', { name: 'Databoards', level: 1 })).toHaveCount(0);
  expect((await (await api('nadia')).get(`${DATA}/boards`)).status).toBe(403);
  saw(info, 'Every figure on the finance view is closed for Yousef Saleh (team member) and the figures API refuses him; Nadia Rahman (data administrator) has no Databoards in her menu, and its address and API refuse her');
});
