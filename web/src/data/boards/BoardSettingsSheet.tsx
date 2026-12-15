import { useState } from 'react';
import type { Board } from '../../features/data/types';
import { Button } from '../common/Button';
import { SelectField, TextArea, TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useRepos } from '../context';
import { titleError } from './boardRules';
import type { useBoardWrite } from './useBoards';

/** Rename and settings: title (required, never a figure), description, and the page the board opens on. */
export function BoardSettingsSheet({ board: b, write, onClose }: { board: Board; write: ReturnType<typeof useBoardWrite>; onClose: () => void }) {
  const { boards } = useRepos();
  const [title, setTitle] = useState(b.title);
  const [description, setDescription] = useState(b.description ?? '');
  const [defaultPage, setDefaultPage] = useState(String(b.defaultPage));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    const err = titleError(title);
    if (err) return setError(err);
    setBusy(true);
    const done = await write((v) => boards.update(b.id, { title: title.trim(), description: description.trim(), defaultPage: Number(defaultPage) }, v), 'Board settings saved');
    setBusy(false);
    if (done) onClose();
  };

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Rename and settings"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={busy} onClick={() => void save()}>
            {busy ? 'Saving…' : 'Save'}
          </Button>
        </>
      }
    >
      <TextField label="Title" value={title} error={error} onChange={(e) => setTitle(e.target.value)} />
      <TextArea label="Description" rows={3} value={description} hint="What the board answers, for people who open it." onChange={(e) => setDescription(e.target.value)} />
      <SelectField label="Default page" value={defaultPage} options={b.pages.map((p, i) => ({ value: String(i), label: p.name }))} hint="The page the board opens on." onChange={(e) => setDefaultPage(e.target.value)} />
      <span className="di-note">Followers see the new title on their next visit.</span>
    </Sheet>
  );
}
