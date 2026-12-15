import { useState } from 'react';
import { describeError, isDataError } from '../../features/data/errors';
import type { Room } from '../../features/data/types';
import { Button } from '../common/Button';
import { SelectField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { usePeople } from '../useData';
import { scopeLabel } from './rules';

/** Invite someone to the room. The invite is refused when their access does not cover the room's data scope. */
export function InviteSheet({ room, onClose }: { room: Room; onClose: () => void }) {
  const { rooms } = useRepos();
  const toast = useToast();
  const { people } = usePeople();
  const candidates = people.filter((p) => p.id !== room.owner && !room.members.some((m) => m.person === p.id));
  const [person, setPerson] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const chosen = person || candidates[0]?.id || '';
  const scope = scopeLabel(room.scope);

  const invite = async () => {
    if (!chosen) return;
    setBusy(true);
    setError(null);
    try {
      await rooms.addMember(room.id, chosen);
      toast.show(`${people.find((p) => p.id === chosen)?.name ?? 'They'} invited. They are told in their notifications`);
      onClose();
    } catch (e) {
      if (isDataError(e, 'out_of_scope') || isDataError(e, 'invalid')) setError(describeError(e));
      else toast.error(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Invite to the room"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={!chosen || busy} onClick={() => void invite()}>
            Invite
          </Button>
        </>
      }
    >
      <p className="di-muted">Data scope of this room: {scope}. Someone whose access does not cover it cannot join.</p>
      {candidates.length ? (
        <SelectField
          label="Person"
          value={chosen}
          onChange={(e) => {
            setPerson(e.target.value);
            setError(null);
          }}
          options={candidates.map((p) => ({ value: p.id, label: `${p.name} · ${p.title}` }))}
          error={error}
        />
      ) : (
        <p className="di-note">Everyone is already in the room.</p>
      )}
    </Sheet>
  );
}
