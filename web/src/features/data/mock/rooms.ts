import { hasFigure, sees as accessSees } from '../access';
import { DataError } from '../errors';
import type { RoomsRepository } from '../rooms.repository';
import type { Case, DailyItem, DataAttachment, Decision, EvidenceRef, Id, Member, Message, MyAccess, Room, RoomNotice, RoomView } from '../types';
import { figureOf, sliceOf, widgetOf } from './figures';
import * as S from './seed';
import { live, type MockStore } from './store';

const DAY = 86_400_000;
export const REOPEN_DAYS = 30;

/** Departments a room can be filed under (sample). */
export const DEPARTMENTS = ['Finance', 'Receivables', 'Treasury', 'Development & Delivery', 'Sales'];

/** Whose departments are whose (sample): "My department's" rooms are those filed under one of them. */
export const PERSON_DEPARTMENTS: Record<Id, string[]> = {
  rania: ['Finance', 'Receivables', 'Treasury'],
  yusuf: DEPARTMENTS,
  hana: ['Receivables'],
  omar: ['Finance'],
  leena: ['Finance'],
  karim: ['Development & Delivery'],
  layla: ['Development & Delivery'],
  yousef: ['Development & Delivery'],
  daniel: ['Sales'],
};

const closedState = (r: Room) => r.state === 'closed' || r.state === 'archived';
/** The proposed decision, unless it was withdrawn. */
const liveDecision = (r: Room): Decision | undefined => (r.decision && !r.decision.withdrawnAt ? r.decision : undefined);
/** The figures a text states, in order-free form: "6 of 14" and "14 of 6" state the same figures. */
const figuresOf = (text: string | undefined) => (text?.match(/\d+(?:[.,]\d+)*/g) ?? []).sort().join('|');
const roomPath = (id: Id) => `/data/rooms/${encodeURIComponent(id)}`;

/** Members removed from a room, kept so the removal can be undone with their role and place (per store). */
const removedMembers = new WeakMap<MockStore, Map<string, { member: Member; index: number }>>();

/**
 * The reader's room notices as items of the daily bundle: new messages as one digest per room, then decisions,
 * closing, reopening and invites. Names only (room titles never carry a figure).
 */
export function roomDaily(store: MockStore): DailyItem[] {
  const me = store.me;
  const mine = store.roomNotices.filter((n) => n.to === me && !n.read).sort((a, b) => b.at.localeCompare(a.at));
  const out: DailyItem[] = [];
  const seen = new Set<string>();
  for (const n of mine) {
    const key = `${n.room}|${n.kind}`;
    if (seen.has(key)) continue;
    seen.add(key);
    const r = store.rooms.find((x) => x.id === n.room && !x.deletedAt);
    if (!r || !(r.owner === me || r.members.some((m) => m.person === me))) continue;
    const t = `“${r.title}”`;
    const count = mine.filter((x) => x.room === n.room && x.kind === 'message').length;
    const item: Record<RoomNotice['kind'], Omit<DailyItem, 'id' | 'to'>> = {
      message: { kind: 'Room', tone: 'blue', text: `${count === 1 ? 'A new message' : `${count} new messages`} in ${t}` },
      decision: { kind: 'Decision', tone: 'amber', text: `A decision is proposed in ${t}` },
      closed: { kind: 'Closed', tone: 'green', text: `${t} was closed with an outcome` },
      reopened: { kind: 'Reopened', tone: 'blue', text: `${t} was reopened` },
      invited: { kind: 'Invited', tone: 'blue', text: `You were invited to ${t}` },
    };
    out.push({ id: `rn-${n.room}-${n.kind}`, to: roomPath(n.room), ...item[n.kind] });
  }
  return out;
}

export function createMockRoomsRepository(store: MockStore): RoomsRepository {
  const isMember = (r: Room) => r.owner === store.me || r.members.some((m) => m.person === store.me);
  const room = (id: Id) => {
    const r = live(store.rooms, (x) => x.id === id);
    if (!isMember(r)) throw new DataError('forbidden', 'You are not a member of this room. Ask its owner to invite you.');
    return r;
  };
  const owned = (id: Id) => {
    const r = room(id);
    if (r.owner !== store.me) throw new DataError('not_owner', 'Only the room’s owner can do this.');
    return r;
  };
  const open = (r: Room) => {
    if (closedState(r)) throw new DataError('is_record', 'The room is closed: its record is kept as it is.');
  };
  const name = (p: Id) => S.PEOPLE.find((x) => x.id === p)?.name ?? p;
  /** The role a person would sit in the room with: refused when their access does not cover the room's data. */
  const fits = (r: Room, person: Id) => {
    const role = store.roles.find((x) => x.people.includes(person));
    const level = role?.levels[store.kpi(r.kpi).domain] ?? 'none';
    if (!role || !role.parts.rooms || (level !== 'view' && level !== 'export')) throw new DataError('out_of_scope', `${name(person)} can’t join: their access does not cover this room’s data.`);
    return role;
  };
  const message = (r: Room, id: Id) => {
    const m = store.messages.find((x) => x.room === r.id && x.id === id);
    if (!m) throw new DataError('not_found');
    return m;
  };
  const step = (r: Room, action: string, extra: { reason?: string } = {}) => {
    store.touch(r);
    store.audit(`room.${action}`, { type: 'room', id: r.id }, extra);
    return out(r);
  };
  const titleOk = (title: string) => {
    if (!title.trim()) throw new DataError('invalid', 'Say what the room is about.');
    /* KPI names ("Payables due in 30 days") are names, not figures. */
    let t = title.toLowerCase();
    for (const k of [...S.KPI_SEED].sort((a, b) => b.label.length - a.label.length)) t = t.split(k.label.toLowerCase()).join(' ');
    if (hasFigure(t)) throw new DataError('figure_in_title');
  };
  const isHeld = (m: Pick<Message, 'text' | 'evidence' | 'card' | 'data' | 'claim'>) => !!m.text && hasFigure(m.text) && !m.evidence.length && !m.card && !m.data && !m.claim;

  /** Whether a person (not only the reader) sees a KPI on a slice: their role's level, or a figure they track. */
  const personSees = (person: Id, kpi: Id, slice: string) => {
    const role = store.roles.find((x) => x.people.includes(person));
    const who = S.PEOPLE.find((x) => x.id === person);
    if (!role || !who) return false;
    return accessSees({ role, person: who as MyAccess['person'], tracked: store.access().tracked }, store.kpi(kpi), slice);
  };
  /** Whether the reader sees the room's figure; when not, any figure written in its text is cut for them. */
  const seesRoom = (r: Room) => store.sees(r.kpi, r.slice);
  const hiddenLabel = 'Evidence outside your data access';
  const cutEvidence = (es: EvidenceRef[]) => es.map((e) => (hasFigure(e.label) ? { ...e, label: hiddenLabel } : e));

  /** Messages the reader has not read in a room: the room's own count until they first open it, then new ones. */
  const unreadOf = (r: Room) => {
    const base = store.roomReads[`${r.id}|${store.me}`] ? 0 : r.unread;
    return base + store.roomNotices.filter((n) => n.room === r.id && n.to === store.me && n.kind === 'message' && !n.read).length;
  };
  /** Tells members (all but the actor, or the people named) of something in the room. */
  const notify = (r: Room, kind: RoomNotice['kind'], to: Id[] = r.members.map((m) => m.person)) => {
    for (const person of new Set(to)) {
      if (person === store.me) continue;
      store.roomNotices.push({ id: `n-${store.roomNotices.length + 1}`, room: r.id, to: person, kind, at: store.iso() });
    }
  };

  /**
   * A room as the reader sees it: their unread count; a withdrawn decision left out; and, when the reader does not see
   * the room's figure, figures written in its description, decisions and disagreements cut (their own text excepted).
   */
  const out = (r: Room): Room => {
    const o = structuredClone(r);
    o.unread = unreadOf(r);
    if (o.decision?.withdrawnAt) delete o.decision;
    if (!seesRoom(r)) {
      if (o.description && hasFigure(o.description)) {
        delete o.description;
        o.descriptionHidden = true;
      }
      const cut = (d: Decision) => {
        if (d.by !== store.me && hasFigure(d.text)) {
          d.text = '';
          d.textHidden = true;
        }
        d.evidence = cutEvidence(d.evidence);
        d.disagreed = d.disagreed.map((x) => (x.who !== store.me && hasFigure(x.reason) ? { who: x.who, reason: '', reasonHidden: true } : x));
      };
      if (o.decision) cut(o.decision);
      o.recorded?.forEach(cut);
    }
    return o;
  };
  /** A department room the reader is not in: what the list shows, nothing of its discussion. */
  const summary = (r: Room): Room => {
    const { id, title, subject, kpi, slice, scope, owner, state, outcome, filedUnder, closedAt, createdBy, createdAt, updatedAt, version } = r;
    return { id, title, subject, kpi, slice, scope, owner, state, createdBy, createdAt, updatedAt, version, ...(outcome ? { outcome } : {}), ...(filedUnder ? { filedUnder } : {}), ...(closedAt ? { closedAt } : {}), members: [], memberCount: r.members.length, tasks: [], unread: 0 };
  };

  /** A figure in a message, as the reader sees it now: cut to their access; live values until it expires. */
  const dataView = (d: DataAttachment): DataAttachment => {
    const expired = d.mode === 'live' && !!d.until && Date.parse(d.until) < store.now();
    const status: DataAttachment['status'] = d.mode === 'snapshot' ? 'snapshot' : expired ? 'expired' : 'live';
    const { values: frozen, ...rest } = d;
    if (!store.sees(d.kpi, d.slice)) return { ...rest, status };
    if (status === 'live') {
      const f = figureOf(store, d.kpi, d.slice);
      return { ...rest, status, values: { unit: store.kpi(d.kpi).unit, value: f.value, prev: f.prev, trend: f.trend, ...(f.target !== undefined ? { target: f.target } : {}), load: f.load } };
    }
    return { ...rest, status, ...(frozen ? { values: frozen } : {}) };
  };
  /**
   * A message as the reader sees it: deleted ones keep only their place; held ones show their text to the author only;
   * a figure written in the text is cut for a reader who does not see the room's figure (the author excepted).
   */
  const view = (m: Message, r: Room): Message => {
    if (m.deletedAt) {
      const { text: _t, card: _c, data: _d, ...rest } = m;
      return { ...rest, evidence: [] };
    }
    let o: Message = m;
    if (m.held && m.author !== store.me) {
      const { text: _t, ...rest } = o;
      o = rest;
    }
    if (o.author !== store.me && !seesRoom(r)) {
      if (o.text && hasFigure(o.text)) {
        const { text: _t, ...rest } = o;
        o = { ...rest, textHidden: true };
      }
      o = { ...o, evidence: cutEvidence(o.evidence) };
    }
    if (o.card?.widget) {
      const w = widgetOf(store, o.card.widget);
      if (!store.sees(w.kpi, sliceOf(w))) {
        const { card: _c, ...rest } = o;
        o = { ...rest, cardHidden: true };
      }
    }
    if (o.data) o = { ...o, data: dataView(o.data) };
    return o;
  };
  const liveMessages = (r: Room) => store.messages.some((m) => m.room === r.id && !m.deletedAt);

  return {
    list: (v?: RoomView) =>
      store.read(() => {
        const rooms = store.rooms.filter((r) => !r.deletedAt);
        if (v === 'department') {
          const mine = PERSON_DEPARTMENTS[store.me] ?? [];
          return rooms.filter((r) => r.filedUnder?.kind === 'department' && mine.includes(r.filedUnder.ref)).map((r) => (isMember(r) ? out(r) : summary(r)));
        }
        const member = rooms.filter(isMember);
        if (v === 'mine') return member.filter((r) => !closedState(r)).map(out);
        if (v === 'closed') return member.filter(closedState).map(out);
        return member.map(out);
      }),
    get: (id) => store.read(() => out(room(id))),
    create: (input) =>
      store.write(() => {
        if (!store.access().role.parts.rooms) throw new DataError('forbidden', 'Opening a room needs “Datarooms: open”.');
        store.assertSees(input.kpi, input.slice);
        titleOk(input.title);
        const k = store.kpi(input.kpi);
        const r: Room = {
          ...store.newLife(),
          id: store.nextId('room'),
          title: input.title.trim(),
          ...(input.description?.trim() ? { description: input.description.trim() } : {}),
          subject: input.subject,
          kpi: input.kpi,
          slice: input.slice,
          scope: [{ domain: k.domain, ref: input.slice }],
          owner: store.me,
          members: [{ person: store.me, role: `${store.persona.title} · opened the room` }],
          state: 'opened',
          tasks: [],
          unread: 0,
        };
        store.rooms.unshift(r);
        store.audit('room.opened', { type: 'room', id: r.id }, { after: { title: r.title } });
        return out(r);
      }),
    update: (id, patch, version) =>
      store.write(() => {
        const r = owned(id);
        store.checkVersion(r, version);
        open(r);
        if (patch.title !== undefined) titleOk(patch.title);
        const before = { title: r.title, description: r.description, filedUnder: r.filedUnder };
        const next = structuredClone(patch);
        if (next.title !== undefined) next.title = next.title.trim();
        Object.assign(r, next);
        if (patch.description !== undefined && !patch.description.trim()) delete r.description;
        if ('filedUnder' in patch && !patch.filedUnder) delete r.filedUnder;
        store.touch(r);
        store.audit('room.updated', { type: 'room', id }, { before, after: patch });
        return out(r);
      }),
    remove: (id, version) =>
      store.write(() => {
        const r = owned(id);
        store.checkVersion(r, version);
        /* A recorded decision is a record, even after the room was reopened or a new decision proposed. */
        if (closedState(r) || r.decision?.recordedAt || r.recorded?.length) throw new DataError('is_record', 'A room with a recorded decision is kept as the record.');
        if (liveDecision(r)) throw new DataError('has_decision');
        r.deletedAt = store.iso();
        r.deletedBy = store.me;
        return store.softDelete('room', id, r.title, () => {
          delete r.deletedAt;
          delete r.deletedBy;
          store.touch(r);
        });
      }),
    restore: (id) =>
      store.write(() => {
        store.restoreItem('room', id);
        return out(room(id));
      }),
    filingOptions: () => store.read(() => ({ departments: [...DEPARTMENTS], projects: S.PROJECTS.map((p) => p.name) })),
    markRead: (roomId) =>
      store.write(() => {
        const r = room(roomId);
        store.roomReads[`${r.id}|${store.me}`] = store.iso();
        store.roomNotices.forEach((n) => {
          if (n.room === r.id && n.to === store.me) n.read = true;
        });
      }),

    addMember: (roomId, person) =>
      store.write(() => {
        const r = room(roomId);
        open(r);
        if (r.members.some((m) => m.person === person)) throw new DataError('invalid', `${name(person)} is already a member.`);
        const role = fits(r, person);
        r.members.push({ person, role: role.name });
        notify(r, 'invited', [person]);
        return step(r, 'member_added', { reason: person });
      }),
    removeMember: (roomId, person) =>
      store.write(() => {
        const r = owned(roomId);
        open(r);
        if (person === r.owner) throw new DataError('invalid', 'The owner stays in the room. Hand it over first.');
        const index = r.members.findIndex((m) => m.person === person);
        if (index < 0) throw new DataError('not_found');
        const kept = removedMembers.get(store) ?? new Map();
        kept.set(`${r.id}|${person}`, { member: r.members[index], index });
        removedMembers.set(store, kept);
        r.members = r.members.filter((m) => m.person !== person);
        return step(r, 'member_removed', { reason: person });
      }),
    restoreMember: (roomId, person) =>
      store.write(() => {
        const r = owned(roomId);
        open(r);
        const kept = removedMembers.get(store);
        const was = kept?.get(`${r.id}|${person}`);
        if (!was) throw new DataError('not_found');
        if (r.members.some((m) => m.person === person)) throw new DataError('invalid', `${name(person)} is already a member.`);
        fits(r, person);
        r.members.splice(Math.min(was.index, r.members.length), 0, was.member);
        kept?.delete(`${r.id}|${person}`);
        return step(r, 'member_restored', { reason: person });
      }),
    handover: (roomId, to, version) =>
      store.write(() => {
        const r = owned(roomId);
        store.checkVersion(r, version);
        if (to === r.owner) throw new DataError('invalid', 'They already own the room.');
        if (!r.members.some((m) => m.person === to)) throw new DataError('invalid', 'Only a member can own the room.');
        r.owner = to;
        return step(r, 'handed_over', { reason: to });
      }),

    messages: (roomId) =>
      store.read(() => {
        const r = room(roomId);
        return store.messages
          .filter((m) => m.room === r.id)
          .sort((a, b) => a.at.localeCompare(b.at))
          .map((m) => view(m, r));
      }),
    post: (roomId, input) =>
      store.write(() => {
        const r = room(roomId);
        open(r);
        const text = input.text?.trim();
        if (!text && !input.card && !input.data) throw new DataError('invalid', 'Write a message.');
        let data: DataAttachment | undefined;
        if (input.data) {
          const w = widgetOf(store, input.data.widget);
          const slice = input.data.slice ?? sliceOf(w);
          store.assertSees(w.kpi, slice);
          const k = store.kpi(w.kpi);
          const f = figureOf(store, w.kpi, slice);
          const live = input.data.mode === 'live';
          if (live && !input.data.days) throw new DataError('invalid', 'Say for how many days it stays live.');
          data = {
            widget: w.id,
            kpi: w.kpi,
            slice,
            title: slice === 'Group' ? k.label : `${k.label}, ${slice}`,
            mode: input.data.mode,
            ...(live ? { days: input.data.days, until: store.iso((input.data.days ?? 0) * DAY) } : {}),
            load: f.load,
            status: live ? 'live' : 'snapshot',
            values: { unit: k.unit, value: f.value, prev: f.prev, trend: f.trend, ...(f.target !== undefined ? { target: f.target } : {}), load: f.load },
          };
        }
        const evidence = input.evidence ?? [];
        const m: Message = { id: store.nextId('m'), room: roomId, author: store.me, at: store.iso(), ...(text ? { text } : {}), ...(input.card ? { card: input.card } : {}), ...(data ? { data } : {}), evidence };
        if (isHeld(m)) m.held = true;
        store.messages.push(m);
        if (r.state === 'opened') r.state = 'discussing';
        store.touch(r);
        notify(r, 'message');
        store.audit('message.posted', { type: 'message', id: m.id }, { after: { room: roomId, held: !!m.held } });
        return view(m, r);
      }),
    editMessage: (roomId, messageId, text) =>
      store.write(() => {
        const r = room(roomId);
        open(r);
        const m = message(r, messageId);
        if (m.author !== store.me) throw new DataError('not_owner', 'Only its author can edit a message.');
        if (m.deletedAt) throw new DataError('not_found');
        if (!text.trim() && !m.card && !m.data) throw new DataError('invalid', 'A message cannot be empty: delete it instead.');
        const before = m.text;
        m.text = text.trim();
        m.editedAt = store.iso();
        /* New figures were never checked: evidence and a claim check were for the old ones, so it is held again. */
        if (hasFigure(m.text) && figuresOf(before) !== figuresOf(m.text) && !m.card && !m.data) {
          delete m.claim;
          m.held = true;
        } else if (isHeld(m)) m.held = true;
        else delete m.held;
        store.audit('message.edited', { type: 'message', id: messageId }, { before, after: m.text });
        return view(m, r);
      }),
    deleteMessage: (roomId, messageId) =>
      store.write(() => {
        const r = room(roomId);
        open(r);
        const m = message(r, messageId);
        if (m.author !== store.me) throw new DataError('not_owner', 'Only its author can delete a message.');
        if (m.deletedAt) throw new DataError('not_found');
        m.deletedAt = store.iso();
        return store.softDelete('message', messageId, `A message in “${r.title}”`, () => void delete m.deletedAt, roomId);
      }),
    restoreMessage: (roomId, messageId) =>
      store.write(() => {
        store.restoreItem('message', messageId);
        const r = room(roomId);
        return view(message(r, messageId), r);
      }),
    attachEvidence: (roomId, messageId, evidence) =>
      store.write(() => {
        const r = room(roomId);
        open(r);
        const m = message(r, messageId);
        if (m.author !== store.me) throw new DataError('not_owner', 'Only its author can attach evidence to a message.');
        if (m.deletedAt) throw new DataError('not_found');
        if (!evidence.length) throw new DataError('needs_evidence');
        const have = new Set(m.evidence.map((e) => `${e.kind}:${e.ref}:${e.label}`));
        m.evidence = [...m.evidence, ...evidence.filter((e) => !have.has(`${e.kind}:${e.ref}:${e.label}`))];
        delete m.held;
        store.audit('message.evidence_attached', { type: 'message', id: messageId }, { after: evidence.map((e) => e.label) });
        return view(m, r);
      }),
    checkClaim: (roomId, messageId) =>
      store.write(() => {
        const r = room(roomId);
        open(r);
        const m = message(r, messageId);
        if (m.author !== store.me) throw new DataError('not_owner', 'Only its author can check the claim of a message.');
        if (m.deletedAt || !m.text) throw new DataError('invalid', 'Only a written statement can be checked.');
        if (m.claim) return view(m, r);
        const k = store.kpi(r.kpi);
        const seen = store.sees(r.kpi, r.slice);
        /* The reviewer must see the figure the statement is about: the owner if they do, else a member who does. */
        const sees = (p: Id) => personSees(p, r.kpi, r.slice);
        const reviewer = sees(r.owner) ? r.owner : (r.members.map((x) => x.person).find((p) => p !== store.me && sees(p)) ?? store.me);
        const c: Case = {
          ...store.newLife(),
          id: store.nextId('case'),
          kind: 'claim',
          subject: `“${m.text}”`,
          meta: `Dataroom, ${r.title} · today`,
          verdict: seen ? 'not_yet' : 'cannot_check',
          summary: seen ? `Checked against ${k.label} on the active load.` : 'The figure is outside your access, so the claim was not checked for you.',
          assertions: [{ verdict: seen ? 'not_yet' : 'cannot_check', text: m.text }],
          artifacts: [],
          hiddenCount: seen ? 0 : 1,
          reviewer,
          claimant: store.me,
        };
        store.cases.unshift(c);
        m.claim = c.id;
        delete m.held;
        store.audit('claim.checked', { type: 'case', id: c.id }, { after: { room: roomId, message: messageId } });
        return view(m, r);
      }),

    proposeDecision: (roomId, text, evidence) =>
      store.write(() => {
        const r = room(roomId);
        open(r);
        if (!text.trim()) throw new DataError('invalid', 'Write the decision.');
        if (liveDecision(r) && !r.decision?.recordedAt) throw new DataError('has_decision', 'A decision is already proposed. Its proposer can withdraw it.');
        if (!evidence.length) throw new DataError('needs_evidence');
        /* A decision recorded before the room was reopened stays on the record; the new one supersedes it. */
        if (r.decision?.recordedAt) r.recorded = [...(r.recorded ?? []), r.decision];
        r.decision = { text: text.trim(), by: store.me, evidence: structuredClone(evidence), agreed: [], disagreed: [] };
        r.state = 'decision_proposed';
        notify(r, 'decision');
        return step(r, 'decision_proposed');
      }),
    agree: (roomId) =>
      store.write(() => {
        const r = room(roomId);
        open(r);
        const d = liveDecision(r);
        if (!d) throw new DataError('not_found');
        if (d.recordedAt) throw new DataError('is_record', 'The decision is recorded: it is kept as it is.');
        if (d.by === store.me) throw new DataError('invalid', 'You proposed it. Withdraw it if you no longer agree.');
        d.disagreed = d.disagreed.filter((x) => x.who !== store.me);
        if (!d.agreed.includes(store.me)) d.agreed.push(store.me);
        return step(r, 'decision_agreed');
      }),
    disagree: (roomId, reason) =>
      store.write(() => {
        if (!reason.trim()) throw new DataError('needs_reason');
        const r = room(roomId);
        open(r);
        const d = liveDecision(r);
        if (!d) throw new DataError('not_found');
        if (d.recordedAt) throw new DataError('is_record', 'The decision is recorded: it is kept as it is.');
        if (d.by === store.me) throw new DataError('invalid', 'You proposed it. Withdraw it if you no longer agree.');
        d.agreed = d.agreed.filter((p) => p !== store.me);
        d.disagreed = [...d.disagreed.filter((x) => x.who !== store.me), { who: store.me, reason: reason.trim() }];
        return step(r, 'decision_disagreed', { reason: reason.trim() });
      }),
    withdraw: (roomId) =>
      store.write(() => {
        const r = room(roomId);
        open(r);
        const d = liveDecision(r);
        if (!d || d.by !== store.me) throw new DataError('not_owner', 'Only who proposed the decision can withdraw it.');
        if (d.recordedAt) throw new DataError('is_record', 'The decision is recorded: it is kept as the record.');
        /* Soft: kept with its agreements and disagreements, so the proposer can restore it. */
        d.withdrawnAt = store.iso();
        r.state = liveMessages(r) ? 'discussing' : 'opened';
        return step(r, 'decision_withdrawn');
      }),
    restoreDecision: (roomId) =>
      store.write(() => {
        const r = room(roomId);
        open(r);
        const d = r.decision;
        if (d && !d.withdrawnAt) throw new DataError('has_decision', 'Another decision is proposed now.');
        if (!d) throw new DataError('not_found');
        if (d.by !== store.me) throw new DataError('not_owner', 'Only who proposed the decision can restore it.');
        delete d.withdrawnAt;
        r.state = 'decision_proposed';
        return step(r, 'decision_restored');
      }),
    close: (roomId, outcome, version, filedUnder) =>
      store.write(() => {
        const r = owned(roomId);
        store.checkVersion(r, version);
        open(r);
        const d = liveDecision(r);
        if (outcome === 'decision' && !d) throw new DataError('invalid', 'Propose a decision first.');
        if (outcome === 'tasks' && !r.tasks.length) throw new DataError('invalid', 'Raise a task from the room first.');
        if (filedUnder && ((filedUnder.kind !== 'department' && filedUnder.kind !== 'project') || !filedUnder.ref.trim())) throw new DataError('invalid', 'Choose where the record is filed.');
        /* One write: the filing changes only when the room closes. */
        if (filedUnder) r.filedUnder = { kind: filedUnder.kind, ref: filedUnder.ref };
        if (outcome === 'decision' && d) d.recordedAt ??= store.iso();
        r.state = 'closed';
        r.outcome = outcome;
        r.closedAt = store.iso();
        notify(r, 'closed');
        return step(r, 'closed', { reason: outcome });
      }),
    reopen: (roomId, version) =>
      store.write(() => {
        const r = owned(roomId);
        store.checkVersion(r, version);
        if (r.state === 'archived') throw new DataError('is_record', 'An archived room is kept as the record.');
        if (r.state !== 'closed') throw new DataError('invalid', 'The room is open.');
        if (r.closedAt && store.now() - Date.parse(r.closedAt) > REOPEN_DAYS * DAY) throw new DataError('is_record', 'A room can be reopened within 30 days of closing.');
        /* A recorded decision stays recorded: reopening never takes it off the record. */
        const d = liveDecision(r);
        r.state = d && !d.recordedAt ? 'decision_proposed' : liveMessages(r) || d ? 'discussing' : 'opened';
        delete r.outcome;
        delete r.closedAt;
        notify(r, 'reopened');
        return step(r, 'reopened');
      }),
    archive: (roomId, version) =>
      store.write(() => {
        const r = owned(roomId);
        store.checkVersion(r, version);
        if (r.state !== 'closed') throw new DataError('invalid', 'Close the room before archiving it.');
        r.state = 'archived';
        return step(r, 'archived');
      }),

    tasks: (roomId) =>
      store.read(() => {
        const r = room(roomId);
        return store.tasks.filter((t) => r.tasks.includes(t.id) || t.room === r.id).map(({ id, title, state, owner, due }) => ({ id, title, state, owner, due }));
      }),
  };
}
