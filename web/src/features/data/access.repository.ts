import type { AdminKpi, AdminLoad, AuditEvent, AuditFilter, Deleted, DeletableType, Domain, EffectiveAccess, GrantChange, Id, LoadControl, Mapping, MappingKind, MappingSuggestion, MappingTarget, MyAccess, Paged, Person, Persona, RefreshSchedule, Role, RoleCreate, RolePreset, ScheduleEntry, SourceChange, WhoCanSee } from './types';

/**
 * Data access and governance: roles × domains, grants with a reason, effective access, who can see a domain,
 * recently deleted (restore within 30 days), and the audit log. Plus who the caller is (`me`).
 * Routes: architecture section 5.2, "Admin" (`data.access:manage`).
 */
export interface AccessRepository {
  /** The caller's (or previewed persona's) access: role, person and tracked tasks. */
  me(): Promise<MyAccess>;
  personas(): Promise<Persona[]>;
  people(): Promise<Person[]>;

  roles(): Promise<Role[]>;
  /** Every change needs a reason (`needs_reason`). */
  updateGrants(roleId: Id, change: GrantChange, reason: string): Promise<Role>;
  effective(personId: Id): Promise<EffectiveAccess>;
  whoCanSee(domain: Domain): Promise<WhoCanSee>;

  deleted(): Promise<Deleted[]>;
  restoreDeleted(type: DeletableType, id: Id): Promise<void>;
  audit(filter?: AuditFilter): Promise<Paged<AuditEvent>>;

  /* Roles from presets, mappings, KPI sign-off, loads and the schedule (admin-sources). Each write needs a reason. */
  presets(): Promise<RolePreset[]>;
  createRole(role: RoleCreate, reason: string): Promise<Role>;
  mappings(): Promise<Mapping[]>;
  /** Replaces what a Brain place maps to; an empty list unmaps it. Audited. */
  setMapping(kind: MappingKind, brainId: Id, items: MappingTarget[], reason: string): Promise<Mapping[]>;
  mappingSuggestions(): Promise<MappingSuggestion[]>;
  kpiCatalogue(): Promise<AdminKpi[]>;
  certifyKpi(kpi: Id, reason: string): Promise<AdminKpi>;
  loads(): Promise<AdminLoad[]>;
  loadControls(load: Id): Promise<LoadControl[]>;
  activateLoad(load: Id, reason: string): Promise<void>;
  schedule(): Promise<ScheduleEntry[]>;
  setSchedule(connection: Id, change: { schedule: RefreshSchedule; scheduleTime: string; enabled: boolean }, reason: string): Promise<void>;
  sourceChanges(): Promise<SourceChange[]>;
  explainSourceChange(id: number, reason: string): Promise<void>;
}
