import { useState } from 'react';
import { isDataError } from '../../features/data/errors';
import type { Room, RoomOutcome } from '../../features/data/types';
import { Button } from '../common/Button';
import { SelectField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { useDataResource } from '../useData';
import { closeOptions, filedValue, parseFiled } from './rules';

/**
 * Close with an outcome (owner): the decision recorded, tasks raised, or no action, filed under a department or
 * project, in one write. The room can be reopened within 30 days; after that it is kept as the record. Undo reopens it
 * and puts back its filing.
 */
export function CloseSheet({ room, onClose, onConflict }: { room: Room; onClose: () => void; onConflict: () => void }) {
  const { rooms } = useRepos();
  const toast = useToast();
  const filing = useDataResource('rooms:filing', () => rooms.filingOptions(), { maxAge: 5 * 60_000 });
  const options = closeOptions(room);
  const [outcome, setOutcome] = useState<RoomOutcome>(() => options.find((o) => !o.disabled)?.outcome ?? 'none');
  const [filed, setFiled] = useState(filedValue(room.filedUnder));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const where = parseFiled(filed);

  const close = async () => {
    if (!where) return setError('Choose where the record is filed.');
    setError(null);
    setBusy(true);
    try {
      /* One write: a refused close leaves the filing as it was. */
      const before = room.filedUnder;
      const refiled = filed !== filedValue(before);
      const closed = await rooms.close(room.id, outcome, room.version, refiled ? where : undefined);
      toast.show(`Room closed and filed under ${where.ref}`, {
        undo: async () => {
          const reopened = await rooms.reopen(room.id, closed.version);
          /* Undo puts the room back where it was filed before. */
          if (refiled && before) await rooms.update(room.id, { filedUnder: before }, reopened.version);
        },
      });
      onClose();
    } catch (e) {
      toast.error(e);
      if (isDataError(e, 'version_conflict')) onConflict();
    } finally {
      setBusy(false);
    }
  };

  const filing_ = [
    { value: '', label: 'Choose where to file it' },
    ...(filing.data?.departments ?? []).map((d) => ({ value: `department|${d}`, label: `Department: ${d}` })),
    ...(filing.data?.projects ?? []).map((p) => ({ value: `project|${p}`, label: `Project: ${p}` })),
  ];
  if (filed && !filing_.some((o) => o.value === filed)) filing_.push({ value: filed, label: room.filedUnder?.ref ?? filed });

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Close with an outcome"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={busy} onClick={() => void close()}>
            {where ? `Close and file under ${where.ref}` : 'Close the room'}
          </Button>
        </>
      }
    >
      <fieldset className="di-box di-fieldset" style={{ gap: 0 }}>
        <legend className="di-sr">Outcome</legend>
        {options.map((o) => (
          <label key={o.outcome} className={`di-opt${o.disabled ? ' dis' : ''}`}>
            <input type="radio" name="room-outcome" value={o.outcome} checked={outcome === o.outcome} disabled={o.disabled} onChange={() => setOutcome(o.outcome)} />
            <span className="di-grow">
              {o.label}
              <span className="di-small di-muted" style={{ display: 'block' }}>
                {o.hint}
              </span>
            </span>
          </label>
        ))}
      </fieldset>
      <SelectField label="Filed under" value={filed} onChange={(e) => setFiled(e.target.value)} options={filing_} error={error} />
      <p className="di-note">The other members are told in their notifications. You can reopen the room within 30 days of closing; after that it is kept as the record and can only be archived.</p>
    </Sheet>
  );
}
