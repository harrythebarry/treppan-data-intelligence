import type { AskRepository } from '../ask.repository';
import { DataError } from '../errors';
import * as S from './seed';
import type { MockStore } from './store';

/** Ask: matches the question to the sample's answer cards; refuses one resting on figures outside access. */
export function createMockAskRepository(store: MockStore): AskRepository {
  return {
    ask: (question, context) =>
      store.read(() => {
        const q = question.toLowerCase().trim();
        if (!q) throw new DataError('invalid', 'Ask a question.');
        const byContext = context?.widget ? S.ANSWERS.find((a) => a.widget === context.widget) : undefined;
        const a = S.ANSWERS.find((x) => x.keys.some((k) => q.includes(k))) ?? byContext ?? S.ANSWERS[0];
        if (!store.sees(a.kpi)) throw new DataError('out_of_scope', 'The answer rests on figures outside your data access.');
        const { keys: _k, question: _q, ...card } = a;
        store.audit('ask.answered', { type: 'answer', id: a.widget }, { after: { route: a.route } });
        return { ...card, question };
      }),
    suggestions: () => store.read(() => S.ANSWERS.filter((a) => store.sees(a.kpi)).map((a) => a.question)),
  };
}
