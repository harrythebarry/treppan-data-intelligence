/**
 * The Data Intelligence domain model (docs/data-intelligence-app-architecture.md, section 4).
 *
 * These are the shapes both repository implementations speak: the in-memory mocks (`mock/`) and the HTTP
 * client (`http/`) for the planned routes of section 5.2. Every object a person can change carries a
 * `Lifecycle` (who made it, when, its optimistic-concurrency `version`, and `deletedAt` once soft-deleted).
 *
 * Rules the model encodes:
 * - Ids only in addresses: no figure is ever part of an id, a title the person types, or a route.
 * - Figures arrive cut to the caller's access. A field outside it is left out and `hiddenCount` says how many.
 */

export type Id = string;
/** An ISO-8601 timestamp. */
export type Iso = string;

/* ------------------------------------------------------------------ access vocabulary */

/** How much of a domain a role may see: nothing, only figures tracked to their tasks, view, or view and export. */
export type Level = 'none' | 'tracked' | 'view' | 'export';

/** The data domains, in the order the Admin matrix shows them. */
export const DOMAINS = ['cash', 'receivables', 'payables', 'vat', 'close', 'projects', 'sales', 'profit', 'work'] as const;
export type Domain = (typeof DOMAINS)[number];

/** What each module lets a role do (Admin, "Parts"). */
export interface PartRights {
  /** Databoards: view and create boards. */
  boards: boolean;
  /** Databoards: publish a copy to a department, company or the group (`databoards:publish`). */
  publish: boolean;
  /** Data Lens: receive signals. */
  lens: boolean;
  /** Data Lens: create, edit and delete lenses (`datalens:manage`). */
  lensManage: boolean;
  /** Datarooms: join and open rooms (`datarooms:open`). */
  rooms: boolean;
  /** Evidence: review cases and see tracked tasks. */
  evidence: boolean;
  /** Evidence: create, edit and retire playbooks (`evidence:playbooks`). */
  playbooks: boolean;
  /** The Data admin page (`data.access:manage`). */
  admin: boolean;
}
export type Part = keyof PartRights;

/** A role's reach: grants never go past it. */
export type RoleScope = 'group' | 'company' | 'department' | 'projects';

export interface Role {
  id: Id;
  name: string;
  /** People who hold the role. */
  people: Id[];
  scope: RoleScope;
  levels: Record<Domain, Level>;
  parts: PartRights;
  /** Finance control: sign off KPIs. */
  certify: boolean;
  /** Finance control: manage sources and loads. */
  sources: boolean;
}

/** One change to a role's access, with the reason every change needs. */
export interface AccessGrant {
  role: Id;
  domain: Domain;
  level: Level;
  parts: PartRights;
  changedBy: Id;
  reason: string;
  at: Iso;
}

/** A change asked of a role: a level per domain and/or parts. */
export interface GrantChange {
  levels?: Partial<Record<Domain, Level>>;
  parts?: Partial<PartRights>;
  /** Finance control (Admin role panel): sign off KPIs, manage sources and loads. */
  controls?: Partial<Pick<Role, 'certify' | 'sources'>>;
}

/** The "Preview as" choices (mocks, and for data administrators and the CFO on a backend). */
export const PERSONA_IDS = ['cfo', 'ceo', 'hod', 'emp'] as const;
export type PersonaId = (typeof PERSONA_IDS)[number];

export interface Person {
  id: Id;
  name: string;
  initials: string;
  /** Their job, as people know it ("CFO", "Receivables"). */
  title: string;
  /** Avatar colour, a CSS colour. */
  color: string;
}

export interface Persona {
  id: PersonaId;
  person: Id;
  name: string;
  title: string;
  role: Id;
  initials: string;
}

/** What the signed-in (or previewed) person may do: everything the access functions need. */
export interface MyAccess {
  persona: PersonaId;
  person: Person;
  role: Role;
  /** Tasks this person owns, raised or watches that are tracked to a figure (the tracked-figure exception). */
  tracked: TrackedTaskRef[];
  /** The role the person holds themselves, also while they preview another (the data engine). */
  ownRole?: Id | null;
  /** The role being previewed; null or absent when the access is the person's own. */
  previewing?: Id | null;
  /** The preview leaves something out: it never opens more than its viewer may open themselves. */
  previewCut?: boolean;
  /** The rows the access covers: the whole group, or businesses with their projects (null: all of them). */
  scope?: '*' | { business: string; projects: string[] | null }[];
}

/** The part of a tracked task the access rules read. */
export interface TrackedTaskRef {
  id: Id;
  kpi: Id;
  slice: string;
  owner: Id;
  raiser: Id;
  watchers: Id[];
}

/** One person's effective access, for Admin "Effective access". */
export interface EffectiveAccess {
  person: Person;
  roles: Id[];
  scope: RoleScope;
  levels: Record<Domain, Level>;
  parts: PartRights;
  /** What opened each part: a role, a Brain permission, or both. A role's switch does not take away what Brain opened. */
  openedBy?: Partial<Record<string, ('role' | 'brain')[]>>;
  /** Where each domain is open at View: the whole group, or companies and projects. A level applies only where its role is held. */
  opens?: Partial<Record<Domain, '*' | { business: string; projects: string[] | null }[]>>;
}

/** Who can see a domain, for Admin "Who can see this?". */
export interface WhoCanSee {
  domain: Domain;
  entries: { role: Id; level: Level; people: Id[] }[];
}

/* ------------------------------------------------------------------ lifecycle, deletion, audit */

/** Who made an object, when, and its version for optimistic concurrency (`If-Match`). */
export interface Lifecycle {
  createdBy: Id;
  createdAt: Iso;
  updatedAt: Iso;
  deletedAt?: Iso;
  deletedBy?: Id;
  version: number;
}

/** Everything that can be soft-deleted, by the name the audit and "Recently deleted" use. */
export type DeletableType =
  | 'board'
  | 'page'
  | 'widget_ref'
  | 'lens'
  | 'alert'
  | 'watch'
  | 'room'
  | 'message'
  | 'claim'
  | 'evidence_description'
  | 'playbook'
  /** A comment on a Brain task (Evidence task page); its author deletes it. */
  | 'task_comment'
  /** The KPI tagged on a Brain task (Evidence task page); restored exactly as it was (when raised, now, room). */
  | 'kpi_tag';

/** What a soft delete answers: the object can be restored until `restoreUntil` (30 days). */
export interface SoftDeleted {
  type: DeletableType;
  id: Id;
  restoreUntil: Iso;
}

/** An entry in Admin › Recently deleted. */
export interface Deleted extends SoftDeleted {
  /** A name for people: the board's title, the lens's name. Never a figure. */
  name: string;
  deletedBy: Id;
  deletedAt: Iso;
  /** Where it lived, for nested objects (the board of a page). */
  parent?: Id;
}

export interface AuditEvent {
  id: Id;
  at: Iso;
  actor: Id;
  /** `board.created`, `alert.deleted`, `access.changed`, ... */
  action: string;
  object: { type: string; id: Id };
  before?: unknown;
  after?: unknown;
  reason?: string;
  /** The scope the actor acted in ("group", "Tréppan Developments"). */
  scope: string;
  load?: Id;
}

export interface AuditFilter {
  actor?: Id;
  objectType?: string;
  objectId?: Id;
  limit?: number;
  /** Words to search for (action, object, reason, who, what changed), on the server over the whole log. */
  q?: string;
}

/** A cursor-paginated list (section 5.1). */
export interface Paged<T> {
  items: T[];
  next?: string;
}

/* ------------------------------------------------------------------ figures */

export type Unit = 'aed' | 'pct' | 'days' | 'count';
/** How a figure was reached: an existing KPI, built from certified measures, or a lead to check. */
export type Route = 'certified' | 'composed' | 'exploratory';
export type Certification = 'certified' | 'review' | 'work';

/** A KPI's definition. Carries no figure: figures come from `FiguresRepository.figure`, cut to access. */
export interface Kpi {
  id: Id;
  label: string;
  domain: Domain;
  unit: Unit;
  /** The team that owns its definition ("Treasury"). */
  owner: string;
  cert: Certification;
  /** Whether a rise is good news. */
  up: boolean;
  /** The target, when the KPI has one. */
  target?: number;
  /** Where its definition stands with finance (the data engine): only `under_review` was flagged on this load. */
  signoffState?: 'certified' | 'reconciled' | 'draft' | 'projection' | 'under_review';
  /** The same in words ("Reconciled, awaiting finance sign-off"). */
  signoff?: string;
  /** Whether the caller sees its figure anywhere. */
  visible?: boolean;
}

/** A KPI's value on the active load, for one slice. Returned only when the caller's access covers it. */
export interface Figure {
  kpi: Id;
  slice: string;
  value: number;
  prev: number;
  target?: number;
  /** Month ends, oldest first. */
  trend: number[];
  load: Load;
  /** From here on the data engine's own words; the mocks leave them out. A figure the records do not give
   *  arrives as null in `value` or `prev`: `known` (data/widgets/format.ts) tells them apart. */
  unit?: Unit;
  /** The change on the last load, worked out by the engine: never subtract in the browser when it is here. */
  change?: number | null;
  /** What `change` compares with ("load of 10 Nov"). */
  compareLabel?: string | null;
  /** The businesses or projects the figure is cut to, when the caller sees only part of the group. */
  within?: string[] | null;
  period?: string | null;
  /** The date the figure is read at (YYYY-MM-DD). */
  asOf?: Iso;
}

/** A load of the source data. */
export interface Load {
  id: Id;
  /** When the load was taken. */
  at: Iso;
  /** As people read it: "21 Nov 2026, 06:10". */
  label: string;
  stale: boolean;
  /** The date the figures are as of (the engine's own; `at` is when the copy was loaded). */
  asOf?: string;
}

/** What a widget asks the data engine for. */
export interface KpiRequest {
  kpi: Id;
  slice?: string;
  groupBy?: 'project' | 'company' | 'month' | 'age' | 'entity' | 'unit' | 'item';
  compare?: 'last_year' | 'last_load';
}

export type WidgetType = 'kpi' | 'bar' | 'line' | 'columns' | 'table' | 'list' | 'checklist';

export interface Widget {
  id: Id;
  type: WidgetType;
  title: string;
  kpi: Id;
  request: KpiRequest;
  route: Route;
  domain: Domain;
  /** Drawn across the full width of a board. */
  wide?: boolean;
}

/** The page's filters (slicers) and a cross-filter from a selected bar or row. */
export interface Filters {
  period?: string;
  company?: string;
  project?: string;
  /** Set by selecting a bar or a row; narrows the rest of the page. */
  cross?: string;
  /** "Compare with" slicer (Databoards): draws the same month last year beside charts that support it. */
  compare?: 'last_year';
}

export interface BarRow {
  label: string;
  value: number;
  /** The same row a year earlier, when the widget compares. */
  compare?: number;
}

export interface TableColumn {
  key: string;
  label: string;
  align?: 'start' | 'end';
  /** How to draw a number cell. */
  format?: Unit | 'aed_exact' | 'days_tag';
}

export type Cell = string | number | null;

export interface ListItem {
  name: string;
  state: string;
  tone: Tone;
  note?: string;
}

export interface ChecklistItem {
  id: Id;
  area: string;
  title: string;
  owner: Id;
  due: string;
  state: 'open' | 'late' | 'blocked' | 'done';
}

/** What a widget draws, by type. Every number here was produced by code, never by a model. */
export type WidgetData =
  | { kind: 'kpi'; unit: Unit; figure: Figure }
  | { kind: 'bar'; unit: Unit; rows: BarRow[]; target?: number; note?: string; selectable: boolean }
  | { kind: 'line'; unit: Unit; labels: string[]; series: { name: string; values: number[]; tone: VizTone }[]; target?: number }
  | { kind: 'columns'; unit: Unit; labels: string[]; values: number[] }
  | { kind: 'table'; columns: TableColumn[]; rows: Record<string, Cell>[]; rowKey: string; note?: string }
  | { kind: 'list'; items: ListItem[]; done: number; total: number; note?: string }
  | { kind: 'checklist'; items: ChecklistItem[] };

export type WidgetDataOf<K extends WidgetData['kind']> = Extract<WidgetData, { kind: K }>;

export type Tone = 'gray' | 'green' | 'red' | 'amber' | 'blue' | 'purple' | 'gold';
export type VizTone = 'viz1' | 'viz2' | 'viz3' | 'viz4' | 'muted';

/** Slicer choices: the companies and projects the caller's access covers. */
export interface Dimensions {
  periods: { id: string; label: string }[];
  companies: string[];
  projects: { name: string; company: string }[];
}

/** Evidence on a figure: definition, load, sign-off, transactions, context in Brain, claim verdicts. */
export interface FigureEvidence {
  kpi: Kpi;
  slice: string;
  definition: string;
  load: Load;
  signedOffBy?: string;
  figure?: Figure;
  transactions: { ref: string; where: string; amount: number; note: string }[];
  around: { kind: 'room' | 'case' | 'task' | 'meeting'; id: Id; title: string }[];
  /** Items the caller's access does not cover, counted. */
  hiddenCount: number;
}

/** A downloaded export: watermarked with the person and the date, cut to access. */
export interface ExportFile {
  filename: string;
  mime: string;
  content: string;
}

/* ------------------------------------------------------------------ Databoards */

export type BoardScope = 'mine' | 'department' | 'company' | 'group';
export type WidgetSize = 'kpi' | 'half' | 'wide';

export interface WidgetRef {
  id: Id;
  widget: Id;
  position: number;
  size: WidgetSize;
  /** Keep the filters it had where it came from, rather than the board's. */
  ownFilters?: Filters;
  /** What the tile is called, for a tile that is not in the library. */
  title?: string;
}

export interface Page {
  id: Id;
  name: string;
  widgets: WidgetRef[];
  filters: Filters;
}

export interface Board extends Lifecycle {
  id: Id;
  title: string;
  description?: string;
  owner: Id;
  scope: BoardScope;
  scopeRef?: Id;
  certified: boolean;
  /** Who certified it: only they delete a certified board (owning it is not enough; a transfer does not pass it on). */
  certifiedBy?: Id;
  defaultPage: number;
  pages: Page[];
  followers: number;
  following: boolean;
  publishedFrom?: Id;
  /** The caller may only view it (a department board without publish rights there). */
  locked?: boolean;
  /** Where it is published, by name ("Development & Delivery"). */
  place?: string;
  /** The board the people of its place see first. */
  isDefault?: boolean;
  publishedAt?: Iso;
  /** For the owner of a published copy: the original has changed since. */
  behind?: boolean;
  /** One of the nine finance views; `opens` is its own screen. */
  standard?: boolean;
  opens?: string;
}

export interface Template {
  id: Id;
  title: string;
  question: string;
  widgets: Id[];
  /** The tiles among them that the widget library does not list (a figure of one business), as the library has tiles. */
  own?: Widget[];
  /** A template a person made from a board: who, and whether everybody sees it. The library's own have neither. */
  madeBy?: Id;
  shared?: boolean;
  version?: number;
}

export interface BoardCreate {
  title: string;
  description?: string;
  /** Tiles to start with, on the first page. */
  widgets?: Id[];
}

export type BoardPatch = Partial<Pick<Board, 'title' | 'description' | 'defaultPage'>>;
export type PagePatch = Partial<Pick<Page, 'name' | 'filters'>>;

/** One change "shape by prompt" proposes; nothing changes until it is applied. */
export interface ShapeChange {
  kind: 'add' | 'change' | 'remove';
  widget: Id;
  text: string;
  route: Route;
  /** For a `change`: the tile it replaces, in the same place. */
  replaces?: Id;
}

/** A table row drilled to its source lines (Databoards "drill down to transactions"). Cut to access. */
export interface RowDrill {
  widget: Id;
  row: string;
  /** Names the row ("Instalment TT-2304"); never a figure. */
  title: string;
  /** Where it sits, in names ("Tréppan Tower · due 10 Oct"). */
  where: string;
  /** The slice it belongs to (its project, or "Group"), for Raise task and Evidence. */
  slice: string;
  lines: { source: string; line: string; amount?: number }[];
  /** How many records there are in all, when `lines` is the first of them. */
  total?: number;
}

/* Databoards, extended (the engine only; the mocks do not answer these) */

export interface BoardPlace {
  scope: Exclude<BoardScope, 'mine'>;
  ref?: Id;
  name: string;
}
/** Who would see a board in a place. Counts of people, with what the count is based on. */
export interface BoardAudience {
  members: number;
  noFinance: number;
  withoutBoards: number;
  basis: string;
}
export interface BoardVersion {
  version: number;
  action: string;
  by: Id;
  at: Iso;
  pages: { name: string; tiles: string[] }[];
}
export interface FilterSet {
  id: Id;
  name: string;
  filters: Filters;
  version: number;
}
export type Cadence = 'daily' | 'weekly' | 'monthly';
export type SendChannel = 'app' | 'email' | 'whatsapp';
export interface BoardSubscription {
  id: Id;
  kind: 'board' | 'weekly_brief';
  board?: Id;
  cadence: Cadence;
  /** 0 is Monday; only when weekly. */
  weekday?: number;
  /** In Dubai. */
  hour: number;
  channels: SendChannel[];
  status: 'on' | 'stopped';
  reason?: string;
  nextAt: Iso;
  lastAt?: Iso;
  version: number;
}
export interface SubscriptionInput {
  cadence: Cadence;
  hour: number;
  weekday?: number;
  channels: SendChannel[];
}
export interface WorkTile {
  id: Id;
  title: string;
}
export interface WorkTileData {
  kind: 'bar';
  title: string;
  rows: { label: string; value: number }[];
  note?: string;
}
export interface BoardSummary {
  id: Id;
  title: string;
  owner: Id;
  version: number;
}
export interface BoardFile {
  export: Id;
}

/** Options for a new page: start it from a template's tiles. */
export interface PageCreateOptions {
  template?: Id;
}

/* ------------------------------------------------------------------ Data Lens */

export type LensKind = 'plan' | 'threshold' | 'trend' | 'reconciliation' | 'restatement' | 'quality' | 'opportunity';
export type LensStatus = 'proposed' | 'active' | 'paused' | 'rejected';
export type Slice = 'project' | 'company' | 'counterparty' | 'account';

export interface Rule {
  kind: LensKind;
  /** The rule in words ("At least 90% each month"). */
  text: string;
  threshold?: number;
}

export interface AudienceRule {
  /** Named groups ("The KPI's owner", "Project leads"). */
  groups: string[];
  people: Id[];
}

export interface Lens extends Lifecycle {
  id: Id;
  name: string;
  objective: string;
  kind: LensKind;
  watches: { boards: Id[]; kpis: Id[]; tables: string[] };
  rule: Rule;
  slice: Slice;
  audience: AudienceRule;
  escalateAfterDays: number;
  /** The owner, a person or a team. */
  owner: string;
  status: LensStatus;
  /** Whether its objective holds on the active load. */
  holds: boolean;
  /** The KPI the lens is tied to and drawn on. Every lens has one. */
  kpi: Id;
  /** The number it holds that KPI to, drawn on the KPI's widget. */
  goal: LensGoal;
  /** It came with the product: its check is fixed (pause, rename, audience and escalation may change), never deleted. */
  shipped?: boolean;
  /** Whether `holds` is the engine's own verdict on the active load; a new lens has none until its next load. */
  checked?: boolean;
}

/**
 * What a lens holds its KPI to: at least (`min`) or at most (`max`) a value in the KPI's unit, not rising three month
 * ends running (`norise`), or no line at all (`none`, a data-quality lens).
 */
export type LensGoalOp = 'min' | 'max' | 'norise' | 'none';
export interface LensGoal {
  op: LensGoalOp;
  /** Required for `min` and `max`, in the KPI's unit (AED as AED, not millions). */
  value?: number;
}

/**
 * `kpi` and `goal` are required on every lens. On create they may be left out by a proposal made from a widget: the
 * KPI is then the first watched KPI and the goal its target (or "no rise"); a lens with neither is refused.
 */
export type LensCreate = Pick<Lens, 'name' | 'objective' | 'kind' | 'watches' | 'rule' | 'slice' | 'audience' | 'escalateAfterDays' | 'owner'> & { kpi?: Id; goal?: LensGoal };
export type LensPatch = Partial<LensCreate>;

export type SignalState = 'new' | 'persisting' | 'escalated' | 'acknowledged' | 'snoozed' | 'dismissed' | 'resolved' | 'lens_removed';
export const OPEN_SIGNAL_STATES: readonly SignalState[] = ['new', 'persisting', 'escalated'];

export interface Signal {
  id: Id;
  lens: Id;
  slice: string;
  kpi: Id;
  severity: 1 | 2 | 3;
  state: SignalState;
  /** In names and directions ("Tréppan Tower collections below plan"). */
  headline: string;
  since: Iso;
  loads: number;
  owner: Id;
  dismissedReason?: string;
  snoozedUntil?: Iso;
  /** The figure over the last loads, when the caller sees it. */
  series?: number[];
  /** What each point of `series` is: a month ("Oct") or a load ("17 Nov"). */
  seriesLabels?: string[];
  /** The last load no longer found it: it closes if the next one agrees. */
  clearing?: boolean;
  objective?: number;
  /** What `series` and `objective` are measured in when it is not the KPI's unit ("weeks covered", "AED M"). */
  measure?: string;
  /** A figure falling out of its objective (default), or a change in a source (a new value or column). */
  about?: 'figure' | 'source';
  /** What happened to the signal after it opened, oldest first (who, when, and a dismissal's reason). */
  history?: SignalEvent[];
}

/** One step in a signal's history (architecture 6, "Signal"); its audit entry carries the same facts. */
export interface SignalEvent {
  action: 'escalated' | 'acknowledged' | 'dismissed' | 'snoozed' | 'reopened' | 'resolved' | 'lens_removed' | 'lens_restored';
  at: Iso;
  /** Who acted; absent when the lens engine did it (escalation, resolution). */
  by?: Id;
  reason?: string;
  until?: Iso;
  /** The state the signal moved to. */
  state: SignalState;
}

export interface SignalFilter {
  state?: 'open' | SignalState;
  lens?: Id;
  assignedToMe?: boolean;
}

export type AlertOp = 'below' | 'above' | 'changes_by';
export type Channel = 'app' | 'email' | 'whatsapp';

export interface Alert extends Lifecycle {
  id: Id;
  owner: Id;
  widget: Id;
  kpi: Id;
  slice: string;
  op: AlertOp;
  value: number;
  frequency: 'first_load' | 'every_load';
  alsoTell: Id[];
  channels: Channel[];
  status: 'on' | 'paused';
}

export type AlertCreate = Pick<Alert, 'widget' | 'slice' | 'op' | 'value' | 'frequency' | 'alsoTell' | 'channels'> & {
  /** The meeting line it came from ("tell me when ..."): one alert per line. */
  source?: { meeting: Id; statement: Id };
};
export type AlertPatch = Partial<AlertCreate & Pick<Alert, 'status'>>;

export type WatchSource = 'rooms' | 'meetings' | 'tasks' | 'mail' | 'whatsapp';

export interface Watch extends Lifecycle {
  id: Id;
  owner: Id;
  widget: Id;
  sources: WatchSource[];
  about: string;
  frequency: 'digest' | 'live';
}

export type WatchCreate = Pick<Watch, 'widget' | 'sources' | 'about' | 'frequency'>;
export type WatchPatch = Partial<Omit<WatchCreate, 'widget'>>;

/** A widget subscribed to an existing lens's signals ("Watch with a lens"). */
export interface LensSubscription {
  lens: Id;
  widget: Id;
  /** Whose subscription it is (subscriptions are per person: `/me/lens-subscriptions`). */
  owner?: Id;
}

/* ------------------------------------------------------------------ Datarooms */

export interface ScopeGrant {
  domain: Domain;
  /** A company or project name, or "Group". */
  ref: string;
}

export interface Member {
  person: Id;
  /** What they are in the room ("CFO · opened the room"). */
  role: string;
}

export interface EvidenceRef {
  kind: 'figure' | 'answer' | 'transactions' | 'document' | 'case';
  ref: Id;
  label: string;
  /** The place of a figure or its transactions, when it is not the room's own (the data engine). */
  slice?: string;
  /** The reader could not open it: `ref` is empty and `label` only says so (the data engine). */
  hidden?: boolean;
}

/** A task a decision raises when the room closes with it (the data engine). Its target is on the room's figure. */
export interface DecisionTaskInput {
  title: string;
  owner: Id;
  due: string;
  target: number;
  direction?: 'min' | 'max';
}
export interface DecisionTask extends DecisionTaskInput {
  id: Id;
  /** `raising`: the decision is recorded and Brain is asked; `refused`: it will not be raised, `problem` says why. */
  state: 'proposed' | 'raising' | 'raised' | 'refused';
  task?: Id;
  problem?: string;
}

/** A message's statement checked against the data (the data engine). Code decides the verdict and writes the findings. */
export interface MessageCheck {
  state: 'checking' | 'done' | 'failed';
  verdict?: 'supported' | 'partly_supported' | 'contradicted' | 'inconclusive' | 'not_testable' | 'explained';
  /** The verdict in words. */
  label?: string;
  findings?: { verdict: string; label: string; text: string }[];
  caveats?: string[];
  /** Why it did not finish, or why the data could not decide. */
  why?: string;
  at?: Iso;
  load?: Load;
  /** It was checked against figures outside the reader's access, so what was found is left out. */
  hidden?: boolean;
}

/** The meeting series a room is held on (the data engine). The pre-read is cut two hours before `meetsAt`. */
export interface RoomMeeting {
  series: Id;
  name: string;
  meetsAt: Iso;
  everyDays?: number | null;
}

/** What members read before the meeting, drawn for the reader on the load it was cut on. */
export interface RoomPreRead {
  room: Id;
  meetsAt: Iso;
  cutAt: Iso;
  load: Load;
  figure: Figure;
  /** The last messages since the pre-read before this one. */
  messages: Message[];
  decision: Decision | null;
}

export interface Decision {
  text: string;
  by: Id;
  evidence: EvidenceRef[];
  agreed: Id[];
  /** `reasonHidden`: the reason states figures outside the reader's access, so `reason` is answered empty. */
  disagreed: { who: Id; reason: string; reasonHidden?: boolean }[];
  withdrawnAt?: Iso;
  recordedAt?: Iso;
  /** The text states figures outside the reader's access: `text` is answered empty. */
  textHidden?: boolean;
  /** Raised in Brain when the room closes with this decision (the data engine). */
  tasks?: DecisionTask[];
}

export type RoomState = 'opened' | 'discussing' | 'decision_proposed' | 'closed' | 'archived';
export type RoomOutcome = 'decision' | 'tasks' | 'none';

export interface Room extends Lifecycle {
  id: Id;
  title: string;
  description?: string;
  /** What it was opened from; `blank` rooms declare their figure (the data scope) themselves. */
  subject: { kind: 'figure' | 'signal' | 'case' | 'blank'; ref: Id };
  /** The KPI and slice of its shared chart. */
  kpi: Id;
  slice: string;
  scope: ScopeGrant[];
  owner: Id;
  members: Member[];
  state: RoomState;
  decision?: Decision;
  outcome?: RoomOutcome;
  filedUnder?: { kind: 'department' | 'project'; ref: string };
  tasks: Id[];
  unread: number;
  closedAt?: Iso;
  /** Decisions recorded earlier and since superseded (a reopened room proposed a new one): kept as the record. */
  recorded?: Decision[];
  /** The description states figures outside the reader's access, so it is left out. */
  descriptionHidden?: boolean;
  /** "My department's" rooms the reader is not in are answered as a summary: no members, only their count. */
  memberCount?: number;
  /** The meeting it is held on (the data engine). */
  meeting?: RoomMeeting;
  /** The time of the meeting its newest pre-read was cut for, once there is one (the data engine). */
  preReadFor?: Iso;
  /** Its owner can no longer open it, so this member may hand it to somebody who can. */
  ownerAway?: boolean;
}

/** A room notice for one member (new messages as a digest, a proposed decision, closing, reopening, an invite). No figures. */
export interface RoomNotice {
  id: Id;
  room: Id;
  to: Id;
  kind: 'message' | 'decision' | 'closed' | 'reopened' | 'invited';
  at: Iso;
  read?: boolean;
}

export interface RoomCreate {
  title: string;
  description?: string;
  subject: Room['subject'];
  kpi: Id;
  slice: string;
}

export type RoomPatch = Partial<Pick<Room, 'title' | 'description' | 'filedUnder'>>;

/** An answer card, posted to a room or shown by Ask. */
export interface AnswerCard {
  route: Route;
  title: string;
  value: string;
  note: string;
  widget?: Id;
}

export interface Message {
  id: Id;
  room: Id;
  author: Id;
  at: Iso;
  text?: string;
  card?: AnswerCard;
  evidence: EvidenceRef[];
  editedAt?: Iso;
  /** A deleted message keeps its place in the thread as "deleted". */
  deletedAt?: Iso;
  /** Held: it states a figure without evidence. */
  held?: boolean;
  /** A figure put in the message ("Add data"), cut to the reader's access. */
  data?: DataAttachment;
  /** The posted answer card rests on figures outside the reader's access: `card` is left out. */
  cardHidden?: boolean;
  /** The claim check (an Evidence case) started on this message; it releases a held message. */
  claim?: Id;
  /** The text states figures outside the reader's access (the room's figure): `text` is left out. */
  textHidden?: boolean;
  /** Its statement checked against the data (the data engine). */
  check?: MessageCheck;
}

export interface MessageCreate {
  text?: string;
  card?: AnswerCard;
  /** The data engine takes an answer card by the id of the reader's own answer, never by its content. */
  answer?: Id;
  evidence?: EvidenceRef[];
  data?: DataAttachmentInput;
}

/** How a figure put in a message shows: frozen when posted, or following loads for a number of days. */
export type DataMode = 'snapshot' | 'live';
export const LIVE_DAYS = [1, 7, 14, 30] as const;
export type LiveDays = (typeof LIVE_DAYS)[number];

/**
 * A figure in a room message. A snapshot keeps the values of the load it was posted on; a live one shows the
 * current load's values until `until`, then its last values ("Was live until ..."). `values` is left out when the
 * reader's access does not cover the figure.
 */
export interface DataAttachment {
  widget: Id;
  kpi: Id;
  slice: string;
  /** The KPI's name and the slice, never a figure. */
  title: string;
  mode: DataMode;
  days?: LiveDays;
  /** The load it was posted on. */
  load: Load;
  /** Live only: when it stops following loads. */
  until?: Iso;
  /** As the reader sees it now (computed by the server). */
  status: 'snapshot' | 'live' | 'expired';
  values?: { unit: Unit; value: number; prev: number; trend: number[]; target?: number; load: Load; change?: number | null; compareLabel?: string | null };
}

export interface DataAttachmentInput {
  widget: Id;
  /** The slice of the figure; the widget's own when not given. */
  slice?: string;
  mode: DataMode;
  /** Live only. */
  days?: LiveDays;
}

/** Which rooms a list shows: open rooms I am in, my departments' rooms, or closed and filed ones I was in. */
export type RoomView = 'mine' | 'department' | 'closed';

/** A task raised from a room, as its Outcome lists it (no figures). */
export interface RoomTask {
  id: Id;
  title: string;
  state: TaskState;
  owner: Id;
  due: string;
}

/** Where a room can be filed: departments and projects. */
export interface FilingOptions {
  departments: string[];
  projects: string[];
}

/* ------------------------------------------------------------------ Evidence */

export type Verdict = 'supported' | 'not_yet' | 'contradicted' | 'cannot_check';
export type CaseKind = 'task_done' | 'claim' | 'ai_work';
export type CaseDecision = 'accept' | 'wait' | 'more' | 'correct' | 'confirm' | 'reopen' | 'override';

/**
 * What a piece of evidence is cut by: a KPI (on a slice, "Group" when not given) or a whole domain. A reader whose
 * access does not cover it is not sent the item; it is counted in the case's `hiddenCount` instead.
 */
export type EvidenceScope = { kpi: Id; slice?: string } | { domain: Domain };

export interface Assertion {
  verdict: Verdict;
  text: string;
  /** Set when the text states a figure: a reader outside it gets the verdict without the words. */
  scope?: EvidenceScope;
  /** `text` only says the reader's access does not cover it (the data engine). */
  closed?: boolean;
}

export interface Artifact {
  kind: 'mail' | 'bank' | 'meeting' | 'figure' | 'document' | 'whatsapp' | 'ledger';
  title: string;
  where: string;
  side: 'for' | 'against';
  /** The access it needs; none means anyone who sees the case may open it. */
  scope?: EvidenceScope;
  /** Where it opens in Brain (the data engine). */
  link?: string;
  /** Found by its words and dates: nobody has judged what it says (the data engine). */
  matched?: boolean;
}

export interface Case extends Lifecycle {
  id: Id;
  kind: CaseKind;
  subject: string;
  task?: Id;
  verdict: Verdict;
  /** In words, for the case's header. */
  summary: string;
  /** Who and when, as people read it ("Hana Qureshi · 2 Dec"). */
  meta: string;
  assertions: Assertion[];
  artifacts: Artifact[];
  hiddenCount: number;
  reviewer: Id;
  /** Who started a claim check (may withdraw it before it is decided). */
  claimant?: Id;
  decision?: { what: CaseDecision; by: Id; reason?: string; at: Iso };
  /** On the roadmap (AI employees). */
  roadmap?: boolean;
  /** The figure the summary states, when it states one: a reader outside it gets the verdict without the figures. */
  scope?: EvidenceScope;
  /** Someone other than the reviewer asked to close the task against its gate: the reviewer decides. */
  overrideRequest?: { by: Id; reason: string; at: Iso };
  /** The load the check ran on. */
  load?: Load;
  /** `checking`: the verdict is not in yet; `failed`: `note` says why (the data engine). */
  state?: 'checking' | 'checked' | 'failed';
  note?: string;
  /** The verdict put in a sentence; the verdict itself is decided by code. */
  explanation?: string;
  where?: string;
  /** When it was last checked. */
  checked?: Iso;
  /** The task's owner, who may ask for the check again. */
  owner?: Id;
  kpi?: Id;
  slice?: string;
  /** Brain did not answer, so its records are unknown rather than absent. */
  recordsUnread?: boolean;
  /** From the list: its records were not read. */
  brief?: boolean;
}

export interface ClaimCreate {
  text: string;
  where: string;
  kpi: Id;
}

export type SourceKind = 'figure' | 'bank' | 'ledger' | 'mail' | 'whatsapp' | 'documents' | 'meeting' | 'portal' | 'approvals' | 'other';

export interface Source {
  kind: SourceKind;
  label: string;
}

/** "How we will know it is done", on every task. */
export interface EvidenceDescription extends Lifecycle {
  task: Id;
  what: string;
  where: Source[];
  /** By when, as a date. */
  by?: Iso;
  confirm?: Id;
  draftedFrom: 'meeting' | 'figure' | 'room' | 'checklist' | 'playbook' | 'manual';
  /** Who wrote this version (the creator until it is edited). */
  updatedBy?: Id;
}

export type EvidenceDescriptionInput = Pick<EvidenceDescription, 'what' | 'where' | 'by' | 'confirm' | 'draftedFrom'>;

export interface Playbook extends Lifecycle {
  id: Id;
  name: string;
  what: string;
  where: Source[];
  retiredAt?: Iso;
  /** How many tasks use it. */
  uses: number;
}

export type PlaybookInput = Pick<Playbook, 'name' | 'what' | 'where'>;

/**
 * `done`: closed on a met evidence gate (or with no gate); `done_override`: closed against the gate with a reason;
 * `verified`: the reviewer accepted it on the evidence; `not_verified`: closed with nothing that could be checked.
 */
export type TaskState = 'open' | 'in_progress' | 'awaiting_evidence' | 'verified' | 'not_verified' | 'done' | 'done_override';

/** A Brain task tracked to a figure. Figures are present only when the caller sees the KPI. */
export interface TrackedTask extends TrackedTaskRef {
  title: string;
  project: string;
  due: string;
  state: TaskState;
  /** What the figure is read for ("October 2026", "Year to date"); the same figure for another period differs. */
  period?: string;
  atRaise?: number;
  now?: number;
  target?: number;
  room?: Id;
  /** The case on it, when there is one the reader may open (the data engine). */
  caseId?: Id;
}

/** Raise task: a title with names and direction (never a figure), a required target, and its evidence description. */
export interface RaiseTaskInput {
  title: string;
  kpi: Id;
  slice: string;
  where: string;
  owner: Id;
  target: number;
  due: string;
  evidence: EvidenceDescriptionInput;
  playbook?: Id;
  /** The room it was raised from. */
  room?: Id;
  /** Where it goes in Brain, by id (else `where` is read as words). */
  project?: Id;
  workArea?: Id;
  parent?: Id;
  /** Which way the figure must go to meet the target; the KPI's good side when left out. */
  direction?: 'min' | 'max';
  /** The signal it was raised from: the task is then checked on that signal's month. */
  signal?: Id;
  watchers?: Id[];
}

/** What a new task on a figure starts from: the open tasks already there, where it goes, whose it is and its target. */
export interface TaskDraft {
  kpi: Id;
  /** The slice as the person sees it: for someone who sees one company, "Group" is that company. */
  slice: string;
  open: TrackedTask[];
  /** The suggested owner first. */
  owners: Id[];
  owner?: Id;
  /** The suggested project first, each with its work areas. */
  projects: { id: Id; name: string; areas: { id: Id; name: string }[] }[];
  project?: Id;
  workArea?: Id;
  direction: 'min' | 'max';
  title: string;
  /** Only where a target exists (the signal's line, a lens's goal, the plan); otherwise the person gives it. */
  target?: number;
}

/** The Monday page: what the last week's loads moved, what is open, and tasks that are done while their figure is not. */
export interface MondayReview {
  load: Load;
  moved: { signal: Id; kpi: Id; slice: string; headline: string; change: SignalEvent['action'] | 'opened' }[];
  signals: Signal[];
  tasks: TrackedTask[];
}

/* ------------------------------------------------------------------ Ask and Home */

export interface AskContext {
  board?: Id;
  room?: Id;
  case?: Id;
  widget?: Id;
  /** The page's filters: the place and the period a question leaves out. */
  filters?: Filters;
}

export interface AskAnswer extends AnswerCard {
  question: string;
  kpi?: Id;
  /** What is kept in place of the card, and what a room posts (the data engine, as everything below). */
  id?: Id;
  /** The route in words ("Certified KPI"). */
  label?: string;
  kind?: 'figure' | 'change' | 'why' | 'definition' | 'answer';
  slice?: string;
  period?: string | null;
  asOf?: string;
  load?: Load;
  signoff?: { state: string; label: string };
  source?: { owner: string; definition: string; formula: string };
  /** The companies "Group" means for this person, when it is not all of them. */
  within?: string[];
  /** The line to read aloud: names and directions, never a figure. */
  spoken?: string;
  /** Questions to ask next. */
  options?: string[];
  /** A planned answer's words (checked against its evidence), its warnings and its rows. */
  paragraphs?: string[];
  caveats?: string[];
  tables?: { title?: string | null; columns: string[]; rows: string[][]; total: number }[];
}

/** What an answer that takes time has so far. The words are checked before they are sent. */
export type AskProgress = { stage?: string; words?: string[] };

/** Something found by name, which this person may open. */
export interface SearchHit {
  type: 'kpi' | 'board' | 'signal' | 'lens' | 'room' | 'case';
  id: Id;
  title: string;
  detail?: string;
  /** For a KPI: the question that reads it. */
  ask?: string;
}

export type ModuleId = 'boards' | 'lens' | 'rooms' | 'evidence' | 'admin';

export interface HomeSummary {
  load: Load;
  certified: number;
  underReview: number;
  /** Neither signed off nor flagged: definitions that wait for finance (the data engine). */
  awaiting?: number;
  /** What waits in each module, for the module cards and the sidebar counts. */
  modules: Record<Exclude<ModuleId, 'admin'>, { count: number; label: string; headline: string }>;
  alerts: number;
  watches: number;
  /** The headline figure line ("Free cash is ..."), present only when the caller sees it. */
  headline?: { kpi: Id; value: number; change: number; unit: Unit };
}

export interface NeedsYouItem {
  id: Id;
  module: ModuleId;
  title: string;
  detail: string;
  due: string;
  /** Overdue or due today. */
  urgent: boolean;
  /** A path inside /data, or a Brain path. */
  to: string;
}

export interface DailyItem {
  id: Id;
  kind: string;
  tone: Tone;
  text: string;
  to: string;
}

/* ------------------------------------------------------------------ Admin: roles, mappings, KPIs, sources (admin-sources) */

/** A role to start from when adding one (`GET /access/presets`). */
export interface RolePreset {
  id: Id;
  name: string;
  scope: RoleScope;
  levels: Record<Domain, Level>;
  parts: PartRights;
  certify: boolean;
  sources: boolean;
}

/** Adding a role: its Brain role id, a name, the preset it starts from, and why. */
export interface RoleCreate {
  id: Id;
  name: string;
  preset: Id;
  scope?: RoleScope;
}

export type MappingKind = 'company' | 'department' | 'project';

/** What one Brain company, department or project maps to in the data. Anything unmapped is visible only at the group. */
export interface Mapping {
  id: Id;
  kind: MappingKind;
  brainId: Id;
  business: string;
  /** Project codes; null: the whole business. */
  projects: string[] | null;
  version: number;
}

export interface MappingTarget {
  business: string;
  projects?: string[] | null;
}

/** A Brain place not yet mapped, with the data's name that matches it by name, if any. A suggestion changes nothing until a person accepts it. */
export interface MappingSuggestion {
  kind: 'company' | 'project';
  brainId: Id;
  name: string;
  suggestion: MappingTarget | null;
}

export type SignoffState = 'certified' | 'reconciled' | 'draft' | 'projection' | 'under_review';

/** A KPI in the admin catalogue: owner, domain, sign-off state. A KPI that does not reconcile is `under_review`, never certified. */
export interface AdminKpi {
  id: Id;
  label: string;
  domain: Domain;
  owner: string;
  kind: string;
  definition: string;
  signoffState: SignoffState;
  signoff: string;
  /** Why it is under review. */
  reasons: string[];
  canCertify: boolean;
  signedOffBy?: Id;
  signedOffAt?: Iso;
  signedOffReason?: string;
}

/** One dated copy of the source data, with how its controls went. */
export interface AdminLoad {
  id: Id;
  asOf: string;
  label: string;
  loadedAt: Iso;
  active: boolean;
  sample: boolean;
  rows: Record<string, number>;
  controlsPassed: number | null;
  controlsTotal: number | null;
  watchItems: number | null;
}

/** A control of a load: pass or fail. The amounts are figures and are not listed. */
export interface LoadControl {
  id: string;
  label: string;
  source: string;
  status: 'pass' | 'fail' | string;
}

/** What changed in a source, waiting for the data owner's explanation. */
export interface SourceChange {
  id: number;
  kind: string;
  subject: string;
  detail: string;
  kpis: Id[];
  status: 'open' | 'explained';
  at: Iso;
}

export type RefreshSchedule = 'manual' | 'hourly' | 'daily' | 'weekly';

/** When a connection refreshes the data. */
export interface ScheduleEntry {
  id: Id;
  name: string;
  connector: string;
  connectorName?: string | null;
  schedule: RefreshSchedule;
  scheduleTime: string;
  enabled: boolean;
  status: string;
  nextRunAt?: Iso | null;
  lastRunAt?: Iso | null;
  syncs: boolean;
}
