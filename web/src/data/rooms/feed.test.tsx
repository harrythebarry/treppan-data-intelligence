import { act } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { DataError } from '../../features/data/errors';
import type { RoomEvent, RoomsExtended } from '../../features/data/http/rooms';
import type { Message, Room } from '../../features/data/types';
import { createMockDataRepositories } from '../../features/data/mock';
import { byText, click, mountDataApp, settle, type, unmountAll, waitFor } from '../test/renderData';

afterEach(() => {
  unmountAll();
  Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' });
  vi.useRealTimers();
});

/** A feed a test writes to. */
class Feed {
  opened = 0;
  signal: AbortSignal | undefined;
  private queue: (RoomEvent | Error | null)[] = [];
  private wake: (() => void) | undefined;

  async *events(_id: string, signal: AbortSignal): AsyncGenerator<RoomEvent> {
    this.opened += 1;
    this.signal = signal;
    signal.addEventListener('abort', () => this.wake?.());
    for (;;) {
      while (this.queue.length) {
        const e = this.queue.shift();
        if (e === null || e === undefined) return;
        if (e instanceof Error) throw e;
        yield e;
      }
      if (signal.aborted) return;
      await new Promise<void>((done) => (this.wake = done));
    }
  }

  async say(e: RoomEvent | Error | null) {
    await act(async () => {
      this.queue.push(e);
      this.wake?.();
    });
    await settle(4);
  }
}

/** The mocks, with what the data engine adds to rooms. */
function engineRepos(extra: Partial<RoomsExtended> = {}) {
  const repos = createMockDataRepositories({ fresh: true, latency: 0, persona: 'cfo' });
  const feed = new Feed();
  const rooms = Object.assign(repos.rooms, { events: feed.events.bind(feed), meetingSeries: async () => [], ...extra }) as RoomsExtended;
  return { repos: { ...repos, rooms }, rooms, feed };
}

async function open(repos: ReturnType<typeof engineRepos>['repos'], path = '/data/rooms/tt') {
  const m = await mountDataApp(path, 'cfo', repos);
  await waitFor(() => !!m.app.querySelector('.di-room-msgs'));
  await settle();
  return m;
}
const sheet = () => document.querySelector<HTMLElement>('.di-sheet');
const field = (root: ParentNode, label: RegExp) => byText(root, 'label', label)?.querySelector<HTMLInputElement & HTMLTextAreaElement & HTMLSelectElement>('input, textarea, select') ?? null;
const visible = async (value: 'visible' | 'hidden') => {
  Object.defineProperty(document, 'visibilityState', { configurable: true, value });
  await act(async () => void document.dispatchEvent(new Event('visibilitychange')));
  await settle(4);
};

describe('a room’s live feed', () => {
  it('shows another member’s message without reloading, and says it is live', async () => {
    const { repos, rooms, feed } = engineRepos();
    const { app } = await open(repos);
    await feed.say({ name: 'open', seq: 4 });
    expect(app.querySelector('.di-room-live')?.textContent).toBe('Live');
    const before = await rooms.messages('tt');
    const theirs: Message = { id: 'm-new', room: 'tt', author: 'hana', at: '2099-01-01T08:00:00Z', text: 'The broker called back', evidence: [] };
    rooms.messages = async () => [...before, theirs];
    expect(app.textContent).not.toContain('The broker called back');
    await feed.say({ name: 'change', seq: 5 });
    await waitFor(() => !!app.textContent?.includes('The broker called back'));
  });

  it('takes the room away from somebody removed while they are connected', async () => {
    const { repos, rooms, feed } = engineRepos();
    const { app } = await open(repos);
    await feed.say({ name: 'open', seq: 4 });
    const gone = async () => {
      throw new DataError('forbidden', 'You are not a member of this room.');
    };
    rooms.get = gone;
    rooms.messages = gone;
    await feed.say({ name: 'end', reason: 'removed' });
    await waitFor(() => !!app.textContent?.includes('You are not a member of this room.'));
    expect(app.querySelector('.di-room-msgs')).toBeNull();
    expect(app.querySelector('[aria-label^="Shared chart"]')).toBeNull();
    await settle(6);
    expect(feed.opened).toBe(1);
  });

  it('takes it away also when an older read was still on its way', async () => {
    const { repos, rooms, feed } = engineRepos();
    const { app } = await open(repos);
    const room = await rooms.get('tt');
    let answer: (r: Room) => void = () => undefined;
    rooms.get = () => new Promise<Room>((done) => (answer = done));
    await feed.say({ name: 'open', seq: 4 });
    rooms.get = async () => {
      throw new DataError('forbidden');
    };
    await feed.say({ name: 'end', reason: 'removed' });
    await act(async () => answer(room));
    await waitFor(() => !app.querySelector('.di-room-msgs'));
    expect(app.textContent).toContain('You are not a member of this room.');
  });

  it('says why when the reader’s data access no longer covers the room', async () => {
    const { repos, rooms, feed } = engineRepos();
    const { app } = await open(repos);
    rooms.get = async () => {
      throw new DataError('out_of_scope');
    };
    await feed.say({ name: 'end', reason: 'access' });
    await waitFor(() => !!app.textContent?.includes('Your data access does not cover this room.'));
    expect(app.textContent).not.toContain('Ask its owner to invite you');
  });

  it('keeps the page and what is being written when a read only fails', async () => {
    const { repos, rooms, feed } = engineRepos();
    const { app } = await open(repos);
    await feed.say({ name: 'open', seq: 4 });
    await type(field(app, /^Reply/)!, 'Half a thought');
    rooms.get = async () => {
      throw new DataError('network');
    };
    await feed.say({ name: 'change', seq: 5 });
    expect(app.querySelector('h1')?.textContent).toBe('Tréppan Tower collections below plan');
    expect(field(app, /^Reply/)!.value).toBe('Half a thought');
  });

  it('opens again at once after its time is up, and closes while the tab is hidden', async () => {
    const { repos, feed } = engineRepos();
    const { app } = await open(repos);
    await feed.say({ name: 'open', seq: 4 });
    await feed.say({ name: 'end', reason: 'time' });
    await feed.say(null);
    await waitFor(() => feed.opened === 2);
    await feed.say({ name: 'open', seq: 4 });
    await visible('hidden');
    expect(feed.signal?.aborted).toBe(true);
    expect(app.querySelector('.di-room-live')?.textContent).toBe('Reconnecting');
    await visible('visible');
    await waitFor(() => feed.opened === 3);
  });

  it('says it is reconnecting when the feed drops', async () => {
    const { repos, feed } = engineRepos();
    const { app } = await open(repos);
    await feed.say({ name: 'open', seq: 4 });
    await feed.say(new TypeError('network'));
    expect(app.querySelector('.di-room-live')?.textContent).toBe('Reconnecting');
    await waitFor(() => feed.opened === 2, 3_000);
  });

  it('opens no feed in the mocks', async () => {
    const m = await mountDataApp('/data/rooms/tt');
    await waitFor(() => !!m.app.querySelector('.di-room-msgs'));
    expect(m.app.querySelector('.di-room-live')).toBeNull();
    expect(m.app.textContent).not.toContain('Hold it on a meeting');
  });
});

describe('a claim checked against the data', () => {
  const withCheck = async (check: Message['check'], more: Partial<Message> = {}) => {
    const { repos, rooms } = engineRepos();
    const held: Message = { id: 'c1', room: 'tt', author: 'rania', at: '2099-01-01T08:00:00Z', text: 'Collections are at 92%', evidence: [], ...more, ...(check ? { check } : {}) };
    rooms.messages = async () => [held];
    const { app } = await open(repos);
    return app.querySelector<HTMLElement>('.di-room-msg')!;
  };

  it('puts the verdict and what was found on the message', async () => {
    const m = await withCheck({ state: 'done', verdict: 'contradicted', label: 'Contradicted', findings: [{ verdict: 'contradicted', label: 'Contradicted', text: 'The load gives 71%.' }], caveats: ['The month is open.'] });
    expect(m.querySelector('[aria-label="Checked against the data"]')?.textContent).toContain('Contradicted');
    expect(m.textContent).toContain('The load gives 71%.');
    expect(m.textContent).toContain('The month is open.');
  });

  it('says so while it runs, when it could not settle, and when its result is outside the reader’s access', async () => {
    const running = await withCheck({ state: 'checking' }, { held: true });
    expect(running.textContent).toContain('Checking this statement against the data');
    expect(byText(running, 'button', 'Check again')).toBeFalsy();
    unmountAll();
    const open_ = await withCheck({ state: 'done', verdict: 'not_testable', label: 'Not testable', findings: [], why: 'No figure in the catalogue holds this.' }, { held: true });
    expect(open_.textContent).toContain('Still held: the data could not settle this figure.');
    expect(open_.textContent).toContain('No figure in the catalogue holds this.');
    expect(byText(open_, 'button', 'Check again')).toBeTruthy();
    unmountAll();
    const hidden = await withCheck({ state: 'done', hidden: true });
    expect(hidden.textContent).toContain('outside your data access, so the result is not shown to you');
  });

  it('names no case the reader cannot open', async () => {
    const m = await withCheck(undefined, { evidence: [{ kind: 'case', ref: '', label: 'A case you cannot open', hidden: true }] });
    expect(m.textContent).toContain('A case you cannot open');
    expect(m.querySelector('a')).toBeNull();
  });
});

describe('a decision with its tasks', () => {
  it('names the tasks it raises, refusing a figure in a title and a missing target', async () => {
    const sent: unknown[] = [];
    const { repos, rooms } = engineRepos();
    const { app } = await open(repos, '/data/rooms/hatimi');
    rooms.proposeDecision = async (...a) => {
      sent.push(a);
      return rooms.get('hatimi');
    };
    await click(byText(app, 'button', 'Propose as the decision'));
    const s = sheet()!;
    await type(field(s, /^The decision/)!, 'Ask for the release');
    await click(byText(s, 'label', 'The shared chart')?.querySelector('input'));
    await click(byText(s, 'button', 'Add a task'));
    await type(field(s, /^What has to be done/)!, 'Collect 5M from the client');
    await click(byText(s, 'button', /^Propose$/));
    expect(s.textContent).toContain('never a figure');
    expect(s.textContent).toContain('Set a target.');
    expect(sent).toEqual([]);
    await type(field(s, /^What has to be done/)!, 'Ask the client for the release');
    await type(field(s, /^Target/)!, '10');
    await click(byText(s, 'button', /^Propose$/));
    await waitFor(() => sent.length === 1);
    const [room, text, evidence, tasks] = sent[0] as [string, string, unknown[], { title: string; owner: string; target: number }[]];
    expect([room, text, evidence.length]).toEqual(['hatimi', 'Ask for the release', 1]);
    expect(tasks).toHaveLength(1);
    expect(tasks[0].title).toBe('Ask the client for the release');
    expect(tasks[0].target).toBeGreaterThan(0);
  });

  it('shows how far each task has come, and why one was not raised', async () => {
    const { repos, rooms } = engineRepos();
    const tt = await rooms.get('tt');
    const decided: Room = {
      ...tt,
      decision: {
        ...tt.decision!,
        tasks: [
          { id: 't1', title: 'Call the buyers', owner: 'hana', due: '2099-01-10', target: 80, state: 'proposed' },
          { id: 't2', title: 'Stop the broker incentive', owner: 'hana', due: '2099-01-10', target: 80, state: 'refused', problem: 'Brain did not let you raise it.' },
        ],
      },
    };
    rooms.get = async () => decided;
    const { app } = await open(repos);
    const card = app.querySelector('[aria-label="Proposed decision"]')!;
    expect(card.textContent).toContain('Call the buyers');
    expect(card.textContent).toContain('Raised on closing');
    expect(card.textContent).toContain('Brain did not let you raise it.');
  });
});

describe('a room on a meeting', () => {
  it('lets its owner choose one of their series and refuses a time that has passed', async () => {
    const set: unknown[] = [];
    const { repos, rooms } = engineRepos({ meetingSeries: async () => [{ id: 'ser-1', name: 'Monday collections' }] });
    rooms.setMeeting = async (...a) => {
      set.push(a);
      return rooms.get('tt');
    };
    const { app } = await open(repos);
    await click(byText(app, 'button', 'Hold it on a meeting'));
    const s = sheet()!;
    await waitFor(() => !!field(s, /^Meeting series/)?.value);
    await type(field(s, /^Next meets/)!, '2020-01-01T09:00');
    await click(byText(s, 'button', 'Save'));
    expect(s.textContent).toContain('Choose a time that has not passed.');
    await type(field(s, /^Next meets/)!, '2098-01-01T09:00');
    await click(byText(s, 'button', 'Save'));
    await waitFor(() => set.length === 1);
    expect((set[0] as unknown[])[1]).toEqual({ series: 'ser-1', meetsAt: new Date('2098-01-01T09:00').toISOString(), everyDays: 7 });
  });

  it('opens the pre-read once it is cut', async () => {
    const { repos, rooms } = engineRepos();
    const tt = await rooms.get('tt');
    const meetsAt = new Date(Date.now() + 3_600_000).toISOString();
    rooms.get = async () => ({ ...tt, meeting: { series: 'ser-1', name: 'Monday collections', meetsAt, everyDays: 7 }, preReadFor: meetsAt });
    const figure = await repos.figures.figure(tt.kpi, tt.slice);
    rooms.preRead = async () => ({ room: 'tt', meetsAt: '2026-12-14T09:00:00Z', cutAt: '2026-12-14T07:00:00Z', load: figure.load, figure, messages: [], decision: null });
    const { app } = await open(repos);
    expect(app.textContent).toContain('Pre-read cut');
    await click(byText(app, 'button', 'Read the pre-read'));
    await waitFor(() => !!sheet()?.querySelector('[aria-label="The figure"]'));
    expect(sheet()!.textContent).toContain('None was proposed.');
    expect(sheet()!.textContent).toContain('Nothing new since the pre-read before.');
  });
});
