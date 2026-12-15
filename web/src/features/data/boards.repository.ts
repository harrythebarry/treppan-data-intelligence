import type { Board, BoardCreate, BoardPatch, Filters, Id, PageCreateOptions, PagePatch, RowDrill, ShapeChange, SoftDeleted, Template, WidgetSize } from './types';

/**
 * Databoards: boards, their pages and the widgets placed on them, templates, and shape by prompt.
 * Routes: architecture section 5.2, "Databoards". Page and widget operations answer the whole board, so a screen
 * holds one object and its `version`.
 *
 * Every update and delete takes the `version` the caller last read (`If-Match`); a stale one throws
 * `DataError('version_conflict')` with the current board. Deletes are soft and answer `SoftDeleted`.
 */
export interface BoardsRepository {
  /** The boards the reader may open; `following` and `followers` are answered for the reader. */
  list(): Promise<Board[]>;
  get(id: Id): Promise<Board>;
  templates(): Promise<Template[]>;

  create(input: BoardCreate): Promise<Board>;
  createFromTemplate(templateId: Id, title?: string): Promise<Board>;
  /** "Collections by project against plan, worst five": each tile says how it was built. No figure recognised → `invalid`. */
  createFromSentence(sentence: string): Promise<Board>;
  duplicate(id: Id): Promise<Board>;
  update(id: Id, patch: BoardPatch, version: number): Promise<Board>;
  /** Owner only. A certified board only by its certifying owner; a board with published copies refuses (`invalid`). */
  remove(id: Id, version: number): Promise<SoftDeleted>;
  restore(id: Id): Promise<Board>;
  transfer(id: Id, to: Id, version: number): Promise<Board>;
  /** Following is per person. */
  follow(id: Id): Promise<Board>;
  unfollow(id: Id): Promise<Board>;

  /** A new page at the end, empty or with a template's tiles. */
  addPage(boardId: Id, name: string, version: number, opts?: PageCreateOptions): Promise<Board>;
  updatePage(boardId: Id, pageId: Id, patch: PagePatch, version: number): Promise<Board>;
  movePage(boardId: Id, pageId: Id, delta: -1 | 1, version: number): Promise<Board>;
  /** Refuses the last page with `last_page`. */
  removePage(boardId: Id, pageId: Id, version: number): Promise<SoftDeleted>;
  restorePage(boardId: Id, pageId: Id): Promise<Board>;

  /** Places a widget on a page (the first page when `pageId` is left out). `ownFilters` keeps where it came from. */
  addWidget(boardId: Id, widget: Id, opts?: { pageId?: Id; size?: WidgetSize; ownFilters?: Filters }): Promise<Board>;
  moveWidget(boardId: Id, pageId: Id, refId: Id, delta: -1 | 1, version: number): Promise<Board>;
  /** Half width or the full width of the page (a figure tile stays a figure tile). */
  resizeWidget(boardId: Id, pageId: Id, refId: Id, size: WidgetSize, version: number): Promise<Board>;
  removeWidget(boardId: Id, pageId: Id, refId: Id, version: number): Promise<SoftDeleted>;
  restoreWidget(boardId: Id, refId: Id): Promise<Board>;

  /** What a sentence would add, change or remove on a page. Changes nothing. */
  shapePreview(boardId: Id, pageId: Id, text: string): Promise<ShapeChange[]>;
  shapeApply(boardId: Id, pageId: Id, changes: ShapeChange[], version: number): Promise<Board>;

  /** A table row's source lines (ledger, bank, mail), cut to the reader's access (`out_of_scope` otherwise). */
  drill(widget: Id, row: string, filters?: Filters): Promise<RowDrill>;
}
