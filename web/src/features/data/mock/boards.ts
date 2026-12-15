import { hasFigure, withoutFigures } from '../access';
import type { BoardsRepository } from '../boards.repository';
import { DataError } from '../errors';
import type { Board, Id, Page, RowDrill, ShapeChange, WidgetRef, WidgetSize } from '../types';
import { widgetOf } from './figures';
import * as S from './seed';
import { live, type MockStore } from './store';

const sizeFor = (widget: Id): WidgetSize => {
  const w = S.WIDGETS.find((x) => x.id === widget);
  return !w || w.type === 'kpi' ? 'kpi' : w.wide ? 'wide' : 'half';
};

/** Figure tiles first, then charts and tables (a board from a sentence reads top-down). */
const figuresFirst = (ids: Id[]): Id[] => [...ids].sort((a, b) => (sizeFor(a) === 'kpi' ? 0 : 1) - (sizeFor(b) === 'kpi' ? 0 : 1));

/** "Split this by company", "add last year": a tile on the page that a sentence turns into another. */
const CHANGES: { re: RegExp; from: Id; to: Id }[] = [
  { re: /compan/, from: 'w-coll-project', to: 'w-coll-company' },
  { re: /last year|compare/, from: 'w-coll-project', to: 'w-coll-lastyear' },
];

/**
 * A sentence as a board's title and description: its figures and the comparisons that lead to them go
 * ("below 90%", "above AED 5,000,000"), so neither carries a figure to the people it is shared with.
 */
export const plainSentence = (s: string): string =>
  withoutFigures(s.replace(/\b(below|above|over|under|at least|at most|more than|less than|worse than|better than)\s+(AED\s*)?[0-9][0-9.,]*\s*(%|[KMB]\b)?/gi, ''))
    .replace(/\s+([,.;:])/g, '$1')
    .replace(/([,;:])(?=[,;:]|$)/g, '')
    .replace(/^[\s,;:]+|[\s,;:]+$/g, '')
    .replace(/\s+/g, ' ')
    .trim();

const ROUTE_LABEL = { certified: 'Certified KPI', composed: 'Composed from certified measures', exploratory: 'Exploratory: a lead to check' } as const;

export function createMockBoardsRepository(store: MockStore): BoardsRepository {
  const board = (id: Id) => live(store.boards, (b) => b.id === id);
  const pageOf = (b: Board, pageId: Id): Page => {
    const p = b.pages.find((x) => x.id === pageId);
    if (!p) throw new DataError('not_found');
    return p;
  };
  /** The board as the reader sees it: following and followers are theirs, and they may change their own boards. */
  const view = (b: Board): Board => {
    const followers = store.boardFollows[b.id] ?? [];
    return { ...b, following: followers.includes(store.me), followers: followers.length, ...(b.owner === store.me ? { locked: false } : {}) };
  };
  /**
   * Only the owner changes a board: its title, pages and tiles (features §1, Who may: "manage own boards"). A data
   * administrator does not edit another person's board; they transfer it to someone who will.
   */
  const mayEdit = (b: Board) => {
    if (b.owner !== store.me) throw new DataError('not_owner', `Only its owner can change “${b.title}”. Administrators transfer it instead.`);
  };
  const isAdmin = () => !!store.access().role.parts.admin;
  /** A tile that keeps a certified board certified: on a certified KPI, by the certified route. */
  const certifiedTile = (w: Id) => {
    const def = S.WIDGETS.find((x) => x.id === w);
    return !!def && def.route === 'certified' && S.KPI_SEED.find((k) => k.id === def.kpi)?.cert === 'certified';
  };
  /** Certification holds only while every tile is certified: placing any other tile clears it, and says so in the audit. */
  const keepCertified = (b: Board, placed: Id[]) => {
    if (!b.certified || placed.every(certifiedTile)) return;
    b.certified = false;
    const before = b.certifiedBy;
    delete b.certifiedBy;
    store.audit('board.uncertified', { type: 'board', id: b.id }, { before, after: { tiles: placed.filter((w) => !certifiedTile(w)) } });
  };
  /** A deleted item of a board, for its restore: `not_found` when it is not (or no longer) in Recently deleted. */
  const deletedOf = (type: 'board' | 'page' | 'widget_ref', id: Id, parent?: Id) => {
    const d = store.listDeleted().find((x) => x.type === type && x.id === id && (parent === undefined || x.parent === parent));
    if (!d) throw new DataError('not_found');
    return d;
  };
  const ref = (widget: Id, position: number, extra: Partial<WidgetRef> = {}): WidgetRef => ({ id: store.nextId('wr'), widget, position, size: extra.size ?? sizeFor(widget), ...extra });
  const renumber = (p: Page) => p.widgets.forEach((w, i) => (w.position = i));
  const assertTitle = (t: string) => {
    if (!t.trim()) throw new DataError('invalid', 'A board needs a title.');
    if (hasFigure(t)) throw new DataError('figure_in_title');
  };
  const newBoard = (title: string, widgets: Id[], description?: string): Board => {
    assertTitle(title);
    const id = store.nextId('b');
    const b: Board = {
      ...store.newLife(),
      id,
      title: title.trim(),
      ...(description ? { description } : {}),
      owner: store.me,
      scope: 'mine',
      certified: false,
      defaultPage: 0,
      followers: 0,
      following: false,
      pages: [{ id: store.nextId('pg'), name: 'Overview', filters: {}, widgets: widgets.map((w, i) => ref(w, i)) }],
    };
    store.boards.unshift(b);
    store.boardFollows[id] = [];
    store.audit('board.created', { type: 'board', id }, { after: { title: b.title } });
    return b;
  };
  const visible = (b: Board) => !b.deletedAt && (b.scope !== 'mine' || b.owner === store.me);
  const words = (text: string, list: [RegExp, Id][]) => {
    const t = text.toLowerCase();
    return [...new Set(list.filter(([re]) => re.test(t)).map(([, w]) => w))];
  };
  const label = (w: Id) => S.WIDGETS.find((x) => x.id === w)?.title ?? w;
  const routeOf = (w: Id) => S.WIDGETS.find((x) => x.id === w)?.route ?? 'certified';
  const setFollow = (id: Id, on: boolean) => {
    const b = board(id);
    if (!visible(b)) throw new DataError('not_found');
    const list = store.boardFollows[id] ?? [];
    if (on !== list.includes(store.me)) {
      store.boardFollows[id] = on ? [...list, store.me] : list.filter((p) => p !== store.me);
      store.audit(on ? 'board.followed' : 'board.unfollowed', { type: 'board', id });
    }
    return view(b);
  };

  return {
    list: () => store.read(() => store.boards.filter(visible).map(view)),
    get: (id) =>
      store.read(() => {
        const b = board(id);
        if (!visible(b)) throw new DataError('not_found');
        return view(b);
      }),
    templates: () => store.read(() => store.templates),

    create: (input) => store.write(() => view(newBoard(input.title, input.widgets ?? [], input.description?.trim() || undefined))),
    createFromTemplate: (templateId, title) =>
      store.write(() => {
        const t = store.templates.find((x) => x.id === templateId);
        if (!t) throw new DataError('not_found');
        return view(newBoard(title ?? t.title, t.widgets, t.question));
      }),
    createFromSentence: (sentence) =>
      store.write(() => {
        const s = sentence.trim();
        const tiles = figuresFirst(words(s, [...S.SENTENCE_TILES, ...S.SHAPE_TILES]));
        if (!tiles.length) throw new DataError('invalid', 'No figure recognised. Name one: collections, overdue, cash, payables, VAT or close.');
        const plain = plainSentence(s);
        const title = (plain.length > 48 ? `${plain.slice(0, 46).trim()}…` : plain).replace(/^./, (c) => c.toUpperCase()) || 'New board';
        return view(newBoard(title, tiles, plain ? `Built from: “${plain}”` : undefined));
      }),
    duplicate: (id) =>
      store.write(() => {
        const src = board(id);
        if (!visible(src)) throw new DataError('not_found');
        const b = newBoard(`Copy of ${src.title}`, [], src.description);
        b.pages = src.pages.map((p) => ({ ...structuredClone(p), id: store.nextId('pg'), widgets: p.widgets.map((w) => ({ ...w, id: store.nextId('wr') })) }));
        b.defaultPage = src.defaultPage;
        return view(b);
      }),
    update: (id, patch, version) =>
      store.write(() => {
        const b = board(id);
        mayEdit(b);
        store.checkVersion(b, version);
        if (patch.title !== undefined) assertTitle(patch.title);
        if (patch.defaultPage !== undefined && (patch.defaultPage < 0 || patch.defaultPage >= b.pages.length)) throw new DataError('invalid');
        const before = { title: b.title, description: b.description, defaultPage: b.defaultPage };
        const clean = { ...patch, ...(patch.title !== undefined ? { title: patch.title.trim() } : {}) };
        Object.assign(b, clean);
        if (clean.description !== undefined && !clean.description.trim()) delete b.description;
        store.touch(b);
        store.audit(patch.title !== undefined && patch.title.trim() !== before.title ? 'board.renamed' : 'board.updated', { type: 'board', id }, { before, after: clean });
        return view(b);
      }),
    remove: (id, version) =>
      store.write(() => {
        const b = board(id);
        /* A certified board only by its certifying owner: owning it (after a transfer) is not enough. */
        if (b.certified && (b.owner !== store.me || b.certifiedBy !== store.me)) {
          throw new DataError('not_owner', `“${b.title}” is certified: only its certifying owner can delete it.`);
        }
        if (b.owner !== store.me) throw new DataError('not_owner', `Only its owner can delete “${b.title}”.`);
        store.checkVersion(b, version);
        if (store.boards.some((x) => !x.deletedAt && x.publishedFrom === id)) throw new DataError('invalid', 'Unpublish its published copies first.');
        b.deletedAt = store.iso();
        b.deletedBy = store.me;
        return store.softDelete('board', id, b.title, () => {
          delete b.deletedAt;
          delete b.deletedBy;
          store.touch(b);
        });
      }),
    restore: (id) =>
      store.write(() => {
        /* The person who deleted it restores it; a data administrator may too (as Admin's Recently deleted does). */
        if (deletedOf('board', id).deletedBy !== store.me && !isAdmin()) throw new DataError('forbidden', 'Only the person who deleted it, or a data administrator, can restore it.');
        store.restoreItem('board', id);
        return view(board(id));
      }),
    transfer: (id, to, version) =>
      store.write(() => {
        const b = board(id);
        /* Its owner transfers it, and so does a data administrator (when someone leaves), but never to themselves. */
        if (b.owner !== store.me && !isAdmin()) throw new DataError('not_owner', `Only its owner or a data administrator can transfer “${b.title}”.`);
        store.checkVersion(b, version);
        if (!S.PEOPLE.some((p) => p.id === to)) throw new DataError('invalid', 'Choose a person to transfer it to.');
        if (to === b.owner) throw new DataError('invalid', 'They already own it. Choose someone else.');
        if (to === store.me) throw new DataError('forbidden', 'An administrator transfers a board to someone else, not to themselves.');
        const before = b.owner;
        b.owner = to;
        store.touch(b);
        store.audit('board.transferred', { type: 'board', id }, { before, after: to });
        return view(b);
      }),
    follow: (id) => store.write(() => setFollow(id, true)),
    unfollow: (id) => store.write(() => setFollow(id, false)),

    addPage: (boardId, name, version, opts = {}) =>
      store.write(() => {
        const b = board(boardId);
        mayEdit(b);
        store.checkVersion(b, version);
        const t = opts.template ? store.templates.find((x) => x.id === opts.template) : undefined;
        if (opts.template && !t) throw new DataError('not_found');
        const title = name.trim() || t?.title || `Page ${b.pages.length + 1}`;
        if (hasFigure(name)) throw new DataError('figure_in_title');
        const p: Page = { id: store.nextId('pg'), name: title, filters: {}, widgets: (t?.widgets ?? []).map((w, i) => ref(w, i)) };
        b.pages.push(p);
        store.touch(b);
        store.audit('page.created', { type: 'page', id: p.id }, { after: { board: boardId, name: p.name, ...(t ? { template: t.id } : {}) } });
        return view(b);
      }),
    updatePage: (boardId, pageId, patch, version) =>
      store.write(() => {
        const b = board(boardId);
        mayEdit(b);
        store.checkVersion(b, version);
        const p = pageOf(b, pageId);
        if (patch.name !== undefined) {
          if (!patch.name.trim()) throw new DataError('invalid', 'A page needs a name.');
          if (hasFigure(patch.name)) throw new DataError('figure_in_title');
        }
        const before = { name: p.name, filters: p.filters };
        Object.assign(p, patch, patch.name !== undefined ? { name: patch.name.trim() } : {});
        store.touch(b);
        store.audit('page.updated', { type: 'page', id: pageId }, { before, after: patch });
        return view(b);
      }),
    movePage: (boardId, pageId, delta, version) =>
      store.write(() => {
        const b = board(boardId);
        mayEdit(b);
        store.checkVersion(b, version);
        const i = b.pages.findIndex((p) => p.id === pageId);
        const j = i + delta;
        if (i < 0 || j < 0 || j >= b.pages.length) throw new DataError('invalid');
        const def = b.pages[b.defaultPage]?.id;
        [b.pages[i], b.pages[j]] = [b.pages[j], b.pages[i]];
        b.defaultPage = Math.max(0, b.pages.findIndex((p) => p.id === def));
        store.touch(b);
        store.audit('page.moved', { type: 'page', id: pageId }, { before: i, after: j });
        return view(b);
      }),
    removePage: (boardId, pageId, version) =>
      store.write(() => {
        const b = board(boardId);
        mayEdit(b);
        store.checkVersion(b, version);
        if (b.pages.length <= 1) throw new DataError('last_page');
        const i = b.pages.findIndex((p) => p.id === pageId);
        if (i < 0) throw new DataError('not_found');
        const def = b.pages[b.defaultPage]?.id;
        const wasDefault = def === pageId;
        const [p] = b.pages.splice(i, 1);
        const keep = b.pages.findIndex((x) => x.id === def);
        b.defaultPage = keep >= 0 ? keep : 0;
        store.touch(b);
        return store.softDelete(
          'page',
          pageId,
          `${p.name} (${b.title})`,
          () => {
            /* Restored where it was; the default page again when it was the default. */
            const d = wasDefault ? p.id : b.pages[b.defaultPage]?.id;
            b.pages.splice(Math.min(i, b.pages.length), 0, p);
            b.defaultPage = Math.max(0, b.pages.findIndex((x) => x.id === d));
            store.touch(b);
          },
          boardId,
        );
      }),
    restorePage: (boardId, pageId) =>
      store.write(() => {
        mayEdit(board(boardId));
        deletedOf('page', pageId, boardId);
        store.restoreItem('page', pageId);
        return view(board(boardId));
      }),

    addWidget: (boardId, widget, opts = {}) =>
      store.write(() => {
        const b = board(boardId);
        /* The same rule as every other change to a board: its owner only. */
        mayEdit(b);
        const p = opts.pageId ? pageOf(b, opts.pageId) : b.pages[0];
        if (!S.WIDGETS.some((w) => w.id === widget) && !widget.startsWith('w-tracked-')) throw new DataError('not_found');
        keepCertified(b, [widget]);
        const r = ref(widget, p.widgets.length, { ...(opts.size ? { size: opts.size } : {}), ...(opts.ownFilters ? { ownFilters: opts.ownFilters } : {}) });
        p.widgets.push(r);
        store.touch(b);
        store.audit('widget.added', { type: 'widget_ref', id: r.id }, { after: { board: boardId, page: p.id, widget } });
        return view(b);
      }),
    moveWidget: (boardId, pageId, refId, delta, version) =>
      store.write(() => {
        const b = board(boardId);
        mayEdit(b);
        store.checkVersion(b, version);
        const p = pageOf(b, pageId);
        const i = p.widgets.findIndex((w) => w.id === refId);
        const j = i + delta;
        if (i < 0 || j < 0 || j >= p.widgets.length) throw new DataError('invalid');
        [p.widgets[i], p.widgets[j]] = [p.widgets[j], p.widgets[i]];
        renumber(p);
        store.touch(b);
        store.audit('widget.moved', { type: 'widget_ref', id: refId }, { before: i, after: j });
        return view(b);
      }),
    resizeWidget: (boardId, pageId, refId, size, version) =>
      store.write(() => {
        const b = board(boardId);
        mayEdit(b);
        store.checkVersion(b, version);
        const r = pageOf(b, pageId).widgets.find((w) => w.id === refId);
        if (!r) throw new DataError('not_found');
        if (sizeFor(r.widget) === 'kpi' ? size !== 'kpi' : size === 'kpi') throw new DataError('invalid', 'A figure tile stays a figure tile.');
        const before = r.size;
        r.size = size;
        store.touch(b);
        store.audit('widget.resized', { type: 'widget_ref', id: refId }, { before, after: size });
        return view(b);
      }),
    removeWidget: (boardId, pageId, refId, version) =>
      store.write(() => {
        const b = board(boardId);
        mayEdit(b);
        store.checkVersion(b, version);
        const p = pageOf(b, pageId);
        const i = p.widgets.findIndex((w) => w.id === refId);
        if (i < 0) throw new DataError('not_found');
        const [r] = p.widgets.splice(i, 1);
        renumber(p);
        store.touch(b);
        return store.softDelete(
          'widget_ref',
          refId,
          `${label(r.widget)} on ${b.title}`,
          () => {
            const page = b.pages.find((x) => x.id === pageId) ?? b.pages[0];
            page.widgets.splice(Math.min(i, page.widgets.length), 0, r);
            renumber(page);
            store.touch(b);
          },
          boardId,
        );
      }),
    restoreWidget: (boardId, refId) =>
      store.write(() => {
        mayEdit(board(boardId));
        deletedOf('widget_ref', refId, boardId);
        store.restoreItem('widget_ref', refId);
        return view(board(boardId));
      }),

    shapePreview: (boardId, pageId, text) =>
      store.read(() => {
        const p = pageOf(board(boardId), pageId);
        const on = new Set(p.widgets.map((w) => w.widget));
        const t = text.toLowerCase();
        const changes: ShapeChange[] = [];
        const changed = new Set<Id>();
        for (const c of CHANGES) {
          if (c.re.test(t) && on.has(c.from) && !on.has(c.to) && !changed.has(c.from)) {
            changed.add(c.from);
            changes.push({ kind: 'change', widget: c.to, replaces: c.from, text: `Change “${label(c.from)}” to “${label(c.to)}”`, route: routeOf(c.to) });
          }
        }
        const made = new Set(changes.map((c) => c.widget));
        for (const w of words(text, S.SHAPE_TILES)) {
          if (!on.has(w) && !made.has(w)) changes.push({ kind: 'add', widget: w, text: `Add “${label(w)}”`, route: routeOf(w) });
        }
        if (/remove|drop|take out|without/.test(t)) {
          for (const r of p.widgets) {
            if (t.includes(label(r.widget).toLowerCase()) && !changes.some((c) => c.kind === 'remove' && c.widget === r.widget)) {
              changes.push({ kind: 'remove', widget: r.widget, text: `Remove “${label(r.widget)}”`, route: routeOf(r.widget) });
            }
          }
        }
        return changes;
      }),
    shapeApply: (boardId, pageId, changes, version) =>
      store.write(() => {
        const b = board(boardId);
        mayEdit(b);
        store.checkVersion(b, version);
        const p = pageOf(b, pageId);
        keepCertified(b, changes.filter((c) => c.kind !== 'remove').map((c) => c.widget));
        for (const c of changes) {
          if (c.kind === 'add' && !p.widgets.some((w) => w.widget === c.widget)) p.widgets.push(ref(c.widget, p.widgets.length));
          if (c.kind === 'remove') p.widgets = p.widgets.filter((w) => w.widget !== c.widget);
          if (c.kind === 'change' && c.replaces) {
            const r = p.widgets.find((w) => w.widget === c.replaces);
            if (r) {
              r.widget = c.widget;
              r.size = sizeFor(c.widget);
            } else p.widgets.push(ref(c.widget, p.widgets.length));
          }
        }
        renumber(p);
        store.touch(b);
        store.audit('board.shaped', { type: 'board', id: boardId }, { after: changes.map((c) => ({ kind: c.kind, widget: c.widget, route: ROUTE_LABEL[c.route] })) });
        return view(b);
      }),

    drill: (widget, row) =>
      store.read((): RowDrill => {
        const w = widgetOf(store, widget);
        if (w.id === 'w-overdue') {
          const r = S.OVERDUE.find((x) => x.unit === row);
          if (!r) throw new DataError('not_found');
          store.assertSees(w.kpi, r.project);
          return {
            widget,
            row,
            title: `Instalment ${r.unit}`,
            where: `${r.project} · due ${r.due} · ${r.days} days overdue`,
            slice: r.project,
            lines: [
              { source: 'Sales ledger', line: `Instalment ${r.unit} raised`, amount: r.amount },
              { source: 'Bank', line: 'No matching receipt on the escrow account' },
              { source: 'Mail', line: r.status },
            ],
          };
        }
        if (w.id === 'w-vat-returns') {
          const r = S.VAT_RETURNS.find((x) => x.entity === row);
          if (!r) throw new DataError('not_found');
          store.assertSees(w.kpi);
          return {
            widget,
            row,
            title: `VAT return, ${r.entity}`,
            where: `${r.period} return · ${r.state}`,
            slice: 'Group',
            lines: [
              { source: 'VAT ledger', line: `Net VAT for ${r.period}`, amount: r.net },
              { source: 'Tax portal', line: r.state === 'Paid' ? 'Return filed and paid' : `Return ${r.state.toLowerCase()}` },
              ...(r.why ? [{ source: 'Note', line: r.why }] : []),
            ],
          };
        }
        throw new DataError('not_found');
      }),
  };
}
