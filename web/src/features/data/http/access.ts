import type { AccessRepository } from '../access.repository';
import type { AuditEvent, Deleted, EffectiveAccess, MyAccess, Paged, Person, Persona, Role, WhoCanSee } from '../types';
import { DATA_BASE, seg, type DataHttp } from './request';

/** Data access and governance on Brain (`data.access:manage`; architecture 5.2, "Admin"). */
export function createHttpAccessRepository(http: DataHttp): AccessRepository {
  return {
    me: () => http.call<MyAccess>('GET', `${DATA_BASE}/access/me`),
    personas: () => http.call<Persona[]>('GET', `${DATA_BASE}/access/personas`),
    people: () => http.all<Person>(`${DATA_BASE}/access/people`),
    roles: () => http.all<Role>(`${DATA_BASE}/access/roles`),
    updateGrants: (role, change, reason) => http.call<Role>('PATCH', `${DATA_BASE}/access/roles/${seg(role)}/grants`, { body: { ...change, reason } }),
    effective: (person) => http.call<EffectiveAccess>('GET', `${DATA_BASE}/access/people/${seg(person)}/effective`),
    whoCanSee: (domain) => http.call<WhoCanSee>('GET', `${DATA_BASE}/access/domains/${seg(domain)}/who`),
    deleted: () => http.all<Deleted>(`${DATA_BASE}/deleted`),
    restoreDeleted: (type, id) => http.call<void>('POST', `${DATA_BASE}/deleted/${seg(type)}/${seg(id)}:restore`),
    audit: (filter = {}) => http.call<Paged<AuditEvent>>('GET', `${DATA_BASE}/audit`, { query: { actor: filter.actor, type: filter.objectType, object: filter.objectId, q: filter.q || undefined, limit: filter.limit } }),
  };
}
