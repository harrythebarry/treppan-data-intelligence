import type { RoomsRepository } from '../rooms.repository';
import type { FilingOptions, Message, Room, RoomTask, SoftDeleted } from '../types';
import { DATA_BASE, seg, type DataHttp } from './request';

/** Datarooms over `/brain/data/v1/rooms` (architecture 5.2). */
export function createHttpRoomsRepository(http: DataHttp): RoomsRepository {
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
    proposeDecision: (id, text, evidence) => http.call<Room>('POST', `${r(id)}/decision`, { body: { text, evidence } }),
    agree: (id) => http.call<Room>('POST', `${r(id)}/decision:agree`),
    disagree: (id, reason) => http.call<Room>('POST', `${r(id)}/decision:disagree`, { body: { reason } }),
    withdraw: (id) => http.call<Room>('POST', `${r(id)}/decision:withdraw`),
    restoreDecision: (id) => http.call<Room>('POST', `${r(id)}/decision:restore`),
    close: (id, outcome, version, filedUnder) => http.call<Room>('POST', `${r(id)}:close`, { body: { outcome, ...(filedUnder ? { filedUnder } : {}) }, version }),
    reopen: (id, version) => http.call<Room>('POST', `${r(id)}:reopen`, { version }),
    archive: (id, version) => http.call<Room>('POST', `${r(id)}:archive`, { version }),
    tasks: (id) => http.all<RoomTask>(`${r(id)}/tasks`),
  };
}
