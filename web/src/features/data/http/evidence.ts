import { DataError, isDataError, isDataErrorCode } from '../errors';
import type { BrainTask, EvidenceRepository } from '../evidence.repository';
import type { Case, EvidenceDescription, EvidenceDescriptionInput, Id, Iso, Playbook, SoftDeleted, TrackedTask } from '../types';
import { DATA_BASE, seg, type DataHttp } from './request';

/** Something Brain holds around a figure that the reader may open. `link` is where it opens in Brain. */
export interface ContextItem {
  kind: 'meeting' | 'mail' | 'whatsapp' | 'task' | 'document';
  id: Id;
  title: string;
  link?: string;
  at?: Iso;
}

/** What is around a figure in Brain. `read` false: Brain did not answer, so nothing is known (which is not "nothing found"). */
export interface FigureContext {
  kpi: Id;
  slice: string;
  from: string;
  to: string;
  items: ContextItem[];
  /** How many more there are that the reader may not open. Only the count is ever sent. */
  hiddenCount: number;
  read: boolean;
  /** Whether a project of Brain is mapped to the figure's place. */
  mapped: boolean;
}

export type PackAbout = { type: 'case' | 'decision' | 'task'; id: Id } | { type: 'figure'; kpi: Id; slice?: string };
export interface EvidencePack {
  id: Id;
  status: 'working' | 'ready' | 'failed';
  detail?: string;
}

/** A first version of "How we will know it is done", for a person to read and save. */
export type DescriptionDraft = EvidenceDescriptionInput & { playbook?: Id };

/** A Brain task as the engine shows it: Brain holds the task, and only its evidence is changed here. */
export interface TaskInBrain extends BrainTask {
  fromBrain: true;
  /** Where the task opens in Brain. */
  url?: string;
  markedDone: boolean;
  may: BrainTask['may'] & { describe: boolean; check: boolean };
}

/** The task when it came from the engine; null for a mock, which holds the whole task itself. */
export function inBrain(task: BrainTask): TaskInBrain | null {
  return 'fromBrain' in task && task.fromBrain ? (task as TaskInBrain) : null;
}

/**
 * What the engine adds to `EvidenceRepository`: the context around a figure, evidence packs, checking a task that was
 * marked done in Brain, and drafting a description from its task. The mocks do not have these, so a screen asks
 * `liveEvidence(repo)` and offers them only when it answers.
 */
export interface EvidenceLive extends EvidenceRepository {
  context(kpi: Id, slice: string): Promise<FigureContext>;
  /** Makes a pack in the background; answers when it can be fetched. */
  pack(about: PackAbout): Promise<EvidencePack>;
  /** Where the PDF is fetched from, with the person's sign-in. */
  packPath(pack: EvidencePack): string;
  /** Checks a task that is marked done in Brain, opening its case or checking the open one again. */
  checkTask(ref: Id): Promise<{ task: Id; case: Id }>;
  draftDescription(ref: Id): Promise<DescriptionDraft>;
}

export function liveEvidence(evidence: EvidenceRepository): EvidenceLive | null {
  return 'checkTask' in evidence ? (evidence as EvidenceLive) : null;
}

/** How long a screen waits for a pack, and how often it looks. Tests make it short. */
export const PACK_WAIT = { every: 700, atMost: 120_000 };

/** Brain holds the task: its status, its comments and its figure are changed there, so no screen offers them here. */
const onlyInBrain = () => Promise.reject(new DataError('invalid', 'This is changed on the task in Brain.'));

/**
 * Evidence on the data engine (engine/app/modules/evidence/router.py). Raising, watching and finding tasks on a figure
 * are the tasks module's routes (`/tracked-tasks`).
 */
export function createHttpEvidenceRepository(http: DataHttp): EvidenceLive {
  const c = (id: string) => `${DATA_BASE}/cases/${seg(id)}`;
  const d = (task: string) => `${DATA_BASE}/tasks/${seg(task)}/evidence-description`;
  const p = (id: string) => `${DATA_BASE}/playbooks/${seg(id)}`;
  const t = (ref: string) => `${DATA_BASE}/tasks/${seg(ref)}`;
  const packs = `${DATA_BASE}/evidence-packs`;
  return {
    cases: (queue = 'review') => http.all<Case>(`${DATA_BASE}/cases`, { queue }),
    getCase: (id) => http.call<Case>('GET', c(id)),
    claim: (input) => http.call<Case>('POST', `${DATA_BASE}/claims`, { body: input }),
    withdrawClaim: (id) => http.call<SoftDeleted>('DELETE', `${DATA_BASE}/claims/${seg(id)}`),
    restoreClaim: (id) => http.call<Case>('POST', `${DATA_BASE}/claims/${seg(id)}:restore`),
    rerun: (id) => http.call<Case>('POST', `${c(id)}:rerun`),
    decide: (id, what, reason) => http.call<Case>('POST', `${c(id)}:decide`, { body: { what, reason } }),

    evidenceDescription: async (task) => {
      try {
        return await http.call<EvidenceDescription>('GET', d(task));
      } catch (e) {
        if (isDataError(e, 'not_found')) return null;
        throw e;
      }
    },
    saveEvidenceDescription: (task, input, version) => http.call<EvidenceDescription>('PUT', d(task), { body: input, version }),
    removeEvidenceDescription: (task, version) => http.call<SoftDeleted>('DELETE', d(task), { version }),
    restoreEvidenceDescription: (task) => http.call<EvidenceDescription>('POST', `${d(task)}:restore`),

    playbooks: (includeRetired = false) => http.all<Playbook>(`${DATA_BASE}/playbooks`, { retired: includeRetired || undefined }),
    createPlaybook: (input) => http.call<Playbook>('POST', `${DATA_BASE}/playbooks`, { body: input }),
    updatePlaybook: (id, patch, version) => http.call<Playbook>('PATCH', p(id), { body: patch, version }),
    retirePlaybook: (id, version) => http.call<Playbook>('POST', `${p(id)}:retire`, { version }),
    restorePlaybook: (id) => http.call<Playbook>('POST', `${p(id)}:restore`),

    trackedTasks: () => http.all<TrackedTask>(`${DATA_BASE}/evidence/tracked`),
    tasksOnFigure: (kpi, slice) => http.all<TrackedTask>(`${DATA_BASE}/tracked-tasks`, { kpi, slice, open: true }),
    raiseTask: (input) => http.call<TrackedTask>('POST', `${DATA_BASE}/tracked-tasks`, { body: input }),
    watchTask: (task) => http.call<TrackedTask>('POST', `${DATA_BASE}/tracked-tasks/${seg(task)}:watch`),

    tasks: () => http.all<BrainTask>(`${DATA_BASE}/tasks`),
    task: (ref) => http.call<BrainTask>('GET', t(ref)),
    checkTask: (ref) => http.call<{ task: Id; case: Id }>('POST', `${t(ref)}:check`),
    overrideGate: async (ref, reason) => {
      await http.call('POST', `${t(ref)}:override`, { body: { reason } });
      return http.call<BrainTask>('GET', t(ref));
    },
    tagKpi: onlyInBrain,
    untagKpi: onlyInBrain,
    restoreKpiTag: onlyInBrain,
    setGate: onlyInBrain,
    removeGate: onlyInBrain,
    markDone: onlyInBrain,
    acceptAsReviewer: onlyInBrain,
    comment: onlyInBrain,
    editComment: onlyInBrain,
    deleteComment: onlyInBrain,
    restoreComment: onlyInBrain,
    previewData: onlyInBrain,

    draftDescription: (ref) => http.call<DescriptionDraft>('GET', `${d(ref)}:draft`),
    context: (kpi, slice) => http.call<FigureContext>('GET', `${DATA_BASE}/evidence/context`, { query: { kpi, slice } }),
    pack: async (about) => {
      let now = await http.call<EvidencePack & { code?: string }>('POST', packs, { body: about });
      const until = Date.now() + PACK_WAIT.atMost;
      while (now.status === 'working') {
        if (Date.now() > until) throw new DataError('data_unavailable', 'The pack is taking longer than usual. Try again in a minute.');
        await new Promise((r) => setTimeout(r, PACK_WAIT.every));
        now = await http.call('GET', `${packs}/${seg(now.id)}`);
      }
      if (now.status === 'failed') throw new DataError(isDataErrorCode(now.code) ? now.code : 'invalid', now.detail ?? 'The pack could not be made. Try again.');
      return now;
    },
    packPath: (pack) => `${packs}/${seg(pack.id)}/download`,
  };
}
