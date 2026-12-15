import type { HomeRepository } from '../home.repository';
import type { DailyItem, HomeSummary, Id, NeedsYouItem } from '../types';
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

export { createHttpAskRepository } from './ask';
