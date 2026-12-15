/**
 * Sample data for the mocks, ported from the prototype's `public/prototypes/data-intelligence/data.js`.
 * Every figure here is invented, for review only. It is never used on a backend (CLAUDE.md rule 5): only
 * `createMockDataRepositories` reads it, and `createDataRepositories` picks the mocks only with an empty API base.
 */
import { levelFromLetter } from '../access';
import { DOMAINS } from '../types';
import type {
  Alert,
  Board,
  Case,
  ChecklistItem,
  DailyItem,
  Domain,
  EvidenceDescription,
  Id,
  Kpi,
  Lens,
  LensSubscription,
  Level,
  Lifecycle,
  Load,
  Message,
  ModuleId,
  NeedsYouItem,
  PartRights,
  Person,
  Persona,
  PersonaId,
  Playbook,
  Role,
  Room,
  Signal,
  Template,
  TrackedTask,
  Watch,
  Widget,
  WidgetSize,
} from '../types';

export const SEED_NOW = '2026-11-21T06:10:00.000Z';
const CREATED = '2026-11-01T09:00:00.000Z';

export const LOAD: Load = { id: 'load-2026-11-21', at: SEED_NOW, label: '21 Nov 2026, 06:10', stale: false };

const life = (createdBy: Id, at = CREATED): Lifecycle => ({ createdBy, createdAt: at, updatedAt: at, version: 1 });

/* ------------------------------------------------------------------ people */

export const PEOPLE: Person[] = [
  { id: 'rania', name: 'Rania Aziz', initials: 'RA', title: 'CFO', color: '#6B4FC8' },
  { id: 'yusuf', name: 'Yusuf Ali', initials: 'YA', title: 'CEO', color: '#12A39A' },
  { id: 'hana', name: 'Hana Qureshi', initials: 'HQ', title: 'Receivables', color: '#2D5BA8' },
  { id: 'omar', name: 'Omar Siddiqui', initials: 'OS', title: 'Finance controller', color: '#8A3B7A' },
  { id: 'leena', name: 'Leena Thomas', initials: 'LT', title: 'Finance controller', color: '#5C6370' },
  { id: 'karim', name: 'Karim Haddad', initials: 'KH', title: 'Head of Development & Delivery', color: '#2F6E4F' },
  { id: 'layla', name: 'Layla Khoury', initials: 'LK', title: 'Project lead, Tréppan Tower', color: '#B4572F' },
  { id: 'yousef', name: 'Yousef Saleh', initials: 'YS', title: 'Team member', color: '#7A5C2E' },
  { id: 'daniel', name: 'Daniel Pereira', initials: 'DP', title: 'Sales', color: '#5C6370' },
];

export const PERSONAS: Persona[] = [
  { id: 'cfo', person: 'rania', name: 'Rania Aziz', title: 'CFO', role: 'cfo', initials: 'RA' },
  { id: 'ceo', person: 'yusuf', name: 'Yusuf Ali', title: 'CEO', role: 'ceo', initials: 'YA' },
  { id: 'hod', person: 'karim', name: 'Karim Haddad', title: 'Head of department', role: 'hod', initials: 'KH' },
  { id: 'emp', person: 'yousef', name: 'Yousef Saleh', title: 'Team member', role: 'emp', initials: 'YS' },
];

export const personaOf = (id: PersonaId): Persona => PERSONAS.find((p) => p.id === id) as Persona;

/* ------------------------------------------------------------------ roles */
/* The CFO preset holds all four parts (design, section 14.1), managing lenses included. */

/** Domain levels as the prototype wrote them: one letter per domain, in `DOMAINS` order. */
const levels = (letters: string): Record<Domain, Level> =>
  Object.fromEntries(DOMAINS.map((d, i) => [d, levelFromLetter(letters[i] ?? 'N')])) as Record<Domain, Level>;
const parts = (p: Partial<PartRights>): PartRights => ({
  boards: false,
  publish: false,
  lens: false,
  lensManage: false,
  rooms: false,
  evidence: false,
  playbooks: false,
  admin: false,
  ...p,
});

export const ROLES: Role[] = [
  { id: 'cfo', name: 'CFO', people: ['rania'], scope: 'group', levels: levels('EEVEEEEEV'), parts: parts({ boards: true, publish: true, lens: true, lensManage: true, rooms: true, evidence: true, playbooks: true, admin: true }), certify: true, sources: false },
  { id: 'ceo', name: 'CEO', people: ['yusuf'], scope: 'group', levels: levels('VVVVVVVVV'), parts: parts({ boards: true, publish: true, lens: true, rooms: true, evidence: true }), certify: false, sources: false },
  { id: 'fc', name: 'Finance controller', people: ['omar', 'leena'], scope: 'group', levels: levels('VVVVEVVVV'), parts: parts({ boards: true, publish: true, lens: true, lensManage: true, rooms: true, evidence: true, playbooks: true }), certify: true, sources: true },
  { id: 'recv', name: 'Receivables', people: ['hana'], scope: 'company', levels: levels('NENNNTVNV'), parts: parts({ boards: true, lens: true, lensManage: true, rooms: true, evidence: true }), certify: false, sources: false },
  { id: 'hod', name: 'Head of department', people: ['karim'], scope: 'department', levels: levels('NTNNNTNNV'), parts: parts({ boards: true, publish: true, rooms: true, evidence: true, playbooks: true }), certify: false, sources: false },
  { id: 'lead', name: 'Project lead', people: ['layla'], scope: 'projects', levels: levels('NTNNNTNNV'), parts: parts({ boards: true, rooms: true, evidence: true }), certify: false, sources: false },
  { id: 'emp', name: 'Team member', people: ['yousef', 'daniel'], scope: 'projects', levels: levels('NTNNNTNNV'), parts: parts({ boards: true }), certify: false, sources: false },
];

/* ------------------------------------------------------------------ KPIs and figures */

export const MONTHS = ['Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov'];
const M = (xs: number[]) => xs.map((x) => x * 1e6);

type KpiSeed = Kpi & { value: number; prev: number; trend: number[] };
const K = (k: KpiSeed): KpiSeed => k;

export const KPI_SEED: KpiSeed[] = [
  K({ id: 'FREE_CASH', label: 'Free cash', domain: 'cash', unit: 'aed', value: 184.6e6, prev: 191.2e6, trend: M([201, 198, 196, 193, 191.2, 184.6]), up: true, owner: 'Treasury', cert: 'certified' }),
  K({ id: 'CASH_BALANCE', label: 'Cash', domain: 'cash', unit: 'aed', value: 312.4e6, prev: 309.9e6, trend: M([298, 301, 305, 307, 309.9, 312.4]), up: true, owner: 'Treasury', cert: 'certified' }),
  K({ id: 'ESCROW', label: 'Escrow and retention', domain: 'cash', unit: 'aed', value: 127.8e6, prev: 118.7e6, trend: M([97, 103, 109, 114, 118.7, 127.8]), up: true, owner: 'Treasury', cert: 'certified' }),
  K({ id: 'COLLECTIONS', label: 'Collections vs plan', domain: 'receivables', unit: 'pct', value: 82.5, prev: 86.1, target: 90, trend: [91, 90, 88, 87, 86.1, 82.5], up: true, owner: 'Receivables', cert: 'certified' }),
  K({ id: 'AR_OVERDUE', label: 'Receivables overdue', domain: 'receivables', unit: 'aed', value: 41.3e6, prev: 37.9e6, trend: M([31, 33, 34, 36, 37.9, 41.3]), up: false, owner: 'Receivables', cert: 'certified' }),
  K({ id: 'AR_90', label: 'Over 90 days', domain: 'receivables', unit: 'aed', value: 12.8e6, prev: 11.7e6, trend: M([8.9, 9.4, 10.1, 10.8, 11.7, 12.8]), up: false, owner: 'Receivables', cert: 'review' }),
  K({ id: 'DSO', label: 'Days sales outstanding', domain: 'receivables', unit: 'days', value: 64, prev: 59, target: 45, trend: [52, 54, 55, 57, 59, 64], up: false, owner: 'Receivables', cert: 'certified' }),
  K({ id: 'AP_DUE_30', label: 'Payables due in 30 days', domain: 'payables', unit: 'aed', value: 58.2e6, prev: 54.6e6, trend: M([49, 51, 50, 53, 54.6, 58.2]), up: false, owner: 'Payables', cert: 'certified' }),
  K({ id: 'UNRECONCILED', label: 'Unreconciled bank lines', domain: 'close', unit: 'count', value: 37, prev: 52, target: 0, trend: [44, 61, 58, 66, 52, 37], up: false, owner: 'Financial control', cert: 'certified' }),
  K({ id: 'OPEN_PERIODS', label: 'Periods not closed', domain: 'close', unit: 'count', value: 2, prev: 3, target: 1, trend: [3, 2, 3, 3, 3, 2], up: false, owner: 'Financial control', cert: 'certified' }),
  K({ id: 'NET_VAT', label: 'Net VAT', domain: 'vat', unit: 'aed', value: 3.9e6, prev: 4.3e6, trend: M([4.6, 4.9, 4.5, 4.4, 4.3, 3.9]), up: false, owner: 'Tax', cert: 'certified' }),
  K({ id: 'BUDGET_USED', label: 'Budget used', domain: 'projects', unit: 'pct', value: 71.4, prev: 69.0, trend: [58, 61, 63, 66, 69, 71.4], up: false, owner: 'Project finance', cert: 'certified' }),
  K({ id: 'SALES_VALUE', label: 'Sales value', domain: 'sales', unit: 'aed', value: 96.2e6, prev: 88.0e6, trend: M([71, 76, 80, 84, 88, 96.2]), up: true, owner: 'Sales', cert: 'certified' }),
  K({ id: 'GROSS_MARGIN', label: 'Gross margin', domain: 'profit', unit: 'pct', value: 31.2, prev: 32.0, trend: [33.1, 32.8, 32.4, 32.5, 32.0, 31.2], up: true, owner: 'Financial control', cert: 'certified' }),
  K({ id: 'WORK_OPEN', label: 'Open tasks', domain: 'work', unit: 'count', value: 69, prev: 72, trend: [81, 78, 76, 74, 72, 69], up: false, owner: 'Brain', cert: 'work' }),
  K({ id: 'WORK_BLOCKED', label: 'Blocked tasks', domain: 'work', unit: 'count', value: 9, prev: 7, trend: [6, 5, 7, 8, 7, 9], up: false, owner: 'Brain', cert: 'work' }),
];

/** Figures for a slice other than the group, where the sample has them. */
export const SLICE_FIGURES: { kpi: Id; slice: string; value: number; prev: number; trend: number[]; target?: number }[] = [
  { kpi: 'COLLECTIONS', slice: 'Tréppan Tower', value: 78.4, prev: 84.0, trend: [93, 92, 90, 88, 84, 78.4], target: 90 },
  { kpi: 'COLLECTIONS', slice: 'Maimoon Gardens', value: 84.0, prev: 86.5, trend: [92, 91, 90, 88, 86.5, 84.0], target: 90 },
  { kpi: 'COLLECTIONS', slice: 'Tréppan Serenique', value: 88.6, prev: 90.1, trend: [94, 93, 92, 91, 90.1, 88.6], target: 90 },
  { kpi: 'COLLECTIONS', slice: 'Hatimi Residences', value: 93.1, prev: 92.0, trend: [90, 91, 91, 92, 92.0, 93.1], target: 90 },
  { kpi: 'COLLECTIONS', slice: 'Tréppan Living Privé', value: 95.2, prev: 94.0, trend: [92, 93, 93, 94, 94.0, 95.2], target: 90 },
  { kpi: 'BUDGET_USED', slice: 'Tréppan Serenique', value: 71.4, prev: 74.0, trend: [62, 66, 70, 73, 74.0, 71.4], target: 70 },
  { kpi: 'ESCROW', slice: 'Hatimi Residences', value: 12.4e6, prev: 12.0e6, trend: M([9.2, 9.6, 10.4, 11.1, 12.0, 12.4]) },
];

export const PROJECTS = [
  { name: 'Tréppan Tower', company: 'Tréppan Developments', nov: 78.4, oct: 84.0 },
  { name: 'Maimoon Gardens', company: 'Fakhruddin Properties', nov: 84.0, oct: 86.5 },
  { name: 'Tréppan Serenique', company: 'Tréppan Developments', nov: 88.6, oct: 90.1 },
  { name: 'Hatimi Residences', company: 'Fakhruddin Properties', nov: 93.1, oct: 92.0 },
  { name: 'Tréppan Living Privé', company: 'Tréppan Developments', nov: 95.2, oct: 94.0 },
];

export const OVERDUE = [
  { unit: 'TT-2304', project: 'Tréppan Tower', due: '10 Oct', days: 42, amount: 1120000, status: 'Notice sent 1 Dec' },
  { unit: 'TT-1810', project: 'Tréppan Tower', due: '15 Oct', days: 37, amount: 865500, status: 'Broker hold' },
  { unit: 'MG-0611', project: 'Maimoon Gardens', due: '1 Nov', days: 20, amount: 410000, status: 'Promise to pay 5 Dec' },
  { unit: 'TT-0907', project: 'Tréppan Tower', due: '5 Nov', days: 16, amount: 742300, status: 'Notice sent 1 Dec' },
  { unit: 'TS-1202', project: 'Tréppan Serenique', due: '10 Nov', days: 11, amount: 388000, status: 'Reminder sent' },
  { unit: 'HR-0403', project: 'Hatimi Residences', due: '18 Nov', days: 3, amount: 214000, status: 'Due reminder' },
];

export const ENTITIES = [
  { name: 'Fakhruddin Properties', state: 'Closed', note: 'Reconciled' },
  { name: 'Tréppan Developments', state: 'Open', note: '21 bank lines open' },
  { name: 'Fakhruddin Facilities', state: 'Open', note: '12 bank lines open' },
  { name: 'Tréppan Hospitality', state: 'Late', note: '4 bank lines open' },
  { name: 'Fakhruddin Holdings UK', state: 'Closed', note: 'Reconciled' },
  { name: 'Fakhruddin Construction', state: 'Open', note: 'Accruals due 3 Dec' },
];

export const VAT_RETURNS = [
  { entity: 'Fakhruddin Properties', period: 'Oct', net: 2.4e6, state: 'Paid', why: '' },
  { entity: 'Tréppan Developments', period: 'Oct', net: 1.5e6, state: 'Blocked', why: 'Input tax on the façade variation claimed twice' },
  { entity: 'Fakhruddin Facilities', period: 'Oct', net: 0.31e6, state: 'Clearing', why: 'Filed 28 Nov, not yet confirmed' },
  { entity: 'Tréppan Hospitality', period: 'Q3', net: -6.2e6, state: 'Variance', why: 'Refund claimed is AED 0.4M above the ledger' },
];

export const CHECKLIST: ChecklistItem[] = [
  { id: 'c1', area: 'Bank reconciliation', title: 'Match the Tréppan Tower escrow lines to the ledger', owner: 'hana', due: 'Today', state: 'late' },
  { id: 'c2', area: 'Bank reconciliation', title: 'Reconcile the Mashreq operating account', owner: 'omar', due: 'Tomorrow', state: 'open' },
  { id: 'c3', area: 'Payables', title: 'Approve the contractor invoices for October work', owner: 'rania', due: 'Today', state: 'open' },
  { id: 'c5', area: 'VAT', title: 'Refile the October return with corrected input tax', owner: 'leena', due: '4 Dec', state: 'blocked' },
  { id: 'c6', area: 'Accruals', title: 'Book the site cost accruals for November', owner: 'hana', due: '3 Dec', state: 'open' },
  { id: 'c8', area: 'Bank reconciliation', title: 'Reconcile the Emirates NBD operating account', owner: 'omar', due: '1 Dec', state: 'done' },
];

/* ------------------------------------------------------------------ widgets */

const kpiDomain = (kpi: Id): Domain => (KPI_SEED.find((k) => k.id === kpi) as KpiSeed).domain;
const kpiLabel = (kpi: Id): string => (KPI_SEED.find((k) => k.id === kpi) as KpiSeed).label;
const W = (id: Id, type: Widget['type'], kpi: Id, extra: Partial<Widget> = {}): Widget => ({
  id,
  type,
  kpi,
  title: extra.title ?? kpiLabel(kpi),
  request: extra.request ?? { kpi, slice: 'Group' },
  route: extra.route ?? 'certified',
  domain: kpiDomain(kpi),
  ...(extra.wide ? { wide: true } : {}),
});

export const WIDGETS: Widget[] = [
  W('w-free-cash', 'kpi', 'FREE_CASH'),
  W('w-cash', 'kpi', 'CASH_BALANCE'),
  W('w-escrow', 'kpi', 'ESCROW'),
  W('w-collections', 'kpi', 'COLLECTIONS'),
  W('w-ar', 'kpi', 'AR_OVERDUE'),
  W('w-ar90', 'kpi', 'AR_90'),
  W('w-dso', 'kpi', 'DSO'),
  W('w-ap', 'kpi', 'AP_DUE_30'),
  W('w-unrec', 'kpi', 'UNRECONCILED'),
  W('w-periods', 'kpi', 'OPEN_PERIODS'),
  W('w-vat', 'kpi', 'NET_VAT'),
  W('w-budget', 'kpi', 'BUDGET_USED'),
  W('w-sales', 'kpi', 'SALES_VALUE'),
  W('w-margin', 'kpi', 'GROSS_MARGIN'),
  W('w-work-open', 'kpi', 'WORK_OPEN'),
  W('w-work-blocked', 'kpi', 'WORK_BLOCKED'),
  W('w-coll-project', 'bar', 'COLLECTIONS', { title: 'Collections vs plan by project', request: { kpi: 'COLLECTIONS', groupBy: 'project' } }),
  W('w-coll-company', 'bar', 'COLLECTIONS', { title: 'Collections vs plan by company', request: { kpi: 'COLLECTIONS', groupBy: 'company' } }),
  W('w-coll-trend', 'line', 'COLLECTIONS', { title: 'Collections trend, % of plan', request: { kpi: 'COLLECTIONS', groupBy: 'month' } }),
  W('w-coll-lastyear', 'bar', 'COLLECTIONS', { title: 'Collections by project, this year and last', route: 'composed', request: { kpi: 'COLLECTIONS', groupBy: 'project', compare: 'last_year' } }),
  W('w-overdue', 'table', 'AR_OVERDUE', { title: 'Overdue instalments', wide: true, request: { kpi: 'AR_OVERDUE', groupBy: 'unit' } }),
  W('w-ageing', 'columns', 'AR_OVERDUE', { title: 'Overdue by age (AED M)', request: { kpi: 'AR_OVERDUE', groupBy: 'age' } }),
  W('w-cash-trend', 'columns', 'FREE_CASH', { title: 'Free cash at month end (AED M)', request: { kpi: 'FREE_CASH', groupBy: 'month' } }),
  W('w-close', 'list', 'OPEN_PERIODS', { title: 'November close by entity', request: { kpi: 'OPEN_PERIODS', groupBy: 'entity' } }),
  W('w-vat-returns', 'table', 'NET_VAT', { title: 'VAT returns', request: { kpi: 'NET_VAT', groupBy: 'entity' } }),
  W('w-checklist', 'checklist', 'UNRECONCILED', { title: 'Month-end checklist', wide: true, request: { kpi: 'UNRECONCILED', groupBy: 'item' } }),
];

export const COLUMNS: Record<Id, { labels: string[]; values: number[] }> = {
  'w-ageing': { labels: ['Current', '1–30', '31–60', '61–90', '90+'], values: [18.4, 9.1, 6.2, 4.8, 12.8] },
  'w-cash-trend': { labels: MONTHS, values: [201, 198, 196, 193, 191.2, 184.6] },
};

/* ------------------------------------------------------------------ boards and templates */

let refSeq = 0;
const page = (id: Id, name: string, widgets: Id[]) => ({
  id,
  name,
  filters: {},
  widgets: widgets.map((w, i) => {
    const def = WIDGETS.find((x) => x.id === w) as Widget;
    const size: WidgetSize = def.type === 'kpi' ? 'kpi' : def.wide ? 'wide' : 'half';
    return { id: `wr-${++refSeq}`, widget: w, position: i, size };
  }),
});

type BoardSeed = Omit<Board, keyof Lifecycle | 'followers' | 'defaultPage'> & { followers?: number };
const B = (b: BoardSeed, by: Id): Board => ({ ...life(by), defaultPage: 0, followers: b.followers ?? (b.following ? 3 : 1), ...b });

export const BOARDS: Board[] = [
  B({ id: 'recv', title: 'Receivables and collections', owner: 'hana', scope: 'group', certified: true, certifiedBy: 'hana', following: true, pages: [page('recv-p1', 'Overview', ['w-collections', 'w-ar', 'w-ar90', 'w-dso', 'w-coll-project', 'w-coll-trend', 'w-overdue']), page('recv-p2', 'By project', ['w-coll-project', 'w-overdue']), page('recv-p3', 'Ageing', ['w-ar90', 'w-ageing'])] }, 'hana'),
  B({ id: 'cash', title: 'Cash position', owner: 'omar', scope: 'group', certified: true, certifiedBy: 'omar', following: true, pages: [page('cash-p1', 'Overview', ['w-free-cash', 'w-cash', 'w-escrow', 'w-ap', 'w-cash-trend'])] }, 'omar'),
  B({ id: 'close', title: 'Close & compliance', owner: 'omar', scope: 'group', certified: true, certifiedBy: 'omar', following: true, pages: [page('close-p1', 'Overview', ['w-periods', 'w-unrec', 'w-vat', 'w-ap', 'w-close', 'w-vat-returns', 'w-checklist'])] }, 'omar'),
  B({ id: 'group', title: 'Group position by company', owner: 'rania', scope: 'mine', certified: false, following: false, pages: [page('group-p1', 'Overview', ['w-free-cash', 'w-collections', 'w-margin', 'w-sales', 'w-coll-company'])] }, 'rania'),
  B({ id: 'pack', title: 'Board pack, November', owner: 'omar', scope: 'group', certified: true, certifiedBy: 'omar', following: false, pages: [page('pack-p1', 'Overview', ['w-free-cash', 'w-collections', 'w-margin', 'w-cash-trend'])] }, 'omar'),
  B({ id: 'weekly', title: 'Finance · weekly', owner: 'karim', scope: 'department', certified: false, following: false, locked: true, pages: [page('weekly-p1', 'Overview', ['w-work-open', 'w-work-blocked', 'w-unrec'])] }, 'karim'),
];

/**
 * Who follows each board: following is per person (a board's `following` is answered for the reader). The CFO keeps
 * Cash, Receivables and Close & compliance (design 5.4); the CEO the board pack; Karim his department's board.
 */
export const BOARD_FOLLOWS: Record<Id, Id[]> = {
  recv: ['rania', 'hana', 'layla'],
  cash: ['rania', 'yusuf', 'omar'],
  close: ['rania', 'omar', 'leena'],
  group: [],
  pack: ['yusuf'],
  weekly: ['karim'],
};

export const TEMPLATES: Template[] = [
  { id: 't-cash', title: 'Cash position', question: 'How much cash, and how much is free?', widgets: ['w-free-cash', 'w-cash', 'w-escrow', 'w-cash-trend'] },
  { id: 't-recv', title: 'Receivables and collections', question: 'Are buyers paying on time, by project?', widgets: ['w-collections', 'w-ar', 'w-coll-project', 'w-overdue'] },
  { id: 't-pay', title: 'Payables', question: 'What do we owe, and what falls due?', widgets: ['w-ap'] },
  { id: 't-proj', title: 'Project finance', question: 'Is each project within budget?', widgets: ['w-budget'] },
  { id: 't-sales', title: 'Sales', question: 'What are we selling, at what value?', widgets: ['w-sales', 'w-margin'] },
  { id: 't-vat', title: 'VAT', question: 'What do we owe, and what is held?', widgets: ['w-vat', 'w-vat-returns'] },
  { id: 't-close', title: 'Month-end close', question: 'Which entities have closed?', widgets: ['w-periods', 'w-close'] },
  { id: 't-recon', title: 'Bank reconciliation', question: 'Is every bank line matched?', widgets: ['w-unrec', 'w-checklist'] },
  { id: 't-cfo', title: 'Close & compliance', question: 'CFO board: entities, VAT, checklist', widgets: ['w-periods', 'w-unrec', 'w-vat', 'w-close', 'w-vat-returns', 'w-checklist'] },
  { id: 't-work', title: 'Delivery against plan', question: 'Department work board', widgets: ['w-work-open', 'w-work-blocked'] },
];

/** Keywords that turn a sentence into tiles (Databoards "from a sentence" and "shape by prompt"). */
export const SENTENCE_TILES: [RegExp, Id][] = [
  [/collect|plan/, 'w-collections'], [/overdue|arrears|instal/, 'w-ar'], [/90 days|arrears/, 'w-ar90'], [/dso|days sales/, 'w-dso'], [/cash/, 'w-cash'], [/escrow/, 'w-escrow'], [/payable|owe/, 'w-ap'],
  [/vat|tax/, 'w-vat'], [/budget/, 'w-budget'], [/sales/, 'w-sales'], [/margin|profit/, 'w-margin'], [/reconcil|bank/, 'w-unrec'], [/task|work/, 'w-work-open'],
  [/collect.*project|by project|worst/, 'w-coll-project'], [/trend/, 'w-coll-trend'], [/overdue|instal/, 'w-overdue'], [/vat|tax/, 'w-vat-returns'], [/close|closing/, 'w-close'], [/checklist|month.end/, 'w-checklist'],
];
export const SHAPE_TILES: [RegExp, Id][] = [[/compan/, 'w-coll-company'], [/last year|compare/, 'w-coll-lastyear'], [/\bage\b|ageing|aging/, 'w-ageing'], [/cash/, 'w-free-cash']];

/* ------------------------------------------------------------------ Data Lens */

const LENS = (l: Omit<Lens, keyof Lifecycle>, by: Id): Lens => ({ ...life(by), ...l });
const aud = (...groups: string[]) => ({ groups, people: [] });

export const LENSES: Lens[] = [
  LENS({ id: 'collections', kpi: 'COLLECTIONS', goal: { op: 'min', value: 90 }, name: 'Collections against plan', kind: 'plan', objective: 'Every project collects at least 90% of the instalments due each month', watches: { boards: ['recv'], kpis: ['COLLECTIONS'], tables: ['instalment_schedule'] }, rule: { kind: 'plan', text: 'Plan against actual, by project', threshold: 90 }, slice: 'project', audience: aud('The KPI’s owner', 'Project leads', 'Board followers', 'CFO as fallback'), escalateAfterDays: 7, owner: 'Receivables', status: 'active', holds: false }, 'hana'),
  LENS({ id: 'arrears', kpi: 'AR_90', goal: { op: 'norise' }, name: 'Arrears trend', kind: 'trend', objective: 'Arrears over 90 days do not rise three months running', watches: { boards: [], kpis: ['AR_90'], tables: ['instalment_schedule'] }, rule: { kind: 'trend', text: 'Trend over three month ends' }, slice: 'project', audience: aud('The KPI’s owner'), escalateAfterDays: 14, owner: 'Receivables', status: 'active', holds: false }, 'hana'),
  LENS({ id: 'runway', kpi: 'FREE_CASH', goal: { op: 'min', value: 190e6 }, name: 'Liquidity runway', kind: 'threshold', objective: 'Free cash covers the next 13 weeks of committed outflows', watches: { boards: ['cash'], kpis: ['FREE_CASH'], tables: ['scheduled_payments'] }, rule: { kind: 'threshold', text: 'Weeks covered at least 13', threshold: 13 }, slice: 'company', audience: aud('The KPI’s owner', 'CFO as fallback'), escalateAfterDays: 3, owner: 'Treasury', status: 'active', holds: false }, 'omar'),
  LENS({ id: 'recon', kpi: 'UNRECONCILED', goal: { op: 'max', value: 40 }, name: 'Bank lines unmatched', kind: 'reconciliation', objective: 'No bank line stays unmatched for more than five days', watches: { boards: [], kpis: ['UNRECONCILED'], tables: ['bank', 'ledger'] }, rule: { kind: 'reconciliation', text: 'Age of unmatched lines', threshold: 5 }, slice: 'account', audience: aud('The KPI’s owner'), escalateAfterDays: 5, owner: 'Financial control', status: 'active', holds: true }, 'omar'),
  LENS({ id: 'restated', kpi: 'OPEN_PERIODS', goal: { op: 'max', value: 2 }, name: 'Restated closed months', kind: 'restatement', objective: 'A closed month’s figures do not change between loads', watches: { boards: [], kpis: ['OPEN_PERIODS'], tables: ['closed_periods'] }, rule: { kind: 'restatement', text: 'Compare closed months load to load' }, slice: 'company', audience: aud('The KPI’s owner', 'CFO as fallback'), escalateAfterDays: 0, owner: 'Financial control', status: 'active', holds: true }, 'omar'),
  LENS({ id: 'sources', kpi: 'COLLECTIONS', goal: { op: 'none' }, name: 'Source changes', kind: 'quality', objective: 'Every new value or column in a source is explained before re-certification', watches: { boards: [], kpis: ['COLLECTIONS'], tables: ['*'] }, rule: { kind: 'quality', text: 'New values and columns' }, slice: 'account', audience: aud('The KPI’s owner'), escalateAfterDays: 3, owner: 'Data administrator', status: 'active', holds: false }, 'omar'),
  LENS({ id: 'budget', kpi: 'BUDGET_USED', goal: { op: 'max', value: 80 }, name: 'Budget used', kind: 'threshold', objective: 'No project spends more than 80% of budget before 70% of progress', watches: { boards: [], kpis: ['BUDGET_USED'], tables: [] }, rule: { kind: 'threshold', text: 'Budget used against progress', threshold: 80 }, slice: 'project', audience: aud('Project leads', 'The KPI’s owner'), escalateAfterDays: 7, owner: 'Project finance', status: 'active', holds: true }, 'karim'),
  /* A proposal awaiting approval (Data Lens: approve or reject). */
  LENS({ id: 'dso', kpi: 'DSO', goal: { op: 'max', value: 60 }, name: 'Days sales outstanding', kind: 'threshold', objective: 'Buyers pay within 60 days of the instalment falling due', watches: { boards: ['recv'], kpis: ['DSO'], tables: ['instalment_schedule'] }, rule: { kind: 'threshold', text: 'Days sales outstanding at most 60', threshold: 60 }, slice: 'company', audience: aud('The KPI’s owner', 'CFO as fallback'), escalateAfterDays: 7, owner: 'Receivables', status: 'proposed', holds: false }, 'yusuf'),
];

const day = (d: number) => `2026-11-${String(d).padStart(2, '0')}T08:00:00.000Z`;

export const SIGNALS: Signal[] = [
  { id: 's1', lens: 'collections', kpi: 'COLLECTIONS', severity: 3, headline: 'Tréppan Tower collections below plan', slice: 'Tréppan Tower', state: 'escalated', since: day(14), loads: 3, owner: 'hana', series: [93, 92, 90, 88, 84, 78.4], objective: 90 },
  { id: 's2', lens: 'runway', kpi: 'FREE_CASH', severity: 3, headline: 'Free cash covers fewer weeks than the objective', slice: 'Group', state: 'persisting', since: day(18), loads: 4, owner: 'rania', series: [15, 15, 14, 13, 12, 11], objective: 13, measure: 'weeks covered' },
  { id: 's3', lens: 'arrears', kpi: 'AR_90', severity: 2, headline: 'Maimoon Gardens arrears over 90 days rising', slice: 'Maimoon Gardens', state: 'new', since: day(21), loads: 1, owner: 'hana', series: [1.1, 1.3, 1.6, 1.8, 2.1, 2.6], measure: 'AED M' },
  { id: 's4', lens: 'sources', kpi: 'COLLECTIONS', severity: 2, headline: 'New instalment status “Broker hold”', slice: 'Sales system', state: 'new', since: day(21), loads: 1, owner: 'omar', about: 'source' },
  { id: 's5', lens: 'collections', kpi: 'COLLECTIONS', severity: 2, headline: 'Tréppan Serenique collections below plan', slice: 'Tréppan Serenique', state: 'acknowledged', since: day(19), loads: 2, owner: 'hana', series: [94, 93, 92, 91, 90.1, 88.6], objective: 90 },
  { id: 's6', lens: 'sources', kpi: 'AP_DUE_30', severity: 1, headline: 'New column “retention_flag” on vendor invoices', slice: 'ERP payables', state: 'new', since: day(21), loads: 1, owner: 'omar', about: 'source' },
];

/** The signed-in person's own alerts and watches belong to the CFO in the sample. */
export const ALERTS: Alert[] = [
  { ...life('rania'), id: 'al1', owner: 'rania', widget: 'w-coll-project', kpi: 'COLLECTIONS', slice: 'Any project', op: 'below', value: 85, frequency: 'first_load', alsoTell: ['hana'], channels: ['app', 'email'], status: 'on' },
];
export const WATCHES: Watch[] = [
  { ...life('rania'), id: 'wt1', owner: 'rania', widget: 'w-coll-project', sources: ['rooms', 'meetings', 'tasks'], about: 'Any project', frequency: 'digest' },
];
export const SUBSCRIPTIONS: LensSubscription[] = [{ lens: 'collections', widget: 'w-coll-project', owner: 'rania' }];

/* ------------------------------------------------------------------ Datarooms */

export const ROOMS: Room[] = [
  {
    ...life('rania', day(14)),
    id: 'tt',
    title: 'Tréppan Tower collections below plan',
    description: 'Why Tréppan Tower is collecting below plan, and what we do about the broker-sold units.',
    subject: { kind: 'signal', ref: 's1' },
    kpi: 'COLLECTIONS',
    slice: 'Tréppan Tower',
    scope: [{ domain: 'receivables', ref: 'Tréppan Developments' }],
    owner: 'rania',
    members: [
      { person: 'rania', role: 'CFO · opened the room' },
      { person: 'yusuf', role: 'CEO' },
      { person: 'hana', role: 'Receivables · KPI owner' },
      { person: 'layla', role: 'Project lead, Tréppan Tower' },
    ],
    state: 'decision_proposed',
    decision: { text: 'Hold the broker incentive while collections are below plan', by: 'rania', evidence: [{ kind: 'answer', ref: 'm2', label: 'The answer card above' }, { kind: 'figure', ref: 'COLLECTIONS', label: 'The shared chart' }], agreed: ['yusuf'], disagreed: [] },
    filedUnder: { kind: 'department', ref: 'Receivables' },
    tasks: ['FIN-41'],
    unread: 2,
  },
  {
    ...life('karim', day(20)),
    id: 'hatimi',
    title: 'Hatimi escrow release',
    description: 'Whether the Hatimi retention can be released once the building completion certificate is in.',
    subject: { kind: 'figure', ref: 'ESCROW' },
    kpi: 'ESCROW',
    slice: 'Hatimi Residences',
    scope: [{ domain: 'cash', ref: 'Fakhruddin Properties' }],
    owner: 'karim',
    members: [
      { person: 'karim', role: 'Head of Development & Delivery · opened the room' },
      { person: 'rania', role: 'CFO' },
    ],
    state: 'discussing',
    filedUnder: { kind: 'project', ref: 'Hatimi Residences' },
    tasks: [],
    unread: 0,
  },
  /* Datarooms: a closed room (reopenable), one closed long ago (kept as the record), and a department room the CFO is not in. */
  {
    ...life('rania', day(6)),
    id: 'close-q3',
    title: 'Unreconciled bank lines before the close',
    description: 'What we clear before the November close, and who signs off the exceptions.',
    subject: { kind: 'figure', ref: 'UNRECONCILED' },
    kpi: 'UNRECONCILED',
    slice: 'Group',
    scope: [{ domain: 'close', ref: 'Group' }],
    owner: 'rania',
    members: [
      { person: 'rania', role: 'CFO · opened the room' },
      { person: 'omar', role: 'Finance controller' },
    ],
    state: 'closed',
    decision: { text: 'Clear every Emirates NBD line before the close; exceptions go to the finance controller', by: 'rania', evidence: [{ kind: 'figure', ref: 'UNRECONCILED', label: 'The shared chart' }, { kind: 'transactions', ref: 'UNRECONCILED', label: 'Transactions behind the figure' }], agreed: ['omar'], disagreed: [], recordedAt: day(12) },
    outcome: 'decision',
    filedUnder: { kind: 'department', ref: 'Finance' },
    tasks: ['FIN-37'],
    unread: 0,
    closedAt: day(12),
  },
  {
    ...life('rania', '2026-09-28T08:00:00.000Z'),
    id: 'vat-timing',
    title: 'VAT return timing for the property companies',
    subject: { kind: 'blank', ref: '' },
    kpi: 'NET_VAT',
    slice: 'Group',
    scope: [{ domain: 'vat', ref: 'Group' }],
    owner: 'rania',
    members: [
      { person: 'rania', role: 'CFO · opened the room' },
      { person: 'leena', role: 'Finance controller' },
    ],
    state: 'closed',
    outcome: 'none',
    filedUnder: { kind: 'department', ref: 'Finance' },
    tasks: [],
    unread: 0,
    closedAt: '2026-10-05T08:00:00.000Z',
  },
  {
    ...life('hana', day(19)),
    id: 'broker-units',
    title: 'Broker-sold units falling overdue',
    subject: { kind: 'figure', ref: 'AR_OVERDUE' },
    kpi: 'AR_OVERDUE',
    slice: 'Group',
    scope: [{ domain: 'receivables', ref: 'Group' }],
    owner: 'hana',
    members: [
      { person: 'hana', role: 'Receivables · opened the room' },
      { person: 'omar', role: 'Finance controller' },
    ],
    state: 'discussing',
    filedUnder: { kind: 'department', ref: 'Receivables' },
    tasks: [],
    unread: 0,
  },
];

export const MESSAGES: Message[] = [
  { id: 'm1', room: 'tt', author: 'rania', at: '2026-11-21T09:12:00.000Z', text: 'Third load below plan. Before we change anything, who is overdue and by how much?', evidence: [] },
  { id: 'm2', room: 'tt', author: 'yusuf', at: '2026-11-21T09:20:00.000Z', card: { route: 'certified', title: 'Buyers more than 30 days overdue', value: '14 buyers · AED 9.6M', note: 'Six bought through the same broker.', widget: 'w-overdue' }, evidence: [{ kind: 'figure', ref: 'AR_OVERDUE', label: 'Receivables overdue' }] },
  { id: 'm3', room: 'hatimi', author: 'karim', at: '2026-11-20T15:00:00.000Z', text: 'Can the retention be released once the BCC is in?', evidence: [] },
  /* Datarooms: figures put in messages (live, snapshot, expired live) and a message held for stating a figure. */
  { id: 'm4', room: 'tt', author: 'hana', at: '2026-11-21T09:40:00.000Z', text: 'The shared figure, live for the week so we all read the same load.', evidence: [], data: { widget: 'w-collections', kpi: 'COLLECTIONS', slice: 'Tréppan Tower', title: 'Collections vs plan, Tréppan Tower', mode: 'live', days: 7, load: LOAD, until: '2026-11-28T09:40:00.000Z', status: 'live', values: { unit: 'pct', value: 78.4, prev: 84.0, trend: [93, 92, 90, 88, 84, 78.4], target: 90, load: LOAD } } },
  { id: 'm5', room: 'tt', author: 'layla', at: '2026-11-21T10:05:00.000Z', text: 'Broker units are about 6 of the 14 overdue buyers.', evidence: [], held: true },
  { id: 'm6', room: 'hatimi', author: 'rania', at: '2026-11-18T11:00:00.000Z', text: 'Free cash when we last spoke about the release.', evidence: [], data: { widget: 'w-free-cash', kpi: 'FREE_CASH', slice: 'Group', title: 'Free cash', mode: 'live', days: 1, load: { id: 'load-2026-11-18', at: '2026-11-18T06:10:00.000Z', label: '18 Nov 2026, 06:10', stale: false }, until: '2026-11-19T11:00:00.000Z', status: 'expired', values: { unit: 'aed', value: 186.0e6, prev: 191.2e6, trend: [201e6, 198e6, 196e6, 193e6, 191.2e6, 186.0e6], load: { id: 'load-2026-11-19', at: '2026-11-19T06:10:00.000Z', label: '19 Nov 2026, 06:10', stale: false } } } },
  { id: 'm7', room: 'hatimi', author: 'rania', at: '2026-11-21T08:30:00.000Z', text: 'Hatimi escrow on today’s load, for the record.', evidence: [], data: { widget: 'w-escrow', kpi: 'ESCROW', slice: 'Hatimi Residences', title: 'Escrow and retention, Hatimi Residences', mode: 'snapshot', load: LOAD, status: 'snapshot', values: { unit: 'aed', value: 12.4e6, prev: 12.0e6, trend: [9.2e6, 9.6e6, 10.4e6, 11.1e6, 12.0e6, 12.4e6], load: LOAD } } },
  { id: 'm8', room: 'close-q3', author: 'omar', at: '2026-11-08T10:00:00.000Z', text: 'Emirates NBD is the bulk of what is open; Mashreq is nearly done.', evidence: [] },
  { id: 'm9', room: 'broker-units', author: 'hana', at: '2026-11-19T12:00:00.000Z', text: 'Which brokers do the late buyers come through?', evidence: [] },
];

/* ------------------------------------------------------------------ Evidence */

export const TASKS: TrackedTask[] = [
  { id: 'FIN-41', title: 'Collect the overdue Tréppan Tower instalments', project: 'Tréppan Tower › Sales and collections', owner: 'hana', raiser: 'rania', watchers: ['karim'], due: '5 Dec', state: 'awaiting_evidence', kpi: 'COLLECTIONS', slice: 'Tréppan Tower', atRaise: 78.4, now: 78.4, target: 90, room: 'tt' },
  { id: 'FIN-37', title: 'Reconcile the Emirates NBD operating account', project: 'Finance operations › Close', owner: 'omar', raiser: 'rania', watchers: [], due: '1 Dec', state: 'verified', kpi: 'UNRECONCILED', slice: 'Group', atRaise: 52, now: 37, target: 40 },
  { id: 'TS-112', title: 'Bring Tréppan Serenique spending back within budget', project: 'Tréppan Serenique › Cost control', owner: 'yousef', raiser: 'karim', watchers: ['karim'], due: '12 Dec', state: 'in_progress', kpi: 'BUDGET_USED', slice: 'Tréppan Serenique', atRaise: 74.0, now: 71.4, target: 70 },
];

export const EVIDENCE_DESCRIPTIONS: EvidenceDescription[] = [
  { ...life('rania'), task: 'FIN-41', what: 'Collections against plan for Tréppan Tower reach their target, and the overdue buyers have been sent notices.', where: [{ kind: 'figure', label: 'The figure' }, { kind: 'bank', label: 'Tréppan Tower escrow bank lines' }, { kind: 'mail', label: 'The Receivables mailbox' }], by: '2026-12-05', confirm: 'hana', draftedFrom: 'room' },
  { ...life('rania'), task: 'FIN-37', what: 'Every Emirates NBD line for November is matched to the ledger.', where: [{ kind: 'bank', label: 'Bank lines' }, { kind: 'ledger', label: 'The ledger' }], by: '2026-12-01', confirm: 'omar', draftedFrom: 'checklist' },
  { ...life('karim'), task: 'TS-112', what: 'Budget used on Tréppan Serenique is within its target.', where: [{ kind: 'figure', label: 'The figure' }, { kind: 'documents', label: 'The project’s purchase orders' }], by: '2026-12-12', confirm: 'karim', draftedFrom: 'meeting' },
];

const CASE = (c: Omit<Case, keyof Lifecycle>, by: Id): Case => ({ ...life(by, day(20)), ...c });

export const CASES: Case[] = [
  CASE({ id: 'fin41', kind: 'task_done', task: 'FIN-41', subject: 'Collect the overdue Tréppan Tower instalments', meta: 'Hana Qureshi · 21 Nov', verdict: 'not_yet', reviewer: 'rania', scope: { kpi: 'COLLECTIONS', slice: 'Tréppan Tower' }, load: LOAD,
    summary: 'Notices went out and 11 buyers paid, but collections stand at 78.4% against a 90% target on the 21 Nov load.',
    assertions: [{ verdict: 'supported', text: 'Notices were sent to the overdue buyers' }, { verdict: 'contradicted', text: 'Collections reach 90%: 78.4% on 21 Nov, tolerance 1 point', scope: { kpi: 'COLLECTIONS', slice: 'Tréppan Tower' } }, { verdict: 'supported', text: 'Receipts arrived after the notices' }],
    artifacts: [
      { kind: 'mail', title: 'Overdue notice sent to 14 buyers', where: 'Receivables mailbox · 19 Nov', side: 'for' },
      { kind: 'bank', title: '11 instalment receipts matched', where: 'Tréppan Tower escrow · 19–21 Nov', side: 'for', scope: { domain: 'cash' } },
      { kind: 'meeting', title: '“Notices went to all overdue buyers”', where: 'Collections stand-up · 20 Nov', side: 'for' },
      { kind: 'figure', title: 'Collections vs plan 78.4%, target 90%', where: 'Load of 21 Nov · certified', side: 'against', scope: { kpi: 'COLLECTIONS', slice: 'Tréppan Tower' } },
      { kind: 'bank', title: 'AED 1.24M escrow deposit unmatched', where: 'Tréppan Tower escrow · since 2 Nov', side: 'against', scope: { domain: 'cash' } },
    ], hiddenCount: 0 }, 'hana'),
  CASE({ id: 'claim92', kind: 'claim', subject: '“We collected 92% in October”', meta: 'Finance weekly · 18 Nov', verdict: 'contradicted', reviewer: 'rania', claimant: 'rania', scope: { kpi: 'COLLECTIONS' }, load: LOAD,
    summary: 'The 21 November load shows 86.1% for October across the group, 5.9 points below what was said; tolerance 1 point.',
    assertions: [{ verdict: 'contradicted', text: 'October collections were 92% of plan' }],
    artifacts: [{ kind: 'figure', title: 'Collections vs plan, October: 86.1%', where: 'Load of 21 Nov · certified', side: 'against', scope: { kpi: 'COLLECTIONS' } }, { kind: 'meeting', title: '“about 92% in October”', where: 'Finance weekly · 18 Nov', side: 'against' }], hiddenCount: 0 }, 'rania'),
  CASE({ id: 'hatimi-vo', kind: 'task_done', subject: 'Send the Hatimi variation order for signature', meta: 'Layla Khoury · 20 Nov', verdict: 'supported', reviewer: 'karim',
    summary: 'The variation order was sent to the contractor and the signed copy is in the project’s documents.',
    assertions: [{ verdict: 'supported', text: 'The variation order was sent' }, { verdict: 'supported', text: 'A signed copy exists' }],
    artifacts: [{ kind: 'mail', title: 'VO-014 sent to the contractor', where: 'Project mail · 17 Nov', side: 'for' }, { kind: 'document', title: 'VO-014 signed', where: 'Hatimi documents · 20 Nov', side: 'for' }], hiddenCount: 0 }, 'layla'),
  CASE({ id: 'rera', kind: 'claim', subject: '“RERA approved the Hatimi escrow release”', meta: 'WhatsApp, Hatimi site group · 18 Nov', verdict: 'cannot_check', reviewer: 'rania', claimant: 'karim',
    summary: 'No approval letter is in the project’s documents and the data holds no record of regulator approvals.',
    assertions: [{ verdict: 'cannot_check', text: 'The regulator approved the escrow release' }],
    artifacts: [{ kind: 'whatsapp', title: '“RERA approved the escrow release”', where: 'Hatimi site group · 18 Nov', side: 'for' }], hiddenCount: 0 }, 'karim'),
  CASE({ id: 'ai-mashreq', kind: 'ai_work', roadmap: true, subject: 'Matched 41 Mashreq lines to the ledger', meta: 'AI reconciliation clerk · reviewer Omar Siddiqui', verdict: 'supported', reviewer: 'omar',
    summary: '41 lines matched with references and amounts; 3 lines have no ledger entry and became tasks.',
    assertions: [{ verdict: 'supported', text: '41 bank lines match ledger entries' }, { verdict: 'contradicted', text: '3 lines have no ledger entry' }],
    artifacts: [{ kind: 'bank', title: '41 matched lines', where: 'Mashreq operating · Nov', side: 'for', scope: { domain: 'close' } }, { kind: 'bank', title: '3 unmatched lines, AED 212K', where: 'Mashreq operating · Nov', side: 'against', scope: { domain: 'close' } }], hiddenCount: 0 }, 'omar'),
];

const PB = (p: Omit<Playbook, keyof Lifecycle>): Playbook => ({ ...life('omar'), ...p });
export const PLAYBOOKS: Playbook[] = [
  PB({ id: 'pb-send', name: 'Send', what: 'The document or message was sent to the people it names, and they received it.', where: [{ kind: 'mail', label: 'Sent mail' }, { kind: 'documents', label: 'The project’s documents' }], uses: 4 }),
  PB({ id: 'pb-submit', name: 'Submit', what: 'The filing or submission was made and its receipt or reference is on file.', where: [{ kind: 'portal', label: 'The portal’s confirmation' }, { kind: 'mail', label: 'The team mailbox' }, { kind: 'documents', label: 'The project’s documents' }], uses: 2 }),
  PB({ id: 'pb-approve', name: 'Approve', what: 'The named approver approved it, within their delegated limit.', where: [{ kind: 'approvals', label: 'The approval record' }, { kind: 'mail', label: 'The approver’s mail' }], uses: 3 }),
  PB({ id: 'pb-pay', name: 'Pay or collect', what: 'The money moved: the payment or receipt is on the bank statement and matched in the ledger.', where: [{ kind: 'bank', label: 'Bank lines' }, { kind: 'ledger', label: 'The ledger' }], uses: 5 }),
  PB({ id: 'pb-recon', name: 'Reconcile', what: 'Every line for the period is matched to the ledger, and each exception is explained.', where: [{ kind: 'bank', label: 'Bank lines' }, { kind: 'ledger', label: 'The ledger' }, { kind: 'documents', label: 'The reconciliation report' }], uses: 2 }),
  PB({ id: 'pb-target', name: 'Reach a target', what: 'The task is marked done, and a load since it was raised shows its figure at the target.', where: [{ kind: 'figure', label: 'The figure' }, { kind: 'ledger', label: 'Its source lines' }], uses: 6 }),
];

/* ------------------------------------------------------------------ Ask */

export const ANSWERS = [
  { keys: ['collection', 'rate', 'collect'], route: 'certified' as const, question: 'What is our collections rate?', title: 'Collections vs plan, November', value: '82.5%', note: '3.6 points down on the last load; target 90%. Tréppan Tower is lowest at 78.4%.', widget: 'w-collections', kpi: 'COLLECTIONS' },
  { keys: ['dso', 'days sales', 'why'], route: 'composed' as const, question: 'Why did DSO rise?', title: 'Days sales outstanding, November', value: '64 days', note: 'Up 5 days, mostly from Tréppan Tower instalments 30–45 days overdue (AED 2.7M) and slower broker-sold units.', widget: 'w-dso', kpi: 'DSO' },
  { keys: ['short', 'runway', 'cash', 'weeks'], route: 'exploratory' as const, question: 'Who runs short of cash in Q1?', title: 'Weeks of committed outflows covered', value: '11 of 13', note: 'Exploratory: joins scheduled receipts and payments in a way no certified KPI covers. Treat it as a lead to check.', widget: 'w-free-cash', kpi: 'FREE_CASH' },
  { keys: ['broker', 'overdue', 'buyers'], route: 'composed' as const, question: 'Which overdue buyers came through one broker?', title: 'Overdue buyers by broker', value: '6 of 14', note: 'AED 4.1M of the AED 9.6M overdue at Tréppan Tower came through one broker.', widget: 'w-overdue', kpi: 'AR_OVERDUE' },
];

/* ------------------------------------------------------------------ Home */

/** The figures Home offers to follow, in order; each person sees those their access covers (at most six). */
export const FOLLOWED = ['w-free-cash', 'w-collections', 'w-ap', 'w-unrec', 'w-vat', 'w-periods', 'w-budget', 'w-work-open', 'w-work-blocked'];

export const NEEDS: (NeedsYouItem & { for: PersonaId[] })[] = [
  { id: 'n1', module: 'boards', title: 'Approve October contractor invoices', detail: 'Close & compliance · two above the delegated limit', due: 'Today', urgent: true, to: '/data/boards/close', for: ['cfo'] },
  { id: 'n2', module: 'boards', title: 'Tréppan Tower escrow lines unmatched', detail: 'Bank reconciliation · Hana Qureshi · late', due: 'Today', urgent: true, to: '/data/boards/close', for: ['cfo', 'ceo'] },
  { id: 'n3', module: 'rooms', title: 'Decide: hold the broker incentive', detail: 'Tréppan Tower collections below plan', due: 'Tomorrow', urgent: false, to: '/data/rooms/tt', for: ['cfo', 'ceo'] },
  { id: 'n4', module: 'evidence', title: 'FIN-41 marked done: not yet supported', detail: 'You raised it · collections short of target', due: '3 Dec', urgent: false, to: '/data/evidence/fin41', for: ['cfo'] },
  { id: 'n5', module: 'evidence', title: 'TS-112: how will we know it is done?', detail: 'Budget within target · you watch it', due: '12 Dec', urgent: false, to: '/data/evidence/tracked', for: ['hod', 'emp'] },
  { id: 'n6', module: 'admin', title: 'Explain 2 source changes', detail: 'Before re-certification', due: '5 Dec', urgent: false, to: '/data/lens/s4', for: ['cfo'] },
];

export const DAILY: (DailyItem & { for: PersonaId[] })[] = [
  { id: 'd1', kind: 'Escalated', tone: 'red', text: 'Tréppan Tower collections below plan, third load', to: '/data/lens/s1', for: ['cfo', 'ceo', 'hod'] },
  { id: 'd2', kind: 'New', tone: 'amber', text: 'Maimoon Gardens arrears over 90 days rising', to: '/data/lens/s3', for: ['cfo', 'ceo'] },
  { id: 'd3', kind: 'Decision', tone: 'amber', text: 'A decision is proposed in a room you belong to', to: '/data/rooms/tt', for: ['cfo', 'ceo'] },
  { id: 'd4', kind: 'Verified', tone: 'green', text: 'Emirates NBD reconciliation verified by the figure', to: '/data/evidence', for: ['cfo', 'ceo', 'hod', 'emp'] },
  { id: 'd5', kind: 'Source', tone: 'gray', text: '2 source changes need a KPI owner’s explanation', to: '/data/lens/s4', for: ['cfo'] },
];

export const MODULE_HEADLINES: Record<Exclude<ModuleId, 'admin'>, string> = {
  boards: 'Close & compliance: 2 of 6 entities closed',
  lens: 'Tréppan Tower collections escalated',
  rooms: 'A decision is proposed on Tréppan Tower',
  evidence: 'FIN-41 marked done: not yet supported',
};

/* ------------------------------------------------------------------ audit */

export const ACCESS_LOG = [
  { at: '2026-11-22T16:40:00.000Z', role: 'cfo', text: 'CFO: Receivables changed from View to Export', reason: 'Board pack needs the receivables run' },
  { at: '2026-11-20T11:05:00.000Z', role: 'recv', text: 'Receivables: Sales set to View', reason: 'Broker statements for collections' },
  { at: '2026-11-18T09:30:00.000Z', role: 'hod', text: 'Head of department role created from its preset', reason: 'First setup' },
];
