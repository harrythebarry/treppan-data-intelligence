import type { AskAnswer, AskContext, AskProgress, SearchHit } from './types';

export interface AskOptions {
  /** Stops waiting for the answer. */
  signal?: AbortSignal;
  /** What there is so far, while an answer takes time. */
  onProgress?: (progress: AskProgress) => void;
}

/**
 * Ask the data: one answer card everywhere, labelled Certified, Composed or Exploratory, asked with the page's
 * context. Route: `POST /ask` (streamed by the server; the repository answers the finished card).
 * Figures in the answer are computed by code; the model only writes the words. A question that gets no answer throws a
 * `DataError` whose `current.options` are questions that do.
 */
export interface AskRepository {
  ask(question: string, context?: AskContext, options?: AskOptions): Promise<AskAnswer>;
  /** Whether a language model may answer what code cannot. Without one, a question about one figure still gets its answer. */
  model(): Promise<boolean>;
  /** Questions to try here. */
  suggestions(context?: AskContext): Promise<string[]>;
  /** Boards, signals, lenses, rooms, cases and KPIs by name: only what this person may open. */
  search(words: string): Promise<SearchHit[]>;
}
