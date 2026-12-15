/**
 * Typed domain errors. The API answers `application/problem+json` with a `code` (architecture, section 5.1); both
 * repository implementations throw `DataError` with that code, so a screen maps one set of codes to messages.
 */

export const DATA_ERROR_CODES = [
  /** The figure or object is outside the caller's data access (403). */
  'out_of_scope',
  /** The change needs a reason (access changes, dismissing a signal, accepting anyway). */
  'needs_reason',
  /** A room with a proposed or recorded decision cannot be deleted. */
  'has_decision',
  /** A board keeps at least one page. */
  'last_page',
  /** A record (closed room, decided case, recorded decision, audit entry) is never deleted. */
  'is_record',
  /** Someone else changed it first: `current` holds the object as it is now (409). */
  'version_conflict',
  /** Only the owner (or the author) may do this. */
  'not_owner',
  /** A title carries a figure; titles carry names and directions only. */
  'figure_in_title',
  /** A task raised from a figure needs a target. */
  'needs_target',
  /** A decision needs evidence attached. */
  'needs_evidence',
  /** The thing was deleted and its 30 days have passed, or never existed (404). */
  'not_found',
  /** The person's role has no right to this (403 without a scope reason). */
  'forbidden',
  /** The session is gone (401): sign in again. */
  'unauthenticated',
  /** The data engine is down (503). Shown on the widget only. */
  'data_unavailable',
  /** The input failed validation (400/422). */
  'invalid',
  /** The request never came back. */
  'network',
] as const;

export type DataErrorCode = (typeof DATA_ERROR_CODES)[number];

export class DataError extends Error {
  readonly code: DataErrorCode;
  readonly status: number;
  /** On `version_conflict`, the object as it is now. */
  readonly current?: unknown;

  constructor(code: DataErrorCode, message?: string, opts: { status?: number; current?: unknown } = {}) {
    super(message ?? MESSAGES[code]);
    this.name = 'DataError';
    this.code = code;
    this.status = opts.status ?? STATUS[code];
    this.current = opts.current;
  }
}

export function isDataError(e: unknown, code?: DataErrorCode): e is DataError {
  return e instanceof DataError && (code === undefined || e.code === code);
}

const STATUS: Record<DataErrorCode, number> = {
  out_of_scope: 403,
  needs_reason: 422,
  has_decision: 409,
  last_page: 409,
  is_record: 409,
  version_conflict: 409,
  not_owner: 403,
  figure_in_title: 422,
  needs_target: 422,
  needs_evidence: 422,
  not_found: 404,
  forbidden: 403,
  unauthenticated: 401,
  data_unavailable: 503,
  invalid: 422,
  network: 0,
};

/** What a person is told, per code. Plain sentences; never a figure. */
const MESSAGES: Record<DataErrorCode, string> = {
  out_of_scope: 'This is outside your data access.',
  needs_reason: 'Say why: this change needs a reason.',
  has_decision: 'A decision is proposed here. Withdraw it first.',
  last_page: 'A board keeps at least one page.',
  is_record: 'This is a record and is kept. It can be archived, not deleted.',
  version_conflict: 'Someone changed this while you were working. Reload and reapply your change.',
  not_owner: 'Only its owner can do this.',
  figure_in_title: 'A title names people and directions, never a figure.',
  needs_target: 'Set a target: a task raised from a figure closes when the figure reaches it.',
  needs_evidence: 'Attach evidence first.',
  not_found: 'It is no longer here. It may have been deleted.',
  forbidden: 'Your role does not allow this.',
  unauthenticated: 'Your session has ended. Sign in again.',
  data_unavailable: 'Data unavailable. The data engine did not answer; Brain is unaffected.',
  invalid: 'Something in the form is not valid.',
  network: 'Could not reach the server. Check the connection and try again.',
};

/** The message for any error a repository threw. */
export function describeError(e: unknown): string {
  if (e instanceof DataError) return e.message;
  if (e instanceof Error) return e.message;
  return 'Something went wrong.';
}

/** The code an HTTP status means when the server sent none. */
export function codeForStatus(status: number): DataErrorCode {
  if (status === 401) return 'unauthenticated';
  if (status === 403) return 'forbidden';
  if (status === 404) return 'not_found';
  if (status === 409) return 'version_conflict';
  if (status === 503) return 'data_unavailable';
  if (status === 0) return 'network';
  return 'invalid';
}

export function isDataErrorCode(v: unknown): v is DataErrorCode {
  return typeof v === 'string' && (DATA_ERROR_CODES as readonly string[]).includes(v);
}
