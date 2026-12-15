import { Ellipsis } from 'lucide-react';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { isDataError } from '../../features/data/errors';
import { Button } from '../common/Button';
import { useConfirm } from '../common/confirm';
import { Menu, type MenuItem } from '../common/Menu';
import { Tag } from '../common/Tag';
import { useToast } from '../common/toast';
import { useSoftDelete } from '../common/useSoftDelete';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { useSheets } from '../sheets/useSheets';
import { CloseSheet } from './CloseSheet';
import { HandoverSheet } from './HandoverSheet';
import { InviteSheet } from './InviteSheet';
import { RoomProgress } from './RoomProgress';
import { useRoom } from './roomContext';
import { deleteBlock, OUTCOME_LABEL, ownerOnly, reopenBlock, reopenUntil, scopeLabel, shortDate, subjectLabel } from './rules';
import { SettingsSheet } from './SettingsSheet';

type Open = 'settings' | 'handover' | 'close' | 'invite' | null;

/** The room's header: title, Invite, Close with an outcome, the ⋯ menu, what it is about, and its progress. */
export function RoomHeader() {
  const { room, messages, me, isOwner, ownerName, open, kpiLabels, widget, kpi, reload } = useRoom();
  const { rooms } = useRepos();
  const { sees } = usePersona();
  const sheets = useSheets();
  const toast = useToast();
  const confirm = useConfirm();
  const softDelete = useSoftDelete();
  const navigate = useNavigate();
  const [sheet, setSheet] = useState<Open>(null);
  const done = () => setSheet(null);
  const conflict = () => {
    setSheet(null);
    reload();
  };

  const byOwner = ownerOnly(room, me, ownerName);
  const delWhy = deleteBlock(room, me, ownerName);
  const reopenWhy = reopenBlock(room, me, ownerName);
  const until = reopenUntil(room);
  const canRaise = open && !!widget && !!kpi && sees(kpi, room.slice);

  const fail = (e: unknown) => {
    toast.error(e);
    if (isDataError(e, 'version_conflict')) reload();
  };
  const reopen = async () => {
    try {
      await rooms.reopen(room.id, room.version);
      toast.show('Room reopened. Members are told');
    } catch (e) {
      fail(e);
    }
  };
  const archive = async () => {
    const ok = await confirm({ title: 'Archive this room?', body: `“${room.title}” stays under Closed and filed, marked Archived, and can no longer be reopened. Its record (thread, decision and outcome) is kept and stays readable by its members.`, confirmLabel: 'Archive', danger: false });
    if (!ok) return;
    try {
      await rooms.archive(room.id, room.version);
      toast.show('Room archived. Its record is kept');
    } catch (e) {
      fail(e);
    }
  };
  const remove = async () => {
    const posted = messages.filter((m) => !m.deletedAt).length;
    const gone = await softDelete({
      confirm: {
        title: `Delete the room “${room.title}”?`,
        body: 'It has no recorded decision, so nothing is lost from the record. Members stop seeing it. You can undo this now, or restore it from Admin › Recently deleted for 30 days.',
        lost: [`${posted} ${posted === 1 ? 'message' : 'messages'}`, `${room.members.length} ${room.members.length === 1 ? 'member' : 'members'}`],
        confirmLabel: 'Delete room',
      },
      remove: () => rooms.remove(room.id, room.version),
      restore: () => rooms.restore(room.id),
      done: `Room “${room.title}” deleted`,
    });
    if (gone) navigate(dataPaths.rooms);
  };

  const items: MenuItem[] = [
    { id: 'settings', label: 'Room settings…', hint: byOwner ?? (open ? 'Title, description, where it is filed' : reopenWhy ? 'Kept as the record: it cannot change' : 'Reopen the room to change it'), disabled: !!byOwner || !open, onSelect: () => setSheet('settings') },
    { id: 'handover', label: 'Hand over…', hint: room.ownerAway ? `${ownerName} can no longer open this room: choose who owns it now` : (byOwner ?? 'Make another member the owner'), disabled: !!byOwner && !room.ownerAway, onSelect: () => setSheet('handover') },
    open
      ? { id: 'close', label: 'Close with an outcome…', hint: byOwner ?? 'Decision recorded, tasks raised, or no action', disabled: !!byOwner, onSelect: () => setSheet('close') }
      : { id: 'reopen', label: 'Reopen', hint: reopenWhy ?? `Until ${until ? shortDate(until) : ''}, 30 days after closing`, disabled: !!reopenWhy, onSelect: () => void reopen() },
    ...(room.state === 'closed' ? [{ id: 'archive', label: 'Archive', hint: byOwner ?? 'Kept as the record, marked Archived; it can no longer be reopened', disabled: !!byOwner, onSelect: () => void archive() }] : []),
    { id: 'task', label: 'Raise a task from this room', section: true, hint: canRaise ? 'In Brain, tracked to the room’s figure; it links back here' : open ? 'Needs access to the room’s figure' : 'The room is closed', disabled: !canRaise, onSelect: () => widget && sheets.open({ type: 'raiseTask', widget: widget.id, slice: room.slice, room: room.id }) },
    { id: 'delete', label: 'Delete room', section: true, danger: true, hint: delWhy ?? 'Restorable for 30 days', disabled: !!delWhy, onSelect: () => void remove() },
  ];

  const scope = scopeLabel(room.scope);
  return (
    <section className="di-card pad di-stack di-room-head" aria-label="Room">
      <div className="di-row center">
        <h1 className="di-grow">{room.title}</h1>
        {open ? <Button onClick={() => setSheet('invite')}>Invite</Button> : null}
        {open && isOwner ? (
          <Button variant="primary" onClick={() => setSheet('close')}>
            Close with an outcome
          </Button>
        ) : null}
        {room.state === 'closed' ? <Tag tone="green">{room.filedUnder ? 'Closed · filed' : 'Closed'}</Tag> : room.state === 'archived' ? <Tag tone="gray">Archived · kept as the record</Tag> : null}
        <Menu
          label="Room options"
          width={300}
          items={items}
          trigger={
            <button type="button" className="di-btn" aria-label="Room options" title="Room options">
              <Ellipsis size={16} aria-hidden="true" />
            </button>
          }
        />
      </div>
      {room.description ? <p className="di-muted">{room.description}</p> : null}
      {room.descriptionHidden ? <p className="di-note">The description states figures outside your data access.</p> : null}
      <div className="di-chips">
        <Tag tone={room.subject.kind === 'signal' ? 'red' : 'gray'}>{subjectLabel(room.subject)}</Tag>
        <Tag tone="gray">{`Data scope: ${scope}`}</Tag>
        {room.filedUnder ? <Tag tone="gold">{`Filed under ${room.filedUnder.ref}`}</Tag> : <Tag tone="gray">{open ? 'Not filed yet' : 'Not filed'}</Tag>}
        <Tag tone="gray">{`Owner ${ownerName}`}</Tag>
        {room.outcome ? <Tag tone="green">{`Outcome: ${OUTCOME_LABEL[room.outcome]}`}</Tag> : null}
      </div>
      <RoomProgress room={room} />
      {!open ? (
        <p className="di-hint di-small">
          {room.state === 'archived'
            ? 'Archived. The thread, the decision and the outcome are kept as the record; nothing here can change.'
            : `Closed${room.closedAt ? ` on ${shortDate(room.closedAt)}` : ''}${room.outcome ? ` with the outcome “${OUTCOME_LABEL[room.outcome]}”` : ''}${room.filedUnder ? `, filed under ${room.filedUnder.ref}` : ''}. ${reopenWhy && reopenWhy !== byOwner ? `${reopenWhy}.` : until ? `Its owner can reopen it until ${shortDate(until)}.` : ''}`}
        </p>
      ) : null}
      {sheet === 'settings' ? <SettingsSheet room={room} kpiLabels={kpiLabels} onClose={done} onConflict={conflict} /> : null}
      {sheet === 'handover' ? <HandoverSheet room={room} onClose={done} onConflict={conflict} /> : null}
      {sheet === 'close' ? <CloseSheet room={room} onClose={done} onConflict={conflict} /> : null}
      {sheet === 'invite' ? <InviteSheet room={room} onClose={done} /> : null}
    </section>
  );
}
