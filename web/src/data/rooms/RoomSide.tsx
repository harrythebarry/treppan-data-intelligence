import { UserPlus, X } from 'lucide-react';
import { useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { describeError, isDataError } from '../../features/data/errors';
import type { AskAnswer, TaskState } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { DataUnavailable } from '../common/DataUnavailable';
import { Button } from '../common/Button';
import { TextField } from '../common/Field';
import { Tag } from '../common/Tag';
import { useToast } from '../common/toast';
import { useSoftDelete } from '../common/useSoftDelete';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { AnswerCard } from '../sheets/AnswerCard';
import { useSheets } from '../sheets/useSheets';
import { useDataResource, usePeople } from '../useData';
import { InviteSheet } from './InviteSheet';
import { MeetingSection } from './MeetingSection';
import { useRoom } from './roomContext';
import { dueLabel, OUTCOME_LABEL } from './rules';

const TASK_STATE: Partial<Record<TaskState, { label: string; tone: 'gray' | 'blue' | 'amber' | 'green' | 'red' }>> = {
  open: { label: 'Open', tone: 'gray' },
  in_progress: { label: 'In progress', tone: 'blue' },
  awaiting_evidence: { label: 'Awaiting evidence', tone: 'amber' },
  verified: { label: 'Verified', tone: 'green' },
  not_verified: { label: 'Not verified', tone: 'red' },
  done: { label: 'Done', tone: 'green' },
  done_override: { label: 'Done against the gate', tone: 'amber' },
};
const taskState = (s: TaskState) => TASK_STATE[s] ?? { label: s.replace(/_/g, ' '), tone: 'gray' as const };

/** Ask the data privately; only the asker sees the answer until they post it to the room. */
function AskPrivately() {
  const { room, open } = useRoom();
  const { ask, rooms } = useRepos();
  const toast = useToast();
  const [q, setQ] = useState('');
  const [answer, setAnswer] = useState<AskAnswer | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  /* One request at a time, even within the same tick (a double Enter or click). */
  const inFlight = useRef(false);

  const go = async () => {
    if (!q.trim() || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError(null);
    try {
      setAnswer(await ask.ask(q, { room: room.id }));
    } catch (e) {
      setAnswer(null);
      setError(e);
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };
  const post = async () => {
    if (!answer || inFlight.current) return;
    const { question: _q, kpi, id, ...card } = answer;
    inFlight.current = true;
    setBusy(true);
    try {
      /* The data engine posts the reader's own answer by its id; a card's content is never taken from the browser. */
      await rooms.post(room.id, id ? { answer: id, evidence: [] } : { card, evidence: kpi ? [{ kind: 'figure', ref: kpi, label: answer.title }] : [] });
      toast.show('Answer card posted to the room');
      setAnswer(null);
      setQ('');
    } catch (e) {
      toast.error(e);
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };

  return (
    <section className="di-stack" aria-labelledby="room-ask-h">
      <h2 id="room-ask-h">Ask, privately</h2>
      <span className="di-note">Only you see this until you post it.</span>
      <form
        className="di-stack"
        onSubmit={(e) => {
          e.preventDefault();
          void go();
        }}
      >
        <TextField label="Ask the data" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Which overdue buyers came through one broker?" />
        <Button size="sm" type="submit" disabled={busy || !q.trim()} style={{ alignSelf: 'flex-start' }}>
          {busy && !answer ? 'Asking…' : 'Ask'}
        </Button>
      </form>
      <div aria-live="polite" className="di-stack">
        {error ? isDataError(error, 'out_of_scope') ? <AccessLock>{describeError(error)}</AccessLock> : <p className="di-alert">{describeError(error)}</p> : null}
        {answer ? (
          <>
            <AnswerCard card={answer} />
            <div className="di-row tight">
              {open ? (
                <Button size="sm" variant="primary" disabled={busy} onClick={() => void post()}>
                  Post to the room
                </Button>
              ) : null}
              <Button size="sm" variant="ghost" onClick={() => setAnswer(null)}>
                Discard
              </Button>
            </div>
          </>
        ) : null}
      </div>
    </section>
  );
}

function Members() {
  const { room, isOwner, open } = useRoom();
  const { rooms } = useRepos();
  const { nameOf, personOf } = usePeople();
  const softDelete = useSoftDelete();
  const [inviting, setInviting] = useState(false);

  const remove = (person: string) =>
    softDelete({
      confirm: { title: `Remove ${nameOf(person)} from the room?`, body: `${nameOf(person)} stops seeing “${room.title}” and is no longer told of new messages. What they posted stays in the thread.`, confirmLabel: 'Remove' },
      remove: () => rooms.removeMember(room.id, person),
      /* Undo puts them back as they were, with the same role in the same place, if their access still covers the room. */
      restore: () => rooms.restoreMember(room.id, person),
      done: `${nameOf(person)} removed from the room`,
    });

  return (
    <section className="di-stack di-room-sec" aria-labelledby="room-members-h">
      <div className="di-row center between">
        <h2 id="room-members-h">Members · {room.members.length}</h2>
        {open ? (
          <Button size="sm" variant="ghost" icon={<UserPlus size={14} aria-hidden="true" />} onClick={() => setInviting(true)}>
            Invite
          </Button>
        ) : null}
      </div>
      <ul className="di-stack" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
        {room.members.map((m) => (
          <li key={m.person} className="di-row center" style={{ gap: 10, flexWrap: 'nowrap' }}>
            <span className="di-av" aria-hidden="true">
              {personOf(m.person)?.initials ?? '?'}
            </span>
            <span className="di-grow">
              <span>{nameOf(m.person)}</span> {m.person === room.owner ? <Tag tone="gold">Owner</Tag> : null}
              <span className="di-small di-muted" style={{ display: 'block' }}>
                {m.role}
              </span>
            </span>
            {isOwner && open && m.person !== room.owner ? (
              <button type="button" className="di-wbtn" aria-label={`Remove ${nameOf(m.person)} from the room`} title="Remove from the room" onClick={() => void remove(m.person)}>
                <X size={14} aria-hidden="true" />
              </button>
            ) : null}
          </li>
        ))}
      </ul>
      {inviting ? <InviteSheet room={room} onClose={() => setInviting(false)} /> : null}
    </section>
  );
}

function Outcome() {
  const { room, open, widget, kpi, widgetsLoaded } = useRoom();
  const { rooms } = useRepos();
  const { sees, can } = usePersona();
  const sheets = useSheets();
  const { nameOf } = usePeople();
  const tasks = useDataResource(`room:${room.id}:tasks`, () => rooms.tasks(room.id));
  const d = room.decision;
  const covered = !!kpi && sees(kpi, room.slice);
  const canRaise = open && !!widget && covered;
  /* Nothing while the catalogue is still loading: "needs access" would not be true yet. */
  const whyNot = !kpi || canRaise ? undefined : covered ? (widgetsLoaded ? 'No widget shows the room’s figure yet' : undefined) : 'Raising a task needs access to the room’s figure';
  const status = room.outcome ? `Closed: ${OUTCOME_LABEL[room.outcome]}` : d?.recordedAt ? 'Decision recorded' : d ? 'Decision proposed' : 'No decision yet';

  return (
    <section className="di-stack di-room-sec" aria-labelledby="room-outcome-h">
      <h2 id="room-outcome-h">Outcome</h2>
      <span className="di-small di-muted">
        {status} · {room.tasks.length} {room.tasks.length === 1 ? 'task' : 'tasks'}
      </span>
      {tasks.error ? <DataUnavailable onRetry={() => void tasks.reload()} /> : null}
      {tasks.data?.length ? (
        <ul className="di-stack" style={{ listStyle: 'none', padding: 0, margin: 0, gap: 6 }}>
          {tasks.data.map((t) => (
            <li key={t.id} className="di-row center tight" style={{ flexWrap: 'nowrap' }}>
              {/* A short number people say out loud; an engine id says nothing to them. */}
              {t.id.length <= 8 ? <span className="di-small di-muted" style={{ whiteSpace: 'nowrap' }}>{t.id}</span> : null}
              <span className="di-grow di-small">
                {t.title}
                <span className="di-muted" style={{ display: 'block' }}>
                  {nameOf(t.owner)} · due {dueLabel(t.due)}
                </span>
              </span>
              <Tag tone={taskState(t.state).tone}>{taskState(t.state).label}</Tag>
            </li>
          ))}
        </ul>
      ) : null}
      {open ? (
        <Button size="sm" disabled={!canRaise} title={whyNot} onClick={() => widget && sheets.open({ type: 'raiseTask', widget: widget.id, slice: room.slice, room: room.id })}>
          Raise a task from this room
        </Button>
      ) : null}
      {whyNot && open ? <span className="di-note">{whyNot}.</span> : null}
      {can('evidence') && tasks.data?.length ? <Link to={dataPaths.tracked}>Tracked tasks</Link> : null}
    </section>
  );
}

/** The room's right pane: Ask privately, members, and the outcome (decision state and tasks raised). */
export function RoomSide() {
  return (
    <aside className="di-side di-room-aside" aria-label="Room details">
      <div className="di-room-side">
        <AskPrivately />
        <Members />
        <MeetingSection />
        <Outcome />
      </div>
    </aside>
  );
}
