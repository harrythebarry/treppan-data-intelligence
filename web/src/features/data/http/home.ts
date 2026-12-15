import type { AskRepository } from '../ask.repository';
import type { HomeRepository } from '../home.repository';
import type { AskAnswer, DailyItem, HomeSummary, Id, NeedsYouItem } from '../types';
import { DATA_BASE, type DataHttp } from './request';

/** Home: four reads (architecture 7, "Performance"). */
export function createHttpHomeRepository(http: DataHttp): HomeRepository {
  return {
    summary: () => http.call<HomeSummary>('GET', `${DATA_BASE}/home/summary`),
    followed: () => http.call<Id[]>('GET', `${DATA_BASE}/home/followed`),
    needsYou: () => http.call<NeedsYouItem[]>('GET', `${DATA_BASE}/home/needs-you`),
    daily: () => http.call<DailyItem[]>('GET', `${DATA_BASE}/home/daily`),
  };
}

/** Ask: `POST /ask` (streamed by the server; this reads the finished card). */
export function createHttpAskRepository(http: DataHttp): AskRepository {
  return {
    ask: (question, context) => http.call<AskAnswer>('POST', `${DATA_BASE}/ask`, { body: { question, context } }),
    suggestions: () => http.call<string[]>('GET', `${DATA_BASE}/ask/suggestions`),
  };
}
