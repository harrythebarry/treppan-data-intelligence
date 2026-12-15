import { useState } from 'react';
import { describeError, isDataError } from '../../features/data/errors';
import type { Room } from '../../features/data/types';
import { Button } from '../common/Button';
import { SelectField, TextArea, TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { useDataResource } from '../useData';
import { FIGURE_IN_TITLE, filedValue, parseFiled, titleHasFigure } from './rules';

/** Room settings (owner): title, description, and where it is filed. */
export function SettingsSheet({ room, kpiLabels, onClose, onConflict }: { room: Room; kpiLabels: string[]; onClose: () => void; onConflict: () => void }) {
  const { rooms } = useRepos();
  const toast = useToast();
  const filing = useDataResource('rooms:filing', () => rooms.filingOptions(), { maxAge: 5 * 60_000 });
  const [title, setTitle] = useState(room.title);
  const [description, setDescription] = useState(room.description ?? '');
  const [filed, setFiled] = useState(filedValue(room.filedUnder));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    const t = title.trim();
    if (!t) return setError('A room needs a title.');
    if (titleHasFigure(t, kpiLabels)) return setError(FIGURE_IN_TITLE);
    setError(null);
    setBusy(true);
    try {
      const f = parseFiled(filed);
      await rooms.update(room.id, { title: t, ...(description.trim() !== (room.description ?? '') ? { description: description.trim() } : {}), ...(f ? { filedUnder: f } : {}) }, room.version);
      toast.show(f ? `Room settings saved · filed under ${f.ref}` : 'Room settings saved');
      onClose();
    } catch (e) {
      if (isDataError(e, 'figure_in_title')) setError(FIGURE_IN_TITLE);
      else {
        toast.error(e);
        if (isDataError(e, 'version_conflict')) onConflict();
      }
    } finally {
      setBusy(false);
    }
  };

  const options = [
    { value: '', label: 'Not filed yet' },
    ...(filing.data?.departments ?? []).map((d) => ({ value: `department|${d}`, label: `Department: ${d}` })),
    ...(filing.data?.projects ?? []).map((p) => ({ value: `project|${p}`, label: `Project: ${p}` })),
  ];
  if (filed && !options.some((o) => o.value === filed)) options.push({ value: filed, label: room.filedUnder?.ref ?? filed });

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Room settings"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={busy} onClick={() => void save()}>
            Save
          </Button>
        </>
      }
    >
      <form
        className="di-stack"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <TextField label="Title (names and directions, never a figure)" value={title} onChange={(e) => setTitle(e.target.value)} error={error} autoFocus />
        <TextArea label="Description" value={description} onChange={(e) => setDescription(e.target.value)} rows={3} />
        <SelectField label="Filed under" value={filed} onChange={(e) => setFiled(e.target.value)} options={options} hint="When the room closes, its record is filed here." />
        {filing.error ? <p className="di-alert">{describeError(filing.error)}</p> : null}
      </form>
    </Sheet>
  );
}
