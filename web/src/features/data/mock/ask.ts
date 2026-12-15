import type { AskRepository } from '../ask.repository';
import { DataError } from '../errors';
import type { SearchHit } from '../types';
import { createMockBoardsRepository } from './boards';
import { createMockEvidenceRepository } from './evidence';
import { createMockFiguresRepository } from './figures';
import { createMockLensRepository } from './lens';
import { createMockRoomsRepository } from './rooms';
import * as S from './seed';
import type { MockStore } from './store';

const plain = (words: string) => words.normalize('NFKD').replace(/[^\p{L}\p{N} ]+/gu, ' ').toLowerCase().replace(/\s+/g, ' ').trim();
const HOW = { certified: 'Certified by finance.', composed: 'Composed from catalogue measures.', exploratory: 'Exploratory, so check it first.' };
/** A list this person has no right to is empty: search says nothing of it. */
const mine = <T>(list: Promise<T[]>): Promise<T[]> => list.catch(() => []);

/** Ask: matches the question to the sample's answer cards; refuses one resting on figures outside access. */
export function createMockAskRepository(store: MockStore): AskRepository {
  const boards = createMockBoardsRepository(store);
  const lens = createMockLensRepository(store);
  const rooms = createMockRoomsRepository(store);
  const evidence = createMockEvidenceRepository(store);
  const figures = createMockFiguresRepository(store);
  return {
    ask: (question, context) =>
      store.read(() => {
        const q = question.toLowerCase().trim();
        if (!q) throw new DataError('invalid', 'Ask a question.');
        const byContext = context?.widget ? S.ANSWERS.find((a) => a.widget === context.widget) : undefined;
        const a = S.ANSWERS.find((x) => x.keys.some((k) => q.includes(k))) ?? byContext ?? S.ANSWERS[0];
        if (!store.sees(a.kpi)) throw new DataError('out_of_scope', 'The answer rests on figures outside your data access.', { current: { options: S.ANSWERS.filter((x) => store.sees(x.kpi)).map((x) => x.question) } });
        const { keys: _k, question: _q, ...card } = a;
        store.audit('ask.answered', { type: 'answer', id: a.widget }, { after: { route: a.route } });
        return { ...card, question, spoken: `${card.title.split(',')[0]} is on the card. ${HOW[card.route]}` };
      }),
    model: () => store.read(() => true),
    suggestions: () => store.read(() => S.ANSWERS.filter((a) => store.sees(a.kpi)).map((a) => a.question)),
    search: async (words) => {
      const wanted = plain(words);
      if (wanted.length < 2) return [];
      const [b, s, l, r, c, k] = await Promise.all([mine(boards.list()), mine(lens.signals()), mine(lens.lenses()), mine(rooms.list()), mine(evidence.cases('all')), mine(figures.kpis())]);
      const all: SearchHit[] = [
        ...k.filter((x) => store.sees(x.id)).map((x) => ({ type: 'kpi' as const, id: x.id, title: x.label, ask: `What is ${x.label.toLowerCase()}?` })),
        ...b.map((x) => ({ type: 'board' as const, id: x.id, title: x.title })),
        ...s.map((x) => ({ type: 'signal' as const, id: x.id, title: x.headline })),
        ...l.map((x) => ({ type: 'lens' as const, id: x.id, title: x.name })),
        ...r.map((x) => ({ type: 'room' as const, id: x.id, title: x.title })),
        ...c.map((x) => ({ type: 'case' as const, id: x.id, title: x.subject })),
      ];
      return all.filter((h) => ` ${plain(h.title)}`.includes(` ${wanted}`)).slice(0, 12);
    },
  };
}
