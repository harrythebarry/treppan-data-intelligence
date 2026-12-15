import { useState } from 'react';
import type { Board, Widget } from '../../features/data/types';
import { Button } from '../common/Button';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { usePersona } from '../persona/usePersona';
import { plural, ROUTE_NAMES } from './boardRules';
import { useLibrary } from './useBoards';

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
  const seen = (w: Widget) => sees({ id: w.kpi, domain: w.domain }, w.request.groupBy ? 'Group' : (w.request.slice ?? 'Group'));

  /* Certification holds only while every tile is on a certified KPI by the certified route. */
  const uncertifies = b.certified && chosen.some((id) => library.data?.find((w) => w.id === id)?.route !== 'certified');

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
        <fieldset className="di-box" style={{ padding: 0, margin: 0 }}>
          <legend className="di-sr">Tiles</legend>
          {library.data.map((w) => {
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
      )}
      {uncertifies ? (
        <p className="di-note" role="note">
          Adding a tile that is not a certified KPI ends the board’s certification.
        </p>
      ) : null}
    </Sheet>
  );
}
