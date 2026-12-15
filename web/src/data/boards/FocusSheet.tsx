import { useState } from 'react';
import type { Filters, WidgetData } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { Button } from '../common/Button';
import { DataUnavailable } from '../common/DataUnavailable';
import { Sheet } from '../common/Sheet';
import { useRepos } from '../context';
import { usePersona } from '../persona/usePersona';
import { useDataResource } from '../useData';
import { DataTable } from '../widgets/charts/DataTable';
import { summarize } from '../widgets/format';
import { Widget } from '../widgets/Widget';
import { asTable } from './boardRules';

/** Focus mode: one tile, larger, with the page's filters; or its data as a table ("Show as table"). */
export function FocusSheet({ widget, filters, onClose }: { widget: string; filters: Filters; onClose: () => void }) {
  const { figures } = useRepos();
  const { sees } = usePersona();
  const [table, setTable] = useState(false);
  const def = useDataResource(`widget:${widget}`, () => figures.widget(widget), { maxAge: 5 * 60_000 });
  const w = def.data;
  const visible = !!w && sees({ id: w.kpi, domain: w.domain }, w.request.groupBy ? 'Group' : (w.request.slice ?? 'Group'));
  /* The same key the tile itself reads, so the table shows exactly what the tile draws. */
  const data = useDataResource<WidgetData>(table && w && visible ? `widget-data:${widget}:${JSON.stringify(filters ?? {})}` : null, () => figures.widgetData(widget, filters));

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={w?.title ?? 'Tile'}
      footer={
        <>
          <Button on={table} aria-pressed={table} disabled={!visible} onClick={() => setTable((t) => !t)}>
            Show as table
          </Button>
          <Button onClick={onClose}>Close</Button>
        </>
      }
    >
      {def.error ? (
        <AccessLock title="This tile is not available" />
      ) : !w ? (
        <div className="di-skel" style={{ height: 160 }} aria-busy="true" />
      ) : !visible ? (
        <AccessLock />
      ) : table ? (
        data.error ? (
          <DataUnavailable onRetry={() => void data.reload()} />
        ) : data.data ? (
          <div className="di-box">
            <DataTable data={asTable(data.data)} caption={summarize(w.title, data.data)} />
          </div>
        ) : (
          <div className="di-skel" style={{ height: 160 }} aria-busy="true" />
        )
      ) : (
        <div className="di-wgrid di-focus">
          <Widget widgetId={widget} filters={filters} wide />
        </div>
      )}
    </Sheet>
  );
}
