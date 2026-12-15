/**
 * Databoards' pure rules: how the workspace groups boards, who may change or delete a board (and why not), the
 * slicers as an address, and a widget's data as a table. The repositories enforce the same rules; these only draw.
 */
import { hasFigure } from '../../features/data/access';
import type { Board, Filters, Id, Kpi, Page, Route, ShapeChange, TableColumn, Template, Tone, Unit, Widget, WidgetData, WidgetDataOf, WidgetRef } from '../../features/data/types';

/* ------------------------------------------------------------------ the workspace */

export interface BoardGroups {
  following: Board[];
  mine: Board[];
  department: Board[];
  group: Board[];
  /** The nine finance views, each opening its own screen. */
  finance: Board[];
}

/**
 * The workspace's sections, each board once: Following first, then the person's own boards, their department's,
 * the company's or group's, and the finance views. Within a section, a place's default board comes first.
 */
export function groupBoards(boards: readonly Board[], me: Id | undefined): BoardGroups {
  const out: BoardGroups = { following: [], mine: [], department: [], group: [], finance: [] };
  for (const b of boards) out[b.following ? 'following' : homeSection(b, me)].push(b);
  for (const list of Object.values(out) as Board[][]) list.sort((a, b) => Number(!!b.isDefault) - Number(!!a.isDefault));
  return out;
}

/** The section a board belongs to when it is not followed. A copy its owner published sits with the place it is for. */
export function homeSection(b: Pick<Board, 'owner' | 'scope' | 'standard' | 'publishedFrom'>, me: Id | undefined): Exclude<keyof BoardGroups, 'following'> {
  return b.standard ? 'finance' : b.owner === me && !b.publishedFrom ? 'mine' : b.scope === 'department' ? 'department' : 'group';
}

export const SECTION_NAMES: Record<keyof BoardGroups, string> = { following: 'Following', mine: 'My boards', department: 'Department', group: 'Group', finance: 'Finance views' };

export const SECTION_EMPTY: Record<keyof BoardGroups, string> = {
  following: 'Follow a board to keep it here. Followed boards also show on Home.',
  mine: 'Boards you make are yours until you publish them. Start one from a template, a sentence or a copy.',
  department: 'No department boards are shared with you.',
  group: 'No company or group boards are shared with you.',
  finance: 'Your role opens none of the finance views.',
};

/**
 * What an empty section says. A section that is empty only because the person follows its boards says where they are
 * (under Following), not that none are shared.
 */
export function sectionEmpty(k: keyof BoardGroups, groups: BoardGroups, me: Id | undefined): string {
  if (k === 'following') return SECTION_EMPTY.following;
  const followed = groups.following.filter((b) => homeSection(b, me) === k).length;
  if (!followed) return SECTION_EMPTY[k];
  const one = followed === 1;
  const what =
    k === 'mine'
      ? one ? 'Your board is' : 'Your boards are all'
      : k === 'department'
        ? one ? 'The department board shared with you is' : 'The department boards shared with you are all'
        : k === 'finance'
        ? one ? 'The finance view open to you is' : 'The finance views open to you are all'
        : one ? 'The company or group board shared with you is' : 'The company and group boards shared with you are all';
  return `${what} under Following.`;
}

/** Where a board is shared, in words. */
export function scopeName(b: Pick<Board, 'scope' | 'place' | 'standard'>): string {
  if (b.standard) return 'Everyone whose role opens it';
  if (b.place) return b.place;
  return b.scope === 'mine' ? 'Only you' : b.scope === 'department' ? 'Department' : b.scope === 'company' ? 'Company' : 'Group';
}

/* ------------------------------------------------------------------ who may */

/**
 * Whether the person may change a board: its title, pages and tiles, adding tiles included. Its owner only (features
 * §1, Who may: "manage own boards"); a data administrator transfers another person's board instead of editing it.
 * A published copy is changed through its original. The workspace, the panel and the board view all draw "View only" from this one rule.
 */
export function canEditBoard(b: Pick<Board, 'owner' | 'publishedFrom' | 'standard'>, me: Id | undefined): boolean {
  return !!me && b.owner === me && !b.standard && !b.publishedFrom;
}

/** Why the person may not change a board, or null when they may. */
export function editBlockedReason(b: Pick<Board, 'owner' | 'publishedFrom' | 'standard'>, me: Id | undefined, ownerName: string): string | null {
  if (b.standard) return 'Finance keeps this view';
  if (me && b.owner === me && b.publishedFrom) return 'This is your published copy. Change the original, then update the copy';
  return canEditBoard(b, me) ? null : `Only its owner, ${ownerName}, can change it`;
}

/** Whether the person may transfer a board: its owner, or a data administrator (when someone leaves). */
export function canTransferBoard(b: Pick<Board, 'owner' | 'publishedFrom' | 'standard'>, me: Id | undefined, isAdmin: boolean): boolean {
  return !!me && !b.standard && !b.publishedFrom && (b.owner === me || isAdmin);
}

/** Who a board may go to: never its owner, and an administrator who does not own it never takes it themselves. */
export function transferChoices<P extends { id: Id }>(people: readonly P[], b: Pick<Board, 'owner'>, me: Id | undefined): P[] {
  return people.filter((p) => p.id !== b.owner && (b.owner === me || p.id !== me));
}

/**
 * Whether the person may delete a board, and the line the menu shows either way. Only the owner deletes; a certified
 * board only its certifying owner (owning it after a transfer is not enough); nobody deletes another person's board
 * (administrators transfer it instead).
 */
export function deleteRule(b: Pick<Board, 'owner' | 'certified' | 'certifiedBy' | 'publishedFrom' | 'standard'>, me: Id | undefined, ownerName: string, certifierName = ownerName): { allowed: boolean; reason: string } {
  if (b.standard) return { allowed: false, reason: 'A finance view is not deleted' };
  if (b.publishedFrom && b.owner === me) return { allowed: false, reason: 'A published copy is unpublished, from Share on the original' };
  if (b.certified && !(me && b.owner === me && b.certifiedBy === me)) return { allowed: false, reason: `Certified: only its certifying owner, ${certifierName}, can delete it` };
  if (me && b.owner === me) return { allowed: true, reason: 'Restorable for 30 days' };
  return { allowed: false, reason: `Only its owner, ${ownerName}, can delete it` };
}

/** Why a page may not be deleted, or null. */
export function pageDeleteReason(b: Pick<Board, 'pages'>, editable: boolean, editReason: string | null): string | null {
  if (!editable) return editReason ?? 'Only the board’s owner can change its pages';
  if (b.pages.length <= 1) return 'A board keeps at least one page';
  return null;
}

/** A title a person typed: required, and never a figure. */
export function titleError(title: string, what = 'board'): string | null {
  if (!title.trim()) return `Give the ${what} a ${what === 'page' ? 'name' : 'title'}.`;
  if (hasFigure(title)) return 'A title names people and directions, never a figure.';
  return null;
}

/* ------------------------------------------------------------------ pages and slicers */

/** The page shown: the one in the address, else the board's default page, else the first. */
export function currentPage(b: Pick<Board, 'pages' | 'defaultPage'>, pageId: string | null): { page: Page; index: number } {
  const byId = pageId ? b.pages.findIndex((p) => p.id === pageId) : -1;
  const index = byId >= 0 ? byId : Math.min(Math.max(b.defaultPage, 0), b.pages.length - 1);
  return { page: b.pages[index], index };
}

export const SLICER_KEYS = ['period', 'company', 'project', 'compare'] as const;
type SlicerKey = (typeof SLICER_KEYS)[number];

/** The slicers read from the address (`?period=Oct&company=…`). Names only, never a figure. */
export function slicersFromParams(params: URLSearchParams): Filters {
  const f: Filters = {};
  const period = params.get('period');
  const company = params.get('company');
  const project = params.get('project');
  if (period) f.period = period;
  if (company) f.company = company;
  if (project) f.project = project;
  if (params.get('compare') === 'last_year') f.compare = 'last_year';
  return f;
}

/** A shared link's query: the open page and the slicers, in that order; nothing else in the address. Names only. */
export function shareSearch(params: URLSearchParams): string {
  const out = new URLSearchParams();
  for (const k of ['page', ...SLICER_KEYS]) {
    const v = params.get(k);
    if (v) out.set(k, v);
  }
  return out.toString();
}

/** The address with one slicer changed (empty removes it). Changing the company clears a project outside it. */
export function withSlicer(params: URLSearchParams, key: SlicerKey, value: string, projects: { name: string; company: string }[] = []): URLSearchParams {
  const next = new URLSearchParams(params);
  if (value) next.set(key, value);
  else next.delete(key);
  if (key === 'company' && value) {
    const p = next.get('project');
    if (p && !projects.some((x) => x.name === p && x.company === value)) next.delete('project');
  }
  return next;
}

/** The address with a saved set of filters in place of the slicers; the page stays. */
export function withFilters(params: URLSearchParams, f: Filters): URLSearchParams {
  const next = new URLSearchParams(params);
  for (const k of SLICER_KEYS) {
    const v = f[k];
    if (v) next.set(k, v);
    else next.delete(k);
  }
  return next;
}

/** What a tile draws with: its own filters when it keeps them, else the page's slicers and the selection. */
export function filtersFor(ref: Pick<WidgetRef, 'ownFilters'>, slicers: Filters, cross: string | null): Filters {
  if (ref.ownFilters) return { ...ref.ownFilters };
  return { ...slicers, ...(cross ? { cross } : {}) };
}

/** The filters in force, as people read them (the Filters pane). */
export function describeFilters(f: Filters, cross: string | null, periods: { id: string; label: string }[]): { name: string; value: string }[] {
  return [
    { name: 'Period', value: periods.find((p) => p.id === (f.period ?? 'Nov'))?.label ?? (f.period ? f.period : 'Each tile’s own') },
    { name: 'Company', value: f.company ?? 'All your access covers' },
    { name: 'Project', value: cross ? `${cross} (selected on a chart)` : (f.project ?? 'All') },
    { name: 'Compare with', value: f.compare === 'last_year' ? 'The same month last year' : 'Nothing' },
  ];
}

/* ------------------------------------------------------------------ shape by prompt and templates */

export const ROUTE_NAMES: Record<Route, string> = { certified: 'Certified KPI', composed: 'Composed from certified measures', exploratory: 'Exploratory: a lead to check, not a figure to report' };

export const SHAPE_TONE: Record<ShapeChange['kind'], Tone> = { add: 'green', change: 'blue', remove: 'red' };
export const SHAPE_KIND: Record<ShapeChange['kind'], string> = { add: 'Add', change: 'Change', remove: 'Remove' };

export interface TemplateFacts {
  tiles: number;
  /** The team that owns most of its figures ("Receivables"). */
  owner: string;
  /** Every tile is on a certified KPI by a certified route. */
  certified: boolean;
  /** Tiles the person's access does not open. */
  locked: number;
}

/** What a template card says: its owner, whether every tile is certified, and how many stay locked for the person. */
export function templateFacts(t: Template, widgets: readonly Widget[], kpis: readonly Kpi[], sees: (w: Widget) => boolean): TemplateFacts {
  const defs = t.widgets.map((id) => widgets.find((w) => w.id === id)).filter((w): w is Widget => !!w);
  const owners = new Map<string, number>();
  let certified = defs.length > 0;
  for (const w of defs) {
    const k = kpis.find((x) => x.id === w.kpi);
    if (k) owners.set(k.owner, (owners.get(k.owner) ?? 0) + 1);
    if (w.route !== 'certified' || k?.cert !== 'certified') certified = false;
  }
  const owner = [...owners.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? 'Finance';
  return { tiles: t.widgets.length, owner, certified, locked: defs.filter((w) => !sees(w)).length };
}

/* ------------------------------------------------------------------ a widget as a table (focus mode) */

const unitFormat = (u: Unit): TableColumn['format'] => u;

/** Any widget's data drawn as a table ("Show as table"). Numbers stay numbers; nothing is computed by a model. */
export function asTable(d: WidgetData): WidgetDataOf<'table'> {
  switch (d.kind) {
    case 'table':
      return d;
    case 'kpi': {
      const f = d.figure;
      const rows = [
        { label: 'Now', value: f.value },
        { label: 'Previous load', value: f.prev },
        ...(f.target !== undefined ? [{ label: 'Target', value: f.target }] : []),
      ];
      return { kind: 'table', rowKey: 'label', columns: [{ key: 'label', label: 'Figure' }, { key: 'value', label: 'Value', align: 'end', format: unitFormat(d.unit) }], rows };
    }
    case 'bar': {
      const compare = d.rows.some((r) => r.compare !== undefined);
      return {
        kind: 'table',
        rowKey: 'label',
        columns: [
          { key: 'label', label: 'Name' },
          { key: 'value', label: 'Value', align: 'end', format: unitFormat(d.unit) },
          ...(compare ? [{ key: 'compare', label: 'Last year', align: 'end' as const, format: unitFormat(d.unit) }] : []),
        ],
        rows: d.rows.map((r) => ({ label: r.label, value: r.value, ...(compare ? { compare: r.compare ?? null } : {}) })),
      };
    }
    case 'line':
      return {
        kind: 'table',
        rowKey: 'month',
        columns: [{ key: 'month', label: 'Month' }, ...d.series.map((s, i) => ({ key: `s${i}`, label: s.name, align: 'end' as const, format: unitFormat(d.unit) }))],
        rows: d.labels.map((m, j) => Object.fromEntries([['month', m], ...d.series.map((s, i) => [`s${i}`, s.values[j] ?? null])])),
      };
    case 'columns':
      return { kind: 'table', rowKey: 'label', columns: [{ key: 'label', label: 'Name' }, { key: 'value', label: 'Value', align: 'end' }], rows: d.labels.map((l, i) => ({ label: l, value: d.values[i] ?? null })) };
    case 'list':
      return { kind: 'table', rowKey: 'name', columns: [{ key: 'name', label: 'Name' }, { key: 'state', label: 'State' }, { key: 'note', label: 'Note' }], rows: d.items.map((i) => ({ name: i.name, state: i.state, note: i.note ?? null })) };
    case 'checklist':
      return {
        kind: 'table',
        rowKey: 'id',
        columns: [{ key: 'title', label: 'Item' }, { key: 'area', label: 'Area' }, { key: 'due', label: 'Due' }, { key: 'state', label: 'State' }],
        rows: d.items.map((i) => ({ id: i.id, title: i.title, area: i.area, due: i.due, state: i.state })),
      };
  }
}

/* ------------------------------------------------------------------ export */

/** One file for a page: each exported tile's CSV under its title, with the watermark lines kept. */
export function joinExports(board: Pick<Board, 'title'>, page: Pick<Page, 'name'>, parts: { title: string; content: string }[]): string {
  return [`# ${board.title} · ${page.name}`, ...parts.map((p) => `\n# ${p.title}\n${p.content}`)].join('\n');
}

/** Counts in words for a confirm dialog ("3 pages", "1 tile"). */
export const plural = (n: number, one: string, many = `${one}s`): string => `${n} ${n === 1 ? one : many}`;

/** How many tiles a board holds across its pages. */
export const tileCount = (b: Pick<Board, 'pages'>): number => b.pages.reduce((a, p) => a + p.widgets.length, 0);
