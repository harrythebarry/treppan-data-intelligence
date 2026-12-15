/**
 * Admin's words and the pending-changes rules, as pure functions (tested): level and domain names, part names, how a
 * matrix cell cycles, and turning unsaved changes into one `GrantChange` per role (every change saved with a reason).
 */
import type { DeletableType, Domain, GrantChange, Level, Part, PartRights, Role, Tone } from '../../features/data/types';

export const LEVEL: Record<Level, { label: string; tone: Tone }> = {
  none: { label: 'None', tone: 'gray' },
  tracked: { label: 'Tracked only', tone: 'amber' },
  view: { label: 'View', tone: 'blue' },
  export: { label: 'View and export', tone: 'green' },
};
export const LEVEL_ORDER: Level[] = ['none', 'tracked', 'view', 'export'];

export const DOMAIN_NAME: Record<Domain, string> = {
  cash: 'Cash and treasury',
  receivables: 'Receivables',
  payables: 'Payables',
  vat: 'VAT and tax',
  close: 'Close and reconciliation',
  projects: 'Project finance',
  sales: 'Sales',
  profit: 'Profitability',
  work: 'Work figures',
};

export const PART_NAME: Record<Part, string> = {
  boards: 'Databoards: view and create',
  publish: 'Databoards: publish',
  lens: 'Data Lens: receive signals',
  lensManage: 'Data Lens: manage lenses',
  rooms: 'Datarooms: open and join',
  evidence: 'Evidence: review cases',
  playbooks: 'Evidence: playbooks',
  admin: 'Data admin page',
};
export const PARTS = Object.keys(PART_NAME) as Part[];

export const CONTROL_NAME = { certify: 'Sign off KPIs', sources: 'Manage sources and loads' } as const;
export type Control = keyof typeof CONTROL_NAME;

export const SCOPE_NAME: Record<Role['scope'], string> = { group: 'Group', company: 'Company', department: 'Department', projects: 'Own projects' };

export const DELETED_TYPE: Record<DeletableType, string> = {
  board: 'Board',
  page: 'Page',
  widget_ref: 'Widget',
  lens: 'Lens',
  alert: 'Alert',
  watch: 'Watch',
  room: 'Room',
  message: 'Message',
  claim: 'Claim check',
  evidence_description: 'Evidence description',
  playbook: 'Playbook',
  task_comment: 'Task comment',
  kpi_tag: 'KPI tag',
};

/** The level a matrix cell moves to when selected: None → Tracked only → View → View and export → None. */
export function nextLevel(level: Level): Level {
  return LEVEL_ORDER[(LEVEL_ORDER.indexOf(level) + 1) % LEVEL_ORDER.length];
}

/** Unsaved changes, per role. A value equal to the saved one is not a change. */
export interface Pending {
  levels: Record<string, Partial<Record<Domain, Level>>>;
  parts: Record<string, Partial<PartRights>>;
  controls: Record<string, Partial<Record<Control, boolean>>>;
}
export const EMPTY_PENDING: Pending = { levels: {}, parts: {}, controls: {} };

function put<K extends string, V>(map: Record<string, Partial<Record<K, V>>>, role: string, key: K, value: V, saved: V): Record<string, Partial<Record<K, V>>> {
  const cur = { ...(map[role] ?? {}) } as Partial<Record<K, V>>;
  if (value === saved) delete cur[key];
  else cur[key] = value;
  const out = { ...map };
  if (Object.keys(cur).length) out[role] = cur;
  else delete out[role];
  return out;
}

/** The level a cell shows: the unsaved one, else the saved one. */
export const levelShown = (p: Pending, role: Role, d: Domain): Level => p.levels[role.id]?.[d] ?? role.levels[d];
export const partShown = (p: Pending, role: Role, part: Part): boolean => p.parts[role.id]?.[part] ?? role.parts[part];
export const controlShown = (p: Pending, role: Role, c: Control): boolean => p.controls[role.id]?.[c] ?? role[c];

/** Selecting a cell: the next level, kept as a change unless it is back to the saved level. */
export function cycleCell(p: Pending, role: Role, d: Domain): Pending {
  return { ...p, levels: put(p.levels, role.id, d, nextLevel(levelShown(p, role, d)), role.levels[d]) };
}
export function setPart(p: Pending, role: Role, part: Part, value: boolean): Pending {
  return { ...p, parts: put(p.parts, role.id, part, value, role.parts[part]) };
}
export function setControl(p: Pending, role: Role, c: Control, value: boolean): Pending {
  return { ...p, controls: put(p.controls, role.id, c, value, role[c]) };
}

/** How many single changes are waiting. */
export function pendingCount(p: Pending): number {
  const n = (m: Record<string, object>) => Object.values(m).reduce((a, x) => a + Object.keys(x).length, 0);
  return n(p.levels) + n(p.parts) + n(p.controls);
}

/** One `GrantChange` per role that has changes. */
export function changesByRole(p: Pending): { role: string; change: GrantChange }[] {
  const roles = new Set([...Object.keys(p.levels), ...Object.keys(p.parts), ...Object.keys(p.controls)]);
  return [...roles].map((role) => ({
    role,
    change: {
      ...(p.levels[role] ? { levels: { ...p.levels[role] } } : {}),
      ...(p.parts[role] ? { parts: { ...p.parts[role] } } : {}),
      ...(p.controls[role] ? { controls: { ...p.controls[role] } } : {}),
    },
  }));
}

/** The changes in words, for the pending bar ("CFO: Payables, View → View and export"). */
export function describePending(p: Pending, roles: readonly Role[]): string[] {
  const out: string[] = [];
  for (const r of roles) {
    for (const [d, l] of Object.entries(p.levels[r.id] ?? {}) as [Domain, Level][]) out.push(`${r.name}: ${DOMAIN_NAME[d]}, ${LEVEL[r.levels[d]].label} → ${LEVEL[l].label}`);
    for (const [k, v] of Object.entries(p.parts[r.id] ?? {}) as [Part, boolean][]) out.push(`${r.name}: ${PART_NAME[k]} ${v ? 'on' : 'off'}`);
    for (const [k, v] of Object.entries(p.controls[r.id] ?? {}) as [Control, boolean][]) out.push(`${r.name}: ${CONTROL_NAME[k]} ${v ? 'on' : 'off'}`);
  }
  return out;
}

/** Drops a role's changes (after they are saved). */
export function withoutRole(p: Pending, role: string): Pending {
  const drop = <T,>(m: Record<string, T>) => Object.fromEntries(Object.entries(m).filter(([k]) => k !== role));
  return { levels: drop(p.levels), parts: drop(p.parts), controls: drop(p.controls) };
}

/** An audit entry's action in words ("access.changed" → "Access changed"). */
export function actionLabel(action: string): string {
  const [obj, verb] = action.split('.');
  const what = (obj ?? '').replace(/_/g, ' ');
  return `${what.charAt(0).toUpperCase()}${what.slice(1)} ${(verb ?? '').replace(/_/g, ' ')}`.trim();
}

/** A CSV cell: quoted when it holds a comma, quote or line break. */
export function csvCell(v: unknown): string {
  const s = v === undefined || v === null ? '' : typeof v === 'string' ? v : JSON.stringify(v);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

/** The rights an audit entry holds: its parts as a map, or (a role as first set up) as the list of those that are on. */
function rightsOf(held: unknown): { levels: Partial<Record<Domain, Level>>; parts: Partial<PartRights>; controls: Partial<Record<Control, boolean>> } {
  const h = (held ?? {}) as { levels?: Partial<Record<Domain, Level>>; parts?: Partial<PartRights> | string[]; controls?: Partial<Record<Control, boolean>>; certify?: boolean; sources?: boolean };
  const on: Record<string, boolean> = Array.isArray(h.parts) ? Object.fromEntries(h.parts.map((p) => [p, true])) : {};
  return {
    levels: h.levels ?? {},
    parts: Array.isArray(h.parts) ? on : (h.parts ?? {}),
    controls: { certify: h.controls?.certify ?? h.certify ?? on.certify, sources: h.controls?.sources ?? h.sources ?? on.sources },
  };
}

/** An access change from the audit log, in words ("CFO: Payables, View → View and export"). */
export function describeAccessChange(e: { object: { id: string }; before?: unknown; after?: unknown; action: string }, roles: readonly Role[]): string {
  if (typeof e.after === 'string') return e.after;
  const name = roles.find((r) => r.id === e.object.id)?.name ?? e.object.id;
  const before = rightsOf(e.before);
  const after = rightsOf(e.after);
  /* The engine records the whole role before and after: only what differs is the change. */
  const bits: string[] = [];
  for (const [d, l] of Object.entries(after.levels) as [Domain, Level][]) {
    const was = before.levels[d];
    if (was !== l) bits.push(`${DOMAIN_NAME[d]}, ${was ? `${LEVEL[was].label} → ` : ''}${LEVEL[l].label}`);
  }
  for (const p of PARTS) if (after.parts[p] !== undefined && after.parts[p] !== before.parts[p]) bits.push(`${PART_NAME[p]} ${after.parts[p] ? 'on' : 'off'}`);
  for (const c of Object.keys(CONTROL_NAME) as Control[]) if (after.controls[c] !== undefined && after.controls[c] !== before.controls[c]) bits.push(`${CONTROL_NAME[c]} ${after.controls[c] ? 'on' : 'off'}`);
  return bits.length ? `${name}: ${bits.join('; ')}` : `${actionLabel(e.action)}: ${name}`;
}
