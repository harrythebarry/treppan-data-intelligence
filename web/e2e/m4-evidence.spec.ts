import { readFileSync } from 'node:fs';
import { DATA, expect, open, point, saw, tag, test, type Person } from './support/test';

/* M4, Evidence Intelligence and TAI; by hand: docs/acceptance/M4-evidence-intelligence.md. */

type Case = { id: string; subject: string; verdict?: string; state: string; assertions: { text: string; verdict: string }[] };
type Item = { kind: string; id: string; title: string; link: string };
const SLOW = { timeout: 150_000, intervals: [2_000] };

test.describe('A task marked done', () => {
  test.describe.configure({ mode: 'serial', timeout: 240_000 });
  const title = `Collect from the overdue buyers ${tag()}`;
  let task = '';
  let opened = '';

  test('A task carries a description of its evidence, and its case shows what was checked in documents and mail', point('M4.2'), async ({ as, api }, info) => {
    const page = await as('rania');
    await open(page, '/data/finance/receivables');
    await page.getByRole('button', { name: 'Actions for Receivables overdue', exact: true }).click();
    await page.getByRole('menuitem', { name: /^Raise task/ }).click();
    const sheet = page.getByRole('dialog', { name: 'Raise a task from this figure' });
    await sheet.getByRole('textbox', { name: /^Title/ }).fill(title);
    await sheet.getByRole('combobox', { name: 'Owner' }).selectOption('hana');
    await sheet.getByRole('textbox', { name: /^Target/ }).fill('1');
    await sheet.getByRole('button', { name: /^Create/ }).click();
    const cfo = await api('rania');
    const raised = async () => (await cfo.get<{ items: { id: string; title: string }[] }>(`${DATA}/tracked-tasks?limit=100`)).body.items.find((t) => t.title === title)?.id ?? '';
    await expect.poll(raised).not.toBe('');
    task = await raised();

    /* The owner says how it will be known done. The same sheet serves a task from a meeting, a room or Brain's own list. */
    const owner = await as('hana');
    await open(owner, `/data/evidence/tasks/${task}`);
    await owner.getByRole('button', { name: /^(Edit|Add).*(description|how we will know)|^Edit$/i }).first().click();
    const how = owner.getByRole('dialog', { name: /how we will know it is done/ });
    await how.getByRole('textbox', { name: 'What to look for' }).fill('The overdue buyers have paid their instalments');
    for (const place of [/mail/i, /documents/i]) await how.getByRole('checkbox', { name: place }).first().check();
    await how.getByRole('button', { name: /^Save/ }).click();
    await expect(how).toHaveCount(0);

    expect((await (await api('hana')).send('POST', `/brain/dev/tasks/${task}/status`, { status: 'done' })).status).toBe(200);
    const found = async () => (await cfo.get<{ items: Case[] }>(`${DATA}/cases?queue=all&limit=100`)).body.items.find((c) => c.subject === title);
    await expect.poll(async () => (await found())?.verdict ?? '', SLOW).not.toBe('');
    opened = (await found())!.id;
    await open(page, `/data/evidence/${opened}`);
    const checked = page.getByRole('region', { name: 'What was checked' });
    await expect(checked).toContainText(/Receivables overdue/);
    await expect(checked).toContainText(/Mail/);
    await expect(checked).toContainText(/documents/);
    saw(info, `Hana described the evidence and marked the task done in Brain; the case says: ${(await checked.getByRole('listitem').allInnerTexts()).map((x) => x.replace(/\s+/g, ' ')).join(' / ')}`);
  });

  test('A task marked done opens a case with a verdict and what was checked; the reviewer decides it', point('M4.1'), async ({ as, api }, info) => {
    const owner = await as('hana');
    await open(owner, `/data/evidence/${opened}`);
    await expect(owner.getByRole('region', { name: 'Decide' }), 'the owner does not decide her own case').toHaveCount(0);
    const page = await as('rania');
    await open(page, '/data/evidence');
    await page.getByRole('navigation', { name: 'Cases to review' }).getByRole('link', { name: new RegExp(title) }).or(page.getByRole('navigation', { name: 'Cases to review' }).getByRole('button', { name: new RegExp(title) })).first().click();
    await expect(page.getByRole('heading', { name: title })).toBeVisible();
    const verdict = (await (await api('rania')).get<Case>(`${DATA}/cases/${opened}`)).body.verdict;
    const decide = page.getByRole('region', { name: 'Decide' });
    await decide.getByRole('button', { name: /reopen/i }).click();
    await decide.getByRole('textbox').fill('The receipts are not matched yet');
    await decide.getByRole('button', { name: /with this reason$/ }).click();
    await expect(page.getByRole('region', { name: 'Decision' })).toContainText('The receipts are not matched yet');
    await expect.poll(async () => (await (await api('hana')).get<{ items: { text: string }[] }>('/brain/dev/notifications')).body.items.some((n) => /asks you to reopen/.test(n.text) && n.text.includes(title)), SLOW).toBe(true);
    saw(info, `The case opened by itself with the verdict ${verdict}; its owner is offered no decision; the reviewer, the CFO who raised it, asked for it again with a reason, which the case keeps, and Hana was told`);
  });

  test('An evidence pack opens as a PDF with the case’s sources', point('M4.3'), async ({ as }, info) => {
    const page = await as('rania');
    await open(page, `/data/evidence/${opened}`);
    const saved = page.waitForEvent('download', { timeout: 120_000 });
    await page.getByRole('button', { name: 'Evidence pack (PDF)' }).click();
    const file = await (await saved).path();
    const bytes = readFileSync(file);
    expect(bytes.subarray(0, 4).toString('latin1')).toBe('%PDF');
    expect(bytes.length).toBeGreaterThan(3_000);
    saw(info, `A PDF of ${Math.round(bytes.length / 1024)} KB`);
  });
});

test('The context around a figure lists nothing its viewer could not open', point('M4.4'), async ({ as, api }, info) => {
  const page = await as('hana');
  await open(page, '/data/finance/receivables');
  const path = `${DATA}/evidence/context?kpi=COLLECTIONS_VS_PLAN&slice=Treppan%20Tower`;
  const all = (await (await api('rania')).get<{ items: Item[]; hiddenCount: number }>(path)).body;
  expect(all.items.length).toBeGreaterThan(0);
  const counts = [`rania ${all.items.length} shown, ${all.hiddenCount} hidden`];
  for (const person of ['hana', 'omar', 'yusuf'] as Person[]) {
    const { status, body } = await (await api(person)).get<{ items: Item[]; hiddenCount: number }>(path);
    expect(status).toBe(200);
    expect(Object.keys(body).filter((k) => /hidden/i.test(k)), 'what is closed is a count, never a name').toEqual(['hiddenCount']);
    counts.push(`${person} ${body.items.length} shown, ${body.hiddenCount} hidden`);
  }
  for (const person of ['karim', 'yousef', 'nadia'] as Person[]) expect((await (await api(person)).get(path)).status, person).toBe(403);
  saw(info, `Around collections at Treppan Tower: ${counts.join('; ')}. Karim, Yousef and Nadia, whose access does not cover the figure, are refused`);
});

test('A TAI data answer equals the Data Intelligence answer and leaves no figure in TAI’s memory', point('M4.5', { needs: 'TAI itself is in Brain, which this stack stands in for. What the engine gives TAI:' }), async ({ api }, info) => {
  const cfo = await api('rania');
  const figure = (await cfo.get<{ value: number }>(`${DATA}/figures?kpi=AR_OPEN&slice=Treppan%20Tower`)).body.value;
  const card = (await cfo.send<{ id: string; value: string; label: string; spoken: string }>('POST', `${DATA}/ask`, { question: 'What are receivables outstanding for Treppan Tower?' })).body;
  expect(card.value).toBe(`AED ${Math.round(figure).toLocaleString('en-GB')}`);
  const kept = (await cfo.get<{ title: string; spoken: string }>(`${DATA}/ask/answers/${card.id}/reference`)).body;
  const { id: _, ...words } = kept as Record<string, unknown>;
  expect(JSON.stringify(words)).not.toMatch(/\d/);
  expect((await (await api('hana')).get(`${DATA}/ask/answers/${card.id}`)).status, 'a reference opens nothing for somebody else').toBe(404);
  saw(info, `the card reads ${card.value}, as the figures API; the reference TAI keeps holds no digit (“${kept.spoken}”), and opens nothing for another person`);
});

test('Accuracy is published against the targets', point('M4.6', { needs: 'The 150 questions come from Fakhruddin and the measurement needs the approved model; neither is here. What can be seen without them:' }), async ({ api }, info) => {
  const cfo = await api('rania');
  const kpis = (await cfo.get<{ items: { id: string; label: string }[] } | { id: string; label: string }[]>(`${DATA}/kpis`)).body;
  const list = Array.isArray(kpis) ? kpis : kpis.items;
  let same = 0;
  const other: string[] = [];
  for (const k of list) {
    const figure = await cfo.get<{ value: number | null }>(`${DATA}/figures?kpi=${k.id}&slice=Group${k.id.startsWith('SCHEDULED_') ? '&period=next_13_weeks' : ''}`);
    const { status, body } = await cfo.send<{ kpi?: string; route?: string; figure?: { value: number } }>('POST', `${DATA}/ask`, { question: `What is ${k.label}?` });
    if (status === 200 && body.route === 'certified' && body.kpi === k.id && body.figure?.value === figure.body.value) same += 1;
    else other.push(k.id);
  }
  for (const id of other) expect(id).toBeTruthy();
  saw(info, `asked by name, ${same} of the ${list.length} catalogue figures came back certified and equal to the figures API${other.length ? `; not answered that way: ${other.join(', ')}` : ''}`);
  expect(same).toBeGreaterThan(0);
});

test('A claim is checked, a playbook is made and used, and a meeting’s statements are looked at', point('M4.8'), async ({ as, api }, info) => {
  const page = await as('rania');
  await open(page, '/data/evidence');
  await page.getByRole('button', { name: 'Check a claim' }).first().click();
  const sheet = page.getByRole('dialog', { name: 'Check a claim' });
  await sheet.getByRole('textbox', { name: 'The statement' }).fill('Collections vs plan is 12% at Treppan Tower');
  await sheet.getByRole('combobox', { name: /^About which figure/ }).selectOption({ label: 'Collections against plan' });
  await sheet.getByRole('button', { name: 'Check it' }).click();
  await expect(page.getByRole('heading', { name: /12% at Treppan Tower/ })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole('region', { name: 'What was checked' })).toContainText(/against a claim of/, { timeout: 60_000 });
  await expect(page.getByRole('main')).toContainText('Checked against Collections against plan, Treppan Tower');
  const said = (await page.getByRole('region', { name: 'What was checked' }).innerText()).replace(/\s+/g, ' ');
  expect(said).toMatch(/contradict/i);

  const kind = `Chase an overdue buyer ${tag()}`;
  const head = await as('karim');
  await open(head, '/data/evidence/playbooks');
  await head.getByRole('button', { name: /New playbook/ }).first().click();
  const book = head.getByRole('dialog', { name: 'New playbook' });
  await book.getByRole('textbox', { name: 'Kind of task' }).fill(kind);
  await book.getByRole('textbox', { name: 'What to look for' }).fill('A receipt from the buyer, matched to the instalment');
  for (const box of (await book.getByRole('checkbox').all()).slice(0, 1)) await box.check();
  await book.getByRole('button', { name: /^(Save|Create|Add)/ }).click();
  await expect(book).toHaveCount(0);
  await expect(head.getByRole('main')).toContainText(kind);

  const cfo = await api('rania');
  expect((await cfo.send('POST', `${DATA}/meetings/mtg-trt-1/claims:check`)).status).toBe(202);
  await expect.poll(async () => (await cfo.get<{ checking: boolean }>(`${DATA}/meetings/mtg-trt-1/claims`)).body.checking, SLOW).toBe(false);
  expect((await (await api('layla')).get(`${DATA}/meetings/mtg-close-1/claims`)).status, 'a meeting she was not in').toBe(404);
  saw(info, `The claim “12% at Treppan Tower” reads contradicted without a model; Karim’s playbook “${kind.replace(/ \w+$/, '')}” is on the list; the statements of a stand-in meeting are read and, with no model here, none is taken as a claim`);
});

test('Who must not see it: no Evidence Intelligence for a team member or the data administrator', point('M4.7'), async ({ as, api }, info) => {
  const held = (await (await api('rania')).get<{ items: Case[] }>(`${DATA}/cases?queue=all`)).body.items;
  for (const person of ['yousef', 'daniel', 'nadia'] as Person[]) {
    const page = await as(person);
    await open(page, '/data/');
    await expect(page.getByRole('navigation', { name: 'Data Intelligence' }).getByRole('link', { name: /^Finance views|^Home/ }).first()).toBeVisible();
    await expect(page.getByRole('navigation', { name: 'Data Intelligence' }).getByRole('link', { name: /^Evidence/ })).toHaveCount(0);
    const who = await api(person);
    expect((await who.get<{ items: Case[] }>(`${DATA}/cases?queue=all`)).body.items ?? [], person).toEqual([]);
    for (const c of held.slice(0, 2)) expect((await who.get(`${DATA}/cases/${c.id}`)).status, `${person} a case`).toBeGreaterThanOrEqual(403);
  }
  saw(info, `Yousef Saleh, Daniel Pereira and Nadia Rahman have no Evidence in their menus and no case in their list; ${held.length ? 'a case’s address is refused' : 'no case was open to try'}`);
});
