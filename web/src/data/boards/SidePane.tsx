import { useState } from 'react';
import type { Board, Filters, Page } from '../../features/data/types';
import { Button } from '../common/Button';
import { Tabs } from '../common/Tabs';
import { useSheets } from '../sheets/useSheets';
import { describeFilters } from './boardRules';
import { ShapePanel } from './ShapePanel';
import { FilterSets } from './FilterSets';
import { useDimensions, type useBoardWrite } from './useBoards';
import { useExtended } from './useExtended';

type PaneTab = 'shape' | 'filters';

/** The right pane: ask about the board or shape the page with a sentence; and the filters in force. */
export function SidePane({
  board: b,
  page,
  editable,
  blocked,
  slicers,
  cross,
  write,
  onClear,
  onFilters,
}: {
  board: Board;
  page: Page;
  editable: boolean;
  blocked: string | null;
  slicers: Filters;
  cross: string | null;
  write: ReturnType<typeof useBoardWrite>;
  onClear: () => void;
  onFilters: (f: Filters) => void;
}) {
  const x = useExtended();
  const [tab, setTab] = useState<PaneTab>('shape');
  const sheets = useSheets();
  const dims = useDimensions();
  const rows = describeFilters(slicers, cross, dims.data?.periods ?? []);
  const any = !!(slicers.period || slicers.company || slicers.project || slicers.compare || cross);
  return (
    <aside className="di-side" aria-label="Ask, shape and filters">
      <Tabs<PaneTab>
        label="Pane"
        tabs={[
          { id: 'shape', label: 'Ask or shape' },
          { id: 'filters', label: 'Filters' },
        ]}
        value={tab}
        onChange={setTab}
      />
      <div className="di-sidebody" role="tabpanel" aria-labelledby={`tab-${tab}`}>
        {tab === 'shape' ? (
          <>
            <Button size="sm" onClick={() => sheets.open({ type: 'ask', question: `What changed on ${b.title.toLowerCase()} since the last load?`, context: { board: b.id, filters: slicers } })}>
              Ask about this board
            </Button>
            <ShapePanel key={page.id} board={b} page={page} editable={editable} blocked={blocked} write={write} />
          </>
        ) : (
          <>
            <h3>Filters on this page</h3>
            {rows.map((r) => (
              <div key={r.name} className="di-box pad">
                <b className="di-small">{r.name}</b>
                <span className="di-small di-muted">is {r.value}</span>
              </div>
            ))}
            <div className="di-box pad">
              <b className="di-small">Your access</b>
              <span className="di-small di-muted">Every tile is cut to the figures your role opens; locked tiles open for colleagues with access.</span>
            </div>
            <Button size="sm" disabled={!any} onClick={onClear}>
              Clear all filters
            </Button>
            {x ? <FilterSets board={b} slicers={slicers} x={x} onUse={onFilters} /> : null}
          </>
        )}
      </div>
    </aside>
  );
}
