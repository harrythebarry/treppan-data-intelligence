import { authorizedFetch, streamLines } from '../../../shared/api/client';
import type { AskRepository } from '../ask.repository';
import { DataError, isDataErrorCode } from '../errors';
import type { AskAnswer, PersonaId, SearchHit } from '../types';
import { DATA_BASE, ENGINE_BASE, seg, toDataError, type DataHttp } from './request';

type Line =
  | { type: 'stage'; stage: string; id?: string }
  | { type: 'partial'; words: string[] }
  | { type: 'wait' }
  | { type: 'working'; id: string }
  | { type: 'answer'; answer: AskAnswer }
  | { type: 'error'; code: string; detail?: string; current?: unknown };

const LATER = 2_000;
const AGAIN = 60;

const pause = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((done, stop) => {
    const t = setTimeout(done, ms);
    signal?.addEventListener('abort', () => (clearTimeout(t), stop(stopped())), { once: true });
  });
const stopped = () => new DataError('network', 'The question was stopped.');

/**
 * Ask and search. `POST /ask` is read as a stream, one JSON object a line, so an answer that needs the planner shows its
 * progress; when the stream ends early the finished answer is read by its id.
 */
export function createHttpAskRepository(http: DataHttp, opts: { preview: () => PersonaId | null; fetcher?: typeof authorizedFetch }): AskRepository {
  const fetcher = opts.fetcher ?? authorizedFetch;

  /** The finished answer of a question that is still being worked out. */
  async function later(id: string, signal?: AbortSignal): Promise<AskAnswer> {
    for (let i = 0; i < AGAIN; i += 1) {
      await pause(LATER, signal);
      const a = await http.call<AskAnswer & { status?: string }>('GET', `${DATA_BASE}/ask/answers/${seg(id)}`);
      if (a.status !== 'working') return a;
    }
    throw new DataError('data_unavailable', 'This is taking too long. Ask again in a minute.');
  }

  return {
    async ask(question, context, options = {}) {
      const { signal, onProgress } = options;
      const headers: Record<string, string> = {
        Accept: 'application/x-ndjson, application/problem+json',
        'Content-Type': 'application/json',
        'Idempotency-Key': globalThis.crypto?.randomUUID?.() ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`,
      };
      const preview = opts.preview();
      if (preview) headers['X-Data-Preview-As'] = preview;
      let response: Response;
      try {
        response = await fetcher(`${DATA_BASE}/ask`, { method: 'POST', headers, body: JSON.stringify({ question, ...(context ? { context } : {}) }), signal });
      } catch (cause) {
        throw signal?.aborted ? stopped() : new DataError('network', undefined, { status: 0, current: cause });
      }
      if (!response.ok) throw await toDataError(response);
      if ((response.headers.get('content-type') ?? '').includes('application/json')) {
        const a = (await response.json()) as AskAnswer & { status?: string; id: string };
        return a.status === 'working' ? later(a.id, signal) : a;
      }
      let id = '';
      try {
        for await (const text of streamLines(response, signal)) {
          const line = JSON.parse(text) as Line;
          if (line.type === 'answer') return line.answer;
          if (line.type === 'error') throw new DataError(isDataErrorCode(line.code) ? line.code : 'invalid', line.detail, { current: line.current });
          if (line.type === 'stage') {
            id = line.id ?? id;
            onProgress?.({ stage: line.stage });
          } else if (line.type === 'partial') onProgress?.({ words: line.words });
          else if (line.type === 'working') id = line.id;
        }
      } catch (e) {
        if (signal?.aborted) throw stopped();
        if (e instanceof DataError || !id) throw e instanceof DataError ? e : new DataError('network', undefined, { status: 0, current: e });
      }
      if (signal?.aborted) throw stopped();
      if (!id) throw new DataError('network');
      return later(id, signal);
    },
    model: async () => !!(await http.call<{ ai?: { chat_configured?: boolean } }>('GET', `${ENGINE_BASE}/data/status`)).ai?.chat_configured,
    suggestions: async (context = {}) =>
      (await http.call<{ items: string[] }>('GET', `${DATA_BASE}/ask/suggestions`, { query: { board: context.board, widget: context.widget, room: context.room, case: context.case } })).items,
    search: async (words) => (await http.call<{ items: SearchHit[] }>('GET', `${DATA_BASE}/search`, { query: { q: words } })).items,
  };
}
