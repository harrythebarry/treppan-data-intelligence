import { useState } from 'react';
import type { Board } from '../../features/data/types';
import { Button } from '../common/Button';
import { TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { useDataResource } from '../useData';
import type { SheetRequest } from './useSheets';

type Req = Extract<SheetRequest, { type: 'addToDashboard' }>;

/** Place a widget on a board the person may change, or start a new board with it. */
export function AddToDashboardSheet({ request, onClose }: { request: Req; onClose: () => void }) {
  const repos = useRepos();
  const toast = useToast();
  const { me, can } = usePersona();
  const boards = useDataResource('boards', () => repos.boards.list());
  const w = useDataResource(`widget:${request.widget}`, () => repos.figures.widget(request.widget));
  const [choice, setChoice] = useState<string>('');
  const [title, setTitle] = useState('');
  const [keep, setKeep] = useState(false);
  const [busy, setBusy] = useState(false);
  /* Databoards' one rule for changing a board (boards/boardRules.ts canEditBoard): its owner only. */
  const blocked = (b: Board) => (b.owner === me?.id ? '' : 'Only its owner adds tiles to it');
  const has = (b: Board) => b.pages[0]?.widgets.some((r) => r.widget === request.widget);
  const name = w.data?.title ?? 'This widget';

  const add = async () => {
    setBusy(true);
    try {
      if (choice === 'new') {
        const b = await repos.boards.create({ title: title.trim() || name, widgets: [request.widget] });
        toast.show(`Added to the new board “${b.title}”`, { link: { label: 'Open it', to: dataPaths.board(b.id) } });
      } else {
        const b = await repos.boards.addWidget(choice, request.widget, keep && request.filters ? { ownFilters: request.filters } : {});
        toast.show(`Added to “${b.title}”`, { link: { label: 'Open it', to: dataPaths.board(b.id) } });
      }
      onClose();
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Add to a dashboard"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={!choice || busy} onClick={() => void add()}>
            Add
          </Button>
        </>
      }
    >
      <p className="di-muted">“{name}” goes in as a live tile: it redraws on each load, for each viewer, with their own access.</p>
      <fieldset className="di-box" style={{ padding: 0, margin: 0 }}>
        <legend className="di-sr">Board</legend>
        {(boards.data ?? []).map((b) => {
          const why = blocked(b);
          return (
            <label key={b.id} className={`di-opt${why ? ' dis' : ''}`}>
              <input type="radio" name="board" value={b.id} disabled={!!why} checked={choice === b.id} onChange={() => setChoice(b.id)} />
              <span className="di-grow">
                {b.title}
                <div className="di-small di-muted">{why || (has(b) ? 'Already on this board' : b.scope === 'mine' ? 'My board' : b.following ? 'Following' : b.scope)}</div>
              </span>
            </label>
          );
        })}
        {can('boards') ? (
          <label className="di-opt">
            <input type="radio" name="board" value="new" checked={choice === 'new'} onChange={() => setChoice('new')} />
            <span className="di-grow" style={{ color: 'var(--primary)' }}>
              New board…<div className="di-small di-muted">Starts with this widget</div>
            </span>
          </label>
        ) : null}
      </fieldset>
      {choice === 'new' ? <TextField label="Board title" value={title} placeholder={name} onChange={(e) => setTitle(e.target.value)} /> : null}
      {request.filters ? (
        <fieldset className="di-fieldset">
          <legend>Filters</legend>
          <label className="di-check">
            <input type="radio" name="flt" checked={!keep} onChange={() => setKeep(false)} />
            Use the board’s filters
          </label>
          <label className="di-check">
            <input type="radio" name="flt" checked={keep} onChange={() => setKeep(true)} />
            Keep this page’s filters
          </label>
        </fieldset>
      ) : null}
    </Sheet>
  );
}
