import type { AccessRepository } from '../access.repository';
import type { AdminKpi, AdminLoad, AuditEvent, Deleted, EffectiveAccess, LoadControl, Mapping, MappingSuggestion, MyAccess, Paged, Person, Persona, Role, RolePreset, ScheduleEntry, SourceChange, WhoCanSee } from '../types';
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
    presets: () => http.call<RolePreset[]>('GET', `${DATA_BASE}/access/presets`),
    createRole: (role, reason) => http.call<Role>('POST', `${DATA_BASE}/access/roles`, { body: { ...role, reason } }),
    mappings: () => http.all<Mapping>(`${DATA_BASE}/access/mappings`),
    setMapping: async (kind, brainId, items, reason) =>
      (await http.call<{ items: Mapping[] }>('PUT', `${DATA_BASE}/access/mappings/${seg(kind)}/${seg(brainId)}`, { body: { items, reason } })).items,
    mappingSuggestions: async () => (await http.call<{ items: MappingSuggestion[] }>('GET', `${DATA_BASE}/admin/mappings/suggestions`)).items,
    kpiCatalogue: () => http.all<AdminKpi>(`${DATA_BASE}/admin/kpis`),
    certifyKpi: (kpi, reason) => http.call<AdminKpi>('POST', `${DATA_BASE}/admin/kpis/${seg(kpi)}:certify`, { body: { reason } }),
    loads: () => http.all<AdminLoad>(`${DATA_BASE}/admin/loads`),
    loadControls: async (load) => (await http.call<{ items: LoadControl[] }>('GET', `${DATA_BASE}/admin/loads/${seg(load)}/controls`)).items,
    activateLoad: async (load, reason) => {
      await http.call<unknown>('POST', `${DATA_BASE}/admin/loads/${seg(load)}:activate`, { body: { reason } });
    },
    schedule: () => http.all<ScheduleEntry>(`${DATA_BASE}/admin/schedule`),
    setSchedule: async (connection, change, reason) => {
      await http.call<unknown>('PUT', `${DATA_BASE}/admin/schedule/${seg(connection)}`, { body: { ...change, reason } });
    },
    sourceChanges: () => http.all<SourceChange>(`${DATA_BASE}/admin/source-changes`),
    explainSourceChange: async (id, reason) => {
      await http.call<unknown>('POST', `${DATA_BASE}/admin/source-changes/${id}:explain`, { body: { reason } });
    },
  };
}
