/**
 * The Data repositories' one way to the API, over `shared/api/client.ts` (`authorizedFetch`: the bearer token, renewed
 * once on a 401). It adds what section 5.1 of the architecture asks of every call:
 * - `Idempotency-Key` on every write, `If-Match: <version>` on updates and deletes;
 * - `X-Data-Preview-As` while previewing a persona (honoured by the server for data administrators and the CFO only);
 * - `application/problem+json` errors mapped to `DataError` by their `code` (or the status when there is none).
 *
 */
import { authorizedFetch } from '../../../shared/api/client';
import { codeForStatus, DataError, isDataErrorCode } from '../errors';
import type { Paged, PersonaId } from '../types';

/** The product API: every Data Intelligence object (decision D2), forwarded by Brain to the engine. */
export const DATA_BASE = '/brain/data/v1';
/** The engine API (finance views, studio, loads, connectors): for the finance screens that arrive next. */
export const ENGINE_BASE = '/brain/data/engine/v1';

type Method = 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';

export interface RequestOptions {
  body?: unknown;
  /** Sent as `If-Match`. */
  version?: number;
  query?: Record<string, string | number | boolean | undefined | null>;
}

export interface DataHttp {
  call<T>(method: Method, path: string, opts?: RequestOptions): Promise<T>;
  /** Follows `next` cursors until the list ends (at most `maxPages`). */
  all<T>(path: string, query?: RequestOptions['query'], maxPages?: number): Promise<T[]>;
}

const enc = encodeURIComponent;
/** A path segment from an id: ids only in addresses, always encoded. */
export const seg = (id: string): string => enc(id);

function idempotencyKey(): string {
  const c = globalThis.crypto as Crypto | undefined;
  if (c?.randomUUID) return c.randomUUID();
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
}

function withQuery(path: string, query?: RequestOptions['query']): string {
  if (!query) return path;
  const q = Object.entries(query)
    .filter(([, v]) => v !== undefined && v !== null && v !== '')
    .map(([k, v]) => `${enc(k)}=${enc(String(v))}`)
    .join('&');
  return q ? `${path}${path.includes('?') ? '&' : '?'}${q}` : path;
}

/** A problem+json body, as far as the UI reads it. */
type Problem = { code?: unknown; detail?: unknown; title?: unknown; current?: unknown };

export async function toDataError(response: Response): Promise<DataError> {
  let problem: Problem = {};
  try {
    problem = (await response.json()) as Problem;
  } catch {
    /* no body, or not JSON */
  }
  const code = isDataErrorCode(problem.code) ? problem.code : codeForStatus(response.status);
  const message = typeof problem.detail === 'string' ? problem.detail : typeof problem.title === 'string' ? problem.title : undefined;
  return new DataError(code, message, { status: response.status, current: problem.current });
}

export function createDataHttp(opts: { preview: () => PersonaId | null; changed: () => void; fetcher?: typeof authorizedFetch }): DataHttp {
  const fetcher = opts.fetcher ?? authorizedFetch;

  async function call<T>(method: Method, path: string, o: RequestOptions = {}): Promise<T> {
    const headers: Record<string, string> = { Accept: 'application/json, application/problem+json' };
    if (o.body !== undefined) headers['Content-Type'] = 'application/json';
    if (method !== 'GET') headers['Idempotency-Key'] = idempotencyKey();
    if (o.version !== undefined) headers['If-Match'] = String(o.version);
    const preview = opts.preview();
    if (preview) headers['X-Data-Preview-As'] = preview;
    let response: Response;
    try {
      response = await fetcher(withQuery(path, o.query), { method, headers, ...(o.body !== undefined ? { body: JSON.stringify(o.body) } : {}) });
    } catch (cause) {
      throw new DataError('network', undefined, { status: 0, current: cause });
    }
    if (!response.ok) throw await toDataError(response);
    if (method !== 'GET') opts.changed();
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  }

  async function all<T>(path: string, query?: RequestOptions['query'], maxPages = 20): Promise<T[]> {
    const out: T[] = [];
    let cursor: string | undefined;
    for (let i = 0; i < maxPages; i += 1) {
      const page = await call<Paged<T>>('GET', path, { query: { ...query, cursor, limit: 100 } });
      out.push(...page.items);
      if (!page.next) break;
      cursor = page.next;
    }
    return out;
  }

  return { call, all };
}
