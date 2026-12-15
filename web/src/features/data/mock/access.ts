import type { AccessRepository } from '../access.repository';
import { DataError } from '../errors';
import { DOMAINS } from '../types';
import type { Domain, EffectiveAccess, Level, PartRights } from '../types';
import * as S from './seed';
import type { MockStore } from './store';

const RANK: Record<Level, number> = { none: 0, tracked: 1, view: 2, export: 3 };
const LEVELS: Level[] = ['none', 'tracked', 'view', 'export'];

export function createMockAccessRepository(store: MockStore): AccessRepository {
  const admin = () => {
    if (!store.access().role.parts.admin) throw new DataError('forbidden', 'The Data admin page needs “data.access:manage”.');
  };
  return {
    me: () => store.read(() => store.access()),
    personas: () => store.read(() => S.PERSONAS),
    people: () => store.read(() => S.PEOPLE),

    roles: () => store.read(() => (admin(), store.roles)),
    updateGrants: (roleId, change, reason) =>
      store.write(() => {
        admin();
        if (!reason.trim()) throw new DataError('needs_reason');
        const r = store.roles.find((x) => x.id === roleId);
        if (!r) throw new DataError('not_found');
        const levels = Object.entries(change.levels ?? {});
        if (levels.some(([d, l]) => !(DOMAINS as readonly string[]).includes(d) || !LEVELS.includes(l as Level))) throw new DataError('invalid', 'Unknown domain or level.');
        if (!levels.length && !Object.keys(change.parts ?? {}).length && !Object.keys(change.controls ?? {}).length) throw new DataError('invalid', 'Nothing to change.');
        if (roleId === store.access().role.id && change.parts?.admin === false) throw new DataError('forbidden', 'You cannot take the Data admin page away from your own role.');
        const before = { levels: { ...r.levels }, parts: { ...r.parts }, certify: r.certify, sources: r.sources };
        Object.assign(r.levels, change.levels ?? {});
        Object.assign(r.parts, change.parts ?? {});
        if (change.controls?.certify !== undefined) r.certify = change.controls.certify;
        if (change.controls?.sources !== undefined) r.sources = change.controls.sources;
        store.audit('access.changed', { type: 'role', id: roleId }, { before, after: change, reason: reason.trim() });
        return r;
      }),
    effective: (personId) =>
      store.read(() => {
        admin();
        const person = S.PEOPLE.find((p) => p.id === personId);
        if (!person) throw new DataError('not_found');
        const roles = store.roles.filter((r) => r.people.includes(personId));
        const levels = Object.fromEntries(DOMAINS.map((d) => [d, roles.reduce<Level>((best, r) => (RANK[r.levels[d]] > RANK[best] ? r.levels[d] : best), 'none')])) as Record<Domain, Level>;
        const parts = roles.reduce<PartRights>(
          (acc, r) => Object.fromEntries(Object.entries(acc).map(([k, v]) => [k, v || r.parts[k as keyof PartRights]])) as PartRights,
          { boards: false, publish: false, lens: false, lensManage: false, rooms: false, evidence: false, playbooks: false, admin: false },
        );
        const out: EffectiveAccess = { person, roles: roles.map((r) => r.id), scope: roles[0]?.scope ?? 'projects', levels, parts };
        return out;
      }),
    whoCanSee: (domain) =>
      store.read(() => {
        admin();
        return { domain, entries: store.roles.filter((r) => r.levels[domain] !== 'none').map((r) => ({ role: r.id, level: r.levels[domain], people: [...r.people] })) };
      }),

    deleted: () => store.read(() => store.listDeleted().filter((d) => store.access().role.parts.admin || d.deletedBy === store.me)),
    restoreDeleted: (type, id) =>
      store.write(() => {
        const d = store.listDeleted().find((x) => x.type === type && x.id === id);
        if (!d) throw new DataError('not_found');
        if (d.deletedBy !== store.me && !store.access().role.parts.admin) throw new DataError('forbidden');
        store.restoreItem(type, id);
      }),
    audit: (filter = {}) =>
      store.read(() => {
        admin();
        const items = store.auditLog
          .filter((e) => !filter.actor || e.actor === filter.actor)
          .filter((e) => !filter.objectType || e.object.type === filter.objectType)
          .filter((e) => !filter.objectId || e.object.id === filter.objectId)
          .filter((e) => {
            /* Words, over the whole log: action, object, reason, who, and what changed. */
            const q = filter.q?.trim().toLowerCase();
            if (!q) return true;
            const who = S.PEOPLE.find((p) => p.id === e.actor)?.name ?? e.actor;
            const hay = [e.action, e.action.replace(/[._]/g, ' '), e.object.type.replace(/_/g, ' '), e.object.id, e.reason ?? '', who, JSON.stringify(e.before ?? ''), JSON.stringify(e.after ?? '')];
            return hay.some((x) => x.toLowerCase().includes(q));
          })
          .slice(0, filter.limit ?? 100);
        return { items };
      }),
  };
}
