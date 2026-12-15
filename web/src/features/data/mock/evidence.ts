import { hasFigure, levelOf, opensFigures, withoutFigures } from '../access';
import { DataError } from '../errors';
import { assertionsOf, figureText, gateStatus, isClosed, markDoneOutcome, verdictOf } from '../evidence.gate';
import type { BrainTask, DescriptionVersion, EvidenceGate, EvidenceRepository, GateStatus, KpiTagInput, MarkDoneResult, TaskComment, TaskKpi } from '../evidence.repository';
import type { Artifact, Case, CaseDecision, DataAttachment, DataAttachmentInput, EvidenceDescription, EvidenceScope, Id, Playbook, Source, TaskState, TrackedTask } from '../types';
import { EXTRA_DESCRIPTIONS, TASK_DETAILS, type CommentRec, type StoredEmbed, type TaskSeed } from './evidenceTasks';
import { sliceOf, widgetOf } from './figures';
import * as S from './seed';
import { live, type MockStore } from './store';
import { LIVE_DAYS } from '../types';

const DAY = 86_400_000;
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** A Brain task as the mock keeps it: the seed's details plus the KPI tag's direction (the tag itself is in `store.tasks`). */
type TaskRec = Omit<TaskSeed, 'activity'> & {
  activity: { id: Id; at: string; actor: Id; text: string }[];
  accepted?: { by: Id; at: string };
  override?: { by: Id; reason: string; at: string };
  /** Asked by someone other than the case's reviewer: the task waits for the reviewer's decision. */
  overrideRequest?: { by: Id; reason: string; at: string };
  descriptionHistory: DescriptionVersion[];
  createdAt: string;
  updatedAt: string;
  createdBy: Id;
  version: number;
};

/** Each store's tasks, and the KPI each claim was checked against (kept beside the shared store, so the evidence module owns them). */
const extras = new WeakMap<MockStore, Map<Id, TaskRec>>();
const claimKpiMaps = new WeakMap<MockStore, Map<Id, Id>>();
/** Removed KPI tags, kept exactly as they were (and where they stood in the list) so Undo puts the same tag back. */
const removedTags = new WeakMap<MockStore, Map<Id, { tag: TrackedTask; index: number }>>();
/** The seeded claims' figures. */
const SEED_CLAIM_KPIS: [Id, Id][] = [['claim92', 'COLLECTIONS']];

/** "5 Dec" → "2026-12-05"; an ISO day stays as it is. */
export function dueIso(due: string): string {
  if (/^\d{4}-\d{2}-\d{2}/.test(due)) return due.slice(0, 10);
  const m = /^(\d{1,2})\s+([A-Za-z]{3})/.exec(due.trim());
  if (!m) return due;
  const month = MONTHS.indexOf(m[2]) + 1;
  return month ? `2026-${String(month).padStart(2, '0')}-${m[1].padStart(2, '0')}` : due;
}

const name = (id: Id) => S.PEOPLE.find((p) => p.id === id)?.name ?? id;
const whereText = (where: Source[]) => where.map((w) => w.label).join(' · ');

export function createMockEvidenceRepository(store: MockStore): EvidenceRepository {
  const isGroup = () => store.access().role.scope === 'group';
  const isAdmin = () => store.access().role.parts.admin;
  /* ---------------------------------------------------------------- cases */
  /** Cases on tasks the person owns, raised, watches or reviews; all of them for a group-wide role. */
  const visibleCase = (c: Case) => {
    if (!store.access().role.parts.evidence && c.reviewer !== store.me) return false;
    if (isGroup() || c.reviewer === store.me || c.claimant === store.me) return true;
    const r = c.task ? records().get(c.task) : undefined;
    return !!r && involvedRec(r);
  };
  /** The stored case (for writes); `not_found` when the reader may not see it. */
  const caseRec = (id: Id) => {
    const c = live(store.cases, (x) => x.id === id);
    if (!visibleCase(c)) throw new DataError('not_found');
    return c;
  };
  /** Whether the reader's access covers a piece of evidence. */
  const seesScope = (s?: EvidenceScope) => !s || ('kpi' in s ? store.sees(s.kpi, s.slice ?? 'Group') : opensFigures(levelOf(store.access().role, s.domain)));
  /**
   * A case as the reader may see it (design 10.4, 10.5 step 3): its reviewer gets every artifact (a claim's reviewer
   * is who checked it, so a claim is always cut); anyone else gets the artifacts their access covers, the rest counted
   * in `hiddenCount`, and no figure in an assertion or the summary that states one outside their access.
   */
  const readerCase = (c: Case): Case => {
    const out: Case = { ...structuredClone(c), load: c.load ?? S.LOAD };
    if (c.reviewer === store.me && c.kind !== 'claim') return out;
    const shown = out.artifacts.filter((a) => seesScope(a.scope));
    out.hiddenCount = c.hiddenCount + (out.artifacts.length - shown.length);
    out.artifacts = shown;
    out.assertions = out.assertions.map((a) => (seesScope(a.scope) ? a : { verdict: a.verdict, text: 'An assertion about a figure outside your data access' }));
    if (!seesScope(c.scope)) out.summary = 'Checked against a figure outside your data access: the verdict is shown without its figures.';
    return out;
  };
  const trackedOf = (id: Id) => store.tasks.find((x) => x.id === id);
  const task = (id: Id) => {
    const t = trackedOf(id);
    if (!t) throw new DataError('not_found');
    return t;
  };
  /** Figures on a task only when the reader sees its KPI on its slice. */
  const cut = (t: TrackedTask): TrackedTask => (store.sees(t.kpi, t.slice) ? t : { ...t, atRaise: undefined, now: undefined, target: undefined });
  const involved = (t: { owner: Id; raiser: Id; watchers: Id[] }) => t.owner === store.me || t.raiser === store.me || t.watchers.includes(store.me);
  /** Who reviews a task's case: the gate's named reviewer, else the raiser (features, section 4, "Who may"). */
  const reviewerOf = (r: TaskRec): Id => r.gate?.reviewer ?? r.raiser;
  /** A task opens for its owner, raiser and watchers, and for whoever reviews it (the gate's reviewer, the case's). */
  const involvedRec = (r: TaskRec) => involved(r) || r.gate?.reviewer === store.me || store.cases.some((c) => c.task === r.id && !c.deletedAt && c.reviewer === store.me);
  const mineOrGroup = (t: TrackedTask) => isGroup() || involved(t);
  const description = (taskId: Id) => store.descriptions.find((d) => d.task === taskId && !d.deletedAt) ?? null;
  /** A description as an earlier version: who wrote it and all it said, replaced at `at`. */
  const versionOf = (d: EvidenceDescription, at: string): DescriptionVersion => ({ at, by: d.updatedBy ?? d.createdBy, what: d.what, where: structuredClone(d.where), ...(d.by ? { until: d.by } : {}), ...(d.confirm ? { confirm: d.confirm } : {}) });
  const mayEdit = (t: { owner: Id; raiser: Id }) => t.owner === store.me || t.raiser === store.me || isAdmin();
  const mayDescribe = (t: { owner: Id; raiser: Id }) => {
    if (!mayEdit(t)) throw new DataError('forbidden', 'Only the task’s owner or raiser can change how it will be checked.');
  };
  const mayPlaybooks = () => {
    if (!store.access().role.parts.playbooks) throw new DataError('forbidden', 'Playbooks need “Evidence: playbooks”.');
  };

  const claimKpis = (): Map<Id, Id> => {
    let m = claimKpiMaps.get(store);
    if (!m) {
      m = new Map(SEED_CLAIM_KPIS);
      claimKpiMaps.set(store, m);
    }
    return m;
  };

  /* ---------------------------------------------------------------- the tasks' records */
  const records = (): Map<Id, TaskRec> => {
    let m = extras.get(store);
    if (!m) {
      m = new Map();
      for (const s of structuredClone(TASK_DETAILS)) {
        m.set(s.id, { ...s, activity: s.activity.map((a, i) => ({ id: `act-${s.id}-${i}`, ...a })), descriptionHistory: [], createdAt: s.activity[0]?.at ?? S.SEED_NOW, updatedAt: S.SEED_NOW, createdBy: s.raiser, version: 1 });
      }
      for (const d of EXTRA_DESCRIPTIONS) if (!store.descriptions.some((x) => x.task === d.task)) store.descriptions.push({ ...store.newLife(), createdBy: 'rania', ...structuredClone(d) });
      extras.set(store, m);
    }
    /* Tasks raised since (Raise task, rooms) get a record on first sight. */
    for (const t of store.tasks) {
      if (m.has(t.id)) continue;
      const k = S.KPI_SEED.find((x) => x.id === t.kpi);
      m.set(t.id, {
        id: t.id,
        title: t.title,
        project: t.project.split(' › ')[0],
        area: t.project.split(' › ')[1],
        owner: t.owner,
        raiser: t.raiser,
        watchers: [...t.watchers],
        due: dueIso(t.due),
        state: t.state,
        priority: 'none',
        labels: [],
        description: '',
        direction: k && !k.up ? 'down' : 'up',
        gate: { figure: true, evidence: true, reviewer: t.raiser },
        evidenceFound: false,
        subtasks: [],
        links: [],
        files: [],
        comments: [],
        activity: [{ id: store.nextId('act'), at: store.iso(), actor: t.raiser, text: `Raised this task from a figure, tagged to ${k?.label ?? 'a KPI'}.` }],
        descriptionHistory: [],
        createdAt: store.iso(),
        updatedAt: store.iso(),
        createdBy: t.raiser,
        version: 1,
      });
    }
    return m;
  };
  const rec = (ref: Id): TaskRec => {
    const r = records().get(ref);
    if (!r) throw new DataError('not_found');
    const t = trackedOf(ref);
    if (t) r.state = t.state;
    if (!isGroup() && !involvedRec(r)) throw new DataError('not_found');
    return r;
  };
  const log = (r: TaskRec, text: string) => {
    r.activity.push({ id: store.nextId('act'), at: store.iso(), actor: store.me, text });
  };
  const bump = (r: TaskRec) => {
    r.version += 1;
    r.updatedAt = store.iso();
  };
  const checkTaskVersion = (r: TaskRec, version: number | undefined) => {
    if (version !== undefined && version !== r.version) throw new DataError('version_conflict', undefined, { current: structuredClone(view(r)) });
  };
  const setState = (r: TaskRec, state: TaskState) => {
    r.state = state;
    const t = trackedOf(r.id);
    if (t) t.state = state;
  };
  /** The latest and previous load's value of a tagged figure (the tracked task's own reading when it has one). */
  const facts = (t: TrackedTask) => {
    const s = S.SLICE_FIGURES.find((f) => f.kpi === t.kpi && f.slice === t.slice);
    const k = S.KPI_SEED.find((x) => x.id === t.kpi);
    const base = s ?? (t.slice === 'Group' ? k : undefined) ?? k;
    const latest = t.now ?? base?.value;
    const trend = base ? [...base.trend.slice(0, -1), latest ?? base.value] : [];
    return { latest, previous: base?.prev, trend, target: t.target };
  };
  const kpiView = (r: TaskRec): TaskKpi | undefined => {
    const t = trackedOf(r.id);
    if (!t) return undefined;
    const direction = r.direction ?? 'up';
    if (!store.sees(t.kpi, t.slice)) return { kpi: t.kpi, slice: t.slice, direction, visible: false };
    const k = store.kpi(t.kpi);
    const f = facts(t);
    return {
      kpi: t.kpi,
      slice: t.slice,
      direction,
      visible: true,
      label: k.label,
      unit: k.unit,
      atRaise: t.atRaise,
      now: f.latest,
      target: t.target,
      trend: f.trend,
      load: S.LOAD,
      twoLoadsAgree: f.latest !== undefined && f.previous !== undefined && t.target !== undefined && (direction === 'down' ? f.latest <= t.target && f.previous <= t.target : f.latest >= t.target && f.previous >= t.target),
    };
  };
  const statusOf = (r: TaskRec, done = r.state === 'awaiting_evidence' || isClosed(r.state)): GateStatus | undefined => {
    if (!r.gate) return undefined;
    const t = trackedOf(r.id);
    const d = description(r.id);
    const f = t ? facts(t) : undefined;
    return gateStatus({
      gate: r.gate,
      kpi: kpiView(r),
      ...(t && f && t.target !== undefined ? { facts: { latest: f.latest, previous: f.previous, target: t.target } } : {}),
      ...(d ? { description: { where: whereText(d.where) } } : {}),
      done: done && r.createdAt < S.LOAD.at,
      evidenceFound: r.evidenceFound,
      ...(r.accepted ? { accepted: r.accepted, acceptedWhen: new Date(r.accepted.at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }) } : {}),
      reviewerName: r.gate.reviewer ? name(r.gate.reviewer) : undefined,
      readerIsReviewer: r.gate.reviewer === store.me,
    });
  };
  /** A figure in a comment as the reader sees it now: no values outside their access; live until `until`, then its last values. */
  const resolveEmbed = (e: StoredEmbed): DataAttachment => {
    const live = e.mode === 'live' && !!e.until && Date.parse(e.until) >= store.now();
    const status: DataAttachment['status'] = e.mode === 'snapshot' ? 'snapshot' : live ? 'live' : 'expired';
    const base: DataAttachment = { widget: e.widget, kpi: e.kpi, slice: e.slice, title: e.title, mode: e.mode, ...(e.days ? { days: e.days } : {}), load: e.load, ...(e.until ? { until: e.until } : {}), status };
    if (!store.sees(e.kpi, e.slice)) return base;
    const k = store.kpi(e.kpi);
    if (live) {
      const s = S.SLICE_FIGURES.find((f) => f.kpi === e.kpi && f.slice === e.slice);
      const cur = s ?? S.KPI_SEED.find((x) => x.id === e.kpi);
      const target = s?.target ?? k.target;
      if (cur) return { ...base, values: { unit: k.unit, value: cur.value, prev: cur.prev, trend: [...cur.trend], load: S.LOAD, ...(target !== undefined ? { target } : {}) } };
    }
    return { ...base, values: { unit: k.unit, value: e.frozen.value, prev: e.frozen.prev, trend: [...e.frozen.trend], load: e.load, ...(e.frozen.target !== undefined ? { target: e.frozen.target } : {}) } };
  };
  const buildEmbed = (spec: DataAttachmentInput): StoredEmbed => {
    const w = widgetOf(store, spec.widget);
    if (w.type !== 'kpi') throw new DataError('invalid', 'Choose a single figure to add.');
    const slice = spec.slice ?? sliceOf(w);
    store.assertSees(w.kpi, slice);
    if (spec.mode === 'live' && !(spec.days && LIVE_DAYS.includes(spec.days))) throw new DataError('invalid', 'Live data runs for 1, 7, 14 or 30 days.');
    const s = S.SLICE_FIGURES.find((f) => f.kpi === w.kpi && f.slice === slice);
    const cur = s ?? S.KPI_SEED.find((x) => x.id === w.kpi);
    const k = store.kpi(w.kpi);
    const target = s?.target ?? k.target;
    return {
      widget: w.id,
      kpi: w.kpi,
      slice,
      title: slice === 'Group' || w.title.includes(slice) ? w.title : `${w.title}, ${slice}`,
      mode: spec.mode,
      ...(spec.mode === 'live' ? { days: spec.days, until: store.iso((spec.days ?? 7) * DAY) } : {}),
      load: S.LOAD,
      frozen: { value: cur?.value ?? Number.NaN, prev: cur?.prev ?? Number.NaN, trend: cur ? [...cur.trend] : [], ...(target !== undefined ? { target } : {}) },
    };
  };
  const commentView = (c: CommentRec): TaskComment => ({ id: c.id, author: c.author, at: c.at, text: c.text, version: c.version, ...(c.editedAt ? { editedAt: c.editedAt } : {}), ...(c.data ? { data: resolveEmbed(c.data) } : {}) });
  const latestCase = (ref: Id) => store.cases.find((c) => c.task === ref && !c.deletedAt && !c.decision) ?? store.cases.find((c) => c.task === ref && !c.deletedAt);
  const view = (r: TaskRec): BrainTask => {
    const status = statusOf(r);
    const kase = latestCase(r.id);
    const kpi = kpiView(r);
    const links = r.links.map((l) => {
      const other = records().get(l.ref);
      return { ...l, ...(other && (isGroup() || involvedRec(other)) ? { title: other.title } : {}) };
    });
    return {
      id: r.id,
      title: r.title,
      project: r.project,
      ...(r.area ? { area: r.area } : {}),
      owner: r.owner,
      raiser: r.raiser,
      watchers: [...r.watchers],
      due: r.due,
      state: r.state,
      priority: r.priority,
      labels: [...r.labels],
      description: r.description,
      subtasks: structuredClone(r.subtasks),
      links,
      files: structuredClone(r.files),
      ...(kpi ? { kpi } : {}),
      ...(r.gate && status ? { gate: { definition: { ...r.gate }, status } } : {}),
      ...(r.accepted ? { accepted: { ...r.accepted } } : {}),
      ...(r.override ? { override: { ...r.override } } : {}),
      ...(r.overrideRequest ? { overrideRequest: { ...r.overrideRequest } } : {}),
      reviewer: reviewerOf(r),
      ...(kase ? { caseId: kase.id } : {}),
      descriptionHistory: structuredClone(r.descriptionHistory),
      comments: r.comments.filter((c) => !c.deletedAt).map(commentView),
      activity: structuredClone(r.activity),
      may: { edit: mayEdit(r), comment: true },
      createdBy: r.createdBy,
      createdAt: r.createdAt,
      updatedAt: r.updatedAt,
      version: r.version,
    };
  };
  const tagsRemoved = (): Map<Id, { tag: TrackedTask; index: number }> => {
    let m = removedTags.get(store);
    if (!m) {
      m = new Map();
      removedTags.set(store, m);
    }
    return m;
  };
  const syncTracked = (r: TaskRec, tag: KpiTagInput) => {
    const i = store.tasks.findIndex((t) => t.id === r.id);
    const now = store.figureValue(tag.kpi, tag.slice);
    if (i >= 0) {
      const t = store.tasks[i];
      const same = t.kpi === tag.kpi && t.slice === tag.slice;
      Object.assign(t, { kpi: tag.kpi, slice: tag.slice, target: tag.target, ...(same ? {} : { atRaise: now, now }) });
      return;
    }
    store.tasks.push({ id: r.id, title: r.title, project: r.area ? `${r.project} › ${r.area}` : r.project, owner: r.owner, raiser: r.raiser, watchers: [...r.watchers], due: r.due, state: r.state, kpi: tag.kpi, slice: tag.slice, target: tag.target, atRaise: now, now });
  };
  /** The case for a check of the task's gate: updates the open one, or opens a new one. */
  const writeCase = (r: TaskRec, patch: Pick<Case, 'verdict' | 'summary' | 'assertions' | 'artifacts'>): Case => {
    const open = store.cases.find((c) => c.task === r.id && !c.deletedAt && !c.decision);
    const meta = `${name(r.owner)} · ${new Date(store.now()).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}`;
    if (open) {
      Object.assign(open, structuredClone(patch), { meta, reviewer: reviewerOf(r), load: S.LOAD });
      store.touch(open);
      store.audit('case.rerun', { type: 'case', id: open.id });
      return open;
    }
    const c: Case = { ...store.newLife(), id: store.nextId('case'), kind: 'task_done', task: r.id, subject: r.title, meta, hiddenCount: 0, reviewer: reviewerOf(r), load: S.LOAD, ...structuredClone(patch) };
    store.cases.unshift(c);
    store.audit('case.opened', { type: 'case', id: c.id }, { after: { task: r.id } });
    return c;
  };
  /** A check of the gate as a case: verdict, assertions and artifacts (judged on the facts, with the reviewer's grant). */
  const gateCase = (r: TaskRec, status: GateStatus): Pick<Case, 'verdict' | 'summary' | 'assertions' | 'artifacts'> => {
    const t = trackedOf(r.id);
    const d = description(r.id);
    const artifacts: Artifact[] = [];
    if (t) {
      const k = store.kpi(t.kpi);
      const f = facts(t);
      const fig = status.parts.find((p) => p.key === 'figure');
      if (fig && f.latest !== undefined && t.target !== undefined) artifacts.push({ kind: 'figure', title: `${k.label}, ${t.slice}: ${figureText(f.latest, k.unit)}, target ${figureText(t.target, k.unit)}`, where: `Load of ${S.LOAD.label}`, side: fig.state === 'met' ? 'for' : 'against', scope: { kpi: t.kpi, slice: t.slice } });
    }
    const figureScope: EvidenceScope | undefined = t ? { kpi: t.kpi, slice: t.slice } : undefined;
    if (d && r.gate?.evidence) artifacts.push({ kind: d.where[0]?.kind === 'bank' ? 'bank' : d.where[0]?.kind === 'mail' ? 'mail' : 'document', title: r.evidenceFound ? 'The described evidence was found' : 'The described evidence was not found yet', where: whereText(d.where), side: r.evidenceFound ? 'for' : 'against' });
    return {
      verdict: verdictOf(status),
      summary: status.met ? 'Every part of the evidence gate is met.' : `Not yet met: ${status.missing.map((p) => p.label).join('; ')}.`,
      /* The figure part's words carry the figure: cut to readers who see it. */
      assertions: assertionsOf(status).map((a, i) => (status.parts[i]?.key === 'figure' && figureScope ? { ...a, scope: figureScope } : a)),
      artifacts,
    };
  };
  const decideTask = (c: Case, what: CaseDecision, reason?: string) => {
    const r = c.task ? records().get(c.task) : undefined;
    if (!r) return;
    if (what === 'accept' || what === 'override' || what === 'reopen') delete r.overrideRequest;
    if (what === 'accept') {
      setState(r, 'verified');
      log(r, 'The reviewer accepted it on the evidence.');
    } else if (what === 'override') {
      setState(r, 'done_override');
      r.override = { by: store.me, reason: reason ?? '', at: store.iso() };
      log(r, `Accepted against the evidence. Reason: “${reason ?? ''}”`);
    } else if (what === 'reopen') {
      setState(r, 'in_progress');
      delete r.accepted;
      log(r, `Reopened by the reviewer. Reason: “${reason ?? ''}”`);
    } else if (what === 'more') {
      /* The owner is told what was not found and where it was looked for (features, section 4, "Notify"). */
      const status = statusOf(r);
      const d = description(r.id);
      const missing = status?.missing.map((p) => p.label) ?? [];
      log(r, `The reviewer asked for more evidence.${missing.length ? ` Not found yet: ${missing.join('; ')}.` : ''}${d ? ` Looked in: ${whereText(d.where)}.` : ' There is no description of where to look.'}`);
    } else if (what === 'confirm') {
      const d = description(r.id);
      log(r, d?.confirm ? `The reviewer asked ${name(d.confirm)} to confirm it.` : 'The reviewer asked who can confirm it: no one is named on the description.');
    } else {
      log(r, what === 'wait' ? 'The reviewer is waiting for the figure.' : 'The reviewer asked for a correction.');
    }
    bump(r);
  };

  /** A claim judged in code: a percentage stated against the group's figure, within one point. */
  const judgeClaim = (text: string, kpi: Id): Pick<Case, 'verdict' | 'summary' | 'assertions' | 'artifacts' | 'hiddenCount'> & { scope?: EvidenceScope } => {
    if (!store.sees(kpi)) return { verdict: 'cannot_check', summary: 'The figure is outside your access, so the claim was not checked for you.', assertions: [{ verdict: 'cannot_check', text }], artifacts: [], hiddenCount: 1 };
    const k = store.kpi(kpi);
    const said = /(\d+(?:\.\d+)?)\s*%/.exec(text);
    const value = store.figureValue(kpi);
    if (!said || k.unit !== 'pct' || !Number.isFinite(value)) {
      return { verdict: 'not_yet', summary: `Checked against ${k.label} on the active load: nothing in the statement can be tested yet. Attach a figure or a document.`, assertions: [{ verdict: 'not_yet', text }], artifacts: [], hiddenCount: 0 };
    }
    const n = Number(said[1]);
    const diff = Math.abs(n - value);
    const ok = diff <= 1;
    return {
      verdict: ok ? 'supported' : 'contradicted',
      summary: `Said “${said[0]}”; the ${S.LOAD.label} load shows ${figureText(value, 'pct')}; tolerance 1 point.`,
      assertions: [{ verdict: ok ? 'supported' : 'contradicted', text }],
      artifacts: [{ kind: 'figure', title: `${k.label}: ${figureText(value, 'pct')}`, where: `Load of ${S.LOAD.label} · ${k.cert === 'certified' ? 'certified' : 'under review'}`, side: ok ? 'for' : 'against', scope: { kpi } }],
      hiddenCount: 0,
      scope: { kpi },
    };
  };

  return {
    cases: (queue = 'review') => store.read(() => store.cases.filter((c) => !c.deletedAt && visibleCase(c) && (queue === 'all' || !c.decision)).map(readerCase)),
    getCase: (id) => store.read(() => readerCase(caseRec(id))),
    claim: (input) =>
      store.write(() => {
        const text = input.text.trim();
        if (!text) throw new DataError('invalid', 'Write the statement to check.');
        store.kpi(input.kpi);
        const c: Case = {
          ...store.newLife(),
          id: store.nextId('case'),
          kind: 'claim',
          subject: `“${text}”`,
          load: S.LOAD,
          meta: `${input.where} · ${new Date(store.now()).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}`,
          ...judgeClaim(text, input.kpi),
          reviewer: store.me,
          claimant: store.me,
        };
        store.cases.unshift(c);
        claimKpis().set(c.id, input.kpi);
        store.audit('claim.checked', { type: 'case', id: c.id }, { after: { kpi: input.kpi } });
        return readerCase(c);
      }),
    withdrawClaim: (id) =>
      store.write(() => {
        const c = caseRec(id);
        if (c.kind !== 'claim' || c.claimant !== store.me) throw new DataError('not_owner', 'Only who started a claim check can withdraw it.');
        if (c.decision) throw new DataError('is_record', 'A decided case is a record and is kept.');
        c.deletedAt = store.iso();
        c.deletedBy = store.me;
        /* The name carries no figure: the statement's words with its figures taken out, and where it was said. */
        const words = withoutFigures(c.subject.replace(/^“|”$/g, ''));
        const short = words.length > 48 ? `${words.slice(0, 47).trimEnd()}…` : words;
        return store.softDelete('claim', id, `Claim check · “${short}” · ${c.meta.split(' · ')[0]}`, () => {
          delete c.deletedAt;
          delete c.deletedBy;
          store.touch(c);
        });
      }),
    restoreClaim: (id) =>
      store.write(() => {
        store.restoreItem('claim', id);
        return readerCase(caseRec(id));
      }),
    rerun: (id) =>
      store.write(() => {
        const c = caseRec(id);
        if (c.decision) throw new DataError('is_record', 'This case is decided and kept as the record.');
        if (c.reviewer !== store.me && c.claimant !== store.me) throw new DataError('forbidden', 'Only the case’s reviewer, or who started the claim check, re-runs it.');
        const r = c.task ? records().get(c.task) : undefined;
        if (c.kind === 'task_done' && r) {
          const status = statusOf(r);
          if (status) Object.assign(c, structuredClone(gateCase(r, status)));
        } else if (c.kind === 'claim') {
          const kpi = claimKpis().get(c.id);
          if (kpi) Object.assign(c, judgeClaim(c.subject.replace(/^“|”$/g, ''), kpi));
        }
        c.load = S.LOAD;
        store.touch(c);
        store.audit('case.rerun', { type: 'case', id });
        return readerCase(c);
      }),
    decide: (id, what, reason) =>
      store.write(() => {
        const c = caseRec(id);
        /* Architecture section 5: "Review a case: being its reviewer". A group-wide role reads it, and does not decide it. */
        if (c.reviewer !== store.me) throw new DataError('forbidden', `Only the case’s reviewer, ${name(c.reviewer)}, decides it.`);
        if (c.decision) throw new DataError('is_record', 'This case is decided and kept as the record.');
        if ((what === 'override' || what === 'reopen') && !reason?.trim()) throw new DataError('needs_reason');
        c.decision = { what, by: store.me, at: store.iso(), ...(reason?.trim() ? { reason: reason.trim() } : {}) };
        store.touch(c);
        store.audit(what === 'override' ? 'case.overridden' : 'case.decided', { type: 'case', id }, { after: what, ...(reason ? { reason } : {}) });
        decideTask(c, what, reason?.trim());
        return readerCase(c);
      }),

    evidenceDescription: (taskId) => store.read(() => (rec(taskId), description(taskId))),
    saveEvidenceDescription: (taskId, input, version) =>
      store.write(() => {
        const r = rec(taskId);
        mayDescribe(r);
        if (!input.what.trim()) throw new DataError('invalid', 'Say what to look for.');
        if (hasFigure(input.what)) throw new DataError('invalid', 'Name the fact in words, never a figure: the target sits on the task’s KPI.');
        if (!input.where.length) throw new DataError('invalid', 'Say where to look.');
        const d = description(taskId);
        if (d) {
          if (version !== undefined) store.checkVersion(d, version);
          const before = { what: d.what, where: d.where };
          r.descriptionHistory.unshift(versionOf(d, store.iso()));
          Object.assign(d, structuredClone(input), { draftedFrom: input.draftedFrom === 'playbook' ? 'playbook' : d.draftedFrom, updatedBy: store.me });
          if (input.by === undefined) delete d.by;
          if (input.confirm === undefined) delete d.confirm;
          store.touch(d);
          store.audit('evidence_description.edited', { type: 'evidence_description', id: taskId }, { before, after: input });
          log(r, 'Edited how we will know it is done; the earlier version is kept.');
          bump(r);
          return d;
        }
        const n: EvidenceDescription = { ...store.newLife(), task: taskId, ...structuredClone(input) };
        store.descriptions.push(n);
        store.audit('evidence_description.created', { type: 'evidence_description', id: taskId }, { after: input });
        log(r, 'Added how we will know it is done.');
        bump(r);
        return n;
      }),
    removeEvidenceDescription: (taskId, version) =>
      store.write(() => {
        const r = rec(taskId);
        mayDescribe(r);
        const d = description(taskId);
        if (!d) throw new DataError('not_found');
        store.checkVersion(d, version);
        d.deletedAt = store.iso();
        d.deletedBy = store.me;
        log(r, 'Removed how we will know it is done: marked done, it closes as not verified.');
        bump(r);
        return store.softDelete('evidence_description', taskId, `How ${taskId} will be checked`, () => {
          /* Never two live descriptions: one written since goes into the earlier versions, kept, and this one comes back. */
          const newer = description(taskId);
          if (newer && newer !== d) {
            r.descriptionHistory.unshift(versionOf(newer, store.iso()));
            newer.deletedAt = store.iso();
            newer.deletedBy = store.me;
            store.touch(newer);
          }
          delete d.deletedAt;
          delete d.deletedBy;
          store.touch(d);
          log(r, newer && newer !== d ? 'Restored how we will know it is done; the description written since is kept in the earlier versions.' : 'Restored how we will know it is done.');
          bump(r);
        });
      }),
    restoreEvidenceDescription: (taskId) =>
      store.write(() => {
        const r = rec(taskId);
        mayDescribe(r);
        store.restoreItem('evidence_description', taskId);
        return description(taskId) as EvidenceDescription;
      }),

    playbooks: (includeRetired = false) => store.read(() => store.playbooks.filter((p) => !p.deletedAt && (includeRetired || !p.retiredAt))),
    createPlaybook: (input) =>
      store.write(() => {
        mayPlaybooks();
        if (!input.name.trim() || !input.what.trim()) throw new DataError('invalid', 'A playbook needs a kind of task and what to look for.');
        if (hasFigure(input.what)) throw new DataError('invalid', 'Name the fact in words, never a figure.');
        if (store.playbooks.some((p) => !p.deletedAt && !p.retiredAt && p.name.toLowerCase() === input.name.trim().toLowerCase())) throw new DataError('invalid', 'A playbook with that name exists.');
        const p: Playbook = { ...store.newLife(), id: store.nextId('pb'), uses: 0, ...structuredClone(input), name: input.name.trim(), what: input.what.trim() };
        store.playbooks.push(p);
        store.audit('playbook.created', { type: 'playbook', id: p.id }, { after: { name: p.name } });
        return p;
      }),
    updatePlaybook: (id, patch, version) =>
      store.write(() => {
        mayPlaybooks();
        const p = live(store.playbooks, (x) => x.id === id);
        if (p.retiredAt) throw new DataError('invalid', 'Restore the playbook before editing it.');
        store.checkVersion(p, version);
        if (patch.name !== undefined && !patch.name.trim()) throw new DataError('invalid', 'A playbook needs a kind of task.');
        if (patch.what !== undefined && (!patch.what.trim() || hasFigure(patch.what))) throw new DataError('invalid', 'Say what to look for, in words.');
        const before = { name: p.name, what: p.what };
        Object.assign(p, structuredClone(patch));
        store.touch(p);
        store.audit('playbook.updated', { type: 'playbook', id }, { before, after: patch });
        return p;
      }),
    retirePlaybook: (id, version) =>
      store.write(() => {
        mayPlaybooks();
        const p = live(store.playbooks, (x) => x.id === id);
        if (p.retiredAt) throw new DataError('invalid', 'It is already retired.');
        store.checkVersion(p, version);
        /* Retiring is not deleting (features, section 4): no 30-day window, restorable at any time, audited. */
        p.retiredAt = store.iso();
        store.touch(p);
        store.audit('playbook.retired', { type: 'playbook', id }, { before: p.name });
        return p;
      }),
    restorePlaybook: (id) =>
      store.write(() => {
        mayPlaybooks();
        const p = live(store.playbooks, (x) => x.id === id);
        if (!p.retiredAt) throw new DataError('invalid', 'This playbook is not retired.');
        if (store.playbooks.some((x) => x !== p && !x.deletedAt && !x.retiredAt && x.name.toLowerCase() === p.name.toLowerCase())) throw new DataError('invalid', 'A playbook with that name is in use: rename it before restoring this one.');
        delete p.retiredAt;
        store.touch(p);
        store.audit('playbook.restored', { type: 'playbook', id }, { after: p.name });
        return p;
      }),

    trackedTasks: () => store.read(() => store.tasks.filter(mineOrGroup).map((t) => cut({ ...t, state: records().get(t.id)?.state ?? t.state }))),
    tasksOnFigure: (kpi, slice) => store.read(() => store.tasks.filter((t) => t.kpi === kpi && (!slice || t.slice === slice) && !isClosed(t.state)).map(cut)),
    raiseTask: (input) =>
      store.write(() => {
        if (!input.title.trim()) throw new DataError('invalid', 'Give the task a title.');
        if (hasFigure(input.title)) throw new DataError('figure_in_title');
        if (!Number.isFinite(input.target)) throw new DataError('needs_target');
        if (!input.evidence.what.trim()) throw new DataError('invalid', 'Say how we will know it is done.');
        store.assertSees(input.kpi, input.slice);
        const figure = store.sees(input.kpi, input.slice) ? store.figureValue(input.kpi, input.slice) : undefined;
        const t: TrackedTask = {
          id: store.nextId('FIN'),
          title: input.title.trim(),
          project: input.where,
          owner: input.owner,
          raiser: store.me,
          watchers: [],
          due: input.due,
          state: 'open',
          kpi: input.kpi,
          slice: input.slice,
          target: input.target,
          ...(figure !== undefined ? { atRaise: figure, now: figure } : {}),
          ...(input.room ? { room: input.room } : {}),
        };
        store.tasks.unshift(t);
        store.descriptions.push({ ...store.newLife(), task: t.id, ...structuredClone(input.evidence) });
        if (input.room) {
          const r = store.rooms.find((x) => x.id === input.room);
          if (r) r.tasks.push(t.id);
        }
        if (input.playbook) {
          const p = store.playbooks.find((x) => x.id === input.playbook);
          if (p) p.uses += 1;
        }
        store.audit('task.raised', { type: 'task', id: t.id }, { after: { title: t.title, kpi: t.kpi, slice: t.slice } });
        return t;
      }),
    watchTask: (taskId) =>
      store.write(() => {
        const t = task(taskId);
        if (!t.watchers.includes(store.me) && t.owner !== store.me) t.watchers.push(store.me);
        const r = records().get(taskId);
        if (r && !r.watchers.includes(store.me) && r.owner !== store.me) r.watchers.push(store.me);
        store.audit('task.watched', { type: 'task', id: taskId });
        return cut(t);
      }),

    /* ---------------------------------------------------------------- the task page */
    tasks: () =>
      store.read(() =>
        [...records().values()]
          .filter((r) => isGroup() || involvedRec(r))
          .map((r) => {
            const t = trackedOf(r.id);
            if (t) r.state = t.state;
            return view(r);
          }),
      ),
    task: (ref) => store.read(() => view(rec(ref))),
    tagKpi: (ref, tag, version) =>
      store.write(() => {
        const r = rec(ref);
        if (!mayEdit(r)) throw new DataError('forbidden', 'Only the task’s owner or raiser can tag a KPI.');
        checkTaskVersion(r, version);
        const k = store.kpi(tag.kpi);
        if (!tag.slice) throw new DataError('invalid', 'Choose a slice.');
        if (!Number.isFinite(tag.target)) throw new DataError('needs_target');
        store.assertSees(tag.kpi, tag.slice);
        const had = trackedOf(ref);
        syncTracked(r, tag);
        tagsRemoved().delete(ref);
        r.direction = tag.direction;
        log(r, had ? `Changed the tagged KPI to ${k.label} (${tag.slice}).` : `Tagged ${k.label} (${tag.slice}) on this task.`);
        bump(r);
        store.audit(had ? 'task.kpi_changed' : 'task.kpi_tagged', { type: 'task', id: ref }, { after: { kpi: tag.kpi, slice: tag.slice, direction: tag.direction } });
        return view(r);
      }),
    untagKpi: (ref, version) =>
      store.write(() => {
        const r = rec(ref);
        if (!mayEdit(r)) throw new DataError('forbidden', 'Only the task’s owner or raiser can remove the KPI.');
        checkTaskVersion(r, version);
        const t = trackedOf(ref);
        if (!t) throw new DataError('not_found', 'No KPI is tagged on this task.');
        /* Soft: the tracked record is kept as it is (when raised, now, its room, its place) for Undo or Recently deleted. */
        const index = store.tasks.indexOf(t);
        store.tasks.splice(index, 1);
        tagsRemoved().set(ref, { tag: t, index });
        log(r, 'Removed the KPI tag.');
        bump(r);
        store.audit('task.kpi_removed', { type: 'task', id: ref }, { before: { kpi: t.kpi, slice: t.slice } });
        return store.softDelete('kpi_tag', ref, `KPI tag on ${ref}`, () => {
          const kept = tagsRemoved().get(ref);
          /* Tagged again since: the newer tag stays (restoreKpiTag refuses with a reason before getting here). */
          if (!kept || trackedOf(ref)) return;
          tagsRemoved().delete(ref);
          store.tasks.splice(Math.min(kept.index, store.tasks.length), 0, kept.tag);
          log(r, 'Put the KPI tag back as it was.');
          bump(r);
        }, ref);
      }),
    restoreKpiTag: (ref) =>
      store.write(() => {
        const r = rec(ref);
        if (!mayEdit(r)) throw new DataError('forbidden', 'Only the task’s owner or raiser can put the KPI back.');
        if (trackedOf(ref)) throw new DataError('invalid', 'A KPI is tagged on the task again: change it instead.');
        /* Not re-checked against the reader's grants: the figure was theirs to see through this very task. */
        store.restoreItem('kpi_tag', ref);
        return view(r);
      }),
    setGate: (ref, gate, version) =>
      store.write(() => {
        const r = rec(ref);
        if (!mayEdit(r)) throw new DataError('forbidden', 'Only the task’s owner or raiser can set its evidence gate.');
        checkTaskVersion(r, version);
        if (!gate.figure && !gate.evidence && !gate.reviewer) throw new DataError('invalid', 'Choose at least one part, or remove the gate.');
        if (gate.figure && !trackedOf(ref)) throw new DataError('invalid', 'Tag a KPI on the task first, or take the figure out of the gate.');
        if (gate.reviewer && !S.PEOPLE.some((p) => p.id === gate.reviewer)) throw new DataError('invalid', 'Choose who reviews it.');
        const had = !!r.gate;
        const next: EvidenceGate = { figure: gate.figure, evidence: gate.evidence, ...(gate.reviewer ? { reviewer: gate.reviewer } : {}) };
        if (r.gate?.reviewer !== next.reviewer) delete r.accepted;
        r.gate = next;
        const parts = [next.figure ? 'the figure reaches its target' : '', next.evidence ? 'evidence found' : '', next.reviewer ? `${name(next.reviewer)} accepts` : ''].filter(Boolean).join(', ');
        log(r, `${had ? 'Changed' : 'Set'} the evidence gate: ${parts}.`);
        /* The named reviewer must be able to open the task and its tagged figure: they watch it (the tracked-figure exception). */
        const rv = next.reviewer;
        if (rv && rv !== r.owner && rv !== r.raiser && !r.watchers.includes(rv)) {
          r.watchers.push(rv);
          const t = trackedOf(ref);
          if (t && !t.watchers.includes(rv)) t.watchers.push(rv);
          log(r, `${name(rv)} now watches it, as the gate’s reviewer.`);
        }
        bump(r);
        store.audit(had ? 'task.gate_changed' : 'task.gate_set', { type: 'task', id: ref }, { after: next });
        return view(r);
      }),
    removeGate: (ref, version) =>
      store.write(() => {
        const r = rec(ref);
        if (!mayEdit(r)) throw new DataError('forbidden', 'Only the task’s owner or raiser can remove its evidence gate.');
        checkTaskVersion(r, version);
        if (!r.gate) throw new DataError('not_found', 'The task has no evidence gate.');
        const before = r.gate;
        delete r.gate;
        delete r.accepted;
        log(r, 'Removed the evidence gate.');
        bump(r);
        store.audit('task.gate_removed', { type: 'task', id: ref }, { before });
        return view(r);
      }),
    markDone: (ref) =>
      store.write((): MarkDoneResult => {
        const r = rec(ref);
        if (!mayEdit(r)) throw new DataError('forbidden', 'Only the task’s owner or raiser can mark it done.');
        if (isClosed(r.state)) throw new DataError('invalid', 'The task is already closed.');
        const d = description(ref);
        const status = statusOf(r, true);
        const { outcome, state } = markDoneOutcome({ hasGate: !!r.gate, gateAsksEvidence: !!r.gate?.evidence, hasDescription: !!d, gateMet: !!status?.met });
        setState(r, state);
        let kase: Case | undefined;
        if (outcome === 'not_verified') {
          kase = writeCase(r, { verdict: 'cannot_check', summary: 'The task has no description of how we will know it is done, so nothing could be looked for. It closes as not verified.', assertions: [{ verdict: 'cannot_check', text: 'No description of what done looks like' }], artifacts: [] });
          log(r, 'Marked done. Nothing could be checked, so it closed as not verified.');
        } else if (outcome === 'done_unchecked') {
          log(r, 'Marked done. No evidence gate was set, so nothing was checked.');
        } else if (status) {
          kase = writeCase(r, gateCase(r, status));
          log(r, status.met ? 'Marked done. The evidence gate is met.' : `Marked done; held at Awaiting evidence. Missing: ${status.missing.map((p) => p.label).join(', ')}.`);
        }
        bump(r);
        store.audit('task.marked_done', { type: 'task', id: ref }, { after: { outcome } });
        return { task: view(r), outcome, ...(kase ? { case: readerCase(kase) } : {}) };
      }),
    overrideGate: (ref, reason) =>
      store.write(() => {
        const r = rec(ref);
        if (!mayEdit(r)) throw new DataError('forbidden', 'Only the task’s owner or raiser can close it against its gate.');
        if (isClosed(r.state)) throw new DataError('invalid', 'The task is already closed.');
        const why = reason.trim();
        if (!why) throw new DataError('needs_reason');
        const status = statusOf(r);
        const reviewer = reviewerOf(r);
        if (reviewer !== store.me) {
          /* The owner (or anyone but the reviewer) cannot decide their own case: the reason goes to the reviewer, who decides. */
          if (r.overrideRequest) throw new DataError('invalid', `Already asked: ${name(reviewer)} decides.`);
          const at = store.iso();
          r.overrideRequest = { by: store.me, reason: why, at };
          if (r.state !== 'awaiting_evidence') setState(r, 'awaiting_evidence');
          log(r, `Asked ${name(reviewer)} to close it against the evidence gate${status && status.missing.length ? ` (missing: ${status.missing.map((p) => p.label).join(', ')})` : ''}. Reason: “${why}”`);
          const kase = writeCase(r, status ? gateCase(r, status) : { verdict: 'not_yet', summary: 'Asked to close against its evidence gate.', assertions: [], artifacts: [] });
          kase.overrideRequest = { by: store.me, reason: why, at };
          bump(r);
          store.audit('task.override_requested', { type: 'task', id: ref }, { reason: why });
          return view(r);
        }
        delete r.overrideRequest;
        setState(r, 'done_override');
        r.override = { by: store.me, reason: why, at: store.iso() };
        log(r, `Closed against the evidence gate${status && status.missing.length ? ` (missing: ${status.missing.map((p) => p.label).join(', ')})` : ''}. Reason: “${why}”`);
        const kase = writeCase(r, status ? gateCase(r, status) : { verdict: 'not_yet', summary: 'Closed against its evidence gate.', assertions: [], artifacts: [] });
        kase.decision = { what: 'override', by: store.me, reason: why, at: store.iso() };
        store.audit('case.overridden', { type: 'case', id: kase.id }, { reason: why });
        bump(r);
        store.audit('task.gate_overridden', { type: 'task', id: ref }, { reason: why });
        return view(r);
      }),
    acceptAsReviewer: (ref) =>
      store.write(() => {
        const r = rec(ref);
        if (!r.gate?.reviewer || r.gate.reviewer !== store.me) throw new DataError('forbidden', 'Only the gate’s named reviewer accepts the work.');
        if (r.accepted) throw new DataError('invalid', 'You already accepted it.');
        r.accepted = { by: store.me, at: store.iso() };
        log(r, 'Accepted the work as the gate’s reviewer.');
        bump(r);
        store.audit('task.reviewer_accepted', { type: 'task', id: ref });
        return view(r);
      }),
    comment: (ref, input) =>
      store.write(() => {
        const r = rec(ref);
        const text = input.text.trim();
        if (!text && !input.data) throw new DataError('invalid', 'Write a comment or add data.');
        const c: CommentRec = { id: store.nextId('cm'), author: store.me, at: store.iso(), text, version: 1, ...(input.data ? { data: buildEmbed(input.data) } : {}) };
        r.comments.push(c);
        bump(r);
        store.audit('task.commented', { type: 'task_comment', id: c.id }, { after: { task: ref, data: input.data ? { widget: input.data.widget, mode: input.data.mode } : undefined } });
        return commentView(c);
      }),
    editComment: (ref, commentId, text, version) =>
      store.write(() => {
        const r = rec(ref);
        const c = live(r.comments, (x) => x.id === commentId);
        if (c.author !== store.me) throw new DataError('not_owner', 'Only its author can edit a comment.');
        if (c.version !== version) throw new DataError('version_conflict', undefined, { current: commentView(c) });
        if (!text.trim() && !c.data) throw new DataError('invalid', 'A comment needs words or data.');
        c.text = text.trim();
        c.editedAt = store.iso();
        c.version += 1;
        bump(r);
        store.audit('task_comment.edited', { type: 'task_comment', id: commentId });
        return commentView(c);
      }),
    deleteComment: (ref, commentId, version) =>
      store.write(() => {
        const r = rec(ref);
        const c = live(r.comments, (x) => x.id === commentId);
        if (c.author !== store.me) throw new DataError('not_owner', 'Only its author can delete a comment.');
        if (c.version !== version) throw new DataError('version_conflict', undefined, { current: commentView(c) });
        c.deletedAt = store.iso();
        log(r, 'Deleted a comment.');
        bump(r);
        return store.softDelete(
          'task_comment',
          commentId,
          `Comment on ${ref}`,
          () => {
            delete c.deletedAt;
            log(r, 'Restored a comment.');
            bump(r);
          },
          ref,
        );
      }),
    restoreComment: (ref, commentId) =>
      store.write(() => {
        const r = rec(ref);
        store.restoreItem('task_comment', commentId);
        return commentView(live(r.comments, (x) => x.id === commentId));
      }),
    previewData: (spec) => store.read(() => resolveEmbed(buildEmbed(spec))),
  };
}
