import type { DailyItem, HomeSummary, Id, NeedsYouItem } from './types';

/**
 * Home (Today): at most four requests (architecture, section 7): the summary, the followed figures, what needs the
 * person, and the daily bundle (at most five items).
 */
export interface HomeRepository {
  summary(): Promise<HomeSummary>;
  /** Widget ids the person follows, in order, already cut to what they see. */
  followed(): Promise<Id[]>;
  needsYou(): Promise<NeedsYouItem[]>;
  /** At most five. */
  daily(): Promise<DailyItem[]>;
}
