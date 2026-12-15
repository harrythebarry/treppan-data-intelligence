import type { AuditEvent, AuditFilter, Deleted, DeletableType, Domain, EffectiveAccess, GrantChange, Id, MyAccess, Paged, Person, Persona, Role, WhoCanSee } from './types';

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
}
