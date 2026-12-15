import type { BrainTask, EvidenceRepository, MarkDoneResult, TaskComment } from '../evidence.repository';
import { isDataError } from '../errors';
import type { Case, DataAttachment, EvidenceDescription, Playbook, SoftDeleted, TrackedTask } from '../types';
import { DATA_BASE, seg, type DataHttp } from './request';

/**
 * Evidence: cases and claims on the data engine; evidence descriptions, playbooks, tracked tasks and the task page's
 * additions (KPI tag, evidence gate, comments) on Brain (architecture 5.2). Tracked tasks, raising a task from a figure
 * and the task page are Brain routes the table does not list yet: `/brain/data/v1/tracked-tasks`, `/brain/data/v1/tasks/{ref}`.
 * An embedded figure's preview is the data engine's (`/embeds:preview`), cut to the caller's access.
 */
export function createHttpEvidenceRepository(http: DataHttp): EvidenceRepository {
  const c = (id: string) => `${DATA_BASE}/cases/${seg(id)}`;
  const d = (task: string) => `${DATA_BASE}/tasks/${seg(task)}/evidence-description`;
  const p = (id: string) => `${DATA_BASE}/playbooks/${seg(id)}`;
  const t = (ref: string) => `${DATA_BASE}/tasks/${seg(ref)}`;
  const cm = (ref: string, id: string) => `${t(ref)}/comments/${seg(id)}`;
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

    trackedTasks: () => http.all<TrackedTask>(`${DATA_BASE}/tracked-tasks`),
    tasksOnFigure: (kpi, slice) => http.all<TrackedTask>(`${DATA_BASE}/tracked-tasks`, { kpi, slice, open: true }),
    raiseTask: (input) => http.call<TrackedTask>('POST', `${DATA_BASE}/tracked-tasks`, { body: input }),
    watchTask: (task) => http.call<TrackedTask>('POST', `${DATA_BASE}/tracked-tasks/${seg(task)}:watch`),

    tasks: () => http.all<BrainTask>(`${DATA_BASE}/tasks`, { data: true }),
    task: (ref) => http.call<BrainTask>('GET', t(ref)),
    tagKpi: (ref, tag, version) => http.call<BrainTask>('PUT', `${t(ref)}/kpi`, { body: tag, version }),
    untagKpi: (ref, version) => http.call<SoftDeleted>('DELETE', `${t(ref)}/kpi`, { version }),
    restoreKpiTag: (ref) => http.call<BrainTask>('POST', `${t(ref)}/kpi:restore`),
    setGate: (ref, gate, version) => http.call<BrainTask>('PUT', `${t(ref)}/gate`, { body: gate, version }),
    removeGate: (ref, version) => http.call<BrainTask>('DELETE', `${t(ref)}/gate`, { version }),
    markDone: (ref) => http.call<MarkDoneResult>('POST', `${t(ref)}:done`),
    overrideGate: (ref, reason) => http.call<BrainTask>('POST', `${t(ref)}:override`, { body: { reason } }),
    acceptAsReviewer: (ref) => http.call<BrainTask>('POST', `${t(ref)}/gate:accept`),
    comment: (ref, input) => http.call<TaskComment>('POST', `${t(ref)}/comments`, { body: input }),
    editComment: (ref, id, text, version) => http.call<TaskComment>('PATCH', cm(ref, id), { body: { text }, version }),
    deleteComment: (ref, id, version) => http.call<SoftDeleted>('DELETE', cm(ref, id), { version }),
    restoreComment: (ref, id) => http.call<TaskComment>('POST', `${cm(ref, id)}:restore`),
    previewData: (spec) => http.call<DataAttachment>('POST', `${DATA_BASE}/embeds:preview`, { body: spec }),
  };
}
