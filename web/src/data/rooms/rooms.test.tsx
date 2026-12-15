import { act } from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { byText, click, mountDataApp, settle, type, unmountAll, waitFor } from '../test/renderData';

afterEach(unmountAll);

const sheet = () => document.querySelector<HTMLElement>('.di-sheet');
const dialog = () => document.querySelector<HTMLElement>('.di-dialog');
const toasts = () => document.querySelector('.di-toasts')?.textContent ?? '';
const field = (root: ParentNode, label: RegExp) => byText(root, 'label', label)?.querySelector<HTMLInputElement & HTMLTextAreaElement & HTMLSelectElement>('input, textarea, select') ?? null;

async function choose(select: HTMLSelectElement | null, value: string) {
  if (!select) throw new Error('no select');
  await waitFor(() => [...select.options].some((o) => o.value === value));
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')?.set?.call(select, value);
    select.dispatchEvent(new Event('change', { bubbles: true }));
  });
  await settle(3);
}

async function roomMenu(app: HTMLElement, item: string) {
  await click(app.querySelector('[aria-label="Room options"]'));
  return byText(document.body, '[role="menuitem"]', new RegExp(`^${item}`));
}

async function openRoom(path: string, persona: 'cfo' | 'ceo' | 'hod' | 'emp' = 'cfo') {
  const m = await mountDataApp(path, persona);
  await waitFor(() => !!m.app.querySelector('.di-room-msgs, .di-empty'));
  await settle();
  return m;
}

describe('the Datarooms list', () => {
  it('shows my open rooms, my department’s rooms and closed rooms filed by where they belong', async () => {
    const { app } = await mountDataApp('/data/rooms');
    await waitFor(() => !!app.querySelector('.di-room-list'));
    const main = app.querySelector('main')!;
    expect(main.textContent).toContain('Tréppan Tower collections below plan');
    expect(main.textContent).not.toContain('Unreconciled bank lines before the close');
    await click(byText(app, '[role="tab"]', /^My department’s/));
    await waitFor(() => !!main.textContent?.includes('Broker-sold units falling overdue'));
    expect(main.textContent).toContain('Not a member: ask Hana Qureshi to invite you');
    await click(byText(app, '[role="tab"]', /^Closed and filed/));
    const group = main.querySelector('[aria-label="Filed under Finance"]');
    expect(group?.textContent).toContain('Unreconciled bank lines before the close');
    expect(group?.textContent).toContain('Decision recorded');
  });

  it('keeps Datarooms from a Team member, whose role does not include it', async () => {
    const { app } = await mountDataApp('/data/rooms', 'emp');
    expect(app.textContent).toContain('Your role does not include Datarooms.');
  });

  it('opens a blank room, refusing a figure in its title, and lands in it', async () => {
    const { app, repos } = await mountDataApp('/data/rooms?open=blank');
    await waitFor(() => !!sheet());
    const s = sheet()!;
    await type(field(s, /^Title/)!, 'Release 5M of escrow');
    await click(byText(s, 'button', 'Open room'));
    expect(s.textContent).toContain('A title names people and directions, never a figure.');
    await type(field(s, /^Title/)!, 'Escrow release timing');
    await click(byText(s, 'button', 'Open room'));
    await waitFor(() => app.querySelector('h1')?.textContent === 'Escrow release timing');
    expect(sheet()).toBeNull();
    expect(app.textContent).toContain('Opened blank');
    const created = (await repos.rooms.list()).find((r) => r.title === 'Escrow release timing');
    expect(created?.subject.kind).toBe('blank');
  });

  it('opens a room from a Data Lens signal and invites the signal’s owner', async () => {
    const { app, repos } = await mountDataApp('/data/rooms?open=signal&signal=s3');
    await waitFor(() => !!sheet() && !!field(sheet()!, /^Title/)?.value);
    expect(field(sheet()!, /^Title/)!.value).toBe('Maimoon Gardens arrears over 90 days rising');
    await click(byText(sheet()!, 'button', 'Open room'));
    await waitFor(() => app.querySelector('h1')?.textContent === 'Maimoon Gardens arrears over 90 days rising');
    const room = (await repos.rooms.list()).find((r) => r.subject.kind === 'signal' && r.subject.ref === 's3');
    expect(room?.members.map((m) => m.person)).toEqual(['rania', 'hana']);
    expect(toasts()).toContain('Hana Qureshi, the signal’s owner, was invited');
  });
});

describe('a Dataroom', () => {
  it('draws its progress, the shared chart on the load, the thread and the proposed decision', async () => {
    const { app } = await openRoom('/data/rooms/tt');
    expect(app.querySelector('[aria-current="step"]')?.textContent).toContain('Decision proposed');
    const chart = app.querySelector('[aria-label="Shared chart: Collections vs plan, Tréppan Tower"]');
    expect(chart?.querySelector('svg[role="img"]')).toBeTruthy();
    expect(chart?.textContent).toContain('Data as of 21 Nov 2026, 06:10');
    expect(app.textContent).toContain('A message here is held');
    expect(app.querySelector('.di-room-data')).toBeTruthy();
    expect(app.querySelector('[aria-label="Proposed decision"]')?.textContent).toContain('Hana Qureshi, Layla Khoury to answer');
    expect(document.title).toBe('Tréppan Tower collections below plan · Datarooms · Data Intelligence');
  });

  it('warns before a reply that states a figure, posts it held, and releases it when evidence is attached', async () => {
    const { app } = await openRoom('/data/rooms/hatimi');
    const reply = field(app, /^Reply/)!;
    await type(reply, 'Retention is 12.4M on Hatimi');
    expect(app.textContent).toContain('This reply states a figure.');
    await click(byText(app, 'button', 'Post'));
    await waitFor(() => toasts().includes('Posted and held'));
    const mine = [...app.querySelectorAll('.di-room-msg')].at(-1) as HTMLElement;
    expect(mine.textContent).toContain('Held: it states a figure without evidence.');
    await click(byText(mine, 'button', 'Attach evidence'));
    const s = sheet()!;
    await click(byText(s, 'label', 'The shared chart')?.querySelector('input'));
    await click(byText(s, 'button', 'Attach and release'));
    await waitFor(() => !sheet());
    const after = [...app.querySelectorAll('.di-room-msg')].find((m) => m.textContent?.includes('Retention is 12.4M on Hatimi')) as HTMLElement;
    expect(after.textContent).not.toContain('Held');
    expect(after.textContent).toContain('Evidence: The shared chart');
  });

  it('checks the claim of a held message, which releases it and links the case', async () => {
    const { app } = await openRoom('/data/rooms/hatimi');
    await type(field(app, /^Reply/)!, 'We released 3M last year');
    await click(byText(app, 'button', 'Post'));
    await waitFor(() => !!byText(app, 'button', 'Check the claim'));
    await click(byText(app, 'button', 'Check the claim'));
    await waitFor(() => toasts().includes('Claim sent to Evidence Intelligence'));
    expect(app.textContent).toContain('Claim check started');
  });

  it('edits your own message and gives the focus back to Edit', async () => {
    const { app } = await openRoom('/data/rooms/tt');
    const first = app.querySelector('.di-room-msg') as HTMLElement;
    await click(first.querySelector('[aria-label="Edit your message"]'));
    const box = field(first, /^Edit your message/)!;
    await type(box, 'Before we change anything: who is overdue?');
    await click(byText(first, 'button', 'Save'));
    await waitFor(() => !!first.textContent?.includes('edited'));
    expect(first.textContent).toContain('Before we change anything: who is overdue?');
    expect(document.activeElement?.getAttribute('aria-label')).toBe('Edit your message');
  });

  it('deletes your own message after asking, shows “Message deleted”, and Undo brings it back', async () => {
    const { app } = await openRoom('/data/rooms/tt');
    const first = app.querySelector('.di-room-msg') as HTMLElement;
    await click(first.querySelector('[aria-label="Delete your message"]'));
    expect(dialog()?.textContent).toContain('Delete your message?');
    await click(byText(dialog()!, 'button', 'Delete message'));
    await waitFor(() => !!first.textContent?.includes('Message deleted'));
    expect(toasts()).toContain('Message deleted');
    await click(byText(document.body, '.di-toast button', 'Undo'));
    await waitFor(() => !!first.textContent?.includes('Third load below plan'));
  });

  it('adds a snapshot of a figure to a message, stamped with its load', async () => {
    const { app } = await openRoom('/data/rooms/hatimi');
    await click(byText(app, 'button', 'Add data'));
    const s = sheet()!;
    await choose(field(s, /^Widget or KPI/), 'w-free-cash|Group');
    await waitFor(() => !!s.querySelector('.di-room-data'));
    expect(s.querySelector('.di-room-data')?.textContent).toContain('Snapshot · load of 21 Nov 2026, 06:10');
    await click(byText(s, 'button', 'Add to message'));
    expect(app.querySelector('.di-room-composer .di-room-data')).toBeTruthy();
    await click(byText(app, 'button', 'Post'));
    await waitFor(() => app.querySelectorAll('.di-room-msgs .di-room-data[data-mode="snapshot"]').length === 2);
  });

  it('adds a figure live for a chosen number of days', async () => {
    const { app, repos } = await openRoom('/data/rooms/hatimi');
    await click(byText(app, 'button', 'Add data'));
    const s = sheet()!;
    await choose(field(s, /^Widget or KPI/), 'w-escrow|Hatimi Residences');
    await click(s.querySelector('input[value="live"]'));
    await choose(s.querySelectorAll('select')[1], '14');
    await waitFor(() => !!s.querySelector('.di-room-data[data-mode="live"]'));
    expect(s.querySelector('.di-room-data')?.textContent).toMatch(/Live until \d+ \w+/);
    await click(byText(s, 'button', 'Add to message'));
    await click(byText(app, 'button', 'Post'));
    await settle();
    const last = (await repos.rooms.messages('hatimi')).at(-1);
    expect(last?.data).toMatchObject({ mode: 'live', days: 14, slice: 'Hatimi Residences' });
  });

  it('shows the access lock on figures a Head of department may not see', async () => {
    const { app } = await openRoom('/data/rooms/hatimi', 'hod');
    expect(app.querySelector('[aria-label^="Shared chart"]')?.textContent).toContain('Outside your data access');
    const cards = [...app.querySelectorAll('.di-room-msgs .di-room-data')];
    expect(cards.length).toBe(2);
    expect(cards.every((c) => c.getAttribute('data-mode') === 'locked')).toBe(true);
    expect(app.querySelector('.di-room-msgs')?.textContent).not.toMatch(/AED/);
  });

  it('needs evidence to propose a decision', async () => {
    const { app } = await openRoom('/data/rooms/hatimi');
    await click(byText(app, 'button', 'Propose as the decision'));
    const s = sheet()!;
    await type(field(s, /^The decision/)!, 'Release the retention once the completion certificate is in');
    await click(byText(s, 'button', 'Propose'));
    expect(s.textContent).toContain('Attach evidence first');
    await click(byText(s, 'label', 'The shared chart')?.querySelector('input'));
    await click(byText(s, 'button', 'Propose'));
    await waitFor(() => !!app.querySelector('[aria-label="Proposed decision"]'));
    expect(app.querySelector('[aria-label="Proposed decision"]')?.textContent).toContain('You proposed it');
    expect(app.querySelector('[aria-current="step"]')?.textContent).toContain('Decision proposed');
  });

  it('needs a reason to disagree, and records it with the decision', async () => {
    const { app } = await openRoom('/data/rooms/tt', 'ceo');
    const card = () => app.querySelector('[aria-label="Proposed decision"]') as HTMLElement;
    await click(byText(card(), 'button', 'Disagree instead…'));
    await click(byText(card(), 'button', 'Record disagreement'));
    expect(card().textContent).toContain('Say why');
    await type(field(card(), /^Why do you disagree/)!, 'Brokers pay on signed plans');
    await click(byText(card(), 'button', 'Record disagreement'));
    await waitFor(() => !!card().textContent?.includes('You disagreed'));
    expect(card().textContent).toContain('Yusuf Ali: Brokers pay on signed plans');
  });

  it('withdraws your proposed decision after asking, and Undo proposes it again', async () => {
    const { app } = await openRoom('/data/rooms/tt');
    await click(byText(app, 'button', 'Withdraw'));
    expect(dialog()?.textContent).toContain('Withdraw your proposed decision?');
    await click(byText(dialog()!, 'button', 'Withdraw'));
    await waitFor(() => !app.querySelector('[aria-label="Proposed decision"]'));
    expect(app.querySelector('[aria-current="step"]')?.textContent).toContain('Discussing');
    await click(byText(document.body, '.di-toast button', 'Undo'));
    await waitFor(() => !!app.querySelector('[aria-label="Proposed decision"]'));
  });

  it('refuses an invite whose access does not cover the room, and invites one that does', async () => {
    const { app } = await openRoom('/data/rooms/tt');
    await click(byText(app, 'button', 'Invite'));
    const s = sheet()!;
    await choose(field(s, /^Person/), 'daniel');
    await click(byText(s, 'button', 'Invite'));
    expect(s.textContent).toContain('Daniel Pereira can’t join: their access does not cover this room’s data.');
    await choose(field(s, /^Person/), 'omar');
    await click(byText(s, 'button', 'Invite'));
    await waitFor(() => !sheet());
    expect(app.querySelector('#room-members-h')?.textContent).toBe('Members · 5');
  });

  it('removes a member after asking, and Undo adds them back', async () => {
    const { app } = await openRoom('/data/rooms/tt');
    await click(app.querySelector('[aria-label="Remove Layla Khoury from the room"]'));
    await click(byText(dialog()!, 'button', 'Remove'));
    await waitFor(() => app.querySelector('#room-members-h')?.textContent === 'Members · 3');
    expect(app.querySelector('[aria-label="Remove Hana Qureshi from the room"]')).toBeTruthy();
    expect(app.querySelector('[aria-label="Remove Rania Aziz from the room"]')).toBeNull();
    await click(byText(document.body, '.di-toast button', 'Undo'));
    await waitFor(() => app.querySelector('#room-members-h')?.textContent === 'Members · 4');
  });

  it('closes with the decision recorded, files the room, and Undo reopens it', async () => {
    const { app } = await openRoom('/data/rooms/tt');
    await click(byText(app, 'button', 'Close with an outcome'));
    const s = sheet()!;
    expect((s.querySelector('input[value="decision"]') as HTMLInputElement).checked).toBe(true);
    await click(byText(s, 'button', 'Close and file under Receivables'));
    await waitFor(() => !!app.textContent?.includes('Closed · filed'));
    expect(app.querySelector('.di-room-composer')).toBeNull();
    expect(app.textContent).toContain('Outcome: Decision recorded');
    const del = await roomMenu(app, 'Delete room');
    expect(del?.getAttribute('aria-disabled')).toBe('true');
    expect(del?.textContent).toContain('Closed rooms are kept as the record');
    await click(byText(document.body, '.di-toast button', 'Undo'));
    await waitFor(() => !!app.querySelector('.di-room-composer'));
  });

  it('does not let a room closed more than 30 days ago be reopened or deleted', async () => {
    const { app } = await openRoom('/data/rooms/vat-timing');
    const reopen = await roomMenu(app, 'Reopen');
    expect(reopen?.getAttribute('aria-disabled')).toBe('true');
    expect(reopen?.textContent).toContain('Closed more than 30 days ago');
    const del = byText(document.body, '[role="menuitem"]', /^Delete room/);
    expect(del?.textContent).toContain('Closed rooms are kept as the record');
  });

  it('explains why a proposed decision blocks deleting, and who may do what', async () => {
    const { app } = await openRoom('/data/rooms/tt');
    const del = await roomMenu(app, 'Delete room');
    expect(del?.textContent).toContain('A decision is proposed: withdraw it first');
    unmountAll();
    const other = await openRoom('/data/rooms/hatimi');
    const notMine = await roomMenu(other.app, 'Delete room');
    expect(notMine?.textContent).toContain('Only the room’s owner, Karim Haddad, can delete it');
  });

  it('lets its owner delete a room before any decision, then Undo restores it', async () => {
    const { app, repos } = await openRoom('/data/rooms/hatimi', 'hod');
    await click(await roomMenu(app, 'Delete room'));
    expect(dialog()?.textContent).toContain('Delete the room “Hatimi escrow release”?');
    expect(dialog()?.querySelector('[aria-label="What will be lost"]')?.textContent).toContain('2 members');
    await click(byText(dialog()!, 'button', 'Delete room'));
    await waitFor(() => !!app.querySelector('.di-room-list, .di-empty'));
    expect((await repos.rooms.list()).some((r) => r.id === 'hatimi')).toBe(false);
    await click(byText(document.body, '.di-toast button', 'Undo'));
    await settle();
    expect((await repos.rooms.list()).some((r) => r.id === 'hatimi')).toBe(true);
  });

  it('saves room settings, refusing a figure in the title', async () => {
    const { app } = await openRoom('/data/rooms/tt');
    await click(await roomMenu(app, 'Room settings'));
    const s = sheet()!;
    await type(field(s, /^Title/)!, 'Tréppan Tower at 78%');
    await click(byText(s, 'button', 'Save'));
    expect(s.textContent).toContain('A title names people and directions, never a figure.');
    await type(field(s, /^Title/)!, 'Tréppan Tower collections and brokers');
    await choose(field(s, /^Filed under/), 'project|Tréppan Tower');
    await click(byText(s, 'button', 'Save'));
    await waitFor(() => app.querySelector('h1')?.textContent === 'Tréppan Tower collections and brokers');
    expect(app.textContent).toContain('Filed under Tréppan Tower');
  });

  it('hands the room over to another member', async () => {
    const { app } = await openRoom('/data/rooms/tt');
    await click(await roomMenu(app, 'Hand over'));
    const s = sheet()!;
    await choose(field(s, /^New owner/), 'yusuf');
    await click(byText(s, 'button', 'Hand over'));
    await waitFor(() => !!app.textContent?.includes('Owner Yusuf Ali'));
    expect(byText(app, 'button', 'Close with an outcome')).toBeUndefined();
  });

  it('asks the data privately and posts the answer card to the room', async () => {
    const { app } = await openRoom('/data/rooms/tt');
    const side = app.querySelector('[aria-label="Room details"]') as HTMLElement;
    await type(field(side, /^Ask the data/)!, 'Which overdue buyers came through one broker?');
    await click(byText(side, 'button', 'Ask'));
    await waitFor(() => !!side.querySelector('.di-answer'));
    await click(byText(side, 'button', 'Post to the room'));
    await waitFor(() => (app.querySelector('.di-room-msgs')?.querySelectorAll('.di-answer').length ?? 0) === 2);
    expect(side.querySelector('.di-answer')).toBeNull();
  });

  it('raises a task from the room with the room’s figure', async () => {
    const { app } = await openRoom('/data/rooms/tt');
    await click(byText(app, 'button', 'Raise a task from this room'));
    expect(sheet()?.querySelector('h2')?.textContent).toBe('Raise a task from this figure');
  });

  it('tells a member who is not in a room that it is not theirs', async () => {
    const { app } = await mountDataApp('/data/rooms/broker-units');
    await waitFor(() => !!app.querySelector('.di-lock'));
    expect(app.textContent).toContain('You are not a member of this room.');
  });
});

describe('a Dataroom: review findings', () => {
  const ctrlEnter = (el: Element) => el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', ctrlKey: true, bubbles: true }));

  it('posts once when Ctrl+Enter is pressed twice in a row', async () => {
    const { app, repos } = await openRoom('/data/rooms/hatimi');
    const reply = field(app, /^Reply/)!;
    await type(reply, 'Checking the retention schedule with the contractor');
    await act(async () => {
      ctrlEnter(reply);
      ctrlEnter(reply);
    });
    await settle();
    const same = (await repos.rooms.messages('hatimi')).filter((m) => m.text === 'Checking the retention schedule with the contractor');
    expect(same).toHaveLength(1);
  });

  it('shows a Head of department a lock, not the figures, in messages and the decision on a figure outside their access', async () => {
    const hod = await openRoom('/data/rooms/hatimi', 'hod');
    /* What the CFO wrote in the room (written straight into this app's store). */
    hod.repos.store.messages.push({ id: 'mx', room: 'hatimi', author: 'rania', at: '2026-11-22T09:00:00.000Z', text: 'Escrow stands at AED 12.4M', evidence: [] });
    hod.repos.store.rooms.find((r) => r.id === 'hatimi')!.decision = { text: 'Release AED 3.1M of the retention now', by: 'rania', evidence: [], agreed: [], disagreed: [] };
    await act(async () => hod.repos.store.changed());
    await waitFor(() => !!hod.app.textContent?.includes('A message stating figures outside your data access.'));
    await waitFor(() => !!hod.app.textContent?.includes('A decision stating figures outside your data access.'));
    expect(hod.app.querySelector('main')?.textContent).not.toMatch(/12\.4M|3\.1M/);
    /* Nor is the room's figure offered to them as evidence. */
    await click(byText(hod.app, 'button', 'Attach evidence'));
    expect(sheet()?.textContent).not.toContain('The shared chart');
  });

  it('restores a withdrawn decision with its agreements when Undo is pressed', async () => {
    const { app } = await openRoom('/data/rooms/tt');
    await click(byText(app, 'button', 'Withdraw'));
    expect(dialog()?.textContent).toContain('with its answers so far (1 agreement)');
    await click(byText(dialog()!, 'button', 'Withdraw'));
    await waitFor(() => !app.querySelector('[aria-label="Proposed decision"]'));
    await click(byText(document.body, '.di-toast button', 'Undo'));
    await waitFor(() => !!app.querySelector('[aria-label="Proposed decision"]'));
    expect(app.querySelector('[aria-label="Proposed decision"]')?.textContent).toContain('Yusuf Ali agreed');
  });

  it('puts a removed member back with their role and place on Undo', async () => {
    const { app } = await openRoom('/data/rooms/tt');
    const names = () => [...app.querySelectorAll('[aria-labelledby="room-members-h"] li')].map((li) => li.textContent);
    const before = names();
    await click(app.querySelector('[aria-label="Remove Hana Qureshi from the room"]'));
    await click(byText(dialog()!, 'button', 'Remove'));
    await waitFor(() => app.querySelector('#room-members-h')?.textContent === 'Members · 3');
    await click(byText(document.body, '.di-toast button', 'Undo'));
    await waitFor(() => app.querySelector('#room-members-h')?.textContent === 'Members · 4');
    expect(names()).toEqual(before);
    expect(names()[2]).toContain('Receivables · KPI owner');
  });

  it('keeps a recorded decision through Reopen: it cannot be withdrawn and the room cannot be deleted', async () => {
    const { app } = await openRoom('/data/rooms/close-q3');
    await click(await roomMenu(app, 'Reopen'));
    await waitFor(() => !!app.querySelector('.di-room-composer'));
    const card = app.querySelector('[aria-label="Recorded decision"]');
    expect(card?.textContent).toContain('kept as the record');
    expect(byText(card as HTMLElement, 'button', 'Withdraw')).toBeUndefined();
    const del = await roomMenu(app, 'Delete room');
    expect(del?.getAttribute('aria-disabled')).toBe('true');
    expect(del?.textContent).toContain('Its recorded decision is kept as the record');
  });

  it('says archived rooms stay under Closed and filed, and writes the scope in words', async () => {
    const { app } = await openRoom('/data/rooms/close-q3');
    expect(app.textContent).toContain('Data scope: Close and reconciliation, the group');
    const archive = await roomMenu(app, 'Archive');
    expect(archive?.textContent).toContain('marked Archived');
    await click(archive);
    expect(dialog()?.textContent).toContain('stays under Closed and filed, marked Archived');
  });

  it('marks “Decision proposed” skipped on a room closed without a decision, and settings as kept', async () => {
    const { app } = await openRoom('/data/rooms/vat-timing');
    expect(app.querySelector('[aria-label="Room progress"]')?.textContent).toContain('Decision proposed (skipped)');
    const settings = await roomMenu(app, 'Room settings');
    expect(settings?.textContent).toContain('Kept as the record: it cannot change');
  });

  it('names a non-member’s lock once, not twice', async () => {
    const { app } = await mountDataApp('/data/rooms/tt', 'hod');
    await waitFor(() => !!app.querySelector('.di-lock'));
    expect(app.textContent?.match(/You are not a member of this room/g)).toHaveLength(1);
  });

  it('clears the reader’s unread count when they open the room', async () => {
    const { app, repos } = await openRoom('/data/rooms/tt');
    await waitFor(() => !app.querySelector('.di-rooms-panel')?.textContent?.includes('unread'));
    expect((await repos.rooms.get('tt')).unread).toBe(0);
  });

  it('offers the room already open on the shared chart’s figure instead of making a second one', async () => {
    const { app, repos } = await openRoom('/data/rooms/tt');
    const before = (await repos.rooms.list()).length;
    await click(app.querySelector('[aria-label="More options for Collections vs plan"]'));
    await click(byText(document.body, '[role="menuitem"]', /^Open a Dataroom/));
    await waitFor(() => !!sheet());
    expect(sheet()?.textContent).toContain('A room on this figure is already open:');
    expect(sheet()?.textContent).toContain('Tréppan Tower collections below plan');
    expect((await repos.rooms.list()).length).toBe(before);
  });

  it('opens a room from an Evidence case, taking its task’s figure as the data scope', async () => {
    const { app, repos } = await mountDataApp('/data/rooms?open=case&case=fin41');
    await waitFor(() => !!sheet());
    const s = sheet()!;
    await waitFor(() => (field(s, /^Case/)?.value ?? '') === 'fin41');
    expect(field(s, /^Figure it is about/)?.value).toBe('COLLECTIONS');
    expect(field(s, /^Slice/)?.value).toBe('Tréppan Tower');
    await type(field(s, /^Title/)!, 'Whether FIN-41 is really done');
    await click(byText(s, 'button', 'Open room'));
    expect(s.textContent).toContain('A title names people and directions, never a figure.');
    await type(field(s, /^Title/)!, 'Whether the Tréppan Tower collection task is really done');
    await click(byText(s, 'button', 'Open room'));
    await waitFor(() => !!app.querySelector('[aria-label="Room"]'));
    expect(app.textContent).toContain('From an Evidence case');
    const made = (await repos.rooms.list()).find((r) => r.subject.kind === 'case');
    expect(made).toMatchObject({ subject: { kind: 'case', ref: 'fin41' }, kpi: 'COLLECTIONS', slice: 'Tréppan Tower' });
  });

  it('offers a Head of department their tracked figure and charts in Add data', async () => {
    const { app } = await openRoom('/data/rooms/hatimi', 'hod');
    await click(byText(app, 'button', 'Add data'));
    const options = [...(field(sheet()!, /^Widget or KPI/)?.options ?? [])].map((o) => o.textContent ?? '');
    expect(options.some((o) => o.includes('Budget used, Tréppan Serenique (tracked on TS-112)'))).toBe(true);
    expect(options.some((o) => /Open tasks/.test(o))).toBe(true);
    expect(options.some((o) => /Escrow|Free cash/.test(o))).toBe(false);
  });
});
