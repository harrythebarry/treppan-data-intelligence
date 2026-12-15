import type {
  Alert,
  AlertCreate,
  AlertPatch,
  Id,
  Iso,
  Kpi,
  Lens,
  LensCreate,
  LensGoal,
  LensPatch,
  LensSubscription,
  MondayReview,
  Signal,
  SignalEvent,
  SignalFilter,
  SignalState,
  SoftDeleted,
  TaskDraft,
  Watch,
  WatchCreate,
  WatchPatch,
} from './types';

/**
 * Data Lens: shared lenses and their signals, and the person's own alerts and watches.
 * Routes: architecture section 5.2, "Data Lens" (`/lenses`, `/signals`, `/me/alerts`, `/me/watches`).
 *
 * Lens writes need `datalens:manage`; without it `createLens` proposes (status `proposed`) and the KPI's owner
 * approves. Deleting a lens closes its open signals as `lens_removed`; their history is kept.
 *
 * Every lens is tied to a KPI and holds it to a goal (`kpi`, `goal`): a create without a KPI, a goal without its
 * number, a KPI the caller cannot see, or a name carrying a figure is refused (`invalid`, `out_of_scope`,
 * `figure_in_title`). Pause, resume and delete need the manage right or to be the lens's creator; approve and reject
 * need the manage right; a rejected proposal can be restored like a deleted lens.
 *
 * Reads need "Data Lens: receive signals" (`forbidden` without it); a lens on a KPI the caller does not see comes
 * without its numbers (`goal.value`, `rule.threshold`). Subscriptions are the caller's own. A signal moves only as its
 * lifecycle allows (`signalMoves`; anything else is `invalid`), and a lens with open signals keeps its KPI.
 */
export interface LensRepository {
  lenses(): Promise<Lens[]>;
  lens(id: Id): Promise<Lens>;
  createLens(input: LensCreate): Promise<Lens>;
  updateLens(id: Id, patch: LensPatch, version: number): Promise<Lens>;
  pauseLens(id: Id, version: number): Promise<Lens>;
  resumeLens(id: Id, version: number): Promise<Lens>;
  approveLens(id: Id, version: number): Promise<Lens>;
  rejectLens(id: Id, version: number): Promise<SoftDeleted>;
  removeLens(id: Id, version: number): Promise<SoftDeleted>;
  restoreLens(id: Id): Promise<Lens>;

  signals(filter?: SignalFilter): Promise<Signal[]>;
  signal(id: Id): Promise<Signal>;
  acknowledge(id: Id): Promise<Signal>;
  /** Needs a reason (`needs_reason`). */
  dismiss(id: Id, reason: string): Promise<Signal>;
  snooze(id: Id, until: Iso): Promise<Signal>;
  reopen(id: Id): Promise<Signal>;
  /** What moved in the last week, what is open, and the tasks awaiting their figure. */
  monday(): Promise<MondayReview>;

  /** What raising a task on this figure starts from; a signal brings its own figure, month and line. */
  taskDraft(kpi: Id, slice: string, signal?: Id): Promise<TaskDraft>;

  /** Widgets subscribed to an existing lens's signals. */
  subscriptions(): Promise<LensSubscription[]>;
  subscribe(lens: Id, widget: Id): Promise<LensSubscription>;
  unsubscribe(lens: Id, widget: Id): Promise<void>;

  alerts(): Promise<Alert[]>;
  /**
   * Who may be told about a widget's figure on a slice ("Any project" is the group): the people whose access covers
   * it. An alert's "Also tell" offers only these; a create or update naming anyone else is refused (`out_of_scope`).
   */
  alertRecipients(widget: Id, slice: string): Promise<Id[]>;
  createAlert(input: AlertCreate): Promise<Alert>;
  updateAlert(id: Id, patch: AlertPatch, version: number): Promise<Alert>;
  removeAlert(id: Id, version: number): Promise<SoftDeleted>;
  restoreAlert(id: Id): Promise<Alert>;

  watches(): Promise<Watch[]>;
  createWatch(input: WatchCreate): Promise<Watch>;
  updateWatch(id: Id, patch: WatchPatch, version: number): Promise<Watch>;
  removeWatch(id: Id, version: number): Promise<SoftDeleted>;
  restoreWatch(id: Id): Promise<Watch>;
}

/* ------------------------------------------------------------------ the lens goal: rules both implementations share */

/** Whether a goal draws a line on the KPI (at least or at most a value). */
export const goalHasLine = (g: LensGoal | undefined): g is LensGoal & { op: 'min' | 'max'; value: number } =>
  !!g && (g.op === 'min' || g.op === 'max') && typeof g.value === 'number' && Number.isFinite(g.value);

/** Whether the value at `i` breaches the goal: under a minimum, over a maximum, or the third rise running. */
export function breachAt(goal: LensGoal | undefined, values: readonly number[], i: number): boolean {
  if (!goal || i < 0 || i >= values.length) return false;
  if (goal.op === 'min') return goalHasLine(goal) && values[i] < goal.value;
  if (goal.op === 'max') return goalHasLine(goal) && values[i] > goal.value;
  if (goal.op === 'norise') return i >= 3 && values[i] > values[i - 1] && values[i - 1] > values[i - 2] && values[i - 2] > values[i - 3];
  return false;
}

/** Each point's breach, in order. */
export const breaches = (goal: LensGoal | undefined, values: readonly number[]): boolean[] => values.map((_, i) => breachAt(goal, values, i));

/** Whether a goal holds on the latest point of a trend. A goal with no line holds unless the lens says otherwise. */
export const goalHolds = (goal: LensGoal | undefined, values: readonly number[]): boolean => !breachAt(goal, values, values.length - 1);

/** A goal that can be saved, or the sentence that says what is missing. */
export function goalProblem(goal: LensGoal | undefined): string | null {
  if (!goal) return 'Say what the lens holds the KPI to.';
  if (!['min', 'max', 'norise', 'none'].includes(goal.op)) return 'Choose how the lens holds the KPI.';
  if ((goal.op === 'min' || goal.op === 'max') && !goalHasLine(goal)) return 'Give the objective a number, or choose a lens with no line.';
  return null;
}

/** The goal a proposal from a widget starts with: the KPI's target in its good direction, else "no rise". */
export const defaultGoal = (kpi: Pick<Kpi, 'target' | 'up'>): LensGoal =>
  kpi.target !== undefined ? { op: kpi.up ? 'min' : 'max', value: kpi.target } : { op: kpi.up ? 'none' : 'norise' };

/* ------------------------------------------------------------------ the signal lifecycle (architecture 6, "Signal") */

/** States in which a signal is still in someone's hands: open, acknowledged or snoozed (deleting its lens closes these). */
export const HANDLED_SIGNAL_STATES: readonly SignalState[] = ['new', 'persisting', 'escalated', 'acknowledged', 'snoozed'];

/**
 * What a person may do to a signal in a state: acknowledge an open one; dismiss or snooze an open or acknowledged
 * one; reopen an acknowledged, snoozed or dismissed one. A resolved signal, or one whose lens was removed, is closed.
 */
export function signalMoves(state: SignalState): { acknowledge: boolean; dismiss: boolean; snooze: boolean; reopen: boolean } {
  const open = state === 'new' || state === 'persisting' || state === 'escalated';
  return {
    acknowledge: open,
    dismiss: open || state === 'acknowledged',
    snooze: open || state === 'acknowledged',
    reopen: state === 'acknowledged' || state === 'snoozed' || state === 'dismissed',
  };
}

/** The state a reopened signal returns to: escalated if it ever was, else persisting after a second load, else new. */
export const reopenedState = (s: Pick<Signal, 'loads'> & { history?: readonly SignalEvent[] }): SignalState =>
  s.history?.some((e) => e.action === 'escalated') ? 'escalated' : s.loads > 1 ? 'persisting' : 'new';
