/**
 * Who may see and do what in Data Intelligence: pure functions over a role and the person's tracked tasks.
 *
 * This is the UI's gate (what to draw, which menu items to offer). The data's gate is the server: Brain's forwarder
 * and the data engine cut every figure to the caller's scope (architecture, section 5.1). The mocks apply these same
 * functions to the sample data so the previewed personas see what they would on a backend.
 */
import type { Domain, Id, Kpi, Level, ModuleId, MyAccess, Part, Role, TrackedTaskRef } from './types';

/** The level a role holds on a domain. */
export function levelOf(role: Role, domain: Domain): Level {
  return role.levels[domain] ?? 'none';
}

/** Whether a level opens figures by itself (without the tracked-figure exception). */
export const opensFigures = (level: Level): boolean => level === 'view' || level === 'export';

/**
 * The tracked-figure exception: the owner, the raiser or a watcher of a task tracked to the KPI sees that one
 * figure, on that task's slice. Without a slice it answers whether any such task exists.
 */
export function tracksFigure(tracked: readonly TrackedTaskRef[], person: Id, kpi: Id, slice?: string): boolean {
  return tracked.some(
    (t) =>
      t.kpi === kpi &&
      (slice === undefined || t.slice === slice) &&
      (t.owner === person || t.raiser === person || t.watchers.includes(person)),
  );
}

/** The slices a person sees of a KPI through tracked tasks alone. */
export function trackedSlices(tracked: readonly TrackedTaskRef[], person: Id, kpi: Id): string[] {
  return [...new Set(tracked.filter((t) => t.kpi === kpi && (t.owner === person || t.raiser === person || t.watchers.includes(person))).map((t) => t.slice))];
}

/**
 * Whether the person sees a KPI's figure (on a slice, when given): View or Export on its domain, or Tracked only
 * and a task of theirs tracked to it.
 */
export function sees(access: Pick<MyAccess, 'role' | 'person' | 'tracked'>, kpi: Pick<Kpi, 'id' | 'domain'>, slice?: string): boolean {
  const level = levelOf(access.role, kpi.domain);
  if (opensFigures(level)) return true;
  if (level === 'tracked') return tracksFigure(access.tracked, access.person.id, kpi.id, slice);
  return false;
}

/** Whether the person may export a KPI's data: View and export on its domain. Tracked figures never export. */
export function canExport(access: Pick<MyAccess, 'role'>, kpi: Pick<Kpi, 'domain'>): boolean {
  return levelOf(access.role, kpi.domain) === 'export';
}

/** Whether the role holds a part (a module right). */
export function can(access: Pick<MyAccess, 'role'>, part: Part): boolean {
  return access.role.parts[part] === true;
}

/** Whether a module is open to the person. Admin opens with `data.access:manage`, or with a finance control (sign off KPIs, manage sources) for that control's own page. */
export function mayUseModule(access: Pick<MyAccess, 'role'>, module: ModuleId): boolean {
  switch (module) {
    case 'boards':
      return can(access, 'boards');
    case 'lens':
      return can(access, 'lens');
    case 'rooms':
      return can(access, 'rooms');
    case 'evidence':
      return can(access, 'evidence');
    case 'admin':
      return can(access, 'admin') || access.role.certify || access.role.sources;
  }
}

/**
 * Pages inside a module that are the person's own and open regardless of the module right:
 * My alerts and My watches live under Data Lens, but anyone who can see a figure may alert on it.
 */
export function isPersonalPath(module: ModuleId, rest: string): boolean {
  /* A task's own page (Evidence, `tasks/<ref>`): its owner, raiser and watchers open it without Evidence review rights; the task's access is checked when it loads. The tracked tasks list is cut the same way, to the tasks the person is on. */
  if (module === 'evidence' && /^(tasks\/[^/]+|tracked)\/?$/.test(rest)) return true;
  return module === 'lens' && /^(alerts|watches)(\/|$)/.test(rest);
}

/** The levels a domain string encodes in the prototype's role table: E, V, T, N per domain. */
export function levelFromLetter(letter: string): Level {
  if (letter === 'E') return 'export';
  if (letter === 'V') return 'view';
  if (letter === 'T') return 'tracked';
  return 'none';
}

/** Whether a title carries a figure: digits, a percentage or an amount. Titles carry names and directions only. */
export function hasFigure(text: string): boolean {
  return /\d/.test(text);
}

/** A title with its figures taken out: "Raise collections on Tréppan Tower to 90%" -> "... to". */
export function withoutFigures(text: string): string {
  return text
    .replace(/(AED\s*)?[0-9][0-9.,]*\s*(%|[KMB]\b)?/gi, '')
    .replace(/\s+/g, ' ')
    .trim();
}
