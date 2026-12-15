import { act } from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { byText, click, mountDataApp, settle, type, unmountAll, waitFor } from '../test/renderData';

afterEach(unmountAll);

const doc = () => document.body;
const toastText = () => document.querySelector('.di-toasts')?.textContent ?? '';
async function choose(select: HTMLSelectElement | null | undefined, value: string) {
  if (!select) throw new Error('no select');
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')?.set?.call(select, value);
    select.dispatchEvent(new Event('change', { bubbles: true }));
  });
  await settle(3);
}
const field = (root: ParentNode, label: RegExp) => [...root.querySelectorAll('label.di-field')].find((l) => label.test(l.textContent ?? ''))?.querySelector('input,textarea,select') as HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement | null;

describe('Evidence: the To review queue and a case', () => {
  it('lists the cases to review, filters by kind, and shows the first case with its verdict-led decision', async () => {
    const { app } = await mountDataApp('/data/evidence');
    await waitFor(() => !!app.querySelector('.di-ev-qi'));
    /* One counting rule: the title and the All chip agree (the roadmap AI case is labelled, and counted). */
    expect(app.querySelector('.di-ev-qtitle')?.textContent).toBe('To review · 5');
    expect(byText(app, '.di-chip', /^All/)?.textContent).toBe('All5');
    expect(app.querySelectorAll('.di-ev-qi')).toHaveLength(5);
    await click(byText(app, '.di-chip', /^Claims/));
    expect([...app.querySelectorAll('.di-ev-qi b')].map((b) => b.textContent)).toEqual(['“We collected 92% in October”', '“RERA approved the Hatimi escrow release”']);
    await waitFor(() => !!app.querySelector('#di-case-h'));
    expect(app.querySelector('#di-case-h')?.textContent).toBe('“We collected 92% in October”');
    expect(byText(app, 'button', 'Ask for a correction')).toBeTruthy();
    expect(byText(app, 'button', 'Withdraw this check')).toBeTruthy();
  });

  it('opens a case: what was checked, artifacts for and against, the load it was checked on', async () => {
    const { app } = await mountDataApp('/data/evidence/fin41');
    await waitFor(() => !!byText(app, 'h3', /Supports/));
    expect(byText(app, '.di-ev-verdict .di-tag', 'Not yet supported')).toBeTruthy();
    expect(byText(app, 'h3', 'Supports · 3')).toBeTruthy();
    expect(byText(app, 'h3', 'Contradicts · 2')).toBeTruthy();
    /* The CFO is its reviewer: nothing is outside her access. */
    expect(app.textContent).not.toContain('outside your access');
    expect(app.querySelector('#di-case-h')?.closest('section')?.querySelector('.di-fresh')?.textContent).toContain('Data as of 21 Nov 2026, 06:10');
    expect(byText(app, 'button', 'Wait for the figure')?.className).toMatch(/primary/);
    await waitFor(() => !!byText(app, 'h3', 'Evidence gate on FIN-41'));
    expect(byText(app, 'a', 'Open FIN-41')?.getAttribute('href')).toBe('/data/evidence/tasks/FIN-41');
  });

  it('shows a Head of department the case without the artifacts outside his access, counted instead', async () => {
    const { app } = await mountDataApp('/data/evidence/fin41', 'hod');
    await waitFor(() => !!byText(app, 'h3', /Contradicts/));
    expect(app.textContent).not.toContain('AED');
    expect(app.textContent).not.toContain('escrow deposit');
    expect(byText(app, 'h3', 'Contradicts · 1')).toBeTruthy();
    expect(byText(app, 'span', '2 more artifacts outside your access.')).toBeTruthy();
    expect(byText(app, 'button', 'Accept anyway, with a reason')).toBeUndefined();
  });

  it('lets a group-wide role read a case it does not review, naming the reviewer, with no decision buttons', async () => {
    const { app } = await mountDataApp('/data/evidence/hatimi-vo', 'ceo');
    await waitFor(() => !!app.querySelector('#di-case-h'));
    expect(app.textContent).toContain('Karim Haddad reviews this case.');
    expect(byText(app, 'button', 'Accept')).toBeUndefined();
    expect(byText(app, 'button', 'Ask for more evidence')).toBeUndefined();
    expect(byText(app, 'button', 'Re-run the check')).toBeUndefined();
  });

  it('says there are no decided cases yet in the Decided view, not that there is nothing to review', async () => {
    const { app } = await mountDataApp('/data/evidence?show=decided');
    await waitFor(() => !!byText(app, 'h1', 'Decided'));
    await waitFor(() => !!byText(app, '.di-main b, .di-main h3, .di-main strong, .di-main p, .di-main div', /No decided cases yet/));
    expect(app.querySelector('.di-main')?.textContent).not.toContain('Nothing to review');
  });

  it('asks for the figure a claim is about instead of picking the first one', async () => {
    const { app, repos } = await mountDataApp('/data/evidence');
    await waitFor(() => !!app.querySelector('.di-ev-qi'));
    await click(byText(app, 'button', 'Check a claim'));
    const sheet = document.querySelector('.di-sheet')!;
    await waitFor(() => ((field(sheet, /About which figure/) as HTMLSelectElement)?.options.length ?? 0) > 2);
    expect((field(sheet, /About which figure/) as HTMLSelectElement).value).toBe('');
    await type(field(sheet, /The statement/) as HTMLTextAreaElement, 'Collections reached 82% this month');
    const before = (await repos.evidence.cases('all')).length;
    await click(byText(sheet, 'button', 'Check it'));
    expect(sheet.textContent).toContain('Choose the figure it is about.');
    expect((await repos.evidence.cases('all')).length).toBe(before);
    await choose(field(sheet, /About which figure/) as HTMLSelectElement, 'COLLECTIONS');
    await click(byText(sheet, 'button', 'Check it'));
    await waitFor(() => !!byText(app, '#di-case-h', /Collections reached/));
    expect(app.textContent).toContain('Collections vs plan');
  });

  it('needs a reason to accept anyway, then keeps the decision as the record', async () => {
    const { app, repos } = await mountDataApp('/data/evidence/fin41');
    await waitFor(() => !!byText(app, 'button', 'Accept anyway, with a reason'));
    await click(byText(app, 'button', 'Accept anyway, with a reason'));
    await click(byText(app, 'button', 'Accept with this reason'));
    expect(app.querySelector('.di-err')?.textContent).toBe('Give a reason: accepting against the evidence is recorded.');
    expect((await repos.evidence.getCase('fin41')).decision).toBeUndefined();
    await type(field(app, /Why accept against the evidence/) as HTMLInputElement, 'The remaining buyers pay under signed plans');
    await click(byText(app, 'button', 'Accept with this reason'));
    await waitFor(() => !!byText(app, 'h3', 'Decision'));
    expect(toastText()).toContain('Accepted with your reason');
    expect(app.textContent).toContain('A decided case is a record: it is kept and is never deleted.');
    expect(byText(app, 'button', 'Re-run the check')).toBeUndefined();
    expect((await repos.evidence.getCase('fin41')).decision).toMatchObject({ what: 'override', reason: 'The remaining buyers pay under signed plans' });
  });

  it('checks a claim (the statement is required) and goes to its case', async () => {
    const { app } = await mountDataApp('/data/evidence');
    await waitFor(() => !!byText(app, 'button', 'Check a claim'));
    await click(byText(app, 'button', 'Check a claim'));
    const sheet = document.querySelector('.di-sheet')!;
    await click(byText(sheet, 'button', 'Check it'));
    expect(sheet.querySelector('.di-err')?.textContent).toBe('Write the statement to check.');
    await type(field(sheet, /The statement/) as HTMLTextAreaElement, 'We collected 95% this month');
    await waitFor(() => (field(sheet, /About which figure/) as HTMLSelectElement).options.length > 1);
    await choose(field(sheet, /About which figure/) as HTMLSelectElement, 'COLLECTIONS');
    await click(byText(sheet, 'button', 'Check it'));
    await waitFor(() => app.querySelector('#di-case-h')?.textContent === '“We collected 95% this month”');
    expect(toastText()).toContain('Claim checked: Contradicted');
    expect(document.querySelector('.di-sheet')).toBeNull();
  });

  it('withdraws an own claim check after asking, and Undo brings it back', async () => {
    const { app, repos } = await mountDataApp('/data/evidence/claim92');
    await waitFor(() => !!byText(app, 'button', 'Withdraw this check'));
    await click(byText(app, 'button', 'Withdraw this check'));
    const dialog = document.querySelector('[role="alertdialog"]')!;
    expect(dialog.querySelector('h2')?.textContent).toBe('Withdraw this claim check?');
    await click(byText(dialog, 'button', 'Withdraw check'));
    await settle();
    expect((await repos.evidence.cases('all')).some((c) => c.id === 'claim92')).toBe(false);
    await click(byText(document.querySelector('.di-toasts')!, 'button', 'Undo'));
    await settle();
    expect((await repos.evidence.cases('all')).some((c) => c.id === 'claim92')).toBe(true);
  });
});

describe('Evidence: tracked tasks and playbooks', () => {
  it('shows tracked tasks with their figures, and a lock where the reader’s access does not reach', async () => {
    const { app } = await mountDataApp('/data/evidence/tracked', 'hod');
    await waitFor(() => !!app.querySelector('tbody tr'));
    const rows = [...app.querySelectorAll('tbody tr')].map((r) => r.textContent ?? '');
    expect(rows.find((r) => r.includes('FIN-41'))).toContain('78.4%');
    expect(rows.find((r) => r.includes('TS-112'))).toContain('71.4%');
    expect(byText(app, 'a', 'Collect the overdue Tréppan Tower instalments')?.getAttribute('href')).toBe('/data/evidence/tasks/FIN-41');
  });

  it('creates a playbook (fields required, no figure), and retires it with Undo', async () => {
    const { app, repos } = await mountDataApp('/data/evidence/playbooks');
    await waitFor(() => !!app.querySelector('tbody tr'));
    await click(byText(app, 'button', 'New playbook'));
    const sheet = document.querySelector('.di-sheet')!;
    await type(field(sheet, /Kind of task/) as HTMLInputElement, 'Sign a contract');
    await type(field(sheet, /What to look for/) as HTMLTextAreaElement, 'Signed by 2 parties');
    await click(byText(sheet, 'button', 'Create playbook'));
    expect(sheet.textContent).toContain('Name the fact in words, never a figure.');
    expect(sheet.textContent).toContain('Choose at least one place to look.');
    await type(field(sheet, /What to look for/) as HTMLTextAreaElement, 'Both parties signed the contract.');
    await click(byText(sheet, 'label', /The project’s documents/)?.querySelector('input'));
    await click(byText(sheet, 'button', 'Create playbook'));
    await waitFor(() => !!byText(app, 'td', /Sign a contract/));
    await click(app.querySelector('[aria-label="Retire Sign a contract"]'));
    await click(byText(document.querySelector('[role="alertdialog"]')!, 'button', 'Retire playbook'));
    await waitFor(() => !byText(app, 'tbody td', /Sign a contract/));
    expect((await repos.evidence.playbooks()).some((p) => p.name === 'Sign a contract')).toBe(false);
    await click(byText(document.querySelector('.di-toasts')!, 'button', 'Undo'));
    await waitFor(() => !!byText(app, 'tbody td', /Sign a contract/));
  });

  it('hides creating playbooks from a role without the right', async () => {
    const { app } = await mountDataApp('/data/evidence/playbooks', 'ceo');
    await waitFor(() => !!app.querySelector('tbody tr'));
    expect(byText(app, 'button', 'New playbook')).toBeUndefined();
    expect(app.textContent).toContain('Finance owners and department heads create, edit and retire playbooks.');
  });
});

describe('Evidence: the task page', () => {
  it('mirrors Brain’s task panel: properties, the live KPI chip, the gate parts and the activity column', async () => {
    const { app } = await mountDataApp('/data/evidence/tasks/FIN-41');
    await waitFor(() => !!app.querySelector('.di-dp-title'));
    expect(app.querySelector('.di-dp-title')?.textContent).toBe('Collect the overdue Tréppan Tower instalments');
    expect([...app.querySelectorAll('.di-dpr-l')].map((e) => e.textContent)).toEqual(['Status', 'Due date', 'Priority', 'Assignee', 'Requested by', 'Watchers', 'Project', 'Work area', 'Labels', 'KPI']);
    expect(app.querySelector('.di-kc')?.getAttribute('aria-label')).toBe('Collections vs plan, Tréppan Tower: when raised 78.4%, now 78.4%, target ≥ 90.0%, short of target.');
    await waitFor(() => app.querySelectorAll('.di-gp').length === 3);
    expect([...app.querySelectorAll('.di-gp')].map((g) => g.getAttribute('data-state'))).toEqual(['not_met', 'met', 'waiting']);
    expect(byText(app, 'button', 'Accept as reviewer')).toBeTruthy();
    expect(app.querySelectorAll('.di-dpa').length).toBe(3);
    expect(app.querySelector('.di-dp-pos')?.textContent).toBe('1 of 4');
  });

  it('marks done against the gate, and closes against it only with a reason', async () => {
    const { app, repos } = await mountDataApp('/data/evidence/tasks/FIN-41');
    await waitFor(() => !!byText(app, 'button', 'Mark done'));
    await click(byText(app, 'button', 'Mark done'));
    await settle();
    expect(toastText()).toContain('Checked: not met yet');
    expect(app.querySelector('.di-warn')?.textContent).toContain('Still missing: Collections vs plan reaches its target · Rania Aziz accepts');
    await click(byText(app, 'button', 'Override with a reason…'));
    await click(byText(app, 'button', 'Close with this reason'));
    expect(app.querySelector('.di-gover .di-err')?.textContent).toBe('Give a reason: closing against the gate is recorded.');
    await type(field(app, /Why close it against the gate/) as HTMLInputElement, 'The remaining buyers pay under signed plans');
    await click(byText(app, 'button', 'Close with this reason'));
    await waitFor(() => !!app.querySelector('.di-gdone'));
    expect(app.querySelector('.di-gdone')?.textContent).toContain('Closed against the gate by Rania Aziz: “The remaining buyers pay under signed plans”');
    expect((await repos.evidence.task('FIN-41')).state).toBe('done_override');
  });

  it('removes the KPI tag after asking, and Undo puts it back', async () => {
    const { app, repos } = await mountDataApp('/data/evidence/tasks/FIN-41');
    await waitFor(() => !!app.querySelector('[aria-label="Remove the KPI tag"]'));
    await click(app.querySelector('[aria-label="Remove the KPI tag"]'));
    await click(byText(document.querySelector('[role="alertdialog"]')!, 'button', 'Remove KPI tag'));
    await waitFor(() => !!byText(app, 'button', 'Tag a KPI'));
    expect((await repos.evidence.task('FIN-41')).kpi).toBeUndefined();
    await click(byText(document.querySelector('.di-toasts')!, 'button', 'Undo'));
    await waitFor(() => !!app.querySelector('.di-kc'));
    expect((await repos.evidence.task('FIN-41')).kpi).toMatchObject({ kpi: 'COLLECTIONS', target: 90, atRaise: 78.4, now: 78.4 });
  });

  it('lets a Team member undo removing the KPI tag he sees only through his task', async () => {
    const { app, repos } = await mountDataApp('/data/evidence/tasks/TS-112', 'emp');
    await waitFor(() => !!app.querySelector('[aria-label="Remove the KPI tag"]'));
    await click(app.querySelector('[aria-label="Remove the KPI tag"]'));
    await click(byText(document.querySelector('[role="alertdialog"]')!, 'button', 'Remove KPI tag'));
    await waitFor(() => !!byText(app, 'button', 'Tag a KPI'));
    await click(byText(document.querySelector('.di-toasts')!, 'button', 'Undo'));
    await waitFor(() => !!app.querySelector('.di-kc'));
    expect(toastText()).not.toContain('outside your data access');
    expect((await repos.evidence.task('TS-112')).kpi).toMatchObject({ atRaise: 74, now: 71.4, target: 70 });
  });

  it('sends a Team member’s override to the reviewer instead of closing the task', async () => {
    const { app, repos } = await mountDataApp('/data/evidence/tasks/TS-112', 'emp');
    await waitFor(() => !!byText(app, 'button', 'Mark done'));
    await click(byText(app, 'button', 'Mark done'));
    await waitFor(() => !!byText(app, 'button', 'Ask to close it anyway…'));
    expect(byText(app, 'button', 'Override with a reason…')).toBeUndefined();
    await click(byText(app, 'button', 'Ask to close it anyway…'));
    await type(field(app, /Why close it against the gate/) as HTMLInputElement, 'The last purchase orders are cancelled');
    await click(byText(app, 'button', 'Ask Karim Haddad to close it'));
    await waitFor(() => /Waiting for Karim Haddad to decide/.test(app.textContent ?? ''));
    expect(toastText()).toContain('Asked Karim Haddad to close it with your reason');
    expect(app.querySelector('.di-gdone')).toBeNull();
    const t = await repos.evidence.task('TS-112');
    expect(t.state).toBe('awaiting_evidence');
  });

  it('tags a KPI on a task without one: a target is required', async () => {
    const { app, repos } = await mountDataApp('/data/evidence/tasks/FIN-44');
    await waitFor(() => !!byText(app, 'button', 'Tag a KPI'));
    await click(byText(app, 'button', 'Tag a KPI'));
    const sheet = document.querySelector('.di-sheet')!;
    await waitFor(() => (field(sheet, /^KPI/) as HTMLSelectElement)?.options.length > 1);
    await choose(field(sheet, /^KPI/) as HTMLSelectElement, 'DSO');
    await type(field(sheet, /^Target/) as HTMLInputElement, '');
    await click(byText(sheet, 'button', 'Tag KPI'));
    expect(sheet.textContent).toContain('Set a target');
    await type(field(sheet, /^Target/) as HTMLInputElement, '50');
    await click(byText(sheet, 'button', 'Tag KPI'));
    await waitFor(() => !!app.querySelector('.di-kc'));
    expect((await repos.evidence.task('FIN-44')).kpi).toMatchObject({ kpi: 'DSO', direction: 'down', target: 50 });
  });

  it('posts a comment with live data, and its author deletes it with Undo', async () => {
    const { app, repos } = await mountDataApp('/data/evidence/tasks/FIN-44');
    await waitFor(() => !!app.querySelector('#di-cm'));
    await type(app.querySelector<HTMLTextAreaElement>('#di-cm')!, 'Where receivables stand');
    await click(byText(app, 'button', 'Add data'));
    const sheet = document.querySelector('.di-sheet')!;
    await waitFor(() => (field(sheet, /^Figure/) as HTMLSelectElement)?.options.length > 2);
    await choose(field(sheet, /^Figure/) as HTMLSelectElement, 'w-ar');
    await click(byText(sheet, 'label', /Live for a number of days/)?.querySelector('input'));
    await waitFor(() => sheet.querySelector('.di-room-data')?.getAttribute('data-mode') === 'live');
    await click(byText(sheet, 'button', 'Add to comment'));
    await waitFor(() => !!app.querySelector('.di-ev-att .di-room-data'));
    await click(byText(app, 'button', 'Comment'));
    await waitFor(() => app.querySelectorAll('.di-dpa').length === 1);
    expect(app.querySelector('.di-dpa .di-room-data')?.getAttribute('data-mode')).toBe('live');
    await click(app.querySelector('[aria-label="Delete your comment"]'));
    await click(byText(document.querySelector('[role="alertdialog"]')!, 'button', 'Delete comment'));
    await waitFor(() => app.querySelectorAll('.di-dpa').length === 0);
    expect((await repos.access.deleted()).some((d) => d.type === 'task_comment')).toBe(true);
    await click(byText(document.querySelector('.di-toasts')!, 'button', 'Undo'));
    await waitFor(() => app.querySelectorAll('.di-dpa').length === 1);
  });

  it('posts a comment once when ⌘↵ is pressed twice in a row', async () => {
    const { app, repos } = await mountDataApp('/data/evidence/tasks/FIN-44');
    await waitFor(() => !!app.querySelector('#di-cm'));
    const box = app.querySelector<HTMLTextAreaElement>('#di-cm')!;
    await type(box, 'Plans signed with four buyers');
    await act(async () => {
      box.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', ctrlKey: true, bubbles: true }));
      box.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', ctrlKey: true, bubbles: true }));
    });
    await waitFor(() => app.querySelectorAll('.di-dpa').length === 1);
    await settle(10);
    expect((await repos.evidence.task('FIN-44')).comments.filter((c) => c.text === 'Plans signed with four buyers')).toHaveLength(1);
  });

  it('puts focus back after cancelling an edit and after deleting a comment', async () => {
    const { app, repos } = await mountDataApp('/data/evidence/tasks/FIN-44');
    await repos.evidence.comment('FIN-44', { text: 'First' });
    await repos.evidence.comment('FIN-44', { text: 'Second' });
    await waitFor(() => app.querySelectorAll('.di-dpa').length === 2);
    await click(app.querySelector('[aria-label="Edit your comment"]'));
    await click(byText(app, 'button', 'Cancel'));
    await waitFor(() => document.activeElement?.getAttribute('aria-label') === 'Edit your comment');
    await click(app.querySelector('[aria-label="Delete your comment"]'));
    await click(byText(document.querySelector('[role="alertdialog"]')!, 'button', 'Delete comment'));
    await waitFor(() => app.querySelectorAll('.di-dpa').length === 1);
    await waitFor(() => document.activeElement !== document.body && !!app.querySelector('.di-dp-s')?.contains(document.activeElement));
  });

  it('shows a Head of department the data in comments only where their access reaches', async () => {
    const { app } = await mountDataApp('/data/evidence/tasks/FIN-41', 'hod');
    await waitFor(() => app.querySelectorAll('.di-dpa .di-room-data').length === 3);
    expect([...app.querySelectorAll('.di-dpa .di-room-data')].map((d) => d.getAttribute('data-mode'))).toEqual(['locked', 'snapshot', 'locked']);
    expect(byText(app, 'button', 'Mark done')).toBeUndefined();
    expect(app.querySelector('[aria-label="Remove the KPI tag"]')).toBeNull();
  });

  it('opens a Team member’s own task without Evidence rights, with only their tracked figure', async () => {
    const { app } = await mountDataApp('/data/evidence/tasks/TS-112', 'emp');
    await waitFor(() => !!app.querySelector('.di-dp-title'));
    expect(app.querySelector('nav[aria-label="Evidence"]')).toBeNull();
    expect(app.querySelector('.di-kc')?.getAttribute('aria-label')).toContain('Budget used, Tréppan Serenique');
    expect(byText(app, 'button', 'Mark done')).toBeTruthy();
    unmountAll();
    const other = await mountDataApp('/data/evidence/tasks/FIN-41', 'emp');
    await waitFor(() => !!other.app.querySelector('.di-empty'));
    expect(other.app.textContent).toContain('This task is not here');
    expect(doc().textContent).not.toContain('78.4%');
    unmountAll();
    const queue = await mountDataApp('/data/evidence', 'emp');
    expect(queue.app.textContent).toContain('Your role does not include Evidence Intelligence.');
  });
});
