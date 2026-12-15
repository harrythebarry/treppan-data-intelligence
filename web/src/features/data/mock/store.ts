/**
 * The mocks' in-memory store: one per app session, seeded from `seed.ts`.
 *
 * It behaves like the planned server where the UI can tell the difference:
 * - reads answer as the previewed persona would see them (figures cut by `../access.ts`);
 * - every create, update, delete and restore writes an audit event;
 * - deletes are soft (30 days), records refuse deletion, updates check `version`;
 * - each call waits 120-250 ms, so loading states are real.
 */
import { sees as accessSees } from '../access';
import { DataError } from '../errors';
import type { AuditEvent, Deleted, DeletableType, Id, Iso, Kpi, Lifecycle, MyAccess, PersonaId, RoomNotice, SoftDeleted } from '../types';
import * as S from './seed';

export interface MockOptions {
  /** Simulated latency in ms, `[min, max]`; 0 for none (tests). Default 120-250. */
  latency?: [number, number] | 0;
  /** The clock; default `Date.now`. */
  now?: () => number;
  /** Who reads first; default the CFO. */
  persona?: PersonaId;
}

const DAY = 86_400_000;
export const RESTORE_DAYS = 30;

type DeletedEntry = { entry: Deleted; restore: () => void };

const clone = <T>(x: T): T => structuredClone(x);

export class MockStore {
  boards = clone(S.BOARDS);
  templates = clone(S.TEMPLATES);
  lenses = clone(S.LENSES);
  signals = clone(S.SIGNALS);
  alerts = clone(S.ALERTS);
  watches = clone(S.WATCHES);
  subscriptions = clone(S.SUBSCRIPTIONS);
  rooms = clone(S.ROOMS);
  messages = clone(S.MESSAGES);
  cases = clone(S.CASES);
  descriptions = clone(S.EVIDENCE_DESCRIPTIONS);
  playbooks = clone(S.PLAYBOOKS);
  tasks = clone(S.TASKS);
  roles = clone(S.ROLES);
  /** Board id → the people who follow it (Databoards: following is per person). */
  boardFollows: Record<Id, Id[]> = clone(S.BOARD_FOLLOWS);
  auditLog: AuditEvent[] = [];
  deletedItems: DeletedEntry[] = [];
  /** Datarooms: notices to members (written by `rooms.ts`, read by the daily bundle) and who has read which room. */
  roomNotices: RoomNotice[] = [];
  roomReads: Record<string, Iso> = {};

  viewer: PersonaId;
  private seq = 100;
  private readonly listeners = new Set<() => void>();
  private readonly latency: [number, number] | 0;
  readonly now: () => number;

  constructor(opts: MockOptions = {}) {
    this.latency = opts.latency ?? [120, 250];
    this.now = opts.now ?? (() => Date.now());
    this.viewer = opts.persona ?? 'cfo';
    S.ACCESS_LOG.forEach((l, i) =>
      this.auditLog.push({ id: `a-seed-${i}`, at: l.at, actor: 'rania', action: 'access.changed', object: { type: 'role', id: l.role }, after: l.text, reason: l.reason, scope: 'group' }),
    );
  }

  /* ---------------------------------------------------------------- identity */

  get persona() {
    return S.personaOf(this.viewer);
  }
  /** The person reading: their id. */
  get me(): Id {
    return this.persona.person;
  }
  access(): MyAccess {
    const p = this.persona;
    const role = this.roles.find((r) => r.id === p.role);
    if (!role) throw new DataError('forbidden');
    return {
      persona: p.id,
      person: clone(S.PEOPLE.find((x) => x.id === p.person) as MyAccess['person']),
      role: clone(role),
      tracked: this.tasks.map(({ id, kpi, slice, owner, raiser, watchers }) => ({ id, kpi, slice, owner, raiser, watchers: [...watchers] })),
    };
  }
  kpi(id: Id): Kpi {
    const k = S.KPI_SEED.find((x) => x.id === id);
    if (!k) throw new DataError('not_found');
    const { value: _v, prev: _p, trend: _t, ...def } = k;
    return def;
  }
  /** Whether the reader sees a KPI on a slice ("Group" when not given): the access rules, as the server applies them. */
  sees(kpi: Id, slice = 'Group'): boolean {
    return accessSees(this.access(), this.kpi(kpi), slice);
  }
  assertSees(kpi: Id, slice = 'Group'): void {
    if (!this.sees(kpi, slice)) throw new DataError('out_of_scope');
  }
  /** A KPI's value on a slice (the group's when the sample has no figure for that slice). No access check. */
  figureValue(kpi: Id, slice = 'Group'): number {
    const s = S.SLICE_FIGURES.find((f) => f.kpi === kpi && f.slice === slice);
    return s ? s.value : (S.KPI_SEED.find((k) => k.id === kpi)?.value ?? Number.NaN);
  }

  /** Whether a person (the reader by default) follows a board. */
  follows(boardId: Id, person: Id = this.me): boolean {
    return (this.boardFollows[boardId] ?? []).includes(person);
  }

  /* ---------------------------------------------------------------- time and ids */

  iso(offsetMs = 0): string {
    return new Date(this.now() + offsetMs).toISOString();
  }
  nextId(prefix: string): Id {
    this.seq += 1;
    return `${prefix}-${this.seq}`;
  }
  newLife(): Lifecycle {
    const at = this.iso();
    return { createdBy: this.me, createdAt: at, updatedAt: at, version: 1 };
  }

  /* ---------------------------------------------------------------- calls */

  /** Every repository call: waits like a network call, then answers a copy (so screens cannot change the store). */
  async read<T>(fn: () => T): Promise<T> {
    await this.wait();
    return clone(fn());
  }
  /** A write: as `read`, then tells listeners. */
  async write<T>(fn: () => T): Promise<T> {
    await this.wait();
    const out = clone(fn());
    this.changed();
    return out;
  }
  private wait(): Promise<void> {
    if (!this.latency) return Promise.resolve();
    const [lo, hi] = this.latency;
    return new Promise((r) => setTimeout(r, lo + Math.random() * (hi - lo)));
  }

  onChange(listener: () => void): () => void {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  }
  changed(): void {
    this.listeners.forEach((l) => l());
  }

  /* ---------------------------------------------------------------- lifecycle helpers */

  /** Throws `version_conflict` with the current object when the caller's version is stale. */
  checkVersion<T extends Lifecycle>(obj: T, version: number): void {
    if (obj.version !== version) throw new DataError('version_conflict', undefined, { current: clone(obj) });
  }
  /** Bumps the version and the update time. */
  touch<T extends Lifecycle>(obj: T): T {
    obj.version += 1;
    obj.updatedAt = this.iso();
    return obj;
  }

  audit(action: string, object: { type: string; id: Id }, extra: { before?: unknown; after?: unknown; reason?: string } = {}): void {
    this.auditLog.unshift({ id: this.nextId('a'), at: this.iso(), actor: this.me, action, object, scope: this.access().role.scope, load: S.LOAD.id, ...clone(extra) });
  }

  /** Records a soft delete: it shows in Recently deleted until restored or 30 days pass. */
  softDelete(type: DeletableType, id: Id, name: string, restore: () => void, parent?: Id): SoftDeleted {
    const deletedAt = this.iso();
    const restoreUntil = this.iso(RESTORE_DAYS * DAY);
    this.deletedItems = this.deletedItems.filter((d) => !(d.entry.type === type && d.entry.id === id));
    this.deletedItems.unshift({ entry: { type, id, name, deletedBy: this.me, deletedAt, restoreUntil, ...(parent ? { parent } : {}) }, restore });
    this.audit(`${type}.deleted`, { type, id }, { before: name });
    return { type, id, restoreUntil };
  }

  /** Restores a soft-deleted item; `not_found` when it was never deleted or its 30 days have passed. */
  restoreItem(type: DeletableType, id: Id): void {
    const i = this.deletedItems.findIndex((d) => d.entry.type === type && d.entry.id === id);
    if (i < 0) throw new DataError('not_found');
    const [d] = this.deletedItems.splice(i, 1);
    if (Date.parse(d.entry.restoreUntil) < this.now()) throw new DataError('not_found');
    d.restore();
    this.audit(`${type}.restored`, { type, id }, { after: d.entry.name });
  }

  listDeleted(): Deleted[] {
    const now = this.now();
    return this.deletedItems.filter((d) => Date.parse(d.entry.restoreUntil) >= now).map((d) => d.entry);
  }
}

let sessionStore: MockStore | null = null;

/** The one store of this app session (a reload starts again from the seed). */
export function getSessionStore(opts?: MockOptions): MockStore {
  if (!sessionStore) sessionStore = new MockStore(opts);
  return sessionStore;
}

/** Tests only: forget the session store. */
export function resetSessionStore(): void {
  sessionStore = null;
}

/** Finds a live (not deleted) object or throws `not_found`. */
export function live<T extends { deletedAt?: string }>(list: T[], pred: (x: T) => boolean): T {
  const x = list.find((y) => pred(y) && !y.deletedAt);
  if (!x) throw new DataError('not_found');
  return x;
}
