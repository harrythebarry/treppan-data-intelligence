import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { describeError } from '../../features/data/errors';
import type { Board } from '../../features/data/types';
import { Button } from '../common/Button';
import { SelectField, TextArea, TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { titleError } from './boardRules';
import { FOCUS_TITLE, useBoardList, useTemplates } from './useBoards';

type Way = 'blank' | 'sentence' | 'template' | 'duplicate';

const SAMPLE = 'Collections by project against plan, overdue instalments and ageing';

/** New board: blank, from a sentence, from a template, or a copy of a board. The new board is the person's, in My boards. */
export function NewBoardSheet({ onClose }: { onClose: () => void }) {
  const { boards } = useRepos();
  const toast = useToast();
  const navigate = useNavigate();
  const list = useBoardList();
  const templates = useTemplates();
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [sentence, setSentence] = useState(SAMPLE);
  const [template, setTemplate] = useState('');
  const [source, setSource] = useState('');
  const [busy, setBusy] = useState<Way | null>(null);
  const [errors, setErrors] = useState<Partial<Record<Way, string>>>({});

  const go = async (way: Way, make: () => Promise<Board>, done: (b: Board) => string) => {
    setBusy(way);
    setErrors({});
    try {
      const b = await make();
      void list.reload(); // a board built in the background is not in the list yet
      toast.show(done(b));
      onClose();
      navigate(dataPaths.board(b.id), { state: FOCUS_TITLE });
    } catch (e) {
      setErrors({ [way]: describeError(e) });
    } finally {
      setBusy(null);
    }
  };

  const blank = () => {
    const err = titleError(title);
    if (err) return setErrors({ blank: err });
    void go('blank', () => boards.create({ title: title.trim(), ...(description.trim() ? { description: description.trim() } : {}) }), (b) => `Board “${b.title}” created. Add tiles from the library or any figure’s menu`);
  };
  const fromSentence = () => {
    if (!sentence.trim()) return setErrors({ sentence: 'Say what the board should show.' });
    void go('sentence', () => boards.createFromSentence(sentence), (b) => `Board “${b.title}” built from your sentence`);
  };
  const tplId = template || templates.data?.[0]?.id || '';
  const fromTemplate = () => {
    if (!tplId) return setErrors({ template: 'Choose a template.' });
    void go('template', () => boards.createFromTemplate(tplId), (b) => `Board “${b.title}” created from the template`);
  };
  const srcId = source || list.data?.[0]?.id || '';
  const duplicate = () => {
    if (!srcId) return setErrors({ duplicate: 'Choose a board to copy.' });
    void go('duplicate', () => boards.duplicate(srcId), (b) => `Duplicated as “${b.title}” in My boards`);
  };

  return (
    <Sheet open onOpenChange={(o) => !o && onClose()} title="New board" description="A new board is yours, in My boards, until you publish it. Tiles you cannot see stay locked for you.">
      <section className="di-box pad" aria-labelledby="nb-blank">
        <h3 id="nb-blank">Blank</h3>
        <TextField label="Title" value={title} placeholder="For example: Tréppan collections" error={errors.blank} onChange={(e) => setTitle(e.target.value)} />
        <TextArea label="Description (optional)" rows={2} value={description} onChange={(e) => setDescription(e.target.value)} />
        <Button size="sm" variant="primary" className="di-self-start" disabled={busy !== null} onClick={blank}>
          {busy === 'blank' ? 'Creating…' : 'Create a blank board'}
        </Button>
      </section>
      <section className="di-box pad" aria-labelledby="nb-sentence">
        <h3 id="nb-sentence">From a sentence</h3>
        <TextArea label="Say what the board should show" rows={2} value={sentence} error={errors.sentence} hint="Each tile says whether it uses certified figures. You can reshape it afterwards." onChange={(e) => setSentence(e.target.value)} />
        <Button size="sm" variant="primary" className="di-self-start" disabled={busy !== null} onClick={fromSentence}>
          {busy === 'sentence' ? 'Building…' : 'Build the board'}
        </Button>
      </section>
      <section className="di-box pad" aria-labelledby="nb-template">
        <h3 id="nb-template">From a template</h3>
        <SelectField label="Template" value={tplId} error={errors.template} options={(templates.data ?? []).map((t) => ({ value: t.id, label: t.question ? `${t.title}: ${t.question}` : t.title }))} onChange={(e) => setTemplate(e.target.value)} />
        <div className="di-row center tight">
          <Button size="sm" disabled={busy !== null || !tplId} onClick={fromTemplate}>
            {busy === 'template' ? 'Creating…' : 'Use this template'}
          </Button>
          <Link to={dataPaths.templates} onClick={onClose} className="di-small">
            Browse all templates
          </Link>
        </div>
      </section>
      <section className="di-box pad" aria-labelledby="nb-dup">
        <h3 id="nb-dup">Duplicate a board</h3>
        <SelectField label="Board" value={srcId} error={errors.duplicate} options={(list.data ?? []).map((b) => ({ value: b.id, label: b.title }))} onChange={(e) => setSource(e.target.value)} />
        <Button size="sm" className="di-self-start" disabled={busy !== null || !srcId} onClick={duplicate}>
          {busy === 'duplicate' ? 'Copying…' : 'Duplicate'}
        </Button>
      </section>
    </Sheet>
  );
}
