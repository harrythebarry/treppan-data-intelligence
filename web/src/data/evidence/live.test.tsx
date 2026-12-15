/**
 * Evidence’s screens over the data engine: what Brain holds is not offered here, a record is never said to have been
 * judged, and what the reader may not open is a number. The engine is a stand-in over the mock store.
 */
import { afterEach, describe, expect, it } from 'vitest';
import { DataError } from '../../features/data/errors';
import type { BrainTask } from '../../features/data/evidence.repository';
import type { EvidenceLive, FigureContext } from '../../features/data/http/evidence';
import { createMockDataRepositories } from '../../features/data/mock';
import type { Case, PersonaId } from '../../features/data/types';
import { byText, click, mountDataApp, unmountAll, waitFor } from '../test/renderData';
import { insidePath } from './insidePath';

afterEach(unmountAll);

const LIFE = { version: 1, createdAt: '2026-11-21T08:00:00Z', createdBy: 'hana', updatedAt: '2026-11-21T08:00:00Z' };
const CASE: Case = {
  ...LIFE,
  id: 'k1',
  kind: 'task_done',
  state: 'checked',
  subject: 'Send the signed variation order',
  task: 'a3f0',
  owner: 'hana',
  verdict: 'not_yet',
  summary: 'A record was found in mail, and none in the project’s documents.',
  meta: 'Hana Qureshi · 21 Nov',
  assertions: [{ verdict: 'not_yet', text: 'No document with its words was found.' }],
  artifacts: [
    { kind: 'mail', title: 'Signed variation order', where: 'Brain’s mail · 20 Nov 2026', side: 'for', link: '/mails/m1', matched: true },
    { kind: 'document', title: 'Elsewhere', where: 'Documents', side: 'for', link: 'https://example.com/x', matched: true },
  ],
  hiddenCount: 3,
  reviewer: 'rania',
};
const TASK = {
  ...LIFE,
  id: 'a3f0',
  title: 'Send the signed variation order',
  project: 'Hatimi',
  owner: 'hana',
  raiser: 'rania',
  watchers: [],
  due: '',
  state: 'awaiting_evidence',
  priority: 'none',
  labels: [],
  description: '',
  subtasks: [],
  links: [],
  files: [],
  comments: [],
  activity: [{ id: 'raised', at: '2026-11-20T08:00:00Z', actor: 'rania', text: 'Raised the task.' }],
  descriptionHistory: [],
  reviewer: 'rania',
  caseId: 'k1',
  fromBrain: true,
  url: '/tasks/a3f0',
  markedDone: true,
  may: { edit: false, comment: false, describe: true, check: true },
} as BrainTask;
const AROUND: FigureContext = { kpi: 'COLLECTIONS', slice: 'Group', from: '2026-08-21', to: '2026-11-21', items: [], hiddenCount: 0, read: true, mapped: true };

function engine(persona: PersonaId, over: Partial<EvidenceLive> = {}) {
  const repos = createMockDataRepositories({ fresh: true, latency: 0, persona });
  const asked: string[] = [];
  const live: EvidenceLive = {
    ...repos.evidence,
    cases: async () => [{ ...CASE, brief: true }],
    getCase: async () => CASE,
    task: async () => TASK,
    tasks: async () => [TASK],
    evidenceDescription: async () => null,
    context: async () => AROUND,
    pack: async (about) => {
      asked.push(JSON.stringify(about));
      return { id: 'p1', status: 'ready' };
    },
    packPath: () => '/pack',
    checkTask: async (ref) => {
      asked.push(`check ${ref}`);
      return { task: ref, case: 'k1' };
    },
    draftDescription: async () => ({ what: 'What was asked is done.', where: [{ kind: 'whatsapp', label: 'WhatsApp' }], draftedFrom: 'manual' }),
    ...over,
  };
  return { repos: { ...repos, evidence: live }, asked };
}

describe('a link sent with a record', () => {
  it('opens only a path inside Brain or this app', () => {
    for (const ok of ['/meetings/m1', '/data/evidence/k1', '/tasks/a?tab=files#top']) expect(insidePath(ok)).toBe(ok);
    for (const bad of [undefined, null, '', 'meetings/m1', 'https://example.com/x', '//example.com/x', '/\\example.com', '/a\\b', 'javascript:alert(1)', ' /x', '/\t/example.com', '/\n/example.com', 'data:text/html,x', 'mailto:a@b.c'])
      expect(insidePath(bad)).toBeNull();
  });
});

describe('a case from the engine', () => {
  it('keeps matched records apart from what supports it, says nobody judged them, and counts the rest', async () => {
    const { repos } = engine('cfo');
    const { app } = await mountDataApp('/data/evidence/k1', 'cfo', repos as never);
    await waitFor(() => !!byText(app, 'h3', /Records in Brain/));
    expect(byText(app, 'h3', 'Supports · 0')).toBeTruthy();
    expect(byText(app, 'h3', 'Records in Brain · 2')).toBeTruthy();
    expect(app.textContent).toContain('Nobody has judged what they say');
    expect(app.textContent).toContain('3 more outside your access.');
    expect(byText(app, 'a', 'Signed variation order')?.getAttribute('href')).toBe('/mails/m1');
    expect(byText(app, 'a', 'Elsewhere')).toBeUndefined();
    expect(byText(app, 'span', 'Elsewhere')).toBeTruthy();
    expect(byText(app, 'button', 'Ask to reopen the task')).toBeTruthy();
    expect(byText(app, 'button', 'Evidence pack (PDF)')).toBeTruthy();
    expect(app.querySelector('.di-main')?.textContent).not.toContain('a3f0');
  });

  it('says Brain did not answer, which is not the same as finding nothing', async () => {
    const { repos } = engine('cfo', { getCase: async () => ({ ...CASE, artifacts: [], hiddenCount: 0, recordsUnread: true }) });
    const { app } = await mountDataApp('/data/evidence/k1', 'cfo', repos as never);
    await waitFor(() => !!byText(app, 'h3', /Records in Brain/));
    expect(app.textContent).toContain('Brain did not answer, so its records could not be read.');
  });

  it('shows no verdict and no decision while it is being checked, then the verdict when it is in', async () => {
    let reads = 0;
    const { repos } = engine('cfo', { getCase: async () => ((reads += 1) > 1 ? CASE : { ...CASE, state: 'checking', verdict: 'cannot_check', artifacts: [] }) });
    const { app } = await mountDataApp('/data/evidence/k1', 'cfo', repos as never);
    await waitFor(() => !!byText(app, '.di-ev-verdict .di-tag', 'Checking'));
    expect(byText(app, 'button', 'Ask who can confirm')).toBeUndefined();
    await waitFor(() => !!byText(app, '.di-ev-verdict .di-tag', 'Not yet supported'), 4_000);
    expect(byText(app, 'button', 'Wait for the figure')).toBeTruthy();
  });
});

describe('a task that Brain holds', () => {
  it('shows its evidence, sends the reader to Brain for the rest, and checks it from here', async () => {
    const { repos, asked } = engine('hod', { task: async () => ({ ...TASK, owner: 'karim' }) as BrainTask });
    const { app } = await mountDataApp('/data/evidence/tasks/a3f0', 'hod', repos as never);
    await waitFor(() => !!byText(app, 'button', 'Check it now'));
    for (const gone of ['Subtasks', 'Linked tasks', 'Attachments', 'Description']) expect(byText(app, '.di-dsec button', gone)).toBeUndefined();
    for (const gone of ['Mark done', 'Define the gate', 'Tag a KPI', 'Comment']) expect(byText(app, 'button', gone)).toBeUndefined();
    expect(app.textContent).not.toContain('a3f0');
    expect(app.textContent).not.toContain('Priority');
    expect(byText(app, 'a', 'Open it in Brain')?.getAttribute('href')).toBe('/tasks/a3f0');
    expect(byText(app, 'button', 'Ask to close it anyway…')).toBeTruthy();
    await click(byText(app, 'button', 'Check it now'));
    expect(asked).toEqual(['check a3f0']);
    await click(byText(app, 'button', 'Add a description'));
    await click(byText(document.body, '.di-sheet button', 'Draft it from the task'));
    expect((document.querySelector('.di-sheet textarea') as HTMLTextAreaElement).value).toBe('What was asked is done.');
  });

  it('offers no check and no description to a watcher', async () => {
    const { repos } = engine('emp', { task: async () => ({ ...TASK, may: { edit: false, comment: false, describe: false, check: false } }) as BrainTask });
    const { app } = await mountDataApp('/data/evidence/tasks/a3f0', 'emp', repos as never);
    await waitFor(() => !!byText(app, 'h1', TASK.title));
    for (const gone of ['Check it now', 'Add a description', 'Ask to close it anyway…']) expect(byText(app, 'button', gone)).toBeUndefined();
  });

  it('opens the tracked tasks to a person without Evidence, and not the playbooks', async () => {
    const { repos } = engine('emp');
    const { app } = await mountDataApp('/data/evidence/tracked', 'emp', repos as never);
    await waitFor(() => !!byText(app, 'h1', 'Tasks tracked to a figure'));
    expect(app.querySelector('nav[aria-label="Evidence"]')).toBeNull();
    unmountAll();
    const closed = await mountDataApp('/data/evidence/playbooks', 'emp', engine('emp').repos as never);
    expect(closed.app.textContent).toContain('Your role does not include Evidence Intelligence.');
  });
});

describe('what is around a figure', () => {
  const open = async (persona: PersonaId, over: Partial<EvidenceLive>) => {
    const { repos, asked } = engine(persona, over);
    const { app } = await mountDataApp('/data/lens', persona, repos as never);
    await waitFor(() => !!byText(app, 'button', /^Evidence$|Show evidence|Open evidence/));
    await click(byText(app, 'button', /^Evidence$|Show evidence|Open evidence/));
    await waitFor(() => !!byText(document.body, '.di-sheet h3', 'Definition'));
    return { sheet: document.querySelector('.di-sheet') as HTMLElement, asked };
  };

  it('lists what Brain holds with safe links, and counts the rest as a number only', async () => {
    const { sheet } = await open('cfo', {
      context: async () => ({ ...AROUND, hiddenCount: 4, items: [{ kind: 'meeting', id: 'm1', title: 'Collections weekly', link: '/meetings/m1', at: '2026-11-18T08:00:00Z' }, { kind: 'mail', id: 'x', title: 'Odd link', link: 'javascript:alert(1)' }] }),
    });
    await waitFor(() => !!byText(sheet, 'a', 'Collections weekly'));
    expect(byText(sheet, 'a', 'Collections weekly')?.getAttribute('href')).toBe('/meetings/m1');
    expect(byText(sheet, 'a', 'Odd link')).toBeUndefined();
    expect(byText(sheet, 'span', 'Odd link')).toBeTruthy();
    expect(byText(sheet, 'span', /^\d+ more outside your access\.$/)).toBeTruthy();
  });

  it('keeps the figure when Brain is away, and does not say that nothing was found', async () => {
    const { sheet } = await open('cfo', { context: () => Promise.reject(new DataError('data_unavailable')) });
    await waitFor(() => /could not be read/.test(sheet.textContent ?? ''));
    expect(byText(sheet, 'h3', 'Definition')).toBeTruthy();
    expect(sheet.textContent).toContain('Value now');
    expect(sheet.textContent).not.toContain('Nothing found');
    expect(byText(sheet, 'button', 'Try again')).toBeTruthy();
  });

  it('offers the pack to whoever may export the figure, and to nobody else', async () => {
    const mine = await open('cfo', {});
    expect(byText(mine.sheet, 'button', 'Evidence pack (PDF)')).toBeTruthy();
    unmountAll();
    const other = await open('ceo', {});
    expect(other.sheet.textContent).toContain('Value now');
    expect(byText(other.sheet, 'button', 'Evidence pack (PDF)')).toBeUndefined();
  });
});
