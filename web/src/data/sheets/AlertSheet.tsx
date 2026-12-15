import { useState } from 'react';
import type { AlertOp, Alert, Channel } from '../../features/data/types';
import { Button } from '../common/Button';
import { Checkbox, SelectField, TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useSoftDelete } from '../common/useSoftDelete';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { useDataResource, usePeople } from '../useData';
import type { SheetRequest } from './useSheets';

type Req = Extract<SheetRequest, { type: 'alert' }>;

const OPS: { value: AlertOp; label: string }[] = [
  { value: 'below', label: 'below' },
  { value: 'above', label: 'above' },
  { value: 'changes_by', label: 'changes by more than' },
];

/** Create an alert on a widget, or edit one: condition, slice, how often, who else, channels; pause, resume, delete. */
export function AlertSheet({ request, onClose }: { request: Req; onClose: () => void }) {
  const repos = useRepos();
  const toast = useToast();
  const softDelete = useSoftDelete();
  const { people } = usePeople();
  const w = useDataResource(`widget:${request.widget}`, () => repos.figures.widget(request.widget));
  const dims = useDataResource('dimensions', () => repos.figures.dimensions());
  const alerts = useDataResource('lens:alerts', () => repos.lens.alerts());
  const existing: Alert | undefined = request.alertId ? alerts.data?.find((a) => a.id === request.alertId) : undefined;
  const editing = !!request.alertId;
  const [form, setForm] = useState<{ slice: string; op: AlertOp; value: string; frequency: Alert['frequency']; alsoTell: string; channels: Channel[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  /* The form starts from the alert being edited (once it has loaded) or from defaults. */
  const f = form ?? (editing && !existing ? null : { slice: existing?.slice ?? 'Any project', op: existing?.op ?? 'below', value: existing ? String(existing.value) : '', frequency: existing?.frequency ?? 'first_load', alsoTell: existing?.alsoTell[0] ?? '', channels: existing?.channels ?? ['app', 'email'] });
  const set = (patch: Partial<NonNullable<typeof f>>) => f && setForm({ ...f, ...patch });

  const save = async () => {
    if (!f) return;
    const value = Number(f.value.replace(/[%,\s]/g, ''));
    if (!f.value.trim() || !Number.isFinite(value)) return setError('Give the value as a number.');
    if (!f.channels.length) return setError('Choose at least one way to be told.');
    setError(null);
    setBusy(true);
    const input = { slice: f.slice, op: f.op, value, frequency: f.frequency, alsoTell: f.alsoTell ? [f.alsoTell] : [], channels: f.channels };
    try {
      if (existing) await repos.lens.updateAlert(existing.id, input, existing.version);
      else await repos.lens.createAlert({ widget: request.widget, ...input });
      toast.show(existing ? 'Alert saved' : 'Alert set', { link: { label: 'My alerts', to: dataPaths.alerts } });
      onClose();
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };
  const pause = async () => {
    if (!existing) return;
    try {
      await repos.lens.updateAlert(existing.id, { status: existing.status === 'on' ? 'paused' : 'on' }, existing.version);
      toast.show(existing.status === 'on' ? 'Alert paused' : 'Alert resumed');
      onClose();
    } catch (e) {
      toast.error(e);
    }
  };
  const remove = async () => {
    if (!existing) return;
    const done = await softDelete({
      confirm: { title: 'Delete this alert?', body: `You will no longer be told about “${w.data?.title ?? 'this figure'}”.`, lost: ['The condition and who else is told'], confirmLabel: 'Delete alert' },
      remove: () => repos.lens.removeAlert(existing.id, existing.version),
      restore: () => repos.lens.restoreAlert(existing.id),
      done: 'Alert deleted',
    });
    if (done) onClose();
  };

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={editing ? 'Edit alert' : 'Set an alert'}
      footer={
        <>
          {existing ? (
            <>
              <Button variant="danger" onClick={() => void remove()} style={{ marginInlineEnd: 'auto' }}>
                Delete
              </Button>
              <Button onClick={() => void pause()}>{existing.status === 'on' ? 'Pause' : 'Resume'}</Button>
            </>
          ) : (
            <Button onClick={onClose}>Cancel</Button>
          )}
          <Button variant="primary" disabled={!f || busy} onClick={() => void save()}>
            {editing ? 'Save changes' : 'Save alert'}
          </Button>
        </>
      }
    >
      <p className="di-muted">An alert is yours. It tells you, and anyone you add, when a condition is met, and counts toward the five data items a day.</p>
      {!f ? (
        <div className="di-skel" style={{ height: 120 }} aria-hidden="true" />
      ) : (
        <>
          <div className="di-grid di-g-2">
            <TextField label="When" value={w.data?.title ?? ''} readOnly />
            <SelectField label="For" value={f.slice} onChange={(e) => set({ slice: e.target.value })} options={['Any project', 'Group', ...(dims.data?.projects.map((p) => p.name) ?? [])].map((v) => ({ value: v, label: v }))} />
            <SelectField label="Is" value={f.op} onChange={(e) => set({ op: e.target.value as AlertOp })} options={OPS} />
            <TextField label="Value" inputMode="decimal" value={f.value} onChange={(e) => set({ value: e.target.value })} placeholder="For example 85" error={error && /number/.test(error) ? error : null} />
          </div>
          <SelectField label="Check" value={f.frequency} onChange={(e) => set({ frequency: e.target.value as Alert['frequency'] })} options={[{ value: 'first_load', label: 'On the first load of each day' }, { value: 'every_load', label: 'On every load' }]} />
          <SelectField label="Also tell" value={f.alsoTell} onChange={(e) => set({ alsoTell: e.target.value })} options={[{ value: '', label: 'Nobody else' }, ...people.map((p) => ({ value: p.id, label: p.name }))]} hint="Only people whose access covers this figure are told." />
          <fieldset className="di-fieldset inline">
            <legend>How</legend>
            {(['app', 'email'] as Channel[]).map((c) => (
              <Checkbox key={c} label={c === 'app' ? 'In Data Intelligence and Brain' : 'Email'} checked={f.channels.includes(c)} onChange={(e) => set({ channels: e.target.checked ? [...f.channels, c] : f.channels.filter((x) => x !== c) })} />
            ))}
            <Checkbox label="WhatsApp (stage 2)" disabled checked={false} onChange={() => undefined} />
          </fieldset>
          {error && !/number/.test(error) ? <p className="di-alert" role="alert">{error}</p> : null}
        </>
      )}
    </Sheet>
  );
}
