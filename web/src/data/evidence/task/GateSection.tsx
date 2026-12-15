import { ShieldCheck } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { isClosed } from '../../../features/data/evidence.gate';
import type { BrainTask } from '../../../features/data/evidence.repository';
import { inBrain, liveEvidence } from '../../../features/data/http/evidence';
import type { Case, EvidenceDescription } from '../../../features/data/types';
import { Button } from '../../common/Button';
import { TextField } from '../../common/Field';
import { Tag } from '../../common/Tag';
import { useToast } from '../../common/toast';
import { useSoftDelete } from '../../common/useSoftDelete';
import { useRepos } from '../../context';
import { dataPaths } from '../../paths';
import { usePersona } from '../../persona/usePersona';
import { usePeople } from '../../useData';
import { caseStatus, dayLabel, DRAFTED_FROM, GATE_PART, TASK_STATE, VERDICT, whenLabel } from '../labels';

const OUTCOME = {
  done: (ref: string) => `${ref} done · the evidence gate is met`,
  awaiting_evidence: () => 'Checked: not met yet · the task waits for its evidence',
  not_verified: (ref: string) => `${ref} closed as not verified · nothing could be checked`,
  done_unchecked: (ref: string) => `${ref} done · no evidence gate was set, so nothing was checked`,
};

/**
 * The evidence gate on the task page: each part with its live state, "How we will know it is done" (edit, remove,
 * earlier versions), and closing: Mark done checks the gate (met → done; not met → awaiting evidence with what is
 * missing); the owner or raiser can close against it with a reason; the named reviewer accepts.
 */
export function GateSection({ task, description, kase, onEditGate, onEditDescription }: { task: BrainTask; description: EvidenceDescription | null; kase?: Case; onEditGate: () => void; onEditDescription: () => void }) {
  const { evidence } = useRepos();
  const toast = useToast();
  const softDelete = useSoftDelete();
  const { nameOf } = usePeople();
  const { access, mayUse } = usePersona();
  const [overriding, setOverriding] = useState(false);
  const [reason, setReason] = useState('');
  const [reasonError, setReasonError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const g = task.gate;
  const live = inBrain(task);
  const may = task.may.edit;
  const mayDescribe = live ? live.may.describe : may;
  const closed = isClosed(task.state);
  /* A task marked done whose figure reached its target is verified before its reviewer decides; they can still say otherwise. */
  const passed = !!g?.status.met || task.state === 'verified';
  const accepted = !!task.accepted || g?.status.parts.find((p) => p.key === 'reviewer')?.state === 'met';
  const blocked = task.state === 'awaiting_evidence' && !!g && !g.status.met;
  const me = access?.person.id;
  const mayAccept = !live && !!g?.definition.reviewer && g.definition.reviewer === me && !task.accepted && !closed;
  /* Only the case's reviewer closes against the gate; anyone else asks them, with the reason. */
  const isReviewer = task.reviewer === me;
  const requested = !!task.overrideRequest && !closed;
  /* In Brain the reviewer decides on the case; its owner or raiser may ask them, once, while the case is open. */
  const mayAsk = !!live?.markedDone && live.may.check && !isReviewer && !requested && task.state === 'awaiting_evidence' && (me === task.owner || me === task.raiser) && (!kase || !kase.decision);

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };
  const markDone = () =>
    run(async () => {
      const r = await evidence.markDone(task.id);
      toast.show(OUTCOME[r.outcome](task.id), r.case && mayUse('evidence') ? { link: { label: 'Open the case', to: dataPaths.evidenceCase(r.case.id) } } : undefined);
    });
  const check = () =>
    run(async () => {
      const r = await liveEvidence(evidence)?.checkTask(task.id);
      toast.show('Checked: its case shows the verdict', r && mayUse('evidence') ? { link: { label: 'Open the case', to: dataPaths.evidenceCase(r.case) } } : undefined);
    });
  const accept = () =>
    run(async () => {
      await evidence.acceptAsReviewer(task.id);
      toast.show('Accepted. The reviewer part of the gate is met');
    });
  const override = () =>
    run(async () => {
      if (!reason.trim()) {
        setReasonError('Give a reason: closing against the gate is recorded.');
        return;
      }
      const t = await evidence.overrideGate(task.id, reason.trim());
      toast.show(isClosed(t.state) ? 'Closed with your reason, recorded in the activity and on the case' : `Asked ${nameOf(task.reviewer)} to close it with your reason: the task closes when they decide`);
      setOverriding(false);
      setReason('');
    });
  const removeDescription = (d: EvidenceDescription) =>
    softDelete({
      confirm: {
        title: 'Remove how we will know it is done?',
        body: `${live ? (task.kpi ? 'When the task is marked done, only its figure is then checked.' : 'When the task is marked done, there is then nothing to check it by.') : `${task.id} then has no description, so when it is marked done it closes as not verified.`} You can undo this right after; a Data admin can restore it from Recently deleted for 30 days.`,
        lost: ['What to look for, where, by when and who can confirm'],
        confirmLabel: 'Remove description',
      },
      remove: () => evidence.removeEvidenceDescription(task.id, d.version),
      restore: () => evidence.restoreEvidenceDescription(task.id),
      done: 'Description removed',
    });

  return (
    <div className="di-stack">
      <div className="di-row center tight">
        <Tag tone={!g ? 'gray' : passed ? 'green' : 'amber'}>{!g ? 'Not set' : passed ? 'Met' : 'Open'}</Tag>
        <span className="di-grow" />
        {may && !closed ? (
          <Button size="sm" variant="ghost" icon={<ShieldCheck size={14} aria-hidden="true" />} onClick={onEditGate}>
            {g ? 'Edit gate' : 'Define the gate'}
          </Button>
        ) : null}
      </div>
      {g ? (
        <ol className="di-gate" aria-label="Evidence gate parts">
          {g.status.parts.map((p, i) => (
            <li key={p.key} className="di-gp" data-state={p.state}>
              <span className={`di-gp-i ${p.state}`} aria-hidden="true">
                {i + 1}
              </span>
              <span className="di-grow">
                <b>{p.label}</b>
                <span className="di-gp-w">{p.why}</span>
              </span>
              <Tag tone={GATE_PART[p.state].tone}>{GATE_PART[p.state].label}</Tag>
            </li>
          ))}
        </ol>
      ) : (
        <div className="di-dp-none">{live ? 'Nothing says how to check this task yet.' : <>No evidence gate. {description ? 'Marking done closes the task without a check.' : 'With no description either, marking done closes it as not verified.'}</>}</div>
      )}

      <div className="di-ev-desc">
        <div className="di-row center tight">
          <span className="di-ev-l">How we will know it is done</span>
          <span className="di-grow" />
          {mayDescribe && description ? (
            <>
              <Button size="sm" onClick={onEditDescription}>
                Edit
              </Button>
              <Button size="sm" variant="danger" onClick={() => void removeDescription(description)}>
                Remove
              </Button>
            </>
          ) : null}
        </div>
        {description ? (
          <>
            <span className="di-ev-w">{description.what}</span>
            <span className="di-small di-muted">
              Where to look: {description.where.map((w) => w.label).join(' · ')}
              {description.by ? ` · by ${dayLabel(description.by)}` : ''}
              {description.confirm ? ` · who can confirm: ${nameOf(description.confirm)}` : ''} · drafted from {DRAFTED_FROM[description.draftedFrom] ?? description.draftedFrom}
              {task.descriptionHistory.length ? ' · edited, earlier version kept' : ''}
            </span>
            {task.descriptionHistory.length ? (
              <details className="di-small">
                <summary>Earlier versions · {task.descriptionHistory.length}</summary>
                <ul className="di-stack" style={{ paddingTop: 6 }}>
                  {task.descriptionHistory.map((h, i) => (
                    <li key={i}>
                      <span className="di-muted">
                        Written by {nameOf(h.by)}, replaced {whenLabel(h.at)}:
                      </span>{' '}
                      {h.what}
                      {h.where?.length || h.until || h.confirm ? (
                        <span className="di-muted" style={{ display: 'block' }}>
                          {[h.where?.length ? `Where to look: ${h.where.map((w) => w.label).join(' · ')}` : '', h.until ? `by ${dayLabel(h.until)}` : '', h.confirm ? `who can confirm: ${nameOf(h.confirm)}` : ''].filter(Boolean).join(' · ')}
                        </span>
                      ) : null}
                    </li>
                  ))}
                </ul>
              </details>
            ) : null}
          </>
        ) : (
          <>
            <span className="di-ev-w">{!live ? 'No description: the task will close as not verified' : task.kpi ? 'No description: only its figure is checked' : 'No description: when the task is marked done, there is nothing to check it by'}</span>
            {mayDescribe ? (
              <Button size="sm" variant="primary" onClick={onEditDescription} style={{ alignSelf: 'flex-start' }}>
                Add a description
              </Button>
            ) : null}
          </>
        )}
      </div>

      {closed ? (
        <div className="di-gdone" role="status">
          <Tag tone={TASK_STATE[task.state].tone}>{TASK_STATE[task.state].label}</Tag>
          <span>{task.override ? `Closed against the gate by ${nameOf(task.override.by)}: “${task.override.reason}”` : task.state === 'not_verified' ? (live && !live.markedDone ? 'Cancelled in Brain.' : 'Nothing could be checked.') : task.state === 'verified' ? (accepted ? 'Accepted on the evidence.' : 'Its figure reached the target after the task was raised.') : 'Closed.'}</span>
        </div>
      ) : overriding ? (
        <form
          className="di-gover di-stack"
          onSubmit={(e) => {
            e.preventDefault();
            void override();
          }}
        >
          <TextField
            label={isReviewer ? 'Why close it against the gate? The reason goes in the activity and on the case' : `Why close it against the gate? ${nameOf(task.reviewer)} reviews the reason and decides`}
            value={reason}
            error={reasonError}
            autoFocus
            placeholder="For example: the remaining buyers pay on 5 Dec under signed plans"
            onChange={(e) => {
              setReason(e.target.value);
              setReasonError(null);
            }}
          />
          <div className="di-row tight">
            <Button type="submit" size="sm" variant="primary" disabled={busy}>
              {isReviewer ? 'Close with this reason' : `Ask ${nameOf(task.reviewer)} to close it`}
            </Button>
            <Button size="sm" onClick={() => setOverriding(false)}>
              Cancel
            </Button>
          </div>
        </form>
      ) : (
        <>
          {blocked && g ? (
            <div className="di-warn" role="status">
              <span>
                <b>Awaiting evidence.</b> Still missing: {g.status.missing.map((p) => p.label).join(' · ')}
              </span>
            </div>
          ) : null}
          {requested && task.overrideRequest ? (
            <div className="di-warn" role="status">
              <span>
                <b>{nameOf(task.overrideRequest.by)} asked to close it against the gate:</b> “{task.overrideRequest.reason}”.{' '}
                {isReviewer ? 'You decide on the case: accept anyway, reopen it, or ask for more.' : `Waiting for ${nameOf(task.reviewer)} to decide.`}
              </span>
            </div>
          ) : null}
          <div className="di-row center tight">
            {mayAccept ? (
              <Button size="sm" onClick={() => void accept()} disabled={busy}>
                Accept as reviewer
              </Button>
            ) : null}
            {may ? (
              <Button size="sm" variant="primary" onClick={() => void markDone()} disabled={busy}>
                Mark done
              </Button>
            ) : null}
            {live?.may.check ? (
              <Button size="sm" variant="primary" onClick={() => void check()} disabled={busy}>
                Check it now
              </Button>
            ) : null}
            {(live ? mayAsk : blocked && may && (isReviewer || !requested)) ? (
              <Button size="sm" variant="ghost" onClick={() => setOverriding(true)}>
                {isReviewer ? 'Override with a reason…' : 'Ask to close it anyway…'}
              </Button>
            ) : null}
            <span className="di-note">{live ? (live.markedDone ? 'It is marked done in Brain.' : 'Mark it done in Brain: its evidence is then checked here.') : g ? 'Mark done checks the gate.' : 'No gate is checked.'}</span>
          </div>
        </>
      )}

      {kase ? (
        <div className="di-row center tight di-gcase">
          <span className="di-small di-muted">Case</span>
          <Tag tone={VERDICT[kase.verdict].tone}>{VERDICT[kase.verdict].label}</Tag>
          <span className="di-small di-muted di-grow">{caseStatus(kase)}</span>
          {mayUse('evidence') ? (
            <Link className="di-small" to={dataPaths.evidenceCase(kase.id)}>
              Open the case
            </Link>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
