/**
 * The one place the app talks HTTP. Repositories use `authorizedFetch` rather than `fetch`, so the origin, the bearer
 * token and the renewal are decided once.
 *
 * - The access token is sent as `Authorization: Bearer`.
 * - A 401 renews the session once and sends the call again; a second 401, or a refused renewal, ends the session
 *   (the shell then shows sign-in) and the 401 is returned to the caller.
 * - The response is returned as it came, never read or cloned here, so a streamed body (an Ask answer, job progress)
 *   arrives piece by piece. A stream cannot use `EventSource` because the token must be sent: read it with `streamLines`.
 */
import { env } from '../config/env';
import { endSession, renewSession } from '../session/session';
import { getToken } from '../session/token';

function authHeader(): Record<string, string> {
  const token = getToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

function headersOf(init?: HeadersInit): Record<string, string> {
  if (!init) return {};
  if (init instanceof Headers) return Object.fromEntries(init.entries());
  if (Array.isArray(init)) return Object.fromEntries(init);
  return { ...init };
}

export async function authorizedFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const go = (): Promise<Response> =>
    fetch(`${env.apiBaseUrl}${path}`, {
      ...(env.apiBaseUrl ? { credentials: 'include' as RequestCredentials } : {}),
      ...init,
      headers: { ...headersOf(init.headers), ...authHeader() },
    });
  const used = getToken();
  const response = await go();
  if (response.status !== 401) return response;
  if (!(await renewSession(used))) return response;
  const again = await go();
  if (again.status === 401) endSession();
  return again;
}

/**
 * The lines of a streamed body as they arrive (newline-delimited JSON, or server-sent `data:` lines with the prefix
 * removed). Stops when the body ends or `signal` aborts. Blank lines are skipped.
 */
export async function* streamLines(response: Response, signal?: AbortSignal): AsyncGenerator<string> {
  if (!response.body) return;
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  const onAbort = () => void reader.cancel().catch(() => undefined);
  signal?.addEventListener('abort', onAbort);
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let at = buffer.indexOf('\n');
      while (at >= 0) {
        const line = buffer.slice(0, at).replace(/\r$/, '');
        buffer = buffer.slice(at + 1);
        const text = line.startsWith('data:') ? line.slice(5).trim() : line;
        if (text) yield text;
        at = buffer.indexOf('\n');
      }
    }
    buffer += decoder.decode();
    const rest = (buffer.startsWith('data:') ? buffer.slice(5) : buffer).trim();
    if (rest) yield rest;
  } finally {
    signal?.removeEventListener('abort', onAbort);
    reader.releaseLock();
  }
}
