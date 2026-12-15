import { useState } from 'react';
import { describeError, isDataError } from '../../features/data/errors';
import { extendedRooms, type RoomsExtended } from '../../features/data/http/rooms';
import type { Room } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { Button } from '../common/Button';
import { DataUnavailable } from '../common/DataUnavailable';
import { SelectField, TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { Stale } from '../common/Stale';
import { Tag } from '../common/Tag';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { AnswerCard } from '../sheets/AnswerCard';
import { useDataResource, usePeople } from '../useData';
import { deltaOf, fmt, known } from '../widgets/format';
import { DataCard } from './DataCard';
import { DecisionTaskList } from './DecisionTasks';
import { useRoom } from './roomContext';
import { dateTime, figureNote, figureTitle, localInput, PREREAD_HOURS, preReadAt, repeatLabel } from './rules';

const REPEATS = [
  { value: '', label: 'Does not repeat' },
  { value: '1', label: 'Every day' },
  { value: '7', label: 'Every week' },
  { value: '14', label: 'Every two weeks' },
  { value: '28', label: 'Every four weeks' },
];

/** Put the room on a meeting series of the owner's, with the time it next meets. Brain names the series, not its next time. */
function MeetingSheet({ room, rooms, onClose, onConflict }: { room: Room; rooms: RoomsExtended; onClose: () => void; onConflict: () => void }) {
  const toast = useToast();
  const series = useDataResource('room-series', () => rooms.meetingSeries(), { maxAge: 60_000 });
  const held = room.meeting;
  const [pick, setPick] = useState(held?.series ?? '');
  const [at, setAt] = useState(() => (held ? localInput(held.meetsAt) : ''));
  const [every, setEvery] = useState(held?.everyDays ? String(held.everyDays) : held ? '' : '7');
  const [errors, setErrors] = useState<{ series?: string; at?: string }>({});
  const [busy, setBusy] = useState(false);
  const options = (series.data ?? []).map((s) => ({ value: s.id, label: s.name }));
  const chosen = options.some((o) => o.value === pick) ? pick : (options[0]?.value ?? '');
  const repeats = every && !REPEATS.some((o) => o.value === every) ? [...REPEATS, { value: every, label: `Every ${every} days` }] : REPEATS;

  const fail = (e: unknown) => {
    if (isDataError(e, 'invalid')) setErrors({ at: describeError(e) });
    else toast.error(e);
    if (isDataError(e, 'version_conflict')) onConflict();
  };
  const save = async () => {
    const when = at ? new Date(at) : null;
    const errs = { ...(chosen ? {} : { series: 'Choose a meeting.' }), ...(!when || Number.isNaN(when.getTime()) ? { at: 'Say when it next meets.' } : when.getTime() <= Date.now() ? { at: 'Choose a time that has not passed.' } : {}) };
    setErrors(errs);
    if (errs.series || errs.at || !when) return;
    setBusy(true);
    try {
      await rooms.setMeeting(room.id, { series: chosen, meetsAt: when.toISOString(), ...(every ? { everyDays: Number(every) } : {}) }, room.version);
      toast.show(`The room is on ${options.find((o) => o.value === chosen)?.label ?? 'the meeting'}`);
      onClose();
    } catch (e) {
      fail(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Hold the room on a meeting"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={busy || !options.length} onClick={() => void save()}>
            Save
          </Button>
        </>
      }
    >
      <p className="di-muted">Two hours before it meets, a pre-read is cut for the members: the figure on the load of that moment, the latest messages and the decision on the table. They are told in their notifications.</p>
      {series.error ? (
        <div className="di-alert">{describeError(series.error)}</div>
      ) : series.data && !options.length ? (
        <p className="di-note">You are in no meeting series in Brain, so there is none to choose.</p>
      ) : (
        <>
          <SelectField label="Meeting series" value={chosen} onChange={(e) => setPick(e.target.value)} options={options.length ? options : [{ value: '', label: 'Loading your meetings…' }]} error={errors.series} />
          <div className="di-grid di-g-2">
            <TextField label="Next meets" type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} error={errors.at} />
            <SelectField label="Repeats" value={every} onChange={(e) => setEvery(e.target.value)} options={repeats} />
          </div>
          <p className="di-note">The time is yours to keep right: Brain names the series, not when it next meets.</p>
        </>
      )}
    </Sheet>
  );
}

/** The newest pre-read, drawn on the load it was cut on and cut to the reader's own access. */
function PreReadSheet({ room, rooms, onClose }: { room: Room; rooms: RoomsExtended; onClose: () => void }) {
  const { kpi } = useRoom();
  const { nameOf } = usePeople();
  const r = useDataResource(`room:${room.id}:pre-read`, () => rooms.preRead(room.id));
  const p = r.data;
  const unit = p?.figure.unit ?? kpi?.unit ?? 'count';
  const d = p && kpi ? deltaOf(p.figure, unit, kpi.up) : null;
  return (
    <Sheet open onOpenChange={(o) => !o && onClose()} title="Pre-read" footer={<Button onClick={onClose}>Close</Button>}>
      {isDataError(r.error, 'not_found') ? (
        <p className="di-note">No pre-read has been cut yet.</p>
      ) : r.error && !p ? (
        isDataError(r.error, 'out_of_scope') || isDataError(r.error, 'forbidden') ? (
          <AccessLock>{describeError(r.error)}</AccessLock>
        ) : (
          <DataUnavailable onRetry={() => void r.reload()} />
        )
      ) : !p ? (
        <div className="di-skel" style={{ height: 120 }} aria-hidden="true" />
      ) : (
        <>
          <p className="di-muted">
            For the meeting on {dateTime(p.meetsAt)}, cut on {dateTime(p.cutAt)}. What happened since is in the room.
          </p>
          <section className="di-card pad di-stack" aria-label="The figure">
            <span className="di-small di-muted">{kpi ? figureTitle(kpi.label, room.slice) : 'The room’s figure'}</span>
            <span className="di-row center tight">
              <span className="di-kv di-num">{known(p.figure.value) ? fmt(p.figure.value, unit) : 'No figure on this load'}</span>
              {d && known(p.figure.value) && known(p.figure.prev) ? (
                <span className={`di-kd ${d.good ? 'di-up' : 'di-down'}`}>
                  <span aria-hidden="true">{d.rising ? '▲' : '▼'} </span>
                  <span className="di-sr">{d.rising ? 'Up' : 'Down'} </span>
                  {d.text}
                </span>
              ) : null}
              <span className="di-small di-muted">{figureNote(p.figure, unit, '')}</span>
            </span>
            <span>
              <Stale load={p.load} />
            </span>
          </section>
          <section className="di-stack" aria-label="The decision on the table">
            <h3>Decision on the table</h3>
            {p.decision ? (
              <>
                {p.decision.textHidden ? <AccessLock>A decision stating figures outside your data access.</AccessLock> : <b>{p.decision.text}</b>}
                <span className="di-small di-muted">Proposed by {nameOf(p.decision.by)}</span>
                {p.decision.tasks?.length ? <DecisionTaskList tasks={p.decision.tasks} kpi={kpi} /> : null}
              </>
            ) : (
              <span className="di-small di-muted">None was proposed.</span>
            )}
          </section>
          <section className="di-stack" aria-label="Latest messages">
            <h3>Latest messages</h3>
            {p.messages.length ? (
              <ol className="di-room-msgs">
                {p.messages.map((m) => (
                  <li key={m.id} className="di-stack" style={{ gap: 4 }}>
                    <span className="di-small di-muted">
                      <b className="di-room-who">{nameOf(m.author)}</b> · {dateTime(m.at)}
                    </span>
                    {m.text ? <p className="di-room-text">{m.text}</p> : null}
                    {m.textHidden ? <AccessLock>A message stating figures outside your data access.</AccessLock> : null}
                    {m.card ? <AnswerCard card={m.card} /> : null}
                    {m.cardHidden ? <AccessLock>An answer card was posted here, on figures your role does not include.</AccessLock> : null}
                    {m.data ? <DataCard data={m.data} /> : null}
                  </li>
                ))}
              </ol>
            ) : (
              <span className="di-small di-muted">Nothing new since the pre-read before.</span>
            )}
          </section>
        </>
      )}
    </Sheet>
  );
}

/** The meeting the room is held on, and its pre-read. Only where the engine serves them (not in the mocks). */
export function MeetingSection() {
  const { room, isOwner, open, reload } = useRoom();
  const repos = useRepos();
  const toast = useToast();
  const rooms = extendedRooms(repos.rooms);
  const [sheet, setSheet] = useState<'meeting' | 'preread' | null>(null);
  const [busy, setBusy] = useState(false);
  if (!rooms) return null;
  const m = room.meeting;
  const cutFor = room.preReadFor;
  if (!m && !cutFor && !(isOwner && open)) return null;
  const ready = !!m && !!cutFor && Date.parse(cutFor) === Date.parse(m.meetsAt);
  const read = (
    <Button size="sm" onClick={() => setSheet('preread')}>
      {ready || !open ? 'Read the pre-read' : 'Read the last pre-read'}
    </Button>
  );

  const drop = async () => {
    setBusy(true);
    try {
      const was = room.meeting;
      const now = await rooms.dropMeeting(room.id, room.version);
      toast.show('The room is off its meeting', was ? { undo: () => rooms.setMeeting(room.id, { series: was.series, meetsAt: was.meetsAt, ...(was.everyDays ? { everyDays: was.everyDays } : {}) }, now.version) } : {});
    } catch (e) {
      toast.error(e);
      if (isDataError(e, 'version_conflict')) reload();
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="di-stack di-room-sec" aria-labelledby="room-meeting-h">
      <h2 id="room-meeting-h">Meeting</h2>
      {m && open ? (
        <>
          <span>
            {m.name}
            <span className="di-small di-muted di-room-sub">
              Next {dateTime(m.meetsAt)}
              {m.everyDays ? ` · ${repeatLabel(m.everyDays)}` : ''}
            </span>
          </span>
          {ready ? <Tag tone="green">Pre-read cut</Tag> : <span className="di-note">The pre-read is cut {PREREAD_HOURS} hours before, on {dateTime(preReadAt(m.meetsAt).toISOString())}.</span>}
          <div className="di-row tight">
            {cutFor ? read : null}
            {isOwner && open ? (
              <>
                <Button size="sm" variant="ghost" onClick={() => setSheet('meeting')}>
                  Change
                </Button>
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => void drop()}>
                  Take off
                </Button>
              </>
            ) : null}
          </div>
        </>
      ) : !open || !isOwner ? (
        <>
          <span className="di-small di-muted">{m ? `The room was on ${m.name}.` : `Its last pre-read was for the meeting on ${dateTime(cutFor ?? '')}.`}</span>
          {cutFor ? <div className="di-row tight">{read}</div> : null}
        </>
      ) : (
        <>
          {cutFor ? <div className="di-row tight">{read}</div> : null}
          <span className="di-small di-muted">On no meeting. Members get a pre-read two hours before a meeting it is held on.</span>
          <Button size="sm" style={{ alignSelf: 'flex-start' }} onClick={() => setSheet('meeting')}>
            Hold it on a meeting
          </Button>
        </>
      )}
      {sheet === 'meeting' ? (
        <MeetingSheet
          room={room}
          rooms={rooms}
          onClose={() => setSheet(null)}
          onConflict={() => {
            setSheet(null);
            reload();
          }}
        />
      ) : null}
      {sheet === 'preread' ? <PreReadSheet room={room} rooms={rooms} onClose={() => setSheet(null)} /> : null}
    </section>
  );
}
