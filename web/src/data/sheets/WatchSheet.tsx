import { useState } from 'react';
import type { Watch, WatchSource } from '../../features/data/types';
import { Button } from '../common/Button';
import { SelectField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useSoftDelete } from '../common/useSoftDelete';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { useDataResource } from '../useData';
import type { SheetRequest } from './useSheets';

type Req = Extract<SheetRequest, { type: 'watch' }>;

const SOURCES: { id: WatchSource; label: string; note: string; on: boolean }[] = [
  { id: 'rooms', label: 'Datarooms on this figure', note: 'Messages and decisions', on: true },
  { id: 'meetings', label: 'What is said in meetings', note: 'Statements checked against the data', on: true },
  { id: 'tasks', label: 'Tasks tracked to it', note: 'Raised, done, verified', on: true },
  { id: 'mail', label: 'Mail threads', note: 'Threads you can open that mention it · read only', on: false },
  { id: 'whatsapp', label: 'WhatsApp groups', note: 'Project groups you belong to', on: false },
];

/** Watch conversations about a figure (create and edit): which places, about which slice, how often. */
export function WatchSheet({ request, onClose }: { request: Req; onClose: () => void }) {
  const repos = useRepos();
  const toast = useToast();
  const softDelete = useSoftDelete();
  const w = useDataResource(`widget:${request.widget}`, () => repos.figures.widget(request.widget));
  const dims = useDataResource('dimensions', () => repos.figures.dimensions());
  const watches = useDataResource('lens:watches', () => repos.lens.watches());
  const existing: Watch | undefined = request.watchId ? watches.data?.find((x) => x.id === request.watchId) : undefined;
  const [form, setForm] = useState<{ sources: WatchSource[]; about: string; frequency: Watch['frequency'] } | null>(null);
  const [busy, setBusy] = useState(false);
  const f = form ?? (request.watchId && !existing ? null : { sources: existing?.sources ?? SOURCES.filter((s) => s.on).map((s) => s.id), about: existing?.about ?? 'Any project', frequency: existing?.frequency ?? 'digest' });
  const title = w.data?.title ?? 'this figure';

  const save = async () => {
    if (!f) return;
    if (!f.sources.length) return toast.show('Choose at least one place to watch.', { tone: 'error' });
    setBusy(true);
    try {
      if (existing) await repos.lens.updateWatch(existing.id, f, existing.version);
      else await repos.lens.createWatch({ widget: request.widget, ...f });
      toast.show(existing ? 'Watch saved' : `Watching “${title}”`, { link: { label: 'My watches', to: dataPaths.watches } });
      onClose();
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };
  const stop = async () => {
    if (!existing) return;
    const done = await softDelete({
      confirm: { title: 'Stop watching?', body: `You will no longer hear what is said about “${title}”.`, lost: [`${existing.sources.length} ${existing.sources.length === 1 ? 'place' : 'places'} watched`], confirmLabel: 'Stop watching' },
      remove: () => repos.lens.removeWatch(existing.id, existing.version),
      restore: () => repos.lens.restoreWatch(existing.id),
      done: `Stopped watching “${title}”`,
    });
    if (done) onClose();
  };

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={existing ? 'Edit what you watch' : 'Watch conversations'}
      footer={
        <>
          {existing ? (
            <Button variant="danger" onClick={() => void stop()} style={{ marginInlineEnd: 'auto' }}>
              Stop watching
            </Button>
          ) : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={!f || busy} onClick={() => void save()}>
            {existing ? 'Save changes' : 'Watch'}
          </Button>
        </>
      }
    >
      <p className="di-muted">Follow what people say and decide about “{title}”, wherever it happens. You see only what your access lets you open.</p>
      {!f ? (
        <div className="di-skel" style={{ height: 160 }} aria-hidden="true" />
      ) : (
        <>
          <fieldset className="di-box" style={{ padding: 0, margin: 0 }}>
            <legend className="di-sr">Places</legend>
            {SOURCES.map((s) => (
              <label key={s.id} className="di-opt">
                <input type="checkbox" checked={f.sources.includes(s.id)} onChange={(e) => setForm({ ...f, sources: e.target.checked ? [...f.sources, s.id] : f.sources.filter((x) => x !== s.id) })} />
                <span className="di-grow">
                  {s.label}
                  <div className="di-small di-muted">{s.note}</div>
                </span>
              </label>
            ))}
          </fieldset>
          <div className="di-grid di-g-2">
            <SelectField label="About" value={f.about} onChange={(e) => setForm({ ...f, about: e.target.value })} options={['Any project', ...(dims.data?.projects.map((p) => p.name) ?? [])].map((v) => ({ value: v, label: v }))} />
            <SelectField label="Tell me" value={f.frequency} onChange={(e) => setForm({ ...f, frequency: e.target.value as Watch['frequency'] })} options={[{ value: 'digest', label: 'In a daily digest' }, { value: 'live', label: 'As it happens' }]} />
          </div>
        </>
      )}
    </Sheet>
  );
}
