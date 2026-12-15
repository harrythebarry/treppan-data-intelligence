import type { AskAnswer, AskContext } from './types';

/**
 * Ask the data: one answer card everywhere, labelled Certified, Composed or Exploratory, asked with the page's
 * context. Route: `POST /ask` (streamed on the server; the repository answers the finished card).
 * Figures in the answer are computed by code; the model only writes the words.
 */
export interface AskRepository {
  ask(question: string, context?: AskContext): Promise<AskAnswer>;
  /** Questions to try. */
  suggestions(): Promise<string[]>;
}
