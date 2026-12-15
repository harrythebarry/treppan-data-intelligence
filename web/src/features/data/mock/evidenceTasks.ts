/**
 * Sample Brain tasks for the Evidence task page (mocks only), ported from the prototype's `data.js` tasks: what Brain's
 * task panel holds (priority, labels, description, subtasks, links, files), plus what Data adds (the KPI tag's
 * direction, the evidence gate, whether the described evidence was found, comments with data, the activity log).
 * Every figure here is invented, for review only. The tracked part (KPI, slice, target) stays in `seed.ts` `TASKS`.
 */
import type { EvidenceGate, KpiDirection, Priority } from '../evidence.repository';
import type { DataMode, Id, Iso, Load, LiveDays, TaskState } from '../types';

/** A figure in a comment as the mock keeps it; read as a `DataAttachment` cut to each reader. */
export interface StoredEmbed {
  widget: Id;
  mode: DataMode;
  kpi: Id;
  slice: string;
  title: string;
  days?: LiveDays;
  /** The load it was posted on. */
  load: Load;
  until?: Iso;
  /** The values when it was posted (a snapshot), or its last live values. */
  frozen: { value: number; prev: number; trend: number[]; target?: number };
}

export interface CommentRec {
  id: Id;
  author: Id;
  at: Iso;
  text: string;
  data?: StoredEmbed;
  editedAt?: Iso;
  deletedAt?: Iso;
  version: number;
}

export interface TaskSeed {
  id: Id;
  title: string;
  project: string;
  area?: string;
  owner: Id;
  raiser: Id;
  watchers: Id[];
  due: Iso;
  state: TaskState;
  priority: Priority;
  labels: string[];
  description: string;
  direction?: KpiDirection;
  gate?: EvidenceGate;
  evidenceFound: boolean;
  subtasks: { key: Id; title: string; done: boolean; who: Id }[];
  links: { rel: string; ref: Id }[];
  files: { name: string; size: string; at: Iso }[];
  comments: CommentRec[];
  activity: { at: Iso; actor: Id; text: string }[];
}

const L = (at: Iso, label: string): Load => ({ id: `load-${at.slice(0, 10)}`, at, label, stale: false });

export const TASK_DETAILS: TaskSeed[] = [
  {
    id: 'FIN-41',
    title: 'Collect the overdue Tréppan Tower instalments',
    project: 'Tréppan Tower',
    area: 'Sales and collections',
    owner: 'hana',
    raiser: 'rania',
    watchers: ['karim'],
    due: '2026-12-05',
    state: 'awaiting_evidence',
    priority: 'urgent',
    labels: ['Collections', 'Escrow'],
    description: 'Fourteen buyers are more than thirty days overdue on Tréppan Tower, six of them sold through one broker. Send notices, agree payment plans, and match receipts to the escrow lines.',
    direction: 'up',
    gate: { figure: true, evidence: true, reviewer: 'rania' },
    evidenceFound: true,
    subtasks: [
      { key: 'FIN-42', title: 'Send overdue notices to the buyers', done: true, who: 'hana' },
      { key: 'FIN-43', title: 'Agree payment plans for the broker-sold units', done: false, who: 'layla' },
    ],
    links: [{ rel: 'Relates to', ref: 'FIN-44' }],
    files: [{ name: 'Overdue notices.pdf', size: '240 KB', at: '2026-11-21T08:00:00.000Z' }],
    comments: [
      {
        id: 'cm1',
        author: 'karim',
        at: '2026-11-10T08:05:00.000Z',
        text: 'Sharing where collections stood before the broker hold, live for a week.',
        data: { widget: 'w-collections', kpi: 'COLLECTIONS', slice: 'Group', title: 'Collections vs plan', mode: 'live', days: 7, load: L('2026-11-10T06:05:00.000Z', '10 Nov 2026, 06:05'), until: '2026-11-17T08:05:00.000Z', frozen: { value: 86.1, prev: 87.0, trend: [92, 91, 90, 88, 87, 86.1], target: 90 } },
        version: 1,
      },
      {
        id: 'cm2',
        author: 'hana',
        at: '2026-11-21T07:00:00.000Z',
        text: 'Notices went to all overdue buyers. This is the figure on the morning load.',
        data: { widget: 'w-tracked-FIN-41', kpi: 'COLLECTIONS', slice: 'Tréppan Tower', title: 'Collections vs plan, Tréppan Tower', mode: 'snapshot', load: L('2026-11-21T06:10:00.000Z', '21 Nov 2026, 06:10'), frozen: { value: 78.4, prev: 84.0, trend: [93, 92, 90, 88, 84, 78.4], target: 90 } },
        version: 1,
      },
      {
        id: 'cm3',
        author: 'rania',
        at: '2026-11-22T09:40:00.000Z',
        text: 'Keeping the overdue amount live here until the plans are signed.',
        data: { widget: 'w-ar', kpi: 'AR_OVERDUE', slice: 'Group', title: 'Receivables overdue', mode: 'live', days: 14, load: L('2026-11-21T06:10:00.000Z', '21 Nov 2026, 06:10'), until: '2026-12-06T09:40:00.000Z', frozen: { value: 41.3e6, prev: 37.9e6, trend: [31e6, 33e6, 34e6, 36e6, 37.9e6, 41.3e6] } },
        version: 1,
      },
    ],
    activity: [
      { at: '2026-11-21T06:30:00.000Z', actor: 'rania', text: 'Raised this task from the Dataroom decision, tagged to Collections vs plan.' },
      { at: '2026-11-21T06:31:00.000Z', actor: 'rania', text: 'Assigned it to Hana Qureshi.' },
      { at: '2026-11-21T06:32:00.000Z', actor: 'rania', text: 'Set the evidence gate: the figure reaches its target, evidence found, Rania Aziz accepts.' },
      { at: '2026-11-21T10:00:00.000Z', actor: 'hana', text: 'Marked done; held at Awaiting evidence. Missing: the figure reaches its target, Rania Aziz accepts.' },
    ],
  },
  {
    id: 'FIN-37',
    title: 'Reconcile the Emirates NBD operating account',
    project: 'Finance operations',
    area: 'Close',
    owner: 'omar',
    raiser: 'rania',
    watchers: [],
    due: '2026-12-01',
    state: 'verified',
    priority: 'high',
    labels: ['Close'],
    description: 'Match every November line on the Emirates NBD operating account to the ledger and explain each exception.',
    direction: 'down',
    gate: { figure: true, evidence: true },
    evidenceFound: true,
    subtasks: [],
    links: [],
    files: [],
    comments: [],
    activity: [
      { at: '2026-11-18T07:00:00.000Z', actor: 'rania', text: 'Created this task from the close checklist.' },
      { at: '2026-11-18T07:01:00.000Z', actor: 'rania', text: 'Assigned it to Omar Siddiqui.' },
    ],
  },
  {
    id: 'TS-112',
    title: 'Bring Tréppan Serenique spending back within budget',
    project: 'Tréppan Serenique',
    area: 'Cost control',
    owner: 'yousef',
    raiser: 'karim',
    watchers: ['karim'],
    due: '2026-12-12',
    state: 'in_progress',
    priority: 'medium',
    labels: ['Cost control'],
    description: 'Hold uncommitted purchase orders on Tréppan Serenique until budget used is back within its target.',
    direction: 'down',
    gate: { figure: true, evidence: true, reviewer: 'karim' },
    evidenceFound: false,
    subtasks: [{ key: 'TS-113', title: 'List uncommitted purchase orders', done: true, who: 'yousef' }],
    links: [],
    files: [],
    comments: [
      {
        id: 'cm4',
        author: 'karim',
        at: '2026-11-19T08:00:00.000Z',
        text: 'Budget used as of the last load, for reference.',
        data: { widget: 'w-tracked-TS-112', kpi: 'BUDGET_USED', slice: 'Tréppan Serenique', title: 'Budget used, Tréppan Serenique', mode: 'snapshot', load: L('2026-11-18T06:10:00.000Z', '18 Nov 2026, 06:10'), frozen: { value: 72.6, prev: 74.0, trend: [58, 61, 63, 66, 74, 72.6], target: 70 } },
        version: 1,
      },
    ],
    activity: [
      { at: '2026-11-18T09:00:00.000Z', actor: 'karim', text: 'Raised this task in a meeting, tagged to Budget used.' },
      { at: '2026-11-18T09:01:00.000Z', actor: 'karim', text: 'Assigned it to Yousef Saleh.' },
    ],
  },
  {
    id: 'FIN-44',
    title: 'Confirm the broker hold with the Tréppan Tower sales team',
    project: 'Tréppan Tower',
    area: 'Sales and collections',
    owner: 'hana',
    raiser: 'rania',
    watchers: [],
    due: '2026-11-28',
    state: 'open',
    priority: 'high',
    labels: ['Collections'],
    description: 'Find out which units the sales team placed on broker hold, since when, and on whose instruction.',
    evidenceFound: false,
    subtasks: [],
    links: [{ rel: 'Relates to', ref: 'FIN-41' }],
    files: [],
    comments: [],
    activity: [
      { at: '2026-11-22T10:00:00.000Z', actor: 'rania', text: 'Created this task.' },
      { at: '2026-11-22T10:01:00.000Z', actor: 'rania', text: 'Assigned it to Hana Qureshi.' },
    ],
  },
];

/** FIN-44's description (it is not tracked to a figure, so it is not in `seed.ts`). */
export const EXTRA_DESCRIPTIONS = [
  { task: 'FIN-44', what: 'The sales team confirmed in writing which units are on broker hold.', where: [{ kind: 'mail' as const, label: 'Sales mail' }, { kind: 'other' as const, label: 'The sales system’s status history' }], by: '2026-11-28', confirm: 'hana', draftedFrom: 'manual' as const },
];
