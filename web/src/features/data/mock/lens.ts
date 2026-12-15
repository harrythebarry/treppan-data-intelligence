import { hasFigure, sees as accessSees, withoutFigures } from '../access';
import { DataError } from '../errors';
import { defaultGoal, goalHasLine, goalHolds, goalProblem, HANDLED_SIGNAL_STATES, reopenedState, signalMoves, type LensRepository } from '../lens.repository';
import type { Alert, Id, Lens, LensCreate, LensGoal, LensPatch, LensSubscription, MyAccess, Signal, SignalEvent, Watch } from '../types';
import { OPEN_SIGNAL_STATES } from '../types';
import { isClosed } from '../evidence.gate';
import { widgetOf } from './figures';
import * as S from './seed';
import { live, type MockStore } from './store';

const DAY = 86_400_000;
const plusDays = (iso: string, days: number) => new Date(Date.parse(iso) + days * DAY).toISOString();

/** The history a seeded signal starts with: how it reached its state (the engine escalated it; its owner acknowledged it). */
function seedHistory(store: MockStore): void {
  for (const s of store.signals) {
    if (s.history) continue;
    const l = store.lenses.find((x) => x.id === s.lens);
    if (s.state === 'escalated') s.history = [{ action: 'escalated', at: plusDays(s.since, l?.escalateAfterDays ?? 0), state: 'escalated' }];
    else if (s.state === 'acknowledged') s.history = [{ action: 'acknowledged', at: plusDays(s.since, 1), by: s.owner, state: 'acknowledged' }];
    else s.history = [];
  }
}

const STATE_WORD: Record<Signal['state'], string> = { new: 'new', persisting: 'persisting', escalated: 'escalated', acknowledged: 'acknowledged', snoozed: 'snoozed', dismissed: 'dismissed', resolved: 'resolved', lens_removed: 'closed (its lens was removed)' };
const MOVE_WORD = { acknowledge: 'acknowledged', dismiss: 'dismissed', snooze: 'snoozed', reopen: 'reopened' } as const;

/** "Any project" on an alert is the group's figure. */
const alertSlice = (slice: string) => (slice === 'Any project' ? 'Group' : slice);

export function createMockLensRepository(store: MockStore): LensRepository {
  seedHistory(store);
  const lens = (id: Id) => live(store.lenses, (l) => l.id === id);
  /** Data Lens needs "receive signals": reads and writes are refused without it. */
  const lensOn = () => store.access().role.parts.lens;
  const gate = () => {
    if (!lensOn()) throw new DataError('forbidden', 'Your role does not include Data Lens.');
  };
  /** A lens on a KPI the reader does not see comes without its numbers (the goal's value, the rule's threshold). */
  const cutLens = (l: Lens): Lens => {
    if (store.sees(l.kpi)) return l;
    const { threshold: _t, ...rule } = l.rule;
    return { ...l, goal: { op: l.goal.op }, rule };
  };
  /** Whether another person's access covers a KPI on a slice: any of their roles, with the tracked-figure exception. */
  const personSees = (person: Id, kpi: Id, slice: string) => {
    const def = store.kpi(kpi);
    const tracked = store.tasks.map(({ id, kpi: k, slice: sl, owner, raiser, watchers }) => ({ id, kpi: k, slice: sl, owner, raiser, watchers: [...watchers] }));
    return store.roles.filter((r) => r.people.includes(person)).some((role) => accessSees({ role, person: { id: person } as MyAccess['person'], tracked }, def, slice));
  };
  const assertTellable = (people: readonly Id[], kpi: Id, slice: string) => {
    const out = people.filter((p) => !personSees(p, kpi, alertSlice(slice)));
    if (out.length) throw new DataError('out_of_scope', `${out.map((p) => S.PEOPLE.find((x) => x.id === p)?.name ?? p).join(', ')} cannot be told: their access does not cover this figure.`);
  };
  const event = (s: Signal, e: Omit<SignalEvent, 'at'>) => (s.history ??= []).push({ at: store.iso(), ...e });
  const signal = (id: Id) => {
    const s = store.signals.find((x) => x.id === id);
    if (!s || !visibleSignal(s)) throw new DataError('not_found');
    return s;
  };
  /** A signal is for people whose access covers its figure (source-change signals: the KPI's group figure). */
  const visibleSignal = (s: Signal) => store.access().role.parts.lens && (store.sees(s.kpi, s.slice) || store.sees(s.kpi));
  const cut = (s: Signal): Signal => (store.sees(s.kpi, s.slice) ? s : { ...s, series: undefined, objective: undefined });
  const manage = () => store.access().role.parts.lensManage;
  const mayChangeLens = (l: Lens) => {
    gate();
    if (!manage() && l.createdBy !== store.me) throw new DataError('forbidden', 'Changing a lens needs “Data Lens: manage lenses”.');
  };
  const mine = <T extends { owner: Id; deletedAt?: string }>(list: T[], id: Id) => {
    const x = live(list, (y) => (y as unknown as { id: Id }).id === id);
    if (x.owner !== store.me) throw new DataError('not_owner');
    return x;
  };
  /** Moves a signal as its lifecycle allows (architecture 6): anything else is refused, as the server would. */
  const signalState = (id: Id, move: 'acknowledge' | 'dismiss' | 'snooze' | 'reopen', extra: Partial<Signal> = {}) => {
    const s = signal(id);
    if (!signalMoves(s.state)[move]) throw new DataError('invalid', `This signal is ${STATE_WORD[s.state]}: it cannot be ${MOVE_WORD[move]} now.`);
    const before = s.state;
    const state: Signal['state'] = move === 'acknowledge' ? 'acknowledged' : move === 'dismiss' ? 'dismissed' : move === 'snooze' ? 'snoozed' : reopenedState(s);
    Object.assign(s, { state }, extra);
    if (state !== 'dismissed') delete s.dismissedReason;
    if (state !== 'snoozed') delete s.snoozedUntil;
    event(s, { action: move === 'reopen' ? 'reopened' : (state as SignalEvent['action']), by: store.me, state, ...(extra.dismissedReason ? { reason: extra.dismissedReason } : {}), ...(extra.snoozedUntil ? { until: extra.snoozedUntil } : {}) });
    store.audit(`signal.${move === 'reopen' ? 'reopened' : state}`, { type: 'signal', id }, { before, after: state, ...(extra.dismissedReason ? { reason: extra.dismissedReason } : {}) });
    return cut(s);
  };
  /** The lifecycle (architecture 6): proposed → active ⇄ paused; a proposal is approved or rejected. */
  const FROM: Record<string, Lens['status']> = { paused: 'active', resumed: 'paused', approved: 'proposed' };
  const lensStatus = (id: Id, version: number, status: Lens['status'], action: string) => {
    const l = lens(id);
    store.checkVersion(l, version);
    if (FROM[action] && l.status !== FROM[action]) throw new DataError('invalid', `Only ${FROM[action] === 'active' ? 'a running' : FROM[action] === 'paused' ? 'a paused' : 'a proposed'} lens can be ${action}.`);
    const before = l.status;
    l.status = status;
    store.touch(l);
    store.audit(`lens.${action}`, { type: 'lens', id }, { before, after: status });
    return l;
  };

  /** Whether the lens holds on the active load: its goal against the KPI's trend (no line: the engine's verdict). */
  const holdsNow = (kpi: Id, goal: LensGoal, fallback: boolean) => {
    const k = S.KPI_SEED.find((x) => x.id === kpi);
    return !k || goal.op === 'none' ? fallback : goalHolds(goal, k.trend);
  };
  /** Checks a lens's fields as the server would; answers the KPI and goal it resolves to. */
  const checkLens = (input: LensCreate | LensPatch, current?: Lens): { kpi: Id; goal: LensGoal } => {
    const name = input.name ?? current?.name ?? '';
    const objective = input.objective ?? current?.objective ?? '';
    if (!name.trim() || !objective.trim()) throw new DataError('invalid', 'A lens needs a name and an objective.');
    if (hasFigure(name)) throw new DataError('figure_in_title', 'A lens’s name carries names and directions, never a figure.');
    const kpi = input.kpi ?? current?.kpi ?? input.watches?.kpis[0];
    if (!kpi) throw new DataError('invalid', 'A lens is always tied to a KPI: choose one.');
    let def;
    try {
      def = store.kpi(kpi);
    } catch {
      throw new DataError('invalid', 'A lens is always tied to a KPI: choose one.');
    }
    store.assertSees(kpi);
    const goal = input.goal ?? (input.kpi && current && input.kpi !== current.kpi ? defaultGoal(def) : current?.goal) ?? defaultGoal(def);
    const problem = goalProblem(goal);
    if (problem) throw new DataError('invalid', problem);
    if (input.audience && !input.audience.groups.length && !input.audience.people.length) throw new DataError('invalid', 'Choose who the lens tells.');
    return { kpi, goal: goalHasLine(goal) ? { op: goal.op, value: goal.value } : { op: goal.op } };
  };

  return {
    lenses: () =>
      store.read(() => {
        gate();
        return store.lenses.filter((l) => !l.deletedAt && l.status !== 'rejected').map(cutLens);
      }),
    lens: (id) =>
      store.read(() => {
        gate();
        return cutLens(lens(id));
      }),
    createLens: (input) =>
      store.write(() => {
        gate();
        const { kpi, goal } = checkLens(input);
        const watches = structuredClone(input.watches);
        if (!watches.kpis.includes(kpi)) watches.kpis.unshift(kpi);
        const l: Lens = { ...store.newLife(), id: store.nextId('lens'), ...structuredClone(input), name: input.name.trim(), objective: input.objective.trim(), watches, kpi, goal, status: manage() ? 'active' : 'proposed', holds: holdsNow(kpi, goal, true) };
        store.lenses.push(l);
        store.audit(l.status === 'active' ? 'lens.created' : 'lens.proposed', { type: 'lens', id: l.id }, { after: { name: l.name, kpi, goal } });
        return l;
      }),
    updateLens: (id, patch, version) =>
      store.write(() => {
        const l = lens(id);
        mayChangeLens(l);
        store.checkVersion(l, version);
        const { kpi, goal } = checkLens(patch, l);
        if (kpi !== l.kpi && store.signals.some((s) => s.lens === id && HANDLED_SIGNAL_STATES.includes(s.state))) {
          throw new DataError('invalid', 'This lens has open signals on its KPI. Close them, or make a new lens for the other KPI.');
        }
        const before = { name: l.name, objective: l.objective, kpi: l.kpi, goal: l.goal };
        Object.assign(l, structuredClone(patch), { kpi, goal });
        if (patch.name) l.name = patch.name.trim();
        if (patch.objective) l.objective = patch.objective.trim();
        if (kpi !== before.kpi && !patch.watches) l.watches.kpis = l.watches.kpis.filter((k) => k !== before.kpi);
        if (!l.watches.kpis.includes(kpi)) l.watches.kpis.unshift(kpi);
        if (goal.value === undefined) delete l.rule.threshold;
        l.holds = holdsNow(kpi, goal, l.holds);
        store.touch(l);
        store.audit('lens.updated', { type: 'lens', id }, { before, after: patch });
        return l;
      }),
    pauseLens: (id, version) => store.write(() => (mayChangeLens(lens(id)), lensStatus(id, version, 'paused', 'paused'))),
    resumeLens: (id, version) => store.write(() => (mayChangeLens(lens(id)), lensStatus(id, version, 'active', 'resumed'))),
    approveLens: (id, version) =>
      store.write(() => {
        if (!manage()) throw new DataError('forbidden');
        return lensStatus(id, version, 'active', 'approved');
      }),
    rejectLens: (id, version) =>
      store.write(() => {
        if (!manage()) throw new DataError('forbidden');
        const l = lens(id);
        store.checkVersion(l, version);
        if (l.status !== 'proposed') throw new DataError('invalid', 'Only a proposed lens can be rejected.');
        l.status = 'rejected';
        store.audit('lens.rejected', { type: 'lens', id }, { before: 'proposed', after: 'rejected' });
        l.deletedAt = store.iso();
        l.deletedBy = store.me;
        return store.softDelete('lens', id, l.name, () => {
          l.status = 'proposed';
          delete l.deletedAt;
          delete l.deletedBy;
          store.touch(l);
        });
      }),
    removeLens: (id, version) =>
      store.write(() => {
        const l = lens(id);
        mayChangeLens(l);
        store.checkVersion(l, version);
        l.deletedAt = store.iso();
        l.deletedBy = store.me;
        const closed = store.signals.filter((s) => s.lens === id && HANDLED_SIGNAL_STATES.includes(s.state));
        const before = closed.map((s) => [s.id, s.state] as const);
        closed.forEach((s) => {
          s.state = 'lens_removed';
          event(s, { action: 'lens_removed', by: store.me, state: 'lens_removed' });
        });
        return store.softDelete('lens', id, l.name, () => {
          delete l.deletedAt;
          delete l.deletedBy;
          before.forEach(([sid, st]) => {
            const s = store.signals.find((x) => x.id === sid);
            if (!s) return;
            s.state = st;
            event(s, { action: 'lens_restored', by: store.me, state: st });
          });
          store.touch(l);
        });
      }),
    restoreLens: (id) =>
      store.write(() => {
        store.restoreItem('lens', id);
        return lens(id);
      }),

    signals: (filter = {}) =>
      store.read(() =>
        store.signals
          .filter(visibleSignal)
          .filter((s) => !filter.lens || s.lens === filter.lens)
          .filter((s) => !filter.assignedToMe || s.owner === store.me)
          .filter((s) => !filter.state || (filter.state === 'open' ? [...OPEN_SIGNAL_STATES, 'acknowledged'].includes(s.state) : s.state === filter.state))
          .sort((a, b) => b.severity - a.severity)
          .map(cut),
      ),
    signal: (id) => store.read(() => cut(signal(id))),
    acknowledge: (id) => store.write(() => signalState(id, 'acknowledge')),
    dismiss: (id, reason) =>
      store.write(() => {
        if (!reason.trim()) throw new DataError('needs_reason');
        return signalState(id, 'dismiss', { dismissedReason: reason.trim() });
      }),
    snooze: (id, until) =>
      store.write(() => {
        const at = Date.parse(until);
        if (Number.isNaN(at)) throw new DataError('invalid', 'Choose a date to snooze until.');
        if (at <= store.now()) throw new DataError('invalid', 'Choose a day after today.');
        return signalState(id, 'snooze', { snoozedUntil: until });
      }),
    reopen: (id) => store.write(() => signalState(id, 'reopen')),
    monday: () =>
      store.read(() => {
        gate();
        const week = store.now() - 7 * DAY;
        const readable = store.signals.filter(visibleSignal);
        const last = (s: Signal) => [...(s.history ?? [])].reverse().find((e) => Date.parse(e.at) >= week && e.at <= store.iso());
        return {
          load: S.LOAD,
          moved: readable.filter((s) => last(s) || Date.parse(s.since) >= week).map((s) => ({ signal: s.id, kpi: s.kpi, slice: s.slice, headline: s.headline, change: last(s)?.action ?? ('opened' as const) })),
          signals: readable.filter((s) => OPEN_SIGNAL_STATES.includes(s.state)).sort((a, b) => b.severity - a.severity).map(cut),
          tasks: store.tasks.filter((t) => t.state === 'awaiting_evidence').map((t) => (store.sees(t.kpi, t.slice) ? t : { ...t, atRaise: undefined, now: undefined, target: undefined })),
        };
      }),
    taskDraft: (kpi, slice, signalId) =>
      store.read(() => {
        const s = signalId ? signal(signalId) : undefined;
        const def = store.kpi(s?.kpi ?? kpi);
        const on = s?.slice ?? slice;
        store.assertSees(def.id, on);
        const target = s?.objective !== undefined && !s.measure ? s.objective : store.sees(def.id, on) ? S.KPI_SEED.find((k) => k.id === def.id)?.target : undefined;
        const area = { id: 'sales-collections', name: 'Sales and collections' };
        const owners = S.PEOPLE.filter((p) => p.id !== store.me && personSees(p.id, def.id, on)).map((p) => p.id);
        return {
          kpi: def.id,
          slice: on,
          open: store.tasks.filter((t) => t.kpi === def.id && t.slice === on && !isClosed(t.state)),
          owners,
          ...(owners.length ? { owner: owners[0] } : {}),
          projects: on === 'Group' ? [{ id: 'finance-operations', name: 'Finance operations', areas: [] }] : [{ id: `project-${on}`, name: on, areas: [area] }, { id: 'finance-operations', name: 'Finance operations', areas: [] }],
          project: on === 'Group' ? 'finance-operations' : `project-${on}`,
          ...(on === 'Group' ? {} : { workArea: area.id }),
          direction: def.up ? ('min' as const) : ('max' as const),
          title: withoutFigures(`${def.up ? 'Raise' : 'Bring down'} ${def.label.toLowerCase()} on ${on === 'Group' ? 'the group' : on} to its target`),
          ...(target !== undefined ? { target } : {}),
        };
      }),

    /* Subscriptions are per person (`/me/lens-subscriptions`): each read and write is the reader's own. */
    subscriptions: () => store.read((): LensSubscription[] => (lensOn() ? store.subscriptions.filter((s) => s.owner === store.me).map(({ lens: l, widget }) => ({ lens: l, widget })) : [])),
    subscribe: (lensId, widget) =>
      store.write(() => {
        gate();
        lens(lensId);
        const w = widgetOf(store, widget);
        store.assertSees(w.kpi);
        const sub = { lens: lensId, widget };
        if (!store.subscriptions.some((s) => s.lens === lensId && s.widget === widget && s.owner === store.me)) store.subscriptions.push({ ...sub, owner: store.me });
        store.audit('lens.subscribed', { type: 'lens', id: lensId }, { after: { widget } });
        return sub;
      }),
    unsubscribe: (lensId, widget) =>
      store.write(() => {
        store.subscriptions = store.subscriptions.filter((s) => !(s.lens === lensId && s.widget === widget && s.owner === store.me));
        store.audit('lens.unsubscribed', { type: 'lens', id: lensId }, { after: { widget } });
      }),

    alerts: () => store.read(() => store.alerts.filter((a) => !a.deletedAt && a.owner === store.me)),
    alertRecipients: (widget, slice) =>
      store.read(() => {
        const w = widgetOf(store, widget);
        store.assertSees(w.kpi, alertSlice(slice));
        return S.PEOPLE.filter((p) => p.id !== store.me && personSees(p.id, w.kpi, alertSlice(slice))).map((p) => p.id);
      }),
    createAlert: (input) =>
      store.write(() => {
        const w = widgetOf(store, input.widget);
        store.assertSees(w.kpi, alertSlice(input.slice));
        assertTellable(input.alsoTell, w.kpi, input.slice);
        if (!Number.isFinite(input.value)) throw new DataError('invalid', 'Give the value as a number.');
        if (!input.channels.length) throw new DataError('invalid', 'Choose at least one way to be told.');
        const a: Alert = { ...store.newLife(), id: store.nextId('al'), owner: store.me, kpi: w.kpi, status: 'on', ...structuredClone(input) };
        store.alerts.push(a);
        store.audit('alert.created', { type: 'alert', id: a.id }, { after: { widget: a.widget, op: a.op } });
        return a;
      }),
    updateAlert: (id, patch, version) =>
      store.write(() => {
        const a = mine(store.alerts, id);
        store.checkVersion(a, version);
        if (patch.value !== undefined && !Number.isFinite(patch.value)) throw new DataError('invalid', 'Give the value as a number.');
        if (patch.slice !== undefined && patch.slice !== a.slice) store.assertSees(a.kpi, alertSlice(patch.slice));
        if (patch.alsoTell !== undefined || patch.slice !== undefined) assertTellable(patch.alsoTell ?? a.alsoTell, a.kpi, patch.slice ?? a.slice);
        const before = { ...a };
        Object.assign(a, structuredClone(patch));
        store.touch(a);
        store.audit(patch.status ? `alert.${patch.status === 'on' ? 'resumed' : 'paused'}` : 'alert.updated', { type: 'alert', id }, { before: { status: before.status, op: before.op }, after: patch });
        return a;
      }),
    removeAlert: (id, version) =>
      store.write(() => {
        const a = mine(store.alerts, id);
        store.checkVersion(a, version);
        a.deletedAt = store.iso();
        a.deletedBy = store.me;
        return store.softDelete('alert', id, `Alert on ${widgetOf(store, a.widget).title}`, () => {
          delete a.deletedAt;
          delete a.deletedBy;
          store.touch(a);
        });
      }),
    restoreAlert: (id) =>
      store.write(() => {
        store.restoreItem('alert', id);
        return live(store.alerts, (a) => a.id === id);
      }),

    watches: () => store.read(() => store.watches.filter((w) => !w.deletedAt && w.owner === store.me)),
    createWatch: (input) =>
      store.write(() => {
        widgetOf(store, input.widget);
        if (!input.sources.length) throw new DataError('invalid', 'Choose at least one place to watch.');
        const w: Watch = { ...store.newLife(), id: store.nextId('wt'), owner: store.me, ...structuredClone(input) };
        store.watches.push(w);
        store.audit('watch.created', { type: 'watch', id: w.id }, { after: { widget: w.widget, sources: w.sources } });
        return w;
      }),
    updateWatch: (id, patch, version) =>
      store.write(() => {
        const w = mine(store.watches, id);
        store.checkVersion(w, version);
        if (patch.sources && !patch.sources.length) throw new DataError('invalid', 'Choose at least one place to watch.');
        const before = { sources: w.sources, about: w.about, frequency: w.frequency };
        Object.assign(w, structuredClone(patch));
        store.touch(w);
        store.audit('watch.updated', { type: 'watch', id }, { before, after: patch });
        return w;
      }),
    removeWatch: (id, version) =>
      store.write(() => {
        const w = mine(store.watches, id);
        store.checkVersion(w, version);
        w.deletedAt = store.iso();
        w.deletedBy = store.me;
        return store.softDelete('watch', id, `Watching ${S.WIDGETS.find((x) => x.id === w.widget)?.title ?? w.widget}`, () => {
          delete w.deletedAt;
          delete w.deletedBy;
          store.touch(w);
        });
      }),
    restoreWatch: (id) =>
      store.write(() => {
        store.restoreItem('watch', id);
        return live(store.watches, (w) => w.id === id);
      }),
  };
}
