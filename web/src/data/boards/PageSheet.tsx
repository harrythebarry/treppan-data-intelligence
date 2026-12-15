import { useState } from 'react';
import type { Board } from '../../features/data/types';
import { Button } from '../common/Button';
import { SelectField, TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useRepos } from '../context';
import { titleError } from './boardRules';
import { useTemplates, type useBoardWrite } from './useBoards';

/** Add a page (empty, or from a template's tiles), or rename one (`pageId`). Names only, never a figure. */
export function PageSheet({ board: b, pageId, write, onClose, onPage }: { board: Board; pageId: string | null; write: ReturnType<typeof useBoardWrite>; onClose: () => void; onPage: (id: string) => void }) {
  const { boards } = useRepos();
  const templates = useTemplates();
  const page = pageId ? b.pages.find((p) => p.id === pageId) : undefined;
  const [name, setName] = useState(page?.name ?? '');
  const [template, setTemplate] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    const chosen = templates.data?.find((t) => t.id === template);
    const err = name.trim() || !chosen ? titleError(name, 'page') : null;
    if (err) return setError(err);
    setBusy(true);
    const done = page
      ? await write((v) => boards.updatePage(b.id, page.id, { name: name.trim() }, v), 'Page renamed')
      : await write((v) => boards.addPage(b.id, name.trim(), v, template ? { template } : {}), chosen ? `Page added with the tiles of “${chosen.title}”` : 'Page added');
    setBusy(false);
    if (!done) return;
    onClose();
    if (!page) onPage(done.pages[done.pages.length - 1].id);
  };

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={page ? 'Rename page' : 'Add a page'}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={busy} onClick={() => void save()}>
            {page ? 'Save' : 'Add page'}
          </Button>
        </>
      }
    >
      <TextField label="Page name" value={name} error={error} placeholder={page ? undefined : 'For example: By project'} onChange={(e) => setName(e.target.value)} />
      {page ? null : (
        <SelectField
          label="Start from"
          value={template}
          hint="A template fills the page with its tiles; you can shape it afterwards."
          options={[{ value: '', label: 'An empty page' }, ...(templates.data ?? []).map((t) => ({ value: t.id, label: `Template: ${t.title}` }))]}
          onChange={(e) => setTemplate(e.target.value)}
        />
      )}
    </Sheet>
  );
}
