import type { LensRepository } from '../lens.repository';
import type { Alert, Lens, LensSubscription, MondayReview, Signal, SoftDeleted, TaskDraft, Watch } from '../types';
import { DATA_BASE, seg, type DataHttp } from './request';

/** Data Lens: lenses and signals on the data engine; alerts, watches and subscriptions on Brain (architecture 5.2). */
export function createHttpLensRepository(http: DataHttp): LensRepository {
  const l = (id: string) => `${DATA_BASE}/lenses/${seg(id)}`;
  const s = (id: string) => `${DATA_BASE}/signals/${seg(id)}`;
  const a = (id: string) => `${DATA_BASE}/me/alerts/${seg(id)}`;
  const w = (id: string) => `${DATA_BASE}/me/watches/${seg(id)}`;
  return {
    lenses: () => http.all<Lens>(`${DATA_BASE}/lenses`),
    lens: (id) => http.call<Lens>('GET', l(id)),
    createLens: (input) => http.call<Lens>('POST', `${DATA_BASE}/lenses`, { body: input }),
    updateLens: (id, patch, version) => http.call<Lens>('PATCH', l(id), { body: patch, version }),
    pauseLens: (id, version) => http.call<Lens>('POST', `${l(id)}:pause`, { version }),
    resumeLens: (id, version) => http.call<Lens>('POST', `${l(id)}:resume`, { version }),
    approveLens: (id, version) => http.call<Lens>('POST', `${l(id)}:approve`, { version }),
    rejectLens: (id, version) => http.call<SoftDeleted>('POST', `${l(id)}:reject`, { version }),
    removeLens: (id, version) => http.call<SoftDeleted>('DELETE', l(id), { version }),
    restoreLens: (id) => http.call<Lens>('POST', `${l(id)}:restore`),

    signals: (filter = {}) => http.all<Signal>(`${DATA_BASE}/signals`, { state: filter.state, lens: filter.lens, mine: filter.assignedToMe }),
    signal: (id) => http.call<Signal>('GET', s(id)),
    acknowledge: (id) => http.call<Signal>('POST', `${s(id)}:acknowledge`),
    dismiss: (id, reason) => http.call<Signal>('POST', `${s(id)}:dismiss`, { body: { reason } }),
    snooze: (id, until) => http.call<Signal>('POST', `${s(id)}:snooze`, { body: { until } }),
    reopen: (id) => http.call<Signal>('POST', `${s(id)}:reopen`),

    monday: () => http.call<MondayReview>('GET', `${DATA_BASE}/signals/monday`),
    taskDraft: (kpi, slice, signal) => http.call<TaskDraft>('GET', `${DATA_BASE}/tracked-tasks/suggest`, { query: { kpi, slice, signal } }),

    subscriptions: () => http.all<LensSubscription>(`${DATA_BASE}/me/lens-subscriptions`),
    subscribe: (lens, widget) => http.call<LensSubscription>('POST', `${DATA_BASE}/me/lens-subscriptions`, { body: { lens, widget } }),
    unsubscribe: (lens, widget) => http.call<void>('DELETE', `${DATA_BASE}/me/lens-subscriptions/${seg(lens)}/${seg(widget)}`),

    alerts: () => http.all<Alert>(`${DATA_BASE}/me/alerts`),
    alertRecipients: (widget, slice) => http.call<string[]>('GET', `${DATA_BASE}/me/alerts/recipients`, { query: { widget, slice } }),
    createAlert: (input) => http.call<Alert>('POST', `${DATA_BASE}/me/alerts`, { body: input }),
    updateAlert: (id, patch, version) => http.call<Alert>('PATCH', a(id), { body: patch, version }),
    removeAlert: (id, version) => http.call<SoftDeleted>('DELETE', a(id), { version }),
    restoreAlert: (id) => http.call<Alert>('POST', `${a(id)}:restore`),

    watches: () => http.all<Watch>(`${DATA_BASE}/me/watches`),
    createWatch: (input) => http.call<Watch>('POST', `${DATA_BASE}/me/watches`, { body: input }),
    updateWatch: (id, patch, version) => http.call<Watch>('PATCH', w(id), { body: patch, version }),
    removeWatch: (id, version) => http.call<SoftDeleted>('DELETE', w(id), { version }),
    restoreWatch: (id) => http.call<Watch>('POST', `${w(id)}:restore`),
  };
}
