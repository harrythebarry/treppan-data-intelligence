import { authorizedFetch, streamLines } from '../../../shared/api/client';
import type { RoomsRepository } from '../rooms.repository';
import type { DecisionTaskInput, EvidenceRef, FilingOptions, Id, Message, Room, RoomPreRead, RoomTask, SoftDeleted } from '../types';
import { DATA_BASE, seg, toDataError, type DataHttp } from './request';

/** What a room's live feed says: how far the room has come, never what changed. */
export type RoomEvent = { name: 'open' | 'change'; seq: number } | { name: 'end'; reason: 'removed' | 'access' | 'deleted' | 'unavailable' | 'time' };

export interface MeetingInput {
  series: Id;
  meetsAt: string;
  everyDays?: number;
}

/**
 * What the engine adds to `RoomsRepository`: the live feed, tasks that a decision raises, an answer card posted by its
 * id, leaving a room, and rooms on a meeting series with a pre-read. The mocks do not have these, so a screen asks
 * `extendedRooms(repo)` and offers them only when it answers.
 */
export interface RoomsExtended extends RoomsRepository {
  /** The room's events until `signal` aborts, the stream drops or the server ends it. */
  events(id: Id, signal: AbortSignal): AsyncGenerator<RoomEvent>;
  proposeDecision(roomId: Id, text: string, evidence: EvidenceRef[], tasks?: DecisionTaskInput[]): Promise<Room>;
  /** The meeting series the reader is in, from Brain. */
  meetingSeries(): Promise<{ id: Id; name: string }[]>;
  setMeeting(id: Id, input: MeetingInput, version: number): Promise<Room>;
  dropMeeting(id: Id, version: number): Promise<Room>;
  /** The newest pre-read (`not_found` until one is cut). */
  preRead(id: Id): Promise<RoomPreRead>;
}

export function extendedRooms(rooms: RoomsRepository): RoomsExtended | null {
  return 'events' in rooms ? (rooms as RoomsExtended) : null;
}

/** The feed's events from its lines (`streamLines` has taken `data:` off). Beats and anything unknown are skipped. */
export async function* roomEvents(lines: AsyncIterable<string>): AsyncGenerator<RoomEvent> {
  let name = '';
  for await (const line of lines) {
    if (line.startsWith('event:')) {
      name = line.slice(6).trim();
      continue;
    }
    if (line.startsWith(':')) continue;
    try {
      const data = JSON.parse(line) as { seq?: number; reason?: string };
      if (name === 'open' || name === 'change') yield { name, seq: data.seq ?? 0 };
      else if (name === 'end') yield { name, reason: data.reason ?? 'time' } as RoomEvent;
    } catch {
      /* not ours */
    }
    name = '';
  }
}

/** Datarooms over `/brain/data/v1/rooms` (architecture 5.2). */
export function createHttpRoomsRepository(http: DataHttp, stream: typeof authorizedFetch = authorizedFetch): RoomsExtended {
  const r = (id: string) => `${DATA_BASE}/rooms/${seg(id)}`;
  const m = (id: string, msg: string) => `${r(id)}/messages/${seg(msg)}`;
  return {
    list: (view) => http.all<Room>(`${DATA_BASE}/rooms`, view ? { view } : undefined),
    get: (id) => http.call<Room>('GET', r(id)),
    create: (input) => http.call<Room>('POST', `${DATA_BASE}/rooms`, { body: input }),
    update: (id, patch, version) => http.call<Room>('PATCH', r(id), { body: patch, version }),
    remove: (id, version) => http.call<SoftDeleted>('DELETE', r(id), { version }),
    restore: (id) => http.call<Room>('POST', `${r(id)}:restore`),
    filingOptions: () => http.call<FilingOptions>('GET', `${DATA_BASE}/rooms/filing-options`),
    markRead: async (id) => {
      await http.call<unknown>('POST', `${r(id)}:read`);
    },
    addMember: (id, person) => http.call<Room>('POST', `${r(id)}/members`, { body: { person } }),
    removeMember: (id, person) => http.call<Room>('DELETE', `${r(id)}/members/${seg(person)}`),
    restoreMember: (id, person) => http.call<Room>('POST', `${r(id)}/members/${seg(person)}:restore`),
    handover: (id, to, version) => http.call<Room>('POST', `${r(id)}:handover`, { body: { to }, version }),
    messages: (id) => http.all<Message>(`${r(id)}/messages`),
    post: (id, message) => http.call<Message>('POST', `${r(id)}/messages`, { body: message }),
    editMessage: (id, msg, text) => http.call<Message>('PATCH', m(id, msg), { body: { text } }),
    deleteMessage: (id, msg) => http.call<SoftDeleted>('DELETE', m(id, msg)),
    restoreMessage: (id, msg) => http.call<Message>('POST', `${m(id, msg)}:restore`),
    attachEvidence: (id, msg, evidence) => http.call<Message>('POST', `${m(id, msg)}/evidence`, { body: { evidence } }),
    checkClaim: (id, msg) => http.call<Message>('POST', `${m(id, msg)}:check`),
    proposeDecision: (id, text, evidence, tasks) => http.call<Room>('POST', `${r(id)}/decision`, { body: { text, evidence, ...(tasks?.length ? { tasks } : {}) } }),
    agree: (id) => http.call<Room>('POST', `${r(id)}/decision:agree`),
    disagree: (id, reason) => http.call<Room>('POST', `${r(id)}/decision:disagree`, { body: { reason } }),
    withdraw: (id) => http.call<Room>('POST', `${r(id)}/decision:withdraw`),
    restoreDecision: (id) => http.call<Room>('POST', `${r(id)}/decision:restore`),
    close: (id, outcome, version, filedUnder) => http.call<Room>('POST', `${r(id)}:close`, { body: { outcome, ...(filedUnder ? { filedUnder } : {}) }, version }),
    reopen: (id, version) => http.call<Room>('POST', `${r(id)}:reopen`, { version }),
    archive: (id, version) => http.call<Room>('POST', `${r(id)}:archive`, { version }),
    tasks: (id) => http.all<RoomTask>(`${r(id)}/tasks`),

    async *events(id, signal) {
      const response = await stream(`${r(id)}/events`, { headers: { Accept: 'text/event-stream' }, signal });
      if (!response.ok) throw await toDataError(response);
      yield* roomEvents(streamLines(response, signal));
    },
    meetingSeries: () => http.all<{ id: Id; name: string }>(`${DATA_BASE}/rooms/meeting-series`),
    setMeeting: (id, input, version) => http.call<Room>('PUT', `${r(id)}/meeting`, { body: input, version }),
    dropMeeting: (id, version) => http.call<Room>('DELETE', `${r(id)}/meeting`, { version }),
    preRead: (id) => http.call<RoomPreRead>('GET', `${r(id)}/pre-read`),
  };
}
