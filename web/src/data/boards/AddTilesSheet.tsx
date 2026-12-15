import { useState } from 'react';
import type { Board, Widget } from '../../features/data/types';
import { Button } from '../common/Button';
import { TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { usePersona } from '../persona/usePersona';
import { useDataResource } from '../useData';
import { plural, ROUTE_NAMES } from './boardRules';
import { useLibrary } from './useBoards';
import { useExtended } from './useExtended';

const TYPE_NAMES: Record<Widget['type'], string> = { kpi: 'Figure', bar: 'Bars', line: 'Line', columns: 'Columns', table: 'Table', list: 'List', checklist: 'Checklist' };

/** The widget library: choose tiles to add to this page. Tiles the person cannot see are shown, locked, and not offered. */
export function AddTilesSheet({ board: b, pageId, onClose }: { board: Board; pageId: string; onClose: () => void }) {
  const { boards } = useRepos();
  const toast = useToast();
  const library = useLibrary();
  const { sees } = usePersona();
  const page = b.pages.find((p) => p.id === pageId);
  const on = new Set(page?.widgets.map((w) => w.widget));
  const [chosen, setChosen] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [words, setWords] = useState('');
  const x = useExtended();
  const work = useDataResource('boards:work-tiles', () => (x ? x.workTiles() : Promise.resolve([])));
  const seen = (w: Widget) => sees({ id: w.kpi, domain: w.domain }, w.request.groupBy ? 'Group' : (w.request.slice ?? 'Group'));

  /* Certification holds only while every tile is on a certified KPI by the certified route. */
  const uncertifies = b.certified && chosen.some((id) => library.data?.find((w) => w.id === id)?.route !== 'certified');

  /* The engine's library is long: what the person can add comes first, and words narrow it. */
  const wanted = words.trim().toLowerCase();
  const tiles = (library.data ?? []).filter((w) => !wanted || w.title.toLowerCase().includes(wanted) || chosen.includes(w.id));
  const shown = x ? [...tiles.filter(seen), ...tiles.filter((w) => !seen(w))] : tiles;
  const workShown = (work.data ?? []).filter((w) => !wanted || w.title.toLowerCase().includes(wanted) || chosen.includes(w.id));

  const add = async () => {
    setBusy(true);
    try {
      for (const id of chosen) await boards.addWidget(b.id, id, { pageId });
      const added = chosen.length === 1 ? 'Tile added to this page' : 'Tiles added to this page';
      toast.show(uncertifies ? `${added}. The board is no longer certified` : added);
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
      title="Add tiles"
      description={`To “${page?.name ?? 'this page'}”. Each tile is a saved question, drawn again on every load for whoever looks.`}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={!chosen.length || busy} onClick={() => void add()}>
            {chosen.length ? `Add ${plural(chosen.length, 'tile')}` : 'Add'}
          </Button>
        </>
      }
    >
      {library.error && !library.data ? (
        <p className="di-alert" role="alert">
          The widget library did not load. Close and try again.
        </p>
      ) : !library.data ? (
        <div className="di-skel" style={{ height: 200 }} aria-busy="true" />
      ) : (
        <>
        {library.data.length > 30 ? <TextField label="Find a tile" type="search" value={words} placeholder="For example: collections" onChange={(e) => setWords(e.target.value)} /> : null}
        <fieldset className="di-box" style={{ padding: 0, margin: 0 }}>
          <legend className="di-sr">Tiles</legend>
          {workShown.map((w) => (
            <label key={w.id} className={`di-opt${on.has(w.id) ? ' dis' : ''}`}>
              <input type="checkbox" disabled={on.has(w.id)} checked={chosen.includes(w.id)} onChange={(e) => setChosen((c) => (e.target.checked ? [...c, w.id] : c.filter((y) => y !== w.id)))} />
              <span className="di-grow">
                {w.title}
                <div className="di-small di-muted">{on.has(w.id) ? 'Already on this page' : 'Work · live from Brain, as each person may read it'}</div>
              </span>
            </label>
          ))}
          {!shown.length && !workShown.length ? <p className="di-note" style={{ padding: '12px 14px' }}>No tile by that name.</p> : null}
          {shown.map((w) => {
            const open = seen(w);
            const already = on.has(w.id);
            const why = !open ? 'Outside your data access' : already ? 'Already on this page' : '';
            return (
              <label key={w.id} className={`di-opt${why ? ' dis' : ''}`}>
                <input
                  type="checkbox"
                  disabled={!!why}
                  checked={chosen.includes(w.id)}
                  onChange={(e) => setChosen((c) => (e.target.checked ? [...c, w.id] : c.filter((x) => x !== w.id)))}
                />
                <span className="di-grow">
                  {w.title}
                  <div className="di-small di-muted">
                    {why || `${TYPE_NAMES[w.type]} · ${ROUTE_NAMES[w.route]}`}
                  </div>
                </span>
              </label>
            );
          })}
        </fieldset>
        </>
      )}
      {uncertifies ? (
        <p className="di-note" role="note">
          Adding a tile that is not a certified KPI ends the board’s certification.
        </p>
      ) : null}
    </Sheet>
  );
}
