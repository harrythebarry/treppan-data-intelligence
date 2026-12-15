import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it } from 'vitest';
import { createMockDataRepositories } from '../../features/data/mock';
import DataApp from '../DataApp';
import { byText, click, mountDataApp, mountNode, settle, type, unmountAll, waitFor } from '../test/renderData';
import { movedGroups } from './signals';

afterEach(unmountAll);

const dialogField = (root: ParentNode, label: RegExp) => byText(root, 'label', label)?.querySelector<HTMLInputElement>('input, select, textarea') ?? null;

describe('the week', () => {
  it('puts what got worse first, and leaves out a group with nothing in it', () => {
    const row = (signal: string, change: 'opened' | 'escalated' | 'resolved') => ({ signal, kpi: 'K', slice: 'Group', headline: signal, change });
    expect(movedGroups([row('a', 'opened'), row('b', 'resolved'), row('c', 'escalated')]).map((g) => [g.title, g.rows.map((r) => r.signal)])).toEqual([
      ['Got worse', ['c']],
      ['New', ['a']],
      ['Recovered', ['b']],
    ]);
  });

  it('lists the open signals with the figure behind each, and the tasks waiting for theirs', async () => {
    const { app, repos } = await mountDataApp('/data/lens/monday');
    const week = await repos.lens.monday();
    expect(app.querySelector('h1')?.textContent).toBe('The week');
    expect(app.querySelectorAll('[aria-label="Signals still open"] tbody tr')).toHaveLength(week.signals.length);
    expect(app.querySelector('[aria-label="Signals still open"]')?.textContent).toContain('78.4% against 90.0%');
    expect(week.tasks.length).toBeGreaterThan(0);
    expect(app.querySelectorAll('[aria-label="Tasks waiting for their figure"] tbody tr')).toHaveLength(week.tasks.length);
    expect(document.title).not.toMatch(/\d/);
  });

  it('is locked for a role that receives no signals', async () => {
    const { app } = await mountDataApp('/data/lens/monday', 'emp');
    expect(app.textContent).not.toContain('Still open');
  });
});

describe('a lens that came with the product', () => {
  it('can be paused and edited, keeps what it checks, and offers no Delete; a lens made here still does', async () => {
    const repos = createMockDataRepositories({ fresh: true, persona: 'cfo', latency: 0 });
    const read = repos.lens.lenses;
    const name = 'Collections against plan';
    repos.lens.lenses = async () => (await read()).map((l) => (l.name === name ? { ...l, shipped: true, escalateAfterDays: 30 } : l));
    const app = mountNode(
      <MemoryRouter initialEntries={['/data/lens/lenses']}>
        <Routes>
          <Route path="/data/*" element={<DataApp repositories={repos} />} />
        </Routes>
      </MemoryRouter>,
    );
    await waitFor(() => !!app.querySelector(`[aria-label="Edit ${name}"]`));
    expect(app.querySelector(`[aria-label="Pause ${name}"]`)).toBeTruthy();
    expect(app.querySelector(`[aria-label="Delete ${name}"]`)).toBeNull();
    expect(app.querySelector('[aria-label^="Delete "]')).toBeTruthy();

    await click(app.querySelector(`[aria-label="Edit ${name}"]`));
    await settle();
    const sheet = document.querySelector<HTMLElement>('.di-sheet')!;
    for (const fixed of [/^KPI/, /^Objective/, /^Holds when/, /^Value/, /^Slice/]) expect(dialogField(sheet, fixed)?.disabled, String(fixed)).toBe(true);
    expect(dialogField(sheet, /^Escalate/)?.value).toBe('30');
    let sent: unknown;
    repos.lens.updateLens = async (_id, patch) => {
      sent = patch;
      return (await read())[0];
    };
    await type(dialogField(sheet, /^Name/)!, 'Collections, every project');
    await click(byText(sheet, 'button', 'Save changes'));
    expect(Object.keys(sent as object).sort()).toEqual(['audience', 'escalateAfterDays', 'name']);
  });
});

describe('raising a task from a signal', () => {
  it('brings the signal’s line as the target, a suggested place and owner, and a due date', async () => {
    const { app, repos } = await mountDataApp('/data/lens/s1');
    await waitFor(() => !!byText(app, '.di-sig button', 'Raise task'));
    await click(byText(app, '.di-sig button', 'Raise task'));
    await settle();
    const sheet = document.querySelector<HTMLElement>('.di-sheet')!;
    const field = (label: RegExp) => byText(sheet, 'label', label)!.querySelector<HTMLInputElement>('input, select')!;
    expect(field(/^Target/).value).toBe('90');
    expect(field(/^Project/).value).toBe('project-Tréppan Tower');
    expect(field(/^Work area/).value).toBe('sales-collections');
    expect(field(/^Due/).value).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(field(/^Owner/).value).not.toBe('');
    await type(field(/^Title/), 'Agree a collections plan with the project');
    await click(byText(sheet, 'button', 'Create in Brain'));
    await settle();
    const task = (await repos.evidence.trackedTasks()).find((t) => t.title === 'Agree a collections plan with the project');
    expect(task).toMatchObject({ slice: 'Tréppan Tower', target: 90, project: 'Tréppan Tower › Sales and collections' });
  });
});
