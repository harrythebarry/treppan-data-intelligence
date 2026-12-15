import { useMemo, useState } from 'react';
import { describeError } from '../../../features/data/errors';
import { LIVE_DAYS, type DataAttachment, type DataAttachmentInput, type DataMode, type LiveDays } from '../../../features/data/types';
import { Button } from '../../common/Button';
import { SelectField } from '../../common/Field';
import { Sheet } from '../../common/Sheet';
import { useRepos } from '../../context';
import { usePersona } from '../../persona/usePersona';
import { DataCard } from '../../rooms/DataCard';
import { useDataResource } from '../../useData';

/** The tracked-figure exception's own widget for a task ("w-tracked-FIN-41"), as the mocks and the API name it. */
const TRACKED = 'w-tracked-';

/**
 * "Add data" to a task comment: a figure frozen now (Snapshot) or Live for 1, 7, 14 or 30 days and then frozen; the
 * same `DataAttachment` and the same card (`rooms/DataCard`) as a Dataroom message. Only figures the person's access
 * covers are offered (their tracked figures included); each reader later sees it only if their own access covers it.
 * Mounted when it opens; it starts from `initial`.
 */
export function AddDataSheet({ onOpenChange, initial, preview, onAdd }: { onOpenChange: (open: boolean) => void; initial?: DataAttachmentInput | null; preview: (spec: DataAttachmentInput) => Promise<DataAttachment>; onAdd: (spec: DataAttachmentInput) => void }) {
  const repos = useRepos();
  const { sees, access } = usePersona();
  const widgets = useDataResource('widgets', () => repos.figures.widgets());
  const kpis = useDataResource('kpis', () => repos.figures.kpis());
  const [widget, setWidget] = useState(initial?.widget ?? '');
  const [mode, setMode] = useState<DataMode>(initial?.mode ?? 'snapshot');
  const [days, setDays] = useState<LiveDays>(initial?.days ?? 7);
  const [error, setError] = useState<string | null>(null);

  const choices = useMemo(() => {
    const ks = kpis.data ?? [];
    const own = (widgets.data ?? [])
      .filter((w) => w.type === 'kpi' && sees({ id: w.kpi, domain: w.domain }, w.request.slice ?? 'Group'))
      .map((w) => ({ value: w.id, label: w.title }));
    /* The tracked-figure exception: a figure the person sees only on a task of theirs, on that task's slice. */
    const me = access?.person.id ?? '';
    const tracked = (access?.tracked ?? [])
      .filter((t) => t.owner === me || t.raiser === me || t.watchers.includes(me))
      .map((t) => {
        const k = ks.find((x) => x.id === t.kpi);
        return k && !sees(k, 'Group') && sees(k, t.slice) ? { value: `${TRACKED}${t.id}`, label: `${k.label}, ${t.slice} (${t.id})` } : null;
      })
      .filter((x): x is { value: string; label: string } => !!x);
    return [...tracked, ...own];
  }, [widgets.data, kpis.data, sees, access]);

  const spec: DataAttachmentInput = mode === 'live' ? { widget, mode, days } : { widget, mode };
  const shown = useDataResource(widget ? `evidence:embed:preview:${widget}:${mode}:${mode === 'live' ? days : 0}` : null, () => preview(spec));

  const add = () => {
    if (!widget) {
      setError('Choose a figure.');
      return;
    }
    onAdd(spec);
    onOpenChange(false);
  };

  return (
    <Sheet
      open
      onOpenChange={onOpenChange}
      title="Add data"
      description="Put a figure in your comment: frozen as it is now, or live for a few days and then frozen. Only figures your access covers are offered, and each reader sees it only if their own access covers it."
      footer={
        <>
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="primary" onClick={add}>
            Add to comment
          </Button>
        </>
      }
    >
      {widgets.error || kpis.error ? <p className="di-alert">{describeError(widgets.error ?? kpis.error)}</p> : null}
      <SelectField
        label="Figure"
        value={widget}
        error={error}
        onChange={(e) => {
          setError(null);
          setWidget(e.target.value);
        }}
        options={[{ value: '', label: choices.length || !widgets.data ? 'Choose a figure' : 'No figure your access covers' }, ...choices]}
      />
      <fieldset className="di-fieldset di-box" style={{ padding: 0, gap: 0 }}>
        <legend className="di-sr">How it shows</legend>
        <label className="di-opt">
          <input type="radio" name="di-ad-mode" checked={mode === 'snapshot'} onChange={() => setMode('snapshot')} />
          <span className="di-grow">
            Snapshot
            <span className="di-note" style={{ display: 'block' }}>
              Values frozen now, stamped with the load they come from
            </span>
          </span>
        </label>
        <label className="di-opt">
          <input type="radio" name="di-ad-mode" checked={mode === 'live'} onChange={() => setMode('live')} />
          <span className="di-grow">
            Live for a number of days
            <span className="di-note" style={{ display: 'block' }}>
              Shows current values until then, and its last values after
            </span>
          </span>
          <select aria-label="Live for how many days" value={String(days)} disabled={mode !== 'live'} onChange={(e) => setDays(Number(e.target.value) as LiveDays)}>
            {LIVE_DAYS.map((d) => (
              <option key={d} value={d}>
                {d === 1 ? '1 day' : `${d} days`}
              </option>
            ))}
          </select>
        </label>
      </fieldset>
      <div className="di-stack">
        <span className="di-small di-muted">Preview</span>
        {!widget ? (
          <div className="di-empty">Choose a figure to preview it.</div>
        ) : shown.error ? (
          <p className="di-alert">{describeError(shown.error)}</p>
        ) : shown.data ? (
          <DataCard data={shown.data} />
        ) : (
          <div className="di-skel" style={{ height: 80 }} aria-hidden="true" />
        )}
      </div>
    </Sheet>
  );
}
