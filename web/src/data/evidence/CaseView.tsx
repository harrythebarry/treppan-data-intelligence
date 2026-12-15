import { RefreshCw } from 'lucide-react';
import { useEffect, useState, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import type { Artifact, CaseDecision } from '../../features/data/types';
import { Button } from '../common/Button';
import { TextField } from '../common/Field';
import { Stale } from '../common/Stale';
import { Tag } from '../common/Tag';
import { useToast } from '../common/toast';
import { useSoftDelete } from '../common/useSoftDelete';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { useDataResource, usePeople } from '../useData';
import { InsideLink } from './InsideLink';
import { CASE_KIND, caseStatus, dayLabel, decisionDone, decisionLabel, decisionStatus, DRAFTED_FROM, GATE_PART, primaryDecision, VERDICT, verdictTag, whenLabel } from './labels';
import { LoadError } from './LoadError';
import { PackButton } from './PackButton';

const ARTIFACT_KIND: Record<Artifact['kind'], string> = { mail: 'Mail', bank: 'Bank', meeting: 'Meeting', figure: 'Figure', document: 'Document', whatsapp: 'WhatsApp', ledger: 'Ledger' };

/** How often a case that is still being checked is read again, and for how long. */
const LOOK = { every: 1_500, atMost: 120_000 };

function Artifacts({ title, items, tone, none = 'None found.', children }: { title: string; items: Artifact[]; tone: 'for' | 'against' | 'found'; none?: string; children?: ReactNode }) {
  return (
    <div className={`di-ev-art ${tone}`}>
      <h3>
        {title} · {items.length}
      </h3>
      {items.length ? (
        <ul className="di-stack" aria-label={title}>
          {items.map((a, i) => (
            <li key={`${a.kind}-${i}`} className="di-row tight" style={{ flexWrap: 'nowrap' }}>
              <Tag>{ARTIFACT_KIND[a.kind]}</Tag>
              <span className="di-grow">
                <InsideLink link={a.link}>{a.title}</InsideLink>
                <span className="di-small di-muted" style={{ display: 'block' }}>
                  {a.where}
                </span>
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <span className="di-small di-muted">{none}</span>
      )}
      {children}
    </div>
  );
}

/**
 * A case: what it is about, the verdict computed by code with its explanation, what was checked, the artifacts for and
 * against (items outside the reader's access counted, not shown), and the reviewer's decision, led by the verdict.
 * A decided case is a record: kept, never deleted. A claim check its author started can be withdrawn before then.
 */
export function CaseView({ id }: { id: string }) {
  const repos = useRepos();
  const toast = useToast();
  const softDelete = useSoftDelete();
  const navigate = useNavigate();
  const { nameOf } = usePeople();
  const { access } = usePersona();
  const kase = useDataResource(`evidence:case:${id}`, () => repos.evidence.getCase(id));
  const summary = useDataResource('home:summary', () => repos.home.summary());
  const c = kase.data;
  const taskRef = c?.task;
  const task = useDataResource(taskRef ? `evidence:task:${taskRef}` : null, () => repos.evidence.task(taskRef ?? ''));
  const desc = useDataResource(taskRef ? `evidence:desc:${taskRef}` : null, () => repos.evidence.evidenceDescription(taskRef ?? ''));
  const [asking, setAsking] = useState<null | 'override' | 'reopen'>(null);
  const [reason, setReason] = useState('');
  const [reasonError, setReasonError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  /* A case being checked is read again until its verdict is in. */
  const checking = c?.state === 'checking';
  const { reload } = kase;
  useEffect(() => {
    if (!checking) return;
    const until = Date.now() + LOOK.atMost;
    const timer = window.setInterval(() => {
      if (Date.now() > until) window.clearInterval(timer);
      else void reload();
    }, LOOK.every);
    return () => window.clearInterval(timer);
  }, [checking, reload]);

  if (kase.error) return <LoadError error={kase.error} onRetry={() => void kase.reload()} what="This case" />;
  if (!c) return <div className="di-skel" style={{ height: 260 }} aria-hidden="true" />;

  const me = access?.person.id;
  /* Only the case's reviewer decides it (architecture section 5): a group-wide role reads it, with the reviewer named. */
  const live = c.state !== undefined;
  const mayDecide = !c.decision && c.reviewer === me;
  /* On the data engine a claim is checked again only by who started it: it reads what they may open. */
  const mayRerun = !c.decision && !checking && (c.claimant === me || (c.reviewer === me && !(live && c.kind === 'claim')) || c.owner === me);
  const latest = summary.data?.load;
  const newerLoad = !!latest && !!c.load && !c.decision && Date.parse(latest.at) > Date.parse(c.load.at);
  const withdrawable = c.kind === 'claim' && c.claimant === me && !c.decision;
  const primary = primaryDecision(c.verdict);
  const supports = c.artifacts.filter((a) => a.side === 'for' && !a.matched);
  const found = c.artifacts.filter((a) => a.matched);
  const against = c.artifacts.filter((a) => a.side === 'against');
  const t = task.data;
  const d = desc.data;

  const decide = async (what: CaseDecision, why?: string) => {
    if ((what === 'override' || what === 'reopen') && !why?.trim()) {
      setReasonError(what === 'override' ? 'Give a reason: accepting against the evidence is recorded.' : 'Say why: the owner is told.');
      return;
    }
    setBusy(true);
    try {
      await repos.evidence.decide(c.id, what, why?.trim());
      toast.show(decisionDone(what, c, !!c.owner && c.owner !== me));
      setAsking(null);
      setReason('');
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };
  const rerun = async () => {
    setBusy(true);
    try {
      const n = await repos.evidence.rerun(c.id);
      toast.show(n.state === 'checking' ? 'Checking again: the verdict appears here when it is in' : `Checked again: ${verdictTag(n).label}`);
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };
  const withdraw = async () => {
    const ok = await softDelete({
      confirm: { title: 'Withdraw this claim check?', body: 'The case leaves the review queue. You can undo this right after, or restore it from Recently deleted for 30 days.', lost: ['Its verdict and what was checked'], confirmLabel: 'Withdraw check' },
      remove: () => repos.evidence.withdrawClaim(c.id),
      restore: () => repos.evidence.restoreClaim(c.id),
      done: 'Claim check withdrawn',
    });
    if (ok) navigate(dataPaths.evidence);
  };

  const banner = checking || c.state === 'failed' ? 'gray' : c.verdict === 'supported' ? 'good' : c.verdict === 'contradicted' ? 'bad' : c.verdict === 'cannot_check' ? 'gray' : 'warn';
  return (
    <>
      <section className="di-card pad di-stack" aria-labelledby="di-case-h">
        <span className="di-small di-muted">
          {CASE_KIND[c.kind]}
          {c.task && !live ? ` · ${c.task}` : ''} · {c.meta} · reviewer {nameOf(c.reviewer)}
          {live ? (c.checked && !checking ? ` · checked ${whenLabel(c.checked)}` : '') : c.version > 1 && !c.decision ? ` · re-checked ${whenLabel(c.updatedAt)}` : ''}
        </span>
        <h1 id="di-case-h">{c.subject}</h1>
        <div className={`di-ev-verdict ${banner}`} role="status">
          <Tag tone={verdictTag(c).tone}>{verdictTag(c).label}</Tag>
          <span className="di-grow">{checking ? 'The verdict appears here when the check ends.' : c.summary}</span>
        </div>
        {c.explanation && !checking ? <p>{c.explanation}</p> : null}
        {c.note ? <p className="di-small di-muted">{c.note}</p> : null}
        {c.overrideRequest && !c.decision ? (
          <div className="di-warn" role="status">
            <span>
              <b>{nameOf(c.overrideRequest.by)} asks to close it against the evidence.</b> Reason: “{c.overrideRequest.reason}” · {whenLabel(c.overrideRequest.at)}.{' '}
              {mayDecide ? 'You decide: accept anyway with a reason, reopen it, or ask for more.' : `${nameOf(c.reviewer)} decides.`}
            </span>
          </div>
        ) : null}
        <div className="di-row center tight">
          <span className="di-small di-muted di-grow">Status: {caseStatus(c)}</span>
          {c.load ? <Stale load={c.load}>{c.decision ? 'checked on this load' : newerLoad ? 'a newer load is in: re-run the check' : 'checked on this load'}</Stale> : null}
          {mayRerun ? (
            <Button size="sm" onClick={() => void rerun()} disabled={busy} icon={<RefreshCw size={13} aria-hidden="true" />}>
              Re-run the check
            </Button>
          ) : null}
          {checking ? null : <PackButton about={{ type: 'case', id: c.id }} />}
          {withdrawable ? (
            <Button size="sm" variant="danger" onClick={() => void withdraw()}>
              Withdraw this check
            </Button>
          ) : null}
        </div>
      </section>

      <div className="di-grid di-g-auto">
        {c.task ? (
          <section className="di-card pad di-stack" aria-label="How we will know it is done">
            <h3>How we will know it is done</h3>
            {task.error ? (
              <LoadError error={task.error} what="The task" />
            ) : !t ? (
              <div className="di-skel" style={{ height: 60 }} aria-hidden="true" />
            ) : (
              <>
                {d ? (
                  <>
                    <span>{d.what}</span>
                    <span className="di-small di-muted">
                      Look in: {d.where.map((w) => w.label).join(' · ')}
                      {d.by ? ` · by ${dayLabel(d.by)}` : ''} · drafted from {DRAFTED_FROM[d.draftedFrom] ?? d.draftedFrom}
                    </span>
                  </>
                ) : (
                  <span className="di-muted">{live ? 'No description is written for this task.' : 'No description: marked done, the task closes as not verified.'}</span>
                )}
                <div className="di-row center tight">
                  <h3 className="di-grow">{live ? 'Evidence gate' : `Evidence gate on ${t.id}`}</h3>
                  <Tag tone={!t.gate ? 'gray' : t.gate.status.met ? 'green' : 'amber'}>{!t.gate ? 'Not set' : t.gate.status.met ? 'Met' : 'Open'}</Tag>
                </div>
                {t.gate ? (
                  <ul className="di-stack" aria-label="Evidence gate parts">
                    {t.gate.status.parts.map((p) => (
                      <li key={p.key} className="di-row tight" style={{ flexWrap: 'nowrap' }}>
                        <Tag tone={GATE_PART[p.state].tone}>{GATE_PART[p.state].label}</Tag>
                        <span>
                          {p.label}
                          <span className="di-small di-muted" style={{ display: 'block' }}>
                            {p.why}
                          </span>
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <span className="di-small di-muted">{live ? 'Nothing says how to check this task.' : 'No gate: the task can close without a check.'}</span>
                )}
                {t.override ? <span className="di-small">Closed against the gate: “{t.override.reason}”</span> : null}
                <Link className="di-small" to={dataPaths.evidenceTask(t.id)}>
                  {live ? 'Open the task' : `Open ${t.id}`}
                </Link>
              </>
            )}
          </section>
        ) : null}
        <section className="di-card pad di-stack" aria-label="What was checked">
          <h3>What was checked</h3>
          <ul className="di-stack">
            {c.assertions.map((a, i) => (
              <li key={i} className="di-row tight" style={{ flexWrap: 'nowrap' }}>
                <Tag tone={VERDICT[a.verdict].tone}>{VERDICT[a.verdict].label}</Tag>
                <span>{a.text}</span>
              </li>
            ))}
          </ul>
        </section>
      </div>

      <section className="di-card di-ev-arts" aria-label="Artifacts">
        <Artifacts title="Supports" items={supports} tone="for" />
        <Artifacts title="Contradicts" items={against} tone="against">
          {c.hiddenCount && !live ? (
            <span className="di-small di-muted">
              {c.hiddenCount} more {c.hiddenCount === 1 ? 'artifact' : 'artifacts'} outside your access.
            </span>
          ) : null}
        </Artifacts>
        {live ? (
          <Artifacts title="Records in Brain" items={found} tone="found" none={c.recordsUnread ? 'Brain did not answer, so its records could not be read. That is not the same as finding none.' : c.hiddenCount ? 'None you can open.' : 'None found.'}>
            {found.length ? <span className="di-note">Found by their words and dates. Nobody has judged what they say: open them to read them.</span> : null}
            {found.length && c.recordsUnread ? <span className="di-note">Brain answered only in part, so there may be more.</span> : null}
            {c.hiddenCount ? <span className="di-small di-muted">{c.hiddenCount} more outside your access.</span> : null}
          </Artifacts>
        ) : null}
      </section>

      {c.decision ? (
        <section className="di-card pad di-stack" aria-label="Decision">
          <h3>Decision</h3>
          <span>
            <b>{live ? decisionStatus(c.decision.what, c) : decisionLabel(c.decision.what, c)}</b> · {nameOf(c.decision.by)} · {whenLabel(c.decision.at)}
          </span>
          {c.decision.reason ? <span className="di-small">Reason: “{c.decision.reason}”</span> : null}
          <span className="di-note">A decided case is a record: it is kept and is never deleted.</span>
        </section>
      ) : checking ? null : mayDecide ? (
        <section className="di-card pad di-stack" aria-label="Decide">
          {asking ? (
            <form
              className="di-stack"
              onSubmit={(e) => {
                e.preventDefault();
                void decide(asking, reason);
              }}
            >
              <TextField
                label={asking === 'override' ? 'Why accept against the evidence? The reason is recorded on the case and the task' : 'Why reopen it? The owner is told'}
                value={reason}
                error={reasonError}
                autoFocus
                placeholder={asking === 'override' ? 'For example: the remaining buyers pay on 5 Dec under signed plans' : 'For example: the receipts are not matched to the escrow lines'}
                onChange={(e) => {
                  setReason(e.target.value);
                  setReasonError(null);
                }}
              />
              <div className="di-row tight">
                <Button type="submit" variant="primary" disabled={busy}>
                  {asking === 'override' ? 'Accept with this reason' : live ? 'Ask with this reason' : 'Reopen with this reason'}
                </Button>
                <Button
                  onClick={() => {
                    setAsking(null);
                    setReasonError(null);
                  }}
                >
                  Cancel
                </Button>
              </div>
            </form>
          ) : (
            <div className="di-row center tight">
              <Button variant="primary" disabled={busy} onClick={() => void decide(primary)}>
                {decisionLabel(primary, c)}
              </Button>
              {primary !== 'more' ? (
                <Button disabled={busy} onClick={() => void decide('more')}>
                  {decisionLabel('more', c)}
                </Button>
              ) : null}
              {c.task ? (
                <Button disabled={busy} onClick={() => setAsking('reopen')}>
                  {decisionLabel('reopen', c)}
                </Button>
              ) : null}
              <span className="di-grow" />
              {c.verdict !== 'supported' ? (
                <Button variant="ghost" disabled={busy} onClick={() => setAsking('override')}>
                  {decisionLabel('override', c)}
                </Button>
              ) : null}
            </div>
          )}
        </section>
      ) : (
        <p className="di-note">{nameOf(c.reviewer)} reviews this case.</p>
      )}
      {c.roadmap ? <p className="di-note">Roadmap: AI employees report their work as cases for their named reviewer. Nothing they do closes without that person.</p> : null}
    </>
  );
}
