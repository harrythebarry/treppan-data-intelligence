import type { HomeRepository } from '../home.repository';
import type { HomeSummary } from '../types';
import { OPEN_SIGNAL_STATES } from '../types';
import { TRACKED_WIDGET_PREFIX } from './figures';
import { roomDaily } from './rooms';
import * as S from './seed';
import type { MockStore } from './store';

export function createMockHomeRepository(store: MockStore): HomeRepository {
  return {
    summary: () =>
      store.read(() => {
        const role = store.access().role;
        const signals = role.parts.lens ? store.signals.filter((s) => OPEN_SIGNAL_STATES.includes(s.state) && (store.sees(s.kpi, s.slice) || store.sees(s.kpi))).length : 0;
        const rooms = store.rooms.filter((r) => !r.deletedAt && r.state !== 'closed' && r.state !== 'archived' && r.members.some((m) => m.person === store.me)).length;
        const cases = role.parts.evidence ? store.cases.filter((c) => !c.deletedAt && !c.decision && !c.roadmap && (role.scope === 'group' || c.reviewer === store.me)).length : 0;
        const following = store.boards.filter((b) => !b.deletedAt && store.follows(b.id)).length;
        const cash = store.sees('FREE_CASH') ? S.KPI_SEED.find((k) => k.id === 'FREE_CASH') : undefined;
        const certified = S.KPI_SEED.filter((k) => k.cert === 'certified').length;
        const out: HomeSummary = {
          load: S.LOAD,
          certified,
          underReview: S.KPI_SEED.filter((k) => k.cert === 'review').length,
          modules: {
            boards: { count: following, label: `${following} followed`, headline: S.MODULE_HEADLINES.boards },
            lens: { count: signals, label: `${signals} open signals`, headline: S.MODULE_HEADLINES.lens },
            rooms: { count: rooms, label: `${rooms} open rooms`, headline: S.MODULE_HEADLINES.rooms },
            evidence: { count: cases, label: `${cases} to review`, headline: S.MODULE_HEADLINES.evidence },
          },
          alerts: store.alerts.filter((a) => !a.deletedAt && a.owner === store.me).length,
          watches: store.watches.filter((w) => !w.deletedAt && w.owner === store.me).length,
          ...(cash ? { headline: { kpi: cash.id, value: cash.value, change: cash.value - cash.prev, unit: cash.unit } } : {}),
        };
        return out;
      }),
    followed: () =>
      store.read(() => {
        const own = S.FOLLOWED.filter((id) => {
          const w = S.WIDGETS.find((x) => x.id === id);
          return !!w && store.sees(w.kpi, w.request.slice ?? 'Group');
        });
        /* The tracked-figure exception: the one figure on each task the person owns, raised or watches. */
        const tracked = store.tasks
          .filter((t) => t.owner === store.me || t.raiser === store.me || t.watchers.includes(store.me))
          .filter((t) => !store.sees(t.kpi) && store.sees(t.kpi, t.slice))
          .map((t) => `${TRACKED_WIDGET_PREFIX}${t.id}`);
        return [...tracked, ...own].slice(0, 6);
      }),
    needsYou: () => store.read(() => S.NEEDS.filter((n) => n.for.includes(store.viewer)).map(({ for: _f, ...n }) => n)),
    /* Datarooms' notices to the reader (new messages as a digest, decisions, closing) come first. */
    daily: () => store.read(() => [...roomDaily(store), ...S.DAILY.filter((d) => d.for.includes(store.viewer)).map(({ for: _f, ...d }) => d)].slice(0, 5)),
  };
}
