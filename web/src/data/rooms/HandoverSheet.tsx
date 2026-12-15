import { useState } from 'react';
import { isDataError } from '../../features/data/errors';
import type { Room } from '../../features/data/types';
import { Button } from '../common/Button';
import { SelectField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { usePeople } from '../useData';

/** Hand the room over to another member (owner). The old owner stays a member. */
export function HandoverSheet({ room, onClose, onConflict }: { room: Room; onClose: () => void; onConflict: () => void }) {
  const { rooms } = useRepos();
  const toast = useToast();
  const { nameOf } = usePeople();
  const others = room.members.filter((m) => m.person !== room.owner);
  const [to, setTo] = useState(others[0]?.person ?? '');
  const [busy, setBusy] = useState(false);

  const hand = async () => {
    if (!to) return;
    setBusy(true);
    try {
      await rooms.handover(room.id, to, room.version);
      toast.show(`${nameOf(to)} now owns the room. You stay a member`);
      onClose();
    } catch (e) {
      toast.error(e);
      if (isDataError(e, 'version_conflict')) onConflict();
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Hand over the room"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={!to || busy} onClick={() => void hand()}>
            Hand over
          </Button>
        </>
      }
    >
      <p className="di-muted">The new owner can change the room, remove members, close it, and delete it before a decision. You stay a member.</p>
      {others.length ? (
        <SelectField label="New owner" value={to} onChange={(e) => setTo(e.target.value)} options={others.map((m) => ({ value: m.person, label: `${nameOf(m.person)} · ${m.role}` }))} />
      ) : (
        <p className="di-warn">Invite someone first: only a member can own the room.</p>
      )}
    </Sheet>
  );
}
