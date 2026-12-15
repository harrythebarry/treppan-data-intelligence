import type {
  Case,
  CaseDecision,
  ClaimCreate,
  DataAttachment,
  DataAttachmentInput,
  EvidenceDescription,
  EvidenceDescriptionInput,
  Id,
  Iso,
  Lifecycle,
  Load,
  Playbook,
  PlaybookInput,
  RaiseTaskInput,
  SoftDeleted,
  Source,
  TaskState,
  TrackedTask,
  Unit,
} from './types';

/* ------------------------------------------------------------------ the task page (a Brain task, as Data shows it) */

/** Which way the tagged KPI must move: rise to at least the target, or come down to at most it. */
export type KpiDirection = 'up' | 'down';

/** What the person sets when tagging a KPI on a task. The target sits on the task's link, never in its title. */
export interface KpiTagInput {
  kpi: Id;
  slice: string;
  target: number;
  direction: KpiDirection;
}

/**
 * The KPI tagged on a task, as the reader may see it. `visible` false: the reader's access does not cover the figure,
 * so no label, value or target is sent (the page shows a lock).
 */
export interface TaskKpi {
  kpi: Id;
  slice: string;
  direction: KpiDirection;
  visible: boolean;
  label?: string;
  unit?: Unit;
  /** What the figure is read for: "October 2026", "Year to date". */
  period?: string;
  atRaise?: number;
  now?: number;
  target?: number;
  trend?: number[];
  load?: Load;
  /** The latest two loads both reach the target: what a task still worked on needs. On one marked done, one load is enough. */
  twoLoadsAgree?: boolean;
}

/** The evidence gate: every part chosen must pass before the task closes. */
export interface EvidenceGate {
  /** The tagged KPI reaches its target: on one load after the task was raised once it is done, on two that agree before. */
  figure: boolean;
  /** The evidence the description names is found where it says to look. */
  evidence: boolean;
  /** A named person accepts the work. */
  reviewer?: Id;
}

export type GatePartKey = 'figure' | 'evidence' | 'reviewer';
export type GatePartState = 'met' | 'not_met' | 'waiting';

export interface GatePart {
  key: GatePartKey;
  /** In names: "Collections vs plan reaches its target", "Rania Aziz accepts". */
  label: string;
  state: GatePartState;
  /** Why it is in that state, with the figure only when the reader sees it. */
  why: string;
}

export interface GateStatus {
  parts: GatePart[];
  met: boolean;
  missing: GatePart[];
}

export type Priority = 'urgent' | 'high' | 'medium' | 'low' | 'none';

export interface TaskComment {
  id: Id;
  author: Id;
  at: Iso;
  text: string;
  /** A figure in the comment, the same shape as in a Dataroom message (`values` cut to the reader). */
  data?: DataAttachment;
  editedAt?: Iso;
  version: number;
}

export interface TaskActivity {
  id: Id;
  at: Iso;
  actor: Id;
  text: string;
}

/** A Brain task with what Data adds to it: the KPI tag, the evidence gate, comments with data, the activity log. */
export interface BrainTask extends Lifecycle {
  /** The task's key ("FIN-41"). */
  id: Id;
  title: string;
  project: string;
  /** The work area inside the project ("Sales and collections"). */
  area?: string;
  owner: Id;
  raiser: Id;
  watchers: Id[];
  /** Due date (ISO day). */
  due: Iso;
  state: TaskState;
  priority: Priority;
  labels: string[];
  description: string;
  subtasks: { key: Id; title: string; done: boolean; who: Id }[];
  links: { rel: string; ref: Id; title?: string }[];
  files: { name: string; size: string; at: Iso }[];
  kpi?: TaskKpi;
  gate?: { definition: EvidenceGate; status: GateStatus };
  accepted?: { by: Id; at: Iso };
  override?: { by: Id; reason: string; at: Iso };
  /** Someone other than the case's reviewer asked to close it against the gate; it stays open until the reviewer decides. */
  overrideRequest?: { by: Id; reason: string; at: Iso };
  /** Who reviews the task's case: the gate's reviewer, else its raiser. */
  reviewer: Id;
  /** The latest evidence case on the task, when there is one. */
  caseId?: Id;
  /** Earlier versions of "How we will know it is done", newest first (the history the spec keeps). */
  descriptionHistory: DescriptionVersion[];
  comments: TaskComment[];
  activity: TaskActivity[];
  /** What the reader may do on it. */
  may: { edit: boolean; comment: boolean };
}

/** An earlier version of "How we will know it is done": who wrote it, when it was replaced, and all it said. */
export interface DescriptionVersion {
  /** When it was replaced. */
  at: Iso;
  /** Who wrote this version. */
  by: Id;
  what: string;
  where?: Source[];
  /** By when, as a date. */
  until?: Iso;
  confirm?: Id;
}

/** What "Mark done" did. */
export interface MarkDoneResult {
  task: BrainTask;
  /** `done`: met (or no gate); `awaiting_evidence`: held with what is missing; `not_verified`: nothing to check. */
  outcome: 'done' | 'awaiting_evidence' | 'not_verified' | 'done_unchecked';
  case?: Case;
}

/**
 * Evidence Intelligence: cases (task done, claim, AI work) and their decisions, claim checks, the evidence
 * description on every task, playbooks, tasks tracked to a figure, and the task page (KPI tag, evidence gate,
 * comments, activity).
 * Routes: architecture section 5.2, "Evidence" (cases and claims on the data engine; descriptions, playbooks and
 * tasks on Brain).
 *
 * A decided case is a record: it is never deleted. A playbook is retired (not deleted) and restored at any time;
 * tasks using it keep their own copy. A case's artifacts and figure-bearing words are cut to the reader (its
 * reviewer gets them all, design 10.5 step 3), and `hiddenCount` counts what was left out. Removing a task's evidence description leaves it with nothing to check: marked done, it closes as
 * "not verified".
 */
export interface EvidenceRepository {
  cases(queue?: 'review' | 'all'): Promise<Case[]>;
  getCase(id: Id): Promise<Case>;
  claim(input: ClaimCreate): Promise<Case>;
  /** Own claim, before it is decided. */
  withdrawClaim(id: Id): Promise<SoftDeleted>;
  restoreClaim(id: Id): Promise<Case>;
  /** Checks again after new evidence (an undecided case only). */
  rerun(id: Id): Promise<Case>;
  /**
   * The case's reviewer only (`forbidden` for anyone else, group-wide roles included). `override` (accept anyway) and
   * `reopen` need a reason (`needs_reason`). Any decision makes the case a record.
   */
  decide(id: Id, what: CaseDecision, reason?: string): Promise<Case>;

  evidenceDescription(taskId: Id): Promise<EvidenceDescription | null>;
  saveEvidenceDescription(taskId: Id, input: EvidenceDescriptionInput, version?: number): Promise<EvidenceDescription>;
  removeEvidenceDescription(taskId: Id, version: number): Promise<SoftDeleted>;
  restoreEvidenceDescription(taskId: Id): Promise<EvidenceDescription>;

  playbooks(includeRetired?: boolean): Promise<Playbook[]>;
  createPlaybook(input: PlaybookInput): Promise<Playbook>;
  updatePlaybook(id: Id, patch: Partial<PlaybookInput>, version: number): Promise<Playbook>;
  /** Retiring is not deleting: it is undone by `restorePlaybook` at any time (no 30-day window), and audited. */
  retirePlaybook(id: Id, version: number): Promise<Playbook>;
  restorePlaybook(id: Id): Promise<Playbook>;

  trackedTasks(): Promise<TrackedTask[]>;
  /** Open tasks on the same figure and slice: offered before raising a new one. */
  tasksOnFigure(kpi: Id, slice?: string): Promise<TrackedTask[]>;
  /** Creates the task in Brain. Throws `figure_in_title` or `needs_target`. */
  raiseTask(input: RaiseTaskInput): Promise<TrackedTask>;
  /** Watch an existing task instead of raising a new one. */
  watchTask(taskId: Id): Promise<TrackedTask>;

  /* ---------------------------------------------------------------- the task page */

  /** Tasks the person owns, raised or watches (every task for a group-wide role), for the page's previous / next. */
  tasks(): Promise<BrainTask[]>;
  /** `not_found` when the reader may not see the task. */
  task(ref: Id): Promise<BrainTask>;
  /** Tag or change the KPI: only one the person sees on that slice (`out_of_scope`); a target is required (`needs_target`). */
  tagKpi(ref: Id, tag: KpiTagInput, version?: number): Promise<BrainTask>;
  /** Soft: the tag is kept as it was and `restoreKpiTag` puts it back exactly (when raised, now, room, its place). */
  untagKpi(ref: Id, version: number): Promise<SoftDeleted>;
  /** Undo of `untagKpi`: not re-checked against the reader's grants (the figure was theirs to see through this task). */
  restoreKpiTag(ref: Id): Promise<BrainTask>;
  /** Define or edit the gate. The figure part needs a tagged KPI; the evidence part needs a description. */
  setGate(ref: Id, gate: EvidenceGate, version?: number): Promise<BrainTask>;
  removeGate(ref: Id, version: number): Promise<BrainTask>;
  /** Checks the gate: met → done; not met → awaiting evidence with what is missing; opens or updates the case. */
  markDone(ref: Id): Promise<MarkDoneResult>;
  /**
   * Close against the gate; the reason goes in the activity and on the case (`needs_reason`). Only the case's reviewer
   * closes it this way; anyone else (the owner) records an override request and the task waits for the reviewer.
   */
  overrideGate(ref: Id, reason: string): Promise<BrainTask>;
  /** The gate's named reviewer accepts the work (`forbidden` for anyone else). */
  acceptAsReviewer(ref: Id): Promise<BrainTask>;
  comment(ref: Id, input: { text: string; data?: DataAttachmentInput }): Promise<TaskComment>;
  /** Author only (`not_owner`). */
  editComment(ref: Id, commentId: Id, text: string, version: number): Promise<TaskComment>;
  /** Author only; soft (Recently deleted, Undo). */
  deleteComment(ref: Id, commentId: Id, version: number): Promise<SoftDeleted>;
  restoreComment(ref: Id, commentId: Id): Promise<TaskComment>;
  /** What an embedded figure would look like now, as the reader sees it (the Add data preview). */
  previewData(spec: DataAttachmentInput): Promise<DataAttachment>;
}
