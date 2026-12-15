import { useState } from 'react';
import { describeError } from '../../features/data/errors';
import type { BoardsExtended } from '../../features/data/http/boards';
import type { Board } from '../../features/data/types';
import { Button } from '../common/Button';
import { Checkbox, TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { titleError } from './boardRules';

/** Keep this board's tiles as a template: the person's own, or everybody's when they publish for the group. */
export function TemplateSheet({ board: b, x, onClose }: { board: Board; x: BoardsExtended; onClose: () => void }) {
  const toast = useToast();
  const { can } = usePersona();
  const [title, setTitle] = useState(b.title);
  const [question, setQuestion] = useState('');
  const [shared, setShared] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    const err = titleError(title, 'template');
    if (err) return setError(err);
    setBusy(true);
    try {
      const t = await x.makeTemplate(b.id, { title: title.trim(), question: question.trim(), shared });
      toast.show(`“${t.title}” is a template now`, { link: { label: 'See templates', to: dataPaths.templates } });
      onClose();
    } catch (e) {
      setError(describeError(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Make a template from this board"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={busy} onClick={() => void save()}>
            {busy ? 'Saving…' : 'Make the template'}
          </Button>
        </>
      }
    >
      <p className="di-muted">It keeps which tiles the board has, on every page, and no figures. A board made from it is its maker’s own.</p>
      <TextField label="Name" value={title} error={error} onChange={(e) => setTitle(e.target.value)} />
      <TextField label="The question it answers" value={question} placeholder="For example: is collection on plan?" onChange={(e) => setQuestion(e.target.value)} />
      {can('publish') ? <Checkbox label="Offer it to everybody (needs the right to publish to the group)" checked={shared} onChange={(e) => setShared(e.target.checked)} /> : null}
    </Sheet>
  );
}
