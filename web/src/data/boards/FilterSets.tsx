import { X } from 'lucide-react';
import { useState } from 'react';
import { describeError } from '../../features/data/errors';
import type { BoardsExtended } from '../../features/data/http/boards';
import type { Board, Filters, FilterSet } from '../../features/data/types';
import { Button } from '../common/Button';
import { TextField } from '../common/Field';
import { useToast } from '../common/toast';
import { titleError } from './boardRules';
import { useFilterSets } from './useExtended';

const inWords = (f: Filters): string => [f.period, f.company, f.project, f.compare ? 'compared with last year' : ''].filter(Boolean).join(' · ');

/** The person's own saved filters on this board: choose one, keep the ones in force, or delete one (with Undo). */
export function FilterSets({ board: b, slicers, x, onUse }: { board: Board; slicers: Filters; x: BoardsExtended; onUse: (f: Filters) => void }) {
  const toast = useToast();
  const sets = useFilterSets(x, b.id);
  const [name, setName] = useState('');
  const [error, setError] = useState<string | null>(null);
  const chosen = !!(slicers.period || slicers.company || slicers.project || slicers.compare);

  const save = async () => {
    const err = titleError(name, 'set');
    if (err) return setError(err);
    try {
      await x.saveFilters(b.id, name.trim(), slicers);
      setName('');
      setError(null);
      toast.show(`Saved “${name.trim()}”. Only you see it`);
      await sets.reload();
    } catch (e) {
      setError(describeError(e));
    }
  };
  const remove = async (s: FilterSet) => {
    try {
      await x.removeFilters(b.id, s.id, s.version);
      await sets.reload();
      toast.show(`“${s.name}” deleted`, { undo: () => void x.restoreFilters(b.id, s.id).then(() => sets.reload()) });
    } catch (e) {
      toast.error(e);
    }
  };
  return (
    <section className="di-box pad" aria-labelledby="fs-h">
      <h3 id="fs-h">Your saved filters</h3>
      {sets.data?.length ? (
        <ul className="di-sets">
          {sets.data.map((s) => (
            <li key={s.id}>
              <button type="button" className="di-btn sm ghost di-grow" onClick={() => onUse(s.filters)}>
                {s.name}
                <span className="di-small di-muted">{inWords(s.filters)}</span>
              </button>
              <button type="button" className="di-wbtn" aria-label={`Delete the saved filters ${s.name}`} onClick={() => void remove(s)}>
                <X size={14} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <span className="di-small di-muted">None yet. Choose filters above the tiles, then save them here.</span>
      )}
      {chosen ? (
        <>
          <TextField label="Save the filters in force as" value={name} error={error} onChange={(e) => setName(e.target.value)} />
          <Button size="sm" className="di-self-start" onClick={() => void save()}>
            Save
          </Button>
        </>
      ) : null}
    </section>
  );
}
