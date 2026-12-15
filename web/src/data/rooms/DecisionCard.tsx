import { useRef, useState } from 'react';
import { isDataError } from '../../features/data/errors';
import type { Decision, Kpi } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { Button } from '../common/Button';
import { TextField } from '../common/Field';
import { Tag } from '../common/Tag';
import { useConfirm } from '../common/confirm';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { usePeople } from '../useData';
import { DecisionTaskList } from './DecisionTasks';
import { useRoom } from './roomContext';
import { shortDate, toAnswer } from './rules';

const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
const HIDDEN = 'A decision stating figures outside your data access.';

/** Decisions recorded before the room was reopened and since superseded: kept as the record, read only. */
function RecordedEarlier({ decisions, kpi }: { decisions: Decision[]; kpi?: Kpi }) {
  const { nameOf } = usePeople();
  return (
    <section className="di-hint" aria-label="Decisions recorded earlier">
      <span className="di-small di-muted">Recorded earlier, kept as the record</span>
      <ul className="di-room-dis">
        {decisions.map((d) => (
          <li key={`${d.by}:${d.recordedAt ?? ''}`} className="di-small">
            {d.textHidden ? <AccessLock>{HIDDEN}</AccessLock> : <b>{d.text}</b>} · {nameOf(d.by)}
            {d.recordedAt ? `, recorded ${shortDate(d.recordedAt)}` : ''}
            {d.tasks?.length ? <DecisionTaskList tasks={d.tasks} kpi={kpi} /> : null}
          </li>
        ))}
      </ul>
    </section>
  );
}

/**
 * The proposed decision: its text and evidence, who agreed and who disagreed (with their reasons), who has yet to
 * answer; Agree, Disagree (a reason is needed), and Withdraw for its proposer (Undo restores it as it was). A recorded
 * decision is kept as the record: no one answers or withdraws it.
 */
export function DecisionCard() {
  const { room, me, open, kpi } = useRoom();
  const { rooms } = useRepos();
  const { nameOf, personOf } = usePeople();
  const toast = useToast();
  const confirm = useConfirm();
  const [disagreeing, setDisagreeing] = useState(false);
  const [reason, setReason] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  /* One write at a time, even within the same tick (Enter pressed twice). */
  const inFlight = useRef(false);
  const d = room.decision;
  const earlier = room.recorded?.length ? <RecordedEarlier decisions={room.recorded} kpi={kpi} /> : null;
  if (!d) return earlier;

  const mine = d.by === me;
  const agreed = !!me && d.agreed.includes(me);
  const disagreed = d.disagreed.find((x) => x.who === me);
  const pending = toAnswer(room);
  const p = personOf(d.by);

  const guarded = async (fn: () => Promise<void>) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    try {
      await fn();
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };
  const agree = () =>
    guarded(async () => {
      try {
        await rooms.agree(room.id);
        toast.show('You agreed with the proposed decision');
      } catch (e) {
        toast.error(e);
      }
    });
  const disagree = () =>
    guarded(async () => {
      if (!reason.trim()) return setError('Say why: a disagreement is recorded with its reason.');
      try {
        await rooms.disagree(room.id, reason.trim());
        toast.show('Your disagreement and its reason are recorded');
        setDisagreeing(false);
        setReason('');
        setError(null);
      } catch (e) {
        if (isDataError(e, 'needs_reason')) setError('Say why: a disagreement is recorded with its reason.');
        else toast.error(e);
      }
    });
  const withdraw = async () => {
    const answers = [...(d.agreed.length ? [count(d.agreed.length, 'agreement', 'agreements')] : []), ...(d.disagreed.length ? [count(d.disagreed.length, 'disagreement', 'disagreements')] : [])];
    const ok = await confirm({
      title: 'Withdraw your proposed decision?',
      body: `${d.textHidden ? 'Your decision' : `“${d.text}”`} is taken off the table${answers.length ? `, with its answers so far (${answers.join(' and ')})` : ''}${d.tasks?.length ? `. Its ${count(d.tasks.length, 'task is', 'tasks are')} not raised` : ''}. Undo puts it back as it was.`,
      lost: answers,
      confirmLabel: 'Withdraw',
      danger: true,
    });
    if (!ok) return;
    await guarded(async () => {
      try {
        await rooms.withdraw(room.id);
        toast.show('Decision withdrawn', { undo: () => rooms.restoreDecision(room.id) });
      } catch (e) {
        toast.error(e);
      }
    });
  };

  return (
    <>
      {earlier}
      <article className="di-room-msg di-room-decision" aria-label={d.recordedAt ? 'Recorded decision' : 'Proposed decision'}>
        <span className="di-av" aria-hidden="true">
          {p?.initials ?? '?'}
        </span>
        <div className="di-grow di-stack" style={{ gap: 6 }}>
          <span className="di-small di-muted">
            <b className="di-room-who">{nameOf(d.by)}</b> · {d.recordedAt ? `decision recorded ${shortDate(d.recordedAt)}, kept as the record` : 'proposed a decision'}
          </span>
          <div className="di-hint">
            {d.textHidden ? <AccessLock>{HIDDEN}</AccessLock> : <b className="di-room-dtext">{d.text}</b>}
            <span className="di-small di-muted">Evidence: {d.evidence.map((e) => e.label).join(' · ')}</span>
            <span className="di-small">
              {d.agreed.length ? `${d.agreed.map(nameOf).join(', ')} agreed` : 'No one has agreed yet'}
              {pending.length && !d.recordedAt ? ` · ${pending.map(nameOf).join(', ')} to answer` : ''}
            </span>
            {d.tasks?.length ? <DecisionTaskList tasks={d.tasks} kpi={kpi} /> : null}
            {d.disagreed.length ? (
              <ul className="di-room-dis">
                {d.disagreed.map((x) => (
                  <li key={x.who} className="di-small">
                    <Tag tone="red">Disagreed</Tag> {nameOf(x.who)}: {x.reasonHidden ? <span className="di-muted">a reason stating figures outside your data access</span> : x.reason}
                  </li>
                ))}
              </ul>
            ) : null}
            {open && !d.recordedAt ? (
              disagreeing ? (
                <form
                  className="di-row tight"
                  style={{ alignItems: 'flex-end' }}
                  onSubmit={(e) => {
                    e.preventDefault();
                    void disagree();
                  }}
                >
                  <div className="di-grow" style={{ minWidth: 220 }}>
                    <TextField label="Why do you disagree? It is recorded with the decision" value={reason} onChange={(e) => setReason(e.target.value)} error={error} autoFocus onKeyDown={(e) => e.key === 'Escape' && setDisagreeing(false)} />
                  </div>
                  <Button size="sm" variant="primary" type="submit" disabled={busy}>
                    Record disagreement
                  </Button>
                  <Button size="sm" onClick={() => setDisagreeing(false)}>
                    Cancel
                  </Button>
                </form>
              ) : (
                <div className="di-row center tight">
                  {mine ? (
                    <>
                      <Tag tone="gold">You proposed it</Tag>
                      <Button size="sm" disabled={busy} onClick={() => void withdraw()}>
                        Withdraw
                      </Button>
                    </>
                  ) : (
                    <>
                      {agreed ? <Tag tone="green">You agreed</Tag> : null}
                      {disagreed ? <Tag tone="red">You disagreed</Tag> : null}
                      {!agreed ? (
                        <Button size="sm" variant="primary" disabled={busy} onClick={() => void agree()}>
                          {disagreed ? 'Agree instead' : 'Agree'}
                        </Button>
                      ) : null}
                      {!disagreed ? (
                        <Button size="sm" disabled={busy} onClick={() => setDisagreeing(true)}>
                          {agreed ? 'Disagree instead…' : 'Disagree…'}
                        </Button>
                      ) : null}
                    </>
                  )}
                </div>
              )
            ) : null}
          </div>
        </div>
      </article>
    </>
  );
}
