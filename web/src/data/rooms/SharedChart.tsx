import { ShieldCheck } from 'lucide-react';
import { isDataError } from '../../features/data/errors';
import type { WidgetDataOf } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { DataUnavailable } from '../common/DataUnavailable';
import { Stale } from '../common/Stale';
import { useRepos } from '../context';
import { usePersona } from '../persona/usePersona';
import { useSheets } from '../sheets/useSheets';
import { useDataResource } from '../useData';
import { LineChart } from '../widgets/charts/LineChart';
import { against, deltaOf, fmt, summarize } from '../widgets/format';
import { WidgetMenu } from '../widgets/WidgetMenu';
import { useRoom } from './roomContext';
import { figureNote, figureTitle, monthLabels } from './rules';

/**
 * The room's shared chart: its figure on its slice, on the same load for every member, with the widget's Evidence
 * button and menu. A member whose access stops covering the figure can no longer open the room; until the page knows, the chart locks.
 */
export function SharedChart() {
  const { room, kpi, widget } = useRoom();
  const { figures } = useRepos();
  const { sees } = usePersona();
  const sheets = useSheets();
  const visible = !!kpi && sees(kpi, room.slice);
  const fig = useDataResource(visible ? `room-figure:${room.kpi}:${room.slice}` : null, () => figures.figure(room.kpi, room.slice));
  const title = kpi ? figureTitle(kpi.label, room.slice) : 'The room’s figure';

  let body;
  if (!kpi) body = <div className="di-skel" style={{ height: 150 }} aria-hidden="true" />;
  else if (!visible) body = <AccessLock>The room’s figure is not in your access.</AccessLock>;
  else if (fig.error) body = isDataError(fig.error, 'out_of_scope') || isDataError(fig.error, 'forbidden') ? <AccessLock /> : <DataUnavailable onRetry={() => void fig.reload()} />;
  else if (!fig.data) body = <div className="di-skel" style={{ height: 150 }} aria-hidden="true" />;
  else {
    const f = fig.data;
    const line: WidgetDataOf<'line'> = { kind: 'line', unit: kpi.unit, labels: monthLabels(f.load.asOf ?? f.load.at, f.trend.length), series: [{ name: room.slice, values: f.trend, tone: 'viz1' }], ...(f.target !== undefined ? { target: f.target } : {}) };
    const d = deltaOf(f, kpi.unit, kpi.up);
    body = (
      <>
        <div className="di-row center tight">
          <span className="di-kv">{fmt(f.value, kpi.unit)}</span>
          {against(f) ? (
            <span className={`di-kd ${d.good ? 'di-up' : 'di-down'}`}>
              <span aria-hidden="true">{d.rising ? '▲' : '▼'} </span>
              <span className="di-sr">{d.rising ? 'Up' : 'Down'} </span>
              {d.text}
            </span>
          ) : null}
          <span className="di-small di-muted">{figureNote(f, kpi.unit, against(f))}</span>
        </div>
        <div className="di-room-chart">
          <LineChart data={line} summary={summarize(title, line)} />
          {f.period ? <span className="di-note">The line is month by month; the figure above it is {f.period.toLowerCase()}.</span> : null}
        </div>
      </>
    );
  }

  return (
    <section className="di-w wide" aria-label={`Shared chart: ${title}`}>
      <div className="di-whead di-room-chead">
        <h2>{title}</h2>
        {fig.data ? <Stale load={fig.data.load}>shared chart</Stale> : <span className="di-small di-muted" style={{ paddingTop: 4 }}>Shared chart</span>}
        {visible ? (
          <button type="button" className="di-wbtn" aria-label={`Evidence for ${title}`} title="Evidence" onClick={() => sheets.open({ type: 'evidence', kpi: room.kpi, slice: room.slice, ...(widget ? { widget: widget.id } : {}) })}>
            <ShieldCheck size={15} aria-hidden="true" />
          </button>
        ) : null}
        {visible && widget ? <WidgetMenu widget={widget} slice={room.slice} /> : null}
      </div>
      {body}
    </section>
  );
}
