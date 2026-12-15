import { useMemo, useState } from 'react';
import { LIVE_DAYS, type DataAttachment, type DataAttachmentInput, type DataMode, type LiveDays, type Room } from '../../features/data/types';
import { Button } from '../common/Button';
import { SelectField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { DataUnavailable } from '../common/DataUnavailable';
import { useRepos } from '../context';
import { usePersona } from '../persona/usePersona';
import { useDataResource } from '../useData';
import { DataCard } from './DataCard';
import { figureTitle, mainWidget } from './rules';

const DAY = 86_400_000;

interface Choice {
  value: string;
  label: string;
  widget: string;
  kpi: string;
  slice: string;
}

/**
 * Add data to a message: a widget or KPI the author may see, as a Snapshot (values frozen, stamped with the load) or
 * Live for 1, 7, 14 or 30 days (current values until then, its last values after). Readers without access see a lock.
 */
export function AddDataSheet({ room, initial, onAdd, onClose }: { room: Room; initial?: DataAttachmentInput | null; onAdd: (input: DataAttachmentInput, preview: DataAttachment) => void; onClose: () => void }) {
  const { figures } = useRepos();
  const { sees, access } = usePersona();
  const widgets = useDataResource('widgets', () => figures.widgets(), { maxAge: 5 * 60_000 });
  const kpis = useDataResource('kpis', () => figures.kpis(), { maxAge: 5 * 60_000 });

  /*
   * Every figure the author may see: the room's own, each widget (tiles, charts and tables) on its slice, and the
   * tracked-figure exception (a figure seen only on a task of theirs, on that task's slice).
   */
  const choices = useMemo<Choice[]>(() => {
    const ws = widgets.data ?? [];
    const ks = kpis.data ?? [];
    const out: Choice[] = [];
    const add = (c: Choice) => {
      if (!out.some((x) => x.value === c.value)) out.push(c);
    };
    const roomKpi = ks.find((k) => k.id === room.kpi);
    const roomWidget = mainWidget(room.kpi, ws);
    if (roomKpi && roomWidget && room.slice !== 'Group' && sees(roomKpi, room.slice)) {
      add({ value: `${roomWidget.id}|${room.slice}`, label: `This room’s figure: ${figureTitle(roomKpi.label, room.slice)}`, widget: roomWidget.id, kpi: roomKpi.id, slice: room.slice });
    }
    const me = access?.person.id ?? '';
    for (const t of access?.tracked ?? []) {
      if (t.owner !== me && t.raiser !== me && !t.watchers.includes(me)) continue;
      const k = ks.find((x) => x.id === t.kpi);
      const w = mainWidget(t.kpi, ws);
      if (!k || !w || sees(k, 'Group') || !sees(k, t.slice)) continue;
      add({ value: `${w.id}|${t.slice}`, label: `${figureTitle(k.label, t.slice)} (${t.id.length <= 8 ? `tracked on ${t.id}` : 'on a task of yours'})`, widget: w.id, kpi: k.id, slice: t.slice });
    }
    for (const w of ws) {
      const slice = w.request.slice ?? 'Group';
      const k = ks.find((x) => x.id === w.kpi);
      if (!k || !sees(k, slice)) continue;
      add({ value: `${w.id}|${slice}`, label: slice === 'Group' ? w.title : `${w.title}, ${slice}`, widget: w.id, kpi: k.id, slice });
    }
    return out;
  }, [widgets.data, kpis.data, room.kpi, room.slice, sees, access]);

  const [pick, setPick] = useState(() => (initial ? `${initial.widget}|${initial.slice ?? 'Group'}` : ''));
  const [mode, setMode] = useState<DataMode>(initial?.mode ?? 'snapshot');
  const [days, setDays] = useState<LiveDays>(initial?.days ?? 7);
  /* "Live until" in the preview counts from when the sheet opened; the server stamps the real time on posting. */
  const [openedAt] = useState(() => Date.now());
  const choice = choices.find((c) => c.value === pick);
  const fig = useDataResource(choice ? `room-figure:${choice.kpi}:${choice.slice}` : null, () => figures.figure(choice?.kpi ?? '', choice?.slice));
  const kpi = kpis.data?.find((k) => k.id === choice?.kpi);

  const preview: DataAttachment | null =
    choice && fig.data && kpi
      ? {
          widget: choice.widget,
          kpi: choice.kpi,
          slice: choice.slice,
          title: figureTitle(kpi.label, choice.slice),
          mode,
          ...(mode === 'live' ? { days, until: new Date(openedAt + days * DAY).toISOString() } : {}),
          load: fig.data.load,
          status: mode === 'live' ? 'live' : 'snapshot',
          values: { unit: kpi.unit, value: fig.data.value, prev: fig.data.prev, trend: fig.data.trend, ...(fig.data.target !== undefined ? { target: fig.data.target } : {}), load: fig.data.load },
        }
      : null;

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Add data"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={!preview} onClick={() => preview && choice && onAdd({ widget: choice.widget, slice: choice.slice, mode, ...(mode === 'live' ? { days } : {}) }, preview)}>
            Add to message
          </Button>
        </>
      }
    >
      <p className="di-muted">Put a figure in your message: frozen as it is now, or live for a few days and then frozen. Only figures your access covers are offered, and each reader sees it only if their own access covers it.</p>
      <SelectField label="Widget or KPI" value={pick} onChange={(e) => setPick(e.target.value)} options={[{ value: '', label: choices.length ? 'Choose a figure' : 'No figure in your access' }, ...choices.map((c) => ({ value: c.value, label: c.label }))]} />
      <fieldset className="di-box di-fieldset" style={{ gap: 0 }}>
        <legend className="di-sr">How it shows</legend>
        <label className="di-opt">
          <input type="radio" name="room-data-mode" value="snapshot" checked={mode === 'snapshot'} onChange={() => setMode('snapshot')} />
          <span className="di-grow">
            Snapshot
            <span className="di-small di-muted" style={{ display: 'block' }}>
              Values frozen now, stamped with the load they come from
            </span>
          </span>
        </label>
        <label className="di-opt">
          <input type="radio" name="room-data-mode" value="live" checked={mode === 'live'} onChange={() => setMode('live')} />
          <span className="di-grow">
            Live for a number of days
            <span className="di-small di-muted" style={{ display: 'block' }}>
              Shows current values until then, and its last values after
            </span>
          </span>
        </label>
      </fieldset>
      {mode === 'live' ? (
        <SelectField label="Live for" value={String(days)} onChange={(e) => setDays(Number(e.target.value) as LiveDays)} options={LIVE_DAYS.map((d) => ({ value: String(d), label: d === 1 ? '1 day' : `${d} days` }))} />
      ) : null}
      <div className="di-stack" aria-live="polite">
        <span className="di-small di-muted">Preview</span>
        {fig.error ? <DataUnavailable onRetry={() => void fig.reload()} /> : preview ? <DataCard data={preview} /> : <div className="di-empty">{choice ? 'Loading the figure…' : 'Choose a figure to preview it.'}</div>}
      </div>
    </Sheet>
  );
}
