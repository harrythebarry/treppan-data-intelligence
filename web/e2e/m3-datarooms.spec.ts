import { DATA, expect, open, point, saw, tag, test, type Person } from './support/test';

/* M3, Datarooms, Ask, the MCP and the Data admin page; by hand: docs/acceptance/M3-datarooms.md. */

type Tool = { result: { isError?: boolean; structuredContent: { code?: string; value?: string; label?: string; title?: string; items?: unknown[] } } };
const read = (kpi: string, slice: string) => ({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'read_figure', arguments: { kpi, slice } } });

test.describe('A decision in a room', () => {
  test.describe.configure({ mode: 'serial' });
  const title = `Overdue buyers at the tower ${tag()}`;
  const decision = 'Stop the broker incentive until the overdue buyers have paid';
  const work = `Call every overdue buyer ${tag()}`;
  let room = '';

  test('Someone outside a room’s scope cannot be invited or read it', point('M3.1'), async ({ as, api }, info) => {
    const page = await as('rania');
    await open(page, '/data/rooms');
    await page.getByRole('main').getByRole('button', { name: /Open a room/ }).first().click();
    const sheet = page.getByRole('dialog', { name: 'Open a Dataroom' });
    await sheet.getByRole('radio', { name: /^A figure/ }).check();
    await sheet.getByRole('combobox', { name: /^Figure/ }).selectOption({ label: 'Receivables overdue' });
    await sheet.getByRole('combobox', { name: 'Slice' }).selectOption({ label: 'Treppan Tower' });
    await sheet.getByRole('textbox', { name: /^Title/ }).fill(title);
    await sheet.getByRole('button', { name: /^Open/ }).click();
    await expect(page.getByRole('heading', { name: title, level: 1 })).toBeVisible();
    room = new URL(page.url()).pathname.split('/').pop() ?? '';

    await page.getByRole('region', { name: 'Room', exact: true }).getByRole('button', { name: 'Invite', exact: true }).click();
    const invite = page.getByRole('dialog', { name: 'Invite to the room' });
    await invite.getByRole('combobox', { name: 'Person' }).selectOption('karim');
    await invite.getByRole('button', { name: 'Invite', exact: true }).click();
    await expect(invite).toContainText('Karim Haddad can’t join');
    await invite.getByRole('combobox', { name: 'Person' }).selectOption('hana');
    await invite.getByRole('button', { name: 'Invite', exact: true }).click();
    await expect(invite).toHaveCount(0);

    const outside = await as('karim');
    await outside.goto(`/data/rooms/${room}`);
    await expect(outside.getByText(/You are not a member of this room|Your data access does not cover this room/)).toBeVisible();
    await expect(outside.getByText(title)).toHaveCount(0);
    expect((await (await api('karim')).get(`${DATA}/rooms/${room}`)).status).toBe(403);
    /* Within the scope but not a member: refused as well. */
    expect((await (await api('omar')).get(`${DATA}/rooms/${room}`)).status).toBe(403);
    saw(info, 'Inviting Karim Haddad is refused: “can’t join: their access does not cover…”; the room’s address shows him no title. Hana Qureshi joins. Omar Siddiqui, whose access covers the figure, is refused until he is invited');
  });

  test('A message appears for other members without reloading', point('M3.2'), async ({ as }, info) => {
    const [one, other] = [await as('rania'), await as('hana')];
    for (const page of [one, other]) await open(page, `/data/rooms/${room}`);
    await other.evaluate(() => Object.assign(window, { notReloaded: true }));
    const words = `Who speaks to the broker ${tag()}`;
    await one.getByRole('textbox', { name: 'Reply' }).fill(words);
    const from = Date.now();
    await one.getByRole('button', { name: 'Post', exact: true }).click();
    await expect(other.getByRole('list', { name: 'Messages' })).toContainText(words, { timeout: 15_000 });
    const took = Date.now() - from;
    expect(await other.evaluate(() => 'notReloaded' in window)).toBe(true);
    saw(info, `Rania Aziz posted; it was on Hana Qureshi’s open page in ${(took / 1000).toFixed(1)} seconds, the page not reloaded`);
  });

  test('A decision cannot be recorded without evidence, and a recorded one raises its tasks in Brain', point('M3.3'), async ({ as, api }, info) => {
    const page = await as('rania');
    await open(page, `/data/rooms/${room}`);
    await page.getByRole('button', { name: 'Propose as the decision' }).click();
    const sheet = page.getByRole('dialog', { name: 'Propose a decision' });
    await sheet.getByRole('textbox', { name: 'The decision' }).fill(decision);
    const evidence = sheet.getByRole('group', { name: /^Evidence it rests on/ }).getByRole('checkbox');
    for (const box of await evidence.all()) await box.uncheck();
    await sheet.getByRole('button', { name: 'Propose', exact: true }).click();
    await expect(evidence.first()).toBeVisible();
    const refusal = (await sheet.locator('#room-propose-ev').innerText()).trim();
    /* The rule is the engine's, not only the sheet's. */
    const refused = await (await api('rania')).send<{ code: string }>('POST', `${DATA}/rooms/${room}/decision`, { text: decision, evidence: [] });
    expect(refused.status).toBeGreaterThanOrEqual(400);
    expect(refused.status).toBeLessThan(500);

    await evidence.first().check();
    await sheet.getByRole('button', { name: /task/i }).first().click();
    const row = sheet.getByRole('group', { name: 'Task 1' });
    await row.getByRole('textbox', { name: 'What has to be done' }).fill(work);
    await row.getByRole('combobox', { name: 'Owner' }).selectOption('hana');
    await row.getByRole('textbox', { name: /^Target/ }).fill('1');
    await sheet.getByRole('button', { name: 'Propose', exact: true }).click();
    await expect(page.getByRole('article', { name: 'Proposed decision' })).toContainText(decision);

    const hana = await as('hana');
    await open(hana, `/data/rooms/${room}`);
    await hana.getByRole('button', { name: 'Agree', exact: true }).click();
    await expect(page.getByRole('article', { name: 'Proposed decision' })).toContainText('Hana Qureshi agreed', { timeout: 20_000 });

    await page.getByRole('button', { name: 'Close with an outcome', exact: true }).click();
    const close = page.getByRole('dialog', { name: 'Close with an outcome' });
    await close.getByRole('radio', { name: /^Record the decision/ }).check();
    await close.getByRole('combobox', { name: 'Filed under' }).selectOption({ index: 1 });
    await close.getByRole('button', { name: /^Close and file under/ }).click();
    await expect(page.getByRole('article', { name: 'Recorded decision' })).toContainText(decision);
    await expect(page.getByText('Closed · filed')).toBeVisible();
    const owner = await api('hana');
    await expect.poll(async () => (await owner.get<{ items: { title: string }[] }>('/brain/dev/tasks')).body.items.some((t) => t.title === work), { timeout: 60_000 }).toBe(true);
    saw(info, `Without evidence: “${refusal}”, and the API answers ${refused.status} (${refused.body.code}). With it, Hana agreed, the room closed and filed, and “Call every overdue buyer” is in her tasks in Brain`);
  });
});

test('An Ask answer equals the same KPI on a view, with its label and source, and no figure is spoken', point('M3.4'), async ({ as, api }, info) => {
  const page = await as('rania');
  const spoken: string[] = [];
  await page.exposeFunction('heard', (words: string) => void spoken.push(words));
  await page.addInitScript(() => {
    speechSynthesis.speak = (u: SpeechSynthesisUtterance) => void (window as unknown as { heard: (w: string) => void }).heard(u.text);
  });
  await open(page, '/data/finance/receivables');
  const tile = page.getByRole('button', { name: /^Receivables overdue:/ });
  const cfo = await api('rania');
  const figure = (await cfo.get<{ value: number }>(`${DATA}/figures?kpi=AR_OVERDUE&slice=Group`)).body.value;
  const onView = `AED ${(figure / 1e6).toFixed(1)}M`; /* the tile counts up to its figure */
  await expect.poll(async () => (await tile.innerText()).replace(/\s+/g, ' ')).toContain(onView);
  await open(page, '/data/ask');
  await page.getByRole('textbox', { name: /question/i }).fill('What are receivables overdue?');
  await page.getByRole('button', { name: 'Ask', exact: true }).click();
  const card = page.getByRole('group', { name: /answer: Receivables overdue/ });
  await expect(card).toBeVisible({ timeout: 60_000 });
  await expect(card).toContainText('Certified');
  const value = await card.locator('.di-v').innerText();
  expect(Math.round(figure).toLocaleString('en-GB')).toBe(value.replace(/[^\d,]/g, ''));
  await expect(page.getByRole('main')).toContainText('Receivables');
  const answer = (await cfo.send<{ spoken: string; source: { definition: string } }>('POST', `${DATA}/ask`, { question: 'What are receivables overdue?' })).body;
  expect(answer.source.definition).toBeTruthy();
  expect(answer.spoken).not.toMatch(/\d/);
  for (const words of spoken) expect(words).not.toMatch(/\d/);
  saw(info, `Finance view ${onView}, answer card ${value}, labelled Certified, with its definition. Read aloud: “${answer.spoken}”. A microphone was not used: the spoken question is checked by hand`);
});

test('An assistant reading through the MCP gets the same figure, within its user’s access', point('M3.5'), async ({ api }, info) => {
  const cfo = await api('rania');
  const view = (await cfo.get<{ value: number }>(`${DATA}/figures?kpi=AR_OVERDUE&slice=Treppan%20Tower`)).body.value;
  const got = (await cfo.send<Tool>('POST', `${DATA}/mcp`, read('AR_OVERDUE', 'Treppan Tower'))).body.result.structuredContent;
  expect(got.value).toBe(`AED ${Math.round(view).toLocaleString('en-GB')}`);
  const hana = await api('hana');
  expect((await hana.send<Tool>('POST', `${DATA}/mcp`, read('AR_OVERDUE', 'Treppan Tower'))).body.result.structuredContent.value).toBe(got.value);
  const refused: string[] = [];
  for (const [person, kpi, slice] of [['hana', 'CASH_BALANCE', 'Hospitality'], ['karim', 'AR_OVERDUE', 'Treppan Tower'], ['yousef', 'CASH_BALANCE', 'Group']] as const) {
    const { result } = (await (await api(person)).send<Tool>('POST', `${DATA}/mcp`, read(kpi, slice))).body;
    expect(result.isError, person).toBe(true);
    expect(JSON.stringify(result)).not.toMatch(/AED/);
    refused.push(`${person} ${result.structuredContent.code}`);
  }
  saw(info, `${got.title}: ${got.value} through the MCP, as on the view, for the CFO and for Hana Qureshi; ${refused.join(', ')}`);
});

test('“Preview as role” shows exactly what that role sees', point('M3.6'), async ({ as, api }, info) => {
  test.setTimeout(300_000);
  const page = await as('rania');
  await open(page, '/data/admin/people');
  await page.getByRole('combobox', { name: 'Person' }).selectOption('daniel');
  await page.getByRole('button', { name: /^Preview as/ }).click();
  const menu = (p: typeof page) => p.getByRole('navigation', { name: 'Data Intelligence' }).getByRole('link');
  const self = await as('daniel');
  await open(self, '/data/');
  await expect(menu(self).first()).toBeVisible();
  const names = async (p: typeof page) => (await menu(p).allInnerTexts()).map((x) => x.trim().split('\n')[0]).join(', ');
  await expect(async () => expect(await names(page)).toBe(await names(self))).toPass({ timeout: 20_000 });
  await expect(page.getByText(/AED [\d.]+/)).toHaveCount(0);
  const banner = (p: typeof page) => p.getByRole('complementary', { name: 'Preview' });
  await expect(banner(page)).toContainText('You are previewing');
  await expect(banner(page), 'the CFO opens everything, so nothing is left out').not.toContainText('left out');

  /* What a role opens, asked by everyone who holds it and by the CFO previewing it: the same answers, to the digit.
     A preview is nobody in particular: what is the previewer's own (boards, rooms, tasks) is not in it. */
  const cfo = await api('rania');
  const personas = (await cfo.get<{ id: string; person: Person; role: string }[]>(`${DATA}/access/personas`)).body;
  const paths = ['kpis', 'figures?kpi=CASH_BALANCE', 'figures?kpi=AR_OVERDUE', 'figures?kpi=AR_OVERDUE&slice=Treppan%20Tower', 'signals?limit=100', 'lenses', 'access/roles'];
  const strip = ({ status, body }: { status: number; body: object }) => JSON.stringify([status, { ...body, requestId: undefined }]);
  type Boards = { items: { id: string; owner: string; scope: string }[] };
  for (const p of personas) {
    const holder = await api(p.person);
    /* A role opens what is published where it belongs; a board the holder made is the person's own, not the role's. */
    const shown = await cfo.get<Boards>(`${DATA}/boards?limit=100`, { 'X-Data-Preview-As': p.id });
    const held = await holder.get<Boards>(`${DATA}/boards?limit=100`);
    expect(shown.status, `${p.role}: boards`).toBe(held.status);
    expect([200, 403], `${p.role}: boards`).toContain(held.status);
    if (held.status === 200) { /* the data administrator has no Databoards */
      expect(JSON.stringify(shown.body.items), `${p.role}: boards`).toBe(JSON.stringify(held.body.items.filter((b) => b.owner !== p.person)));
      expect(shown.body.items.filter((b) => b.owner === 'rania' && b.scope === 'mine'), `${p.role}: none of the CFO’s own boards`).toEqual([]);
    }
    for (const path of paths) expect(strip(await cfo.get(`${DATA}/${path}`, { 'X-Data-Preview-As': p.id })), `${p.role}: ${path}`).toBe(strip(await holder.get(`${DATA}/${path}`)));
  }
  const rooms = async (who: typeof cfo, as?: string) => (await who.get<{ items: { id: string }[] }>(`${DATA}/rooms?limit=100`, as ? { 'X-Data-Preview-As': as } : undefined)).body.items.map((r) => r.id);
  expect(await rooms(cfo, 'ceo'), 'the CFO’s own rooms are not in a preview').toEqual(await rooms(await api('yusuf')));
  expect((await cfo.send('POST', `${DATA}/boards`, { title: 'Made while previewing' }, undefined, { 'X-Data-Preview-As': 'emp' })).status, 'a preview changes nothing').toBeGreaterThanOrEqual(400);

  /* A preview never opens more than its viewer may open: the data administrator reads no figure as the CFO. */
  const admin = await api('nadia');
  const asCfo = { 'X-Data-Preview-As': 'cfo' };
  expect((await admin.get<{ previewCut?: boolean }>(`${DATA}/access/me`, asCfo)).body.previewCut).toBe(true);
  for (const kpi of ['CASH_BALANCE', 'AR_OVERDUE', 'COLLECTIONS_VS_PLAN']) {
    const { status, body } = await admin.get<{ value?: unknown; code?: string }>(`${DATA}/figures?kpi=${kpi}`, asCfo);
    expect(status, `${kpi}: ${body.code}`).toBe(403);
    expect(body.value).toBeUndefined();
  }
  const nadia = await as('nadia');
  await open(nadia, '/data/admin/people');
  await nadia.getByRole('combobox', { name: 'Person' }).selectOption('rania');
  await nadia.getByRole('button', { name: /^Preview as/ }).click();
  await expect(banner(nadia)).toContainText('Figures outside your own access are left out of this preview.');
  await open(nadia, '/data/');
  await expect(nadia.getByRole('heading', { level: 1 })).toBeVisible();
  await nadia.waitForTimeout(1_500);
  await expect(nadia.getByText(/AED [\d.]+/)).toHaveCount(0);
  await banner(nadia).getByRole('button', { name: 'End preview' }).click();
  await expect(banner(nadia)).toHaveCount(0);

  saw(info, `Previewing a team member, the CFO’s menu is his (${await names(self)}) and no finance figure shows. For ${personas.length} roles, ${paths.length + 1} reads each gave the previewer the same answer as a person who holds the role (boards a person made for themselves are theirs, not the role’s); the CFO’s own boards and rooms are in no preview; nothing can be written in a preview. Nadia Rahman (data administrator) previewing the CFO is refused every figure, sees no amount, and reads “Figures outside your own access are left out of this preview.”`);
});

test('Who must not see it: no Datarooms for a team member, sales or the data administrator', point('M3.7'), async ({ as, api }, info) => {
  for (const person of ['yousef', 'daniel', 'nadia'] as Person[]) {
    const page = await as(person);
    await open(page, '/data/');
    await expect(page.getByRole('navigation', { name: 'Data Intelligence' }).getByRole('link', { name: /^Datarooms/ })).toHaveCount(0);
    await page.goto('/data/rooms');
    await expect(page.getByRole('heading', { name: 'Datarooms', level: 1 })).toHaveCount(0);
    expect((await (await api(person)).get(`${DATA}/rooms`)).status, person).toBe(403);
  }
  expect((await (await api('hana')).get(`${DATA}/access/roles`)).status, 'the Data admin page is closed to others').toBe(403);
  saw(info, 'Yousef Saleh, Daniel Pereira and Nadia Rahman have no Datarooms in their menus, its address shows nothing and the API refuses them; Hana Qureshi is refused the roles on the Data admin page');
});
