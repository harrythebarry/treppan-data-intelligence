import type { BoardsRepository } from '../boards.repository';
import { DataError, isDataErrorCode } from '../errors';
import type {
  Board,
  BoardAudience,
  BoardFile,
  BoardPlace,
  BoardSubscription,
  BoardSummary,
  BoardVersion,
  Deleted,
  Filters,
  FilterSet,
  Id,
  RowDrill,
  ShapeChange,
  SoftDeleted,
  SubscriptionInput,
  Template,
  WorkTile,
  WorkTileData,
} from '../types';
import { DATA_BASE, ENGINE_BASE, seg, type DataHttp } from './request';

/**
 * What the engine adds to `BoardsRepository`: publishing, certification, history, filter sets, sending, work tiles,
 * templates from a board and a page as a file. The mocks do not have these, so a screen asks `extendedBoards(repo)`
 * and offers them only when it answers.
 */
export interface BoardsExtended extends BoardsRepository {
  /** What the person deleted in Databoards and can restore. */
  deletedHere(): Promise<Deleted[]>;
  /** For an administrator: other people's boards, by name, to hand over. */
  others(): Promise<BoardSummary[]>;

  places(): Promise<BoardPlace[]>;
  audience(id: Id, place: BoardPlace): Promise<BoardAudience>;
  /** Publishes to a place, or brings the copy there up to date. */
  publish(id: Id, place: BoardPlace, version: number): Promise<{ board: Board; audience: BoardAudience }>;
  copies(id: Id): Promise<Board[]>;
  unpublish(copy: Id, version: number): Promise<void>;
  setDefault(copy: Id, on: boolean, version: number): Promise<void>;

  certify(id: Id, version: number): Promise<Board>;
  uncertify(id: Id, version: number, reason?: string): Promise<Board>;

  versions(id: Id): Promise<BoardVersion[]>;
  restoreVersion(id: Id, wanted: number, version: number): Promise<Board>;

  filterSets(id: Id): Promise<FilterSet[]>;
  saveFilters(id: Id, name: string, filters: Filters): Promise<FilterSet>;
  removeFilters(id: Id, set: Id, version: number): Promise<SoftDeleted>;
  restoreFilters(id: Id, set: Id): Promise<FilterSet>;

  subscriptions(): Promise<BoardSubscription[]>;
  /** The person's own sending of a board; with no board, their weekly brief. */
  subscribe(board: Id | null, input: SubscriptionInput): Promise<BoardSubscription>;
  unsubscribe(subscription: Id, version: number): Promise<SoftDeleted>;
  resubscribe(subscription: Id): Promise<BoardSubscription>;

  makeTemplate(id: Id, input: { title: string; question?: string; shared: boolean }): Promise<Template>;
  removeTemplate(template: Id, version: number): Promise<SoftDeleted>;
  restoreTemplate(template: Id): Promise<Template>;

  workTiles(): Promise<WorkTile[]>;
  workData(tile: Id): Promise<WorkTileData>;

  /** A page as a PDF or an Excel file, made in the background; answers when it can be fetched. */
  exportPage(id: Id, page: Id, format: 'pdf' | 'xlsx', filters: Filters): Promise<BoardFile>;
  /** Where the file is fetched from, with the person's sign-in. */
  filePath(file: BoardFile): string;
}

export function extendedBoards(boards: BoardsRepository): BoardsExtended | null {
  return 'publish' in boards ? (boards as BoardsExtended) : null;
}

interface Working {
  job: Id;
  status: 'working' | 'ready' | 'failed';
  code?: string;
  detail?: string;
}
interface Designed extends Working {
  board?: Board;
  changes?: ShapeChange[];
  notes?: string[];
}

/** How long a screen waits for the worker, and how often it looks. Tests make it short. */
export const WAIT = { every: 700, atMost: 120_000 };

/** Databoards over `/brain/data/v1/boards` (architecture 5.2). */
export function createHttpBoardsRepository(http: DataHttp): BoardsExtended {
  const B = `${DATA_BASE}/boards`;
  const S = `${DATA_BASE}/board-subscriptions`;
  const b = (id: string) => `${B}/${seg(id)}`;
  const p = (id: string, page: string) => `${b(id)}/pages/${seg(page)}`;
  const f = (id: string, set: string) => `${b(id)}/filter-sets/${seg(set)}`;

  /** Follows a background job to its end. A failure is thrown with the engine's own words. */
  const follow = async <T extends Working>(first: T, at: string): Promise<T> => {
    const until = Date.now() + WAIT.atMost;
    let now = first;
    while (now.status === 'working') {
      if (Date.now() > until) throw new DataError('data_unavailable', 'It is taking longer than usual. Look again in a minute.');
      await new Promise((r) => setTimeout(r, WAIT.every));
      now = await http.call<T>('GET', `${at}/${seg(first.job)}`);
    }
    if (now.status === 'failed') throw new DataError(isDataErrorCode(now.code) ? now.code : 'invalid', now.detail);
    return now;
  };

  return {
    list: () => http.all<Board>(B),
    get: (id) => http.call<Board>('GET', b(id)),
    templates: () => http.all<Template>(`${DATA_BASE}/templates`),
    create: (input) => http.call<Board>('POST', B, { body: input }),
    createFromTemplate: (template, title) => http.call<Board>('POST', `${B}:from-template`, { body: { template, title } }),
    createFromSentence: async (sentence) => {
      const asked = await http.call<Board | Designed>('POST', `${B}:from-sentence`, { body: { sentence } });
      if (!('job' in asked)) return asked;
      const done = await follow(asked, `${B}/designs`);
      if (!done.board) throw new DataError('invalid');
      return done.board;
    },
    duplicate: (id) => http.call<Board>('POST', `${b(id)}:duplicate`),
    update: (id, patch, version) => http.call<Board>('PATCH', b(id), { body: patch, version }),
    remove: (id, version) => http.call<SoftDeleted>('DELETE', b(id), { version }),
    restore: (id) => http.call<Board>('POST', `${b(id)}:restore`),
    transfer: (id, to, version) => http.call<Board>('POST', `${b(id)}:transfer`, { body: { to }, version }),
    follow: (id) => http.call<Board>('POST', `${b(id)}:follow`),
    unfollow: (id) => http.call<Board>('POST', `${b(id)}:unfollow`),
    addPage: (id, name, version, opts = {}) => http.call<Board>('POST', `${b(id)}/pages`, { body: { name, ...(opts.template ? { template: opts.template } : {}) }, version }),
    updatePage: (id, page, patch, version) => http.call<Board>('PATCH', p(id, page), { body: patch, version }),
    movePage: (id, page, delta, version) => http.call<Board>('POST', `${p(id, page)}:move`, { body: { delta }, version }),
    removePage: (id, page, version) => http.call<SoftDeleted>('DELETE', p(id, page), { version }),
    restorePage: (id, page) => http.call<Board>('POST', `${p(id, page)}:restore`),
    addWidget: async (id, widget, opts = {}) => {
      const page = opts.pageId ?? (await http.call<Board>('GET', b(id))).pages[0]?.id;
      return http.call<Board>('POST', `${p(id, page ?? '')}/widgets`, { body: { widget, size: opts.size, ownFilters: opts.ownFilters } });
    },
    moveWidget: (id, page, ref, delta, version) => http.call<Board>('PATCH', `${p(id, page)}/widgets/${seg(ref)}`, { body: { move: delta }, version }),
    resizeWidget: (id, page, ref, size, version) => http.call<Board>('PATCH', `${p(id, page)}/widgets/${seg(ref)}`, { body: { size }, version }),
    removeWidget: (id, page, ref, version) => http.call<SoftDeleted>('DELETE', `${p(id, page)}/widgets/${seg(ref)}`, { version }),
    restoreWidget: (id, ref) => http.call<Board>('POST', `${b(id)}/widgets/${seg(ref)}:restore`),
    shapePreview: async (id, page, text) => {
      const asked = await http.call<ShapeChange[] | Designed>('POST', `${b(id)}:shape`, { body: { page, text } });
      return Array.isArray(asked) ? asked : ((await follow(asked, `${B}/designs`)).changes ?? []);
    },
    shapeApply: (id, page, changes, version) => http.call<Board>('POST', `${b(id)}:apply`, { body: { page, changes }, version }),
    drill: (widget, row, filters?: Filters) =>
      http.call<RowDrill>('GET', `${DATA_BASE}/widgets/${seg(widget)}/rows/${seg(row)}/transactions`, { query: { period: filters?.period, company: filters?.company, project: filters?.project } }),

    deletedHere: () => http.all<Deleted>(`${B}/deleted`),
    others: () => http.all<BoardSummary>(`${B}/others`),
    places: () => http.all<BoardPlace>(`${B}/places`),
    audience: (id, place) => http.call<BoardAudience>('GET', `${b(id)}/audience`, { query: { scope: place.scope, ref: place.ref } }),
    publish: (id, place, version) => http.call('POST', `${b(id)}:publish`, { body: { scope: place.scope, ref: place.ref }, version }),
    copies: (id) => http.all<Board>(`${b(id)}/copies`),
    unpublish: (copy, version) => http.call('POST', `${b(copy)}:unpublish`, { version }),
    setDefault: (copy, on, version) => http.call('POST', `${b(copy)}:default`, { body: { on }, version }),
    certify: (id, version) => http.call<Board>('POST', `${b(id)}:certify`, { version }),
    uncertify: (id, version, reason) => http.call<Board>('POST', `${b(id)}:uncertify`, { body: { reason }, version }),
    versions: (id) => http.all<BoardVersion>(`${b(id)}/versions`),
    restoreVersion: (id, wanted, version) => http.call<Board>('POST', `${b(id)}:restore-version`, { body: { version: wanted }, version }),
    filterSets: (id) => http.all<FilterSet>(`${b(id)}/filter-sets`),
    saveFilters: (id, name, filters) => http.call<FilterSet>('POST', `${b(id)}/filter-sets`, { body: { name, filters } }),
    removeFilters: (id, set, version) => http.call<SoftDeleted>('DELETE', f(id, set), { version }),
    restoreFilters: (id, set) => http.call<FilterSet>('POST', `${f(id, set)}:restore`),
    subscriptions: () => http.all<BoardSubscription>(S),
    subscribe: (board, input) => http.call<BoardSubscription>('PUT', board ? `${b(board)}/subscription` : `${DATA_BASE}/weekly-brief/subscription`, { body: input }),
    unsubscribe: (subscription, version) => http.call<SoftDeleted>('DELETE', `${S}/${seg(subscription)}`, { version }),
    resubscribe: (subscription) => http.call<BoardSubscription>('POST', `${S}/${seg(subscription)}:restore`),
    makeTemplate: (id, input) => http.call<Template>('POST', `${b(id)}:template`, { body: input }),
    removeTemplate: (template, version) => http.call<SoftDeleted>('DELETE', `${DATA_BASE}/templates/${seg(template)}`, { version }),
    restoreTemplate: (template) => http.call<Template>('POST', `${DATA_BASE}/templates/${seg(template)}:restore`),
    workTiles: () => http.all<WorkTile>(`${DATA_BASE}/work-tiles`),
    workData: (tile) => http.call<WorkTileData>('GET', `${DATA_BASE}/work-tiles/${seg(tile)}/data`),
    exportPage: async (id, page, format, filters) => {
      const asked = await http.call<Working & BoardFile>('POST', `${b(id)}:export`, { body: { page, format, filters } });
      const done = await follow(asked, `${B}/exports`);
      return { export: done.export };
    },
    filePath: (file) => `${ENGINE_BASE}/exports/${seg(file.export)}/download`,
  };
}
