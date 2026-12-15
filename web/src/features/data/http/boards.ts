import type { BoardsRepository } from '../boards.repository';
import type { Board, Filters, RowDrill, ShapeChange, SoftDeleted, Template } from '../types';
import { DATA_BASE, seg, type DataHttp } from './request';

/** Databoards over `/brain/data/v1/boards` (architecture 5.2). */
export function createHttpBoardsRepository(http: DataHttp): BoardsRepository {
  const b = (id: string) => `${DATA_BASE}/boards/${seg(id)}`;
  const p = (id: string, page: string) => `${b(id)}/pages/${seg(page)}`;
  return {
    list: () => http.all<Board>(`${DATA_BASE}/boards`),
    get: (id) => http.call<Board>('GET', b(id)),
    templates: () => http.all<Template>(`${DATA_BASE}/templates`),
    create: (input) => http.call<Board>('POST', `${DATA_BASE}/boards`, { body: input }),
    createFromTemplate: (template, title) => http.call<Board>('POST', `${DATA_BASE}/boards:from-template`, { body: { template, title } }),
    createFromSentence: (sentence) => http.call<Board>('POST', `${DATA_BASE}/boards:from-sentence`, { body: { sentence } }),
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
    shapePreview: (id, page, text) => http.call<ShapeChange[]>('POST', `${b(id)}:shape`, { body: { page, text } }),
    shapeApply: (id, page, changes, version) => http.call<Board>('POST', `${b(id)}:apply`, { body: { page, changes }, version }),
    drill: (widget, row, filters?: Filters) =>
      http.call<RowDrill>('GET', `${DATA_BASE}/widgets/${seg(widget)}/rows/${seg(row)}/transactions`, { query: { period: filters?.period, company: filters?.company, project: filters?.project } }),
  };
}
