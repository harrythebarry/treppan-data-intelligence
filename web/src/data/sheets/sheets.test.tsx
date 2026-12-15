import { afterEach, describe, expect, it } from 'vitest';
import { byText, click, mountDataApp, settle, type, unmountAll } from '../test/renderData';

afterEach(unmountAll);

async function openFromMenu(app: HTMLElement, widget: string, item: RegExp) {
  await click(app.querySelector(`[aria-label="More options for ${widget}"]`));
  await click(byText(document.body, '[role="menuitem"]', item));
  await settle();
  return document.querySelector<HTMLElement>('.di-sheet')!;
}

describe('the shared sheets', () => {
  it('drafts a task title with no figure, and refuses a figure in the title or a missing target', async () => {
    const { app } = await mountDataApp('/data');
    const sheet = await openFromMenu(app, 'Collections vs plan', /^Raise task/);
    const title = byText(sheet, 'label', /^Title/)!.querySelector('input')!;
    expect(title.value).toBe('Raise collections vs plan on the group to its target');
    await type(title, 'Collect 90% this month');
    const target = byText(sheet, 'label', /^Target/)!.querySelector('input')!;
    await type(target, '');
    await click(byText(sheet, 'button', 'Create in Brain'));
    expect(sheet.textContent).toContain('A title names people and directions, never a figure.');
    expect(sheet.textContent).toContain('Set a target: the task closes when the figure reaches it.');
    expect(document.querySelector('.di-sheet')).toBeTruthy();
  });

  it('raises the task when it is valid, and says so', async () => {
    const { app, repos } = await mountDataApp('/data');
    const sheet = await openFromMenu(app, 'Collections vs plan', /^Raise task/);
    await type(byText(sheet, 'label', /^Target/)!.querySelector('input')!, '90');
    await click(byText(sheet, 'button', 'Create in Brain'));
    await settle();
    expect(document.querySelector('.di-sheet')).toBeNull();
    expect(document.querySelector('.di-toasts')?.textContent).toMatch(/Task FIN-\d+ created in Brain/);
    expect((await repos.evidence.trackedTasks()).some((t) => t.title === 'Raise collections vs plan on the group to its target')).toBe(true);
  });

  it('sets an alert from a widget, and the widget then says Alert on', async () => {
    const { app, repos } = await mountDataApp('/data');
    const sheet = await openFromMenu(app, 'Free cash', /^Set an alert/);
    await click(byText(sheet, 'button', 'Save alert'));
    expect(sheet.textContent).toContain('Give the value as a number.');
    await type(byText(sheet, 'label', /^Value/)!.querySelector('input')!, '150');
    await click(byText(sheet, 'button', 'Save alert'));
    await settle();
    expect((await repos.lens.alerts()).find((a) => a.widget === 'w-free-cash' || a.kpi === 'FREE_CASH')?.value).toBe(150e6); // typed in millions
    const tile = app.querySelector('[aria-label="Free cash"]');
    expect(tile?.textContent).toContain('Alert on');
  });

  it('makes a lens whose sentence says what it checks, and asks for a line where one is needed', async () => {
    const { app, repos } = await mountDataApp('/data');
    const sheet = await openFromMenu(app, 'Free cash', /^Watch with a lens/);
    const field = (label: RegExp) => byText(sheet, 'label', label)!.querySelector<HTMLInputElement>('input, select')!;
    expect(field(/^Holds when/).value).toBe('min');
    expect(field(/^Objective/).value).toBe('Every project’s free cash stays at or above its line');
    const before = (await repos.lens.lenses()).length;
    await click(byText(sheet, 'button', 'Create lens'));
    expect(sheet.textContent).toContain('Give the line as a number.');
    expect(await repos.lens.lenses()).toHaveLength(before);
    await type(field(/^Line/), '150');
    await click(byText(sheet, 'button', 'Create lens'));
    await settle();
    const made = (await repos.lens.lenses()).find((l) => l.name === 'Free cash: threshold');
    expect(made).toMatchObject({ kpi: 'FREE_CASH', goal: { op: 'min', value: 150e6 }, rule: { threshold: 150e6 } });
  });

  it('answers a question with a labelled card', async () => {
    const { app } = await mountDataApp('/data');
    await click(byText(app, '.di-top button', /Ask the data/));
    const sheet = document.querySelector<HTMLElement>('.di-sheet')!;
    await click(byText(sheet, 'button', 'Why did DSO rise?'));
    await settle();
    expect(sheet.querySelector('.di-answer')?.textContent).toContain('Composed');
    expect(sheet.querySelector('.di-answer')?.textContent).toContain('64 days');
  });

  it('shows the evidence behind a figure', async () => {
    const { app } = await mountDataApp('/data');
    await click(app.querySelector('[aria-label="Evidence for Collections vs plan"]'));
    await settle();
    const sheet = document.querySelector<HTMLElement>('.di-sheet')!;
    expect(sheet.querySelector('h2')?.textContent).toBe('Evidence · Collections vs plan');
    expect(sheet.textContent).toContain('Certified');
    expect(sheet.textContent).toContain('Value now 82.5%');
  });
});
