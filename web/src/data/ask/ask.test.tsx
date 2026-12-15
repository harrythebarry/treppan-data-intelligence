import { afterEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createMockDataRepositories } from '../../features/data/mock';
import { DataError } from '../../features/data/errors';
import type { AskAnswer, SearchHit } from '../../features/data/types';
import { byText, click, mountDataApp, press, settle, type, unmountAll, waitFor } from '../test/renderData';

afterEach(() => {
  unmountAll();
  vi.unstubAllGlobals();
});

const CARD: AskAnswer = {
  id: 'abcdef',
  question: 'What is our collections rate?',
  route: 'certified',
  title: 'Collections rate, Group',
  value: '71.5%',
  note: 'Certified KPI.',
  widget: 'w-collections',
  kpi: 'COLLECTIONS',
  slice: 'Development',
  signoff: { state: 'certified', label: 'Signed off' } as AskAnswer['signoff'],
  spoken: 'Collections rate is on the card, up since last month. Certified by finance.',
};

async function withAnswer(answer: () => Promise<AskAnswer> = async () => CARD) {
  const repos = createMockDataRepositories({ fresh: true, latency: 0, persona: 'cfo' });
  const asked: string[] = [];
  repos.ask.ask = async (q) => {
    asked.push(q);
    return answer();
  };
  const { app } = await mountDataApp('/data', 'cfo', repos);
  await click(byText(app, '.di-top button', /Ask the data/));
  return { app, repos, asked, sheet: app.querySelector('.di-sheet') as HTMLElement };
}
const askIt = async (sheet: HTMLElement, q: string) => {
  await type(sheet.querySelector('input')!, q);
  await click(byText(sheet, 'button', 'Ask'));
  await settle();
};
const enter = (input: HTMLInputElement) => act(async () => input.form?.requestSubmit());
const find = async (app: HTMLElement, words: string) => {
  const input = app.querySelector<HTMLInputElement>('.di-search input')!;
  await act(async () => input.focus());
  await type(input, words);
  await waitFor(() => !!app.querySelector('.di-hits'));
  return input;
};

describe('the Ask sheet', () => {
  it('shows the card as it came, who signed it off and the spoken line without the figure', async () => {
    const { sheet } = await withAnswer();
    await askIt(sheet, CARD.question);
    expect(sheet.querySelector('.di-answer')?.textContent).toContain('71.5%');
    expect(sheet.textContent).toContain('Signed off by finance');
    expect(sheet.querySelector('.di-ask-say')?.textContent).toBe(CARD.spoken);
    expect(sheet.querySelector('.di-ask-say')?.textContent).not.toMatch(/\d/);
  });

  it('opens the evidence of the slice that was asked about', async () => {
    const { app, sheet } = await withAnswer();
    await askIt(sheet, CARD.question);
    await click(byText(sheet, 'button', 'Evidence'));
    await waitFor(() => !byText(app, '.di-sheet h2', 'Ask the data'));
    expect(app.querySelector('.di-sheet h2')?.textContent).not.toBe('Ask the data');
  });

  it('posts the answer to a room by its id, with no figure from the browser', async () => {
    const { sheet, repos } = await withAnswer();
    const sent: unknown[] = [];
    repos.rooms.post = (async (_room: string, message: unknown) => {
      sent.push(message);
    }) as never;
    await askIt(sheet, CARD.question);
    await click(byText(sheet, 'button', 'Post to a room'));
    await waitFor(() => !!byText(sheet, 'button', 'Post'));
    await click(byText(sheet, 'button', 'Post'));
    expect(sent).toEqual([{ answer: 'abcdef', evidence: [] }]);
  });

  it('offers the questions that do have an answer when there is none, and asks the one chosen', async () => {
    const { sheet, asked } = await withAnswer(async () => {
      throw new DataError('invalid', 'No figure answers that.', { current: { options: ['What is cash?'] } });
    });
    await askIt(sheet, 'Will it rain?');
    expect(sheet.textContent).toContain('No figure answers that.');
    await click(byText(sheet, 'button', 'What is cash?'));
    expect(asked).toEqual(['Will it rain?', 'What is cash?']);
  });

  it('keeps the newer answer when an older one arrives late', async () => {
    const waiting: ((a: AskAnswer) => void)[] = [];
    const { sheet } = await withAnswer(() => new Promise((done) => waiting.push(done)));
    const form = sheet.querySelector('input')!;
    await type(form, 'first');
    await enter(form);
    await type(form, 'second');
    await enter(form);
    await act(async () => waiting[1]({ ...CARD, value: 'newer' }));
    await act(async () => waiting[0]({ ...CARD, value: 'older' }));
    expect(sheet.querySelector('.di-answer')?.textContent).toContain('newer');
  });
});

describe('speaking', () => {
  type Rec = { processLocally?: boolean; lang: string; onresult: (e: unknown) => void; onend: () => void };
  function browser(available: string) {
    const made: Rec[] = [];
    class Recognition {
      static available = async () => available;
      constructor() {
        made.push(this as unknown as Rec);
      }
      start() {}
      stop() {}
      abort() {}
    }
    const said: string[] = [];
    vi.stubGlobal('SpeechRecognition', Recognition);
    vi.stubGlobal('SpeechSynthesisUtterance', class { constructor(public text: string) {} });
    vi.stubGlobal('speechSynthesis', { getVoices: () => [{ lang: 'en-GB', localService: true }], speak: (u: { text: string }) => said.push(u.text), cancel() {}, addEventListener() {}, removeEventListener() {} });
    return { made, said };
  }

  it('asks what was heard on the device and reads back only the spoken line', async () => {
    const { made, said } = browser('available');
    const { sheet, asked } = await withAnswer();
    await click(byText(sheet, 'button', 'Speak'));
    expect(made[0].processLocally).toBe(true);
    await act(async () => made[0].onresult({ results: [Object.assign([{ transcript: 'what is our collections rate' }], { isFinal: true })] }));
    await settle();
    expect(asked).toEqual(['what is our collections rate']);
    expect(said).toEqual([CARD.spoken]);
    expect(byText(sheet, 'button', 'Hear it')).toBeTruthy();
  });

  it('shows no microphone where the browser would send the voice away', async () => {
    browser('downloadable');
    const { sheet } = await withAnswer();
    await settle();
    expect(byText(sheet, 'button', 'Speak')).toBeUndefined();
  });

  it('never reads a line that holds a figure', async () => {
    const { said } = browser('available');
    const { sheet } = await withAnswer(async () => ({ ...CARD, spoken: 'It is 71 percent.' }));
    await askIt(sheet, CARD.question);
    await click(byText(sheet, 'button', 'Hear it'));
    expect(said).toEqual([]);
  });

  it('does not claim a voice it cannot keep on the device', async () => {
    browser('available');
    vi.stubGlobal('speechSynthesis', { getVoices: () => [{ lang: 'en-GB', localService: false }], speak() {}, cancel() {}, addEventListener() {}, removeEventListener() {} });
    const { sheet } = await withAnswer();
    await askIt(sheet, CARD.question);
    expect(byText(sheet, 'button', 'Hear it')).toBeUndefined();
  });
});

describe('search in the top bar', () => {
  const HITS: SearchHit[] = [
    { type: 'room', id: 'tt', title: 'Cash call on the tower' },
    { type: 'kpi', id: 'CASH_BALANCE', title: 'Cash', ask: 'What is cash?' },
  ];
  async function searching(hits: SearchHit[] = HITS) {
    const repos = createMockDataRepositories({ fresh: true, latency: 0, persona: 'cfo' });
    const searched: string[] = [];
    const asked: string[] = [];
    repos.ask.search = async (w) => {
      searched.push(w);
      return hits;
    };
    const ask = repos.ask.ask;
    repos.ask.ask = (q, c, o) => {
      asked.push(q);
      return ask(q, c, o);
    };
    const { app } = await mountDataApp('/data', 'cfo', repos);
    return { app, searched, asked };
  }

  it('lists what the words name under the box, and Enter still asks', async () => {
    const { app } = await searching();
    const input = await find(app, 'cash');
    expect([...app.querySelectorAll('[role="option"]')].map((o) => o.textContent)).toEqual(['Cash call on the towerRoom', 'CashFigure']);
    expect(input.getAttribute('aria-expanded')).toBe('true');
    await enter(input);
    await settle();
    expect(app.querySelector<HTMLInputElement>('.di-sheet input')?.value).toBe('cash');
    expect(app.querySelector('.di-hits')).toBeNull();
  });

  it('goes to a result by keyboard: arrows choose it, Enter opens it, and a figure is asked about', async () => {
    const { app } = await searching();
    const input = await find(app, 'cash');
    await press('ArrowDown', input);
    await press('ArrowDown', input);
    const chosen = app.querySelector('[role="option"][aria-selected="true"]');
    expect(chosen?.textContent).toBe('CashFigure');
    expect(input.getAttribute('aria-activedescendant')).toBe(chosen?.id);
    await press('ArrowDown', input);
    expect(app.querySelector('[role="option"][aria-selected="true"]')).toBeNull();
    await press('ArrowDown', input);
    await enter(input);
    await waitFor(() => /Datarooms/.test(app.querySelector('.di-crumb')?.textContent ?? ''));
    expect(app.querySelector('.di-crumb')?.textContent).toMatch(/Datarooms/);
  });

  it('closes on Escape and keeps the words', async () => {
    const { app } = await searching();
    const input = await find(app, 'cash');
    await press('Escape', input);
    expect(app.querySelector('.di-hits')).toBeNull();
    expect(input.value).toBe('cash');
  });

  it('says only that nothing has that name, never that something is hidden', async () => {
    const { app } = await searching([]);
    await find(app, 'payroll');
    const text = app.querySelector('.di-hits')?.textContent ?? '';
    expect(text).toContain('Nothing by that name');
    expect(text).not.toMatch(/hidden|access|\d/);
  });

  it('opens from a button of its own where the box does not fit', async () => {
    const { app } = await searching();
    await click(app.querySelector('.di-search-open'));
    const input = app.querySelector<HTMLInputElement>('.di-sheet .di-search input')!;
    expect(input).toBeTruthy();
    await type(input, 'cash');
    await waitFor(() => !!app.querySelector('.di-sheet .di-hits'));
    await click(app.querySelectorAll('.di-sheet [role="option"]')[1]);
    await settle();
    expect(byText(app, '.di-sheet h2', 'Ask the data')).toBeTruthy();
    expect(app.querySelector<HTMLInputElement>('.di-sheet input')?.value).toBe('What is cash?');
  });
});

describe('the sample ask', () => {
  it('finds only what the person may open', async () => {
    const everyone = createMockDataRepositories({ fresh: true, latency: 0, persona: 'cfo' });
    const few = createMockDataRepositories({ fresh: true, latency: 0, persona: 'emp' });
    const kpis = (hits: SearchHit[]) => hits.filter((h) => h.type === 'kpi').length;
    expect(kpis(await everyone.ask.search('collections'))).toBeGreaterThan(0);
    expect(kpis(await few.ask.search('collections'))).toBe(0);
  });

  it('gives every answer a spoken line with no figure in it', async () => {
    const { ask } = createMockDataRepositories({ fresh: true, latency: 0, persona: 'cfo' });
    for (const q of await ask.suggestions()) expect((await ask.ask(q)).spoken).toMatch(/^[^\d]+$/);
  });
});

describe('the Ask page', () => {
  const page = async (answer: (q: string) => Promise<AskAnswer>, model = false, at = '/data/ask') => {
    const repos = createMockDataRepositories({ fresh: true, latency: 0, persona: 'cfo' });
    const asked: { q: string; filters?: unknown }[] = [];
    repos.ask.model = async () => model;
    repos.ask.ask = async (q, context) => {
      asked.push({ q, filters: context?.filters });
      return answer(q);
    };
    const { app } = await mountDataApp(at, 'cfo', repos);
    await waitFor(() => !!app.querySelector('.di-ask-page input'));
    return { asked, main: app.querySelector('.di-ask-page') as HTMLElement };
  };

  it('answers with no model set up, says which questions need one, and keeps the answers before', async () => {
    const { main } = await page(async (q) => ({ ...CARD, id: q, question: q }));
    await waitFor(() => !!main.textContent?.includes('need a model'));
    expect(main.querySelector<HTMLInputElement>('input')!.disabled).toBe(false);
    await askIt(main, 'What is cash?');
    expect(main.querySelector('.di-answer')?.textContent).toContain('71.5%');
    expect(main.textContent).not.toContain('Asked before');
    await askIt(main, 'What is revenue?');
    expect(main.querySelector('[aria-label="Asked before on this page"]')?.textContent).toContain('What is cash?');
  });

  it('keeps an answer on the page when the next question has none', async () => {
    const { main } = await page(async (q) => {
      if (q.includes('rain')) throw new DataError('invalid', 'No figure answers that.');
      return CARD;
    });
    await askIt(main, CARD.question);
    await askIt(main, 'Will it rain?');
    expect(main.textContent).toContain('No figure answers that.');
    expect(main.querySelector('[aria-label="Asked before on this page"]')?.textContent).toContain('71.5%');
  });

  it('fills the box from the address, with the page filters, and asks only when told to', async () => {
    const { main, asked } = await page(async () => CARD, true, '/data/ask?question=What+is+cash%3F&project=TRT&period=last_month');
    expect(main.querySelector('input')!.value).toBe('What is cash?');
    expect(asked).toEqual([]);
    expect(main.textContent).not.toContain('need a model');
    await click(byText(main, 'button', 'Ask'));
    await settle();
    expect(asked).toEqual([{ q: 'What is cash?', filters: { project: 'TRT', period: 'last_month' } }]);
  });
});
