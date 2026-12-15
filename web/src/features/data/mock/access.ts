import type { AccessRepository } from '../access.repository';
import { DataError } from '../errors';
import { DOMAINS } from '../types';
import type { AdminKpi, AdminLoad, Domain, EffectiveAccess, Level, LoadControl, Mapping, MappingSuggestion, PartRights, RefreshSchedule, Role, RolePreset, ScheduleEntry, SourceChange } from '../types';
import * as S from './seed';
import type { MockStore } from './store';

const RANK: Record<Level, number> = { none: 0, tracked: 1, view: 2, export: 3 };
const LEVELS: Level[] = ['none', 'tracked', 'view', 'export'];

/** The sample's loads, controls, source changes and refresh schedule: demo data, only in the mocks mode. */
const SAMPLE_LOADS: AdminLoad[] = [
  { id: 'load-2026-11-21', asOf: '2026-11-21', label: '21 Nov 2026', loadedAt: S.SEED_NOW, active: true, sample: true, rows: { gl_entries: 48210 }, controlsPassed: 11, controlsTotal: 12, watchItems: 1 },
  { id: 'load-2026-11-14', asOf: '2026-11-14', label: '14 Nov 2026', loadedAt: '2026-11-14T06:10:00.000Z', active: false, sample: true, rows: { gl_entries: 47890 }, controlsPassed: 12, controlsTotal: 12, watchItems: 0 },
];

export function createMockAccessRepository(store: MockStore): AccessRepository {
  const admin = () => {
    if (!store.access().role.parts.admin) throw new DataError('forbidden', 'The Data admin page needs “data.access:manage”.');
  };
  const control = (part: 'certify' | 'sources') => {
    if (!store.access().role[part]) throw new DataError('forbidden', part === 'certify' ? 'Signing off needs “data.kpis:certify”.' : 'Loads and sources need “data.connections:manage”.');
  };
  const reasoned = (reason: string) => {
    if (!reason.trim()) throw new DataError('needs_reason');
    return reason.trim();
  };
  let mappings: Mapping[] = [
    { id: 'm1', kind: 'company', brainId: 'co-development', business: 'Development', projects: null, version: 1 },
    { id: 'm2', kind: 'company', brainId: 'co-hospitality', business: 'Hospitality', projects: null, version: 1 },
  ];
  const signedOff = new Map<string, { by: string; at: string; reason: string }>();
  const kpiRow = (id: string): AdminKpi => {
    const k = store.kpi(id);
    const sign = signedOff.get(id);
    const review = k.cert === 'review';
    return {
      id: k.id, label: k.label, domain: k.domain, owner: k.owner, kind: 'balance', definition: `${k.label}, as the finance team defines it.`,
      signoffState: review ? 'under_review' : sign || k.cert === 'certified' ? 'certified' : 'reconciled',
      signoff: review ? 'Under review' : sign || k.cert === 'certified' ? 'Certified' : 'Reconciled, awaiting finance sign-off',
      reasons: review ? ['Control failed: bank reconciliation'] : [], canCertify: !review && !sign && k.cert !== 'certified',
      ...(sign ? { signedOffBy: sign.by, signedOffAt: sign.at, signedOffReason: sign.reason } : {}),
    };
  };
  let loads = structuredClone(SAMPLE_LOADS);
  let changes: SourceChange[] = [{ id: 1, kind: 'balance_moved', subject: 'Over 90 days', detail: 'The over-90-days receivable moved after a ledger re-statement.', kpis: ['AR_90'], status: 'open', at: S.SEED_NOW }];
  let schedule: ScheduleEntry[] = [{ id: 'c1', name: 'ERP extract drop', connector: 'sftp_extracts', connectorName: 'Extracts over SFTP', schedule: 'daily', scheduleTime: '06:00', enabled: true, status: 'ok', nextRunAt: null, lastRunAt: S.SEED_NOW, syncs: true }];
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
    presets: () => store.read(() => (admin(), store.roles.map<RolePreset>((r) => ({ id: r.id, name: r.name, scope: r.scope, levels: { ...r.levels }, parts: { ...r.parts }, certify: r.certify, sources: r.sources })))),
    createRole: (role, reason) =>
      store.write(() => {
        admin();
        reasoned(reason);
        const preset = store.roles.find((r) => r.id === role.preset);
        if (!preset) throw new DataError('invalid', 'Choose a preset.');
        if (store.roles.some((r) => r.id === role.id)) throw new DataError('invalid', 'A role with that id exists.');
        const made: Role = { ...structuredClone(preset), id: role.id, name: role.name, people: [], scope: role.scope ?? preset.scope };
        store.roles.push(made);
        store.audit('role.created', { type: 'role', id: role.id }, { after: made, reason: reason.trim() });
        return made;
      }),
    mappings: () => store.read(() => (admin(), structuredClone(mappings))),
    setMapping: (kind, brainId, items, reason) =>
      store.write(() => {
        admin();
        reasoned(reason);
        const before = mappings.filter((m) => m.kind === kind && m.brainId === brainId);
        mappings = mappings.filter((m) => !(m.kind === kind && m.brainId === brainId));
        const made = items.map<Mapping>((i, n) => ({ id: `m-${brainId}-${n}`, kind, brainId, business: i.business, projects: i.projects ?? null, version: 1 }));
        mappings.push(...made);
        store.audit('mapping.changed', { type: 'mapping', id: `${kind}:${brainId}` }, { before: before.map((m) => ({ business: m.business, projects: m.projects })), after: items, reason: reason.trim() });
        return made;
      }),
    mappingSuggestions: () =>
      store.read<MappingSuggestion[]>(() => {
        admin();
        const done = new Set(mappings.map((m) => `${m.kind}:${m.brainId}`));
        const all: MappingSuggestion[] = [
          { kind: 'company', brainId: 'co-construction', name: 'Construction', suggestion: { business: 'Construction' } },
          { kind: 'company', brainId: 'co-facilities', name: 'Facilities Management', suggestion: { business: 'Facilities Management' } },
          { kind: 'project', brainId: 'prj-new', name: 'Palm Annex', suggestion: null },
        ];
        return all.filter((s) => !done.has(`${s.kind}:${s.brainId}`));
      }),
    kpiCatalogue: () => store.read(() => (control('certify'), S.KPI_SEED.map((k) => kpiRow(k.id)))),
    certifyKpi: (kpi, reason) =>
      store.write(() => {
        control('certify');
        reasoned(reason);
        const row = kpiRow(kpi);
        if (row.signoffState === 'under_review') throw new DataError('invalid', 'This KPI does not reconcile on the current load, so it is under review and cannot be signed off.');
        signedOff.set(kpi, { by: store.me, at: store.iso(), reason: reason.trim() });
        store.audit('kpi.certified', { type: 'kpi', id: kpi }, { after: { signoff: 'certified' }, reason: reason.trim() });
        return kpiRow(kpi);
      }),
    loads: () => store.read(() => (control('sources'), structuredClone(loads))),
    loadControls: (load) =>
      store.read<LoadControl[]>(() => {
        control('sources');
        if (!loads.some((l) => l.id === load)) throw new DataError('not_found');
        return [
          { id: 'tb_ties', label: 'Trial balance ties to the ledger', source: 'Trial balance', status: 'pass' },
          { id: 'ar_ties', label: 'Receivables ledger ties to the control account', source: 'AR ageing', status: load === 'load-2026-11-21' ? 'fail' : 'pass' },
        ];
      }),
    activateLoad: (load, reason) =>
      store.write(() => {
        control('sources');
        reasoned(reason);
        if (!loads.some((l) => l.id === load)) throw new DataError('not_found');
        loads = loads.map((l) => ({ ...l, active: l.id === load }));
        store.audit('load.activated', { type: 'load', id: load }, { after: { active: load }, reason: reason.trim() });
      }),
    schedule: () => store.read(() => (control('sources'), structuredClone(schedule))),
    setSchedule: (connection, change, reason) =>
      store.write(() => {
        control('sources');
        reasoned(reason);
        if (!schedule.some((s) => s.id === connection)) throw new DataError('not_found');
        schedule = schedule.map((s) => (s.id === connection ? { ...s, ...change, schedule: change.schedule as RefreshSchedule } : s));
        store.audit('schedule.changed', { type: 'connection', id: connection }, { after: change, reason: reason.trim() });
      }),
    sourceChanges: () => store.read(() => (control('certify'), structuredClone(changes))),
    explainSourceChange: (id, reason) =>
      store.write(() => {
        control('certify');
        reasoned(reason);
        if (!changes.some((c) => c.id === id)) throw new DataError('not_found');
        changes = changes.map((c) => (c.id === id ? { ...c, status: 'explained' as const } : c));
        store.audit('source_change.explained', { type: 'source_change', id: String(id) }, { after: { status: 'explained' }, reason: reason.trim() });
      }),
  };
}
