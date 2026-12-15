import { useState } from 'react';
import type { AlertOp, Alert, Channel } from '../../features/data/types';
import { Button } from '../common/Button';
import { Checkbox, SelectField, TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useSoftDelete } from '../common/useSoftDelete';
import { useRepos } from '../context';
import { fromInput, toInput } from '../lens/goal';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { useDataResource, usePeople } from '../useData';
import type { SheetRequest } from './useSheets';

type Req = Extract<SheetRequest, { type: 'alert' }>;

const OPS: { value: AlertOp; label: string }[] = [
  { value: 'below', label: 'below' },
  { value: 'above', label: 'above' },
  { value: 'changes_by', label: 'changes by more than' },
];

const CHANNELS: { value: Channel; label: string }[] = [
  { value: 'app', label: 'In Data Intelligence and Brain' },
  { value: 'email', label: 'Email' },
  { value: 'whatsapp', label: 'WhatsApp' },
];

/**
 * Create an alert on a widget, or edit one: condition, slice, how often, who else, channels; pause, resume, delete.
 * "For" offers only slices the person sees, "Also tell" only people whose access covers the figure there (the server
 * refuses anyone else). AED is typed in millions, as everywhere.
 */
export function AlertSheet({ request, onClose }: { request: Req; onClose: () => void }) {
  const repos = useRepos();
  const toast = useToast();
  const softDelete = useSoftDelete();
  const { people, nameOf } = usePeople();
  const { sees } = usePersona();
  const w = useDataResource(`widget:${request.widget}`, () => repos.figures.widget(request.widget));
  const dims = useDataResource('dimensions', () => repos.figures.dimensions());
  const alerts = useDataResource('lens:alerts', () => repos.lens.alerts());
  const existing: Alert | undefined = request.alertId ? alerts.data?.find((a) => a.id === request.alertId) : undefined;
  const kpis = useDataResource('kpis', () => repos.figures.kpis());
  const kpi = kpis.data?.find((k) => k.id === w.data?.kpi);
  const unit = kpi?.unit ?? 'count';
  const editing = !!request.alertId;
  const [form, setForm] = useState<{ slice: string; op: AlertOp; value: string; frequency: Alert['frequency']; alsoTell: string; channels: Channel[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  /* The form starts from the alert being edited (once it has loaded) or from defaults. */
  const f = form ?? ((editing && !existing) || !kpi ? null : { slice: existing?.slice ?? 'Any project', op: existing?.op ?? 'below', value: toInput(existing?.value, unit), frequency: existing?.frequency ?? 'first_load', alsoTell: existing?.alsoTell[0] ?? '', channels: existing?.channels ?? ['app', 'email'] });
  const set = (patch: Partial<NonNullable<typeof f>>) => f && setForm({ ...f, ...patch });

  const at = f?.slice ?? 'Any project';
  const recipients = useDataResource(w.data ? `lens:recipients:${request.widget}:${at}` : null, () => repos.lens.alertRecipients(request.widget, at));
  const tellable = people.filter((p) => recipients.data?.includes(p.id));
  const cannotTell = !!f?.alsoTell && !!recipients.data && !recipients.data.includes(f.alsoTell);
  const slices = ['Any project', 'Group', ...(dims.data?.projects.map((p) => p.name) ?? [])].filter((v) => v === at || (!!kpi && sees(kpi, v === 'Any project' ? 'Group' : v)));

  const save = async () => {
    if (!f) return;
    const value = fromInput(f.value, unit);
    if (value === undefined) return setError('Give the value as a number.');
    if (cannotTell) return setError(`${nameOf(f.alsoTell)}’s access does not cover this figure there: choose someone else.`);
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
            <SelectField label="For" value={f.slice} onChange={(e) => set({ slice: e.target.value })} options={slices.map((v) => ({ value: v, label: v }))} />
            <SelectField label="Is" value={f.op} onChange={(e) => set({ op: e.target.value as AlertOp })} options={OPS} />
            <TextField label={`Value${unit === 'aed' ? ' (AED M)' : unit === 'pct' ? ' (%)' : unit === 'days' ? ' (days)' : ''}`} inputMode="decimal" value={f.value} onChange={(e) => set({ value: e.target.value })} placeholder="For example 85" error={error && /number/.test(error) ? error : null} />
          </div>
          <SelectField label="Check" value={f.frequency} onChange={(e) => set({ frequency: e.target.value as Alert['frequency'] })} options={[{ value: 'first_load', label: 'On the first load of each day' }, { value: 'every_load', label: 'On every load' }]} />
          <SelectField label="Also tell" value={f.alsoTell} onChange={(e) => set({ alsoTell: e.target.value })} options={[{ value: '', label: 'Nobody else' }, ...tellable.map((p) => ({ value: p.id, label: p.name })), ...(cannotTell ? [{ value: f.alsoTell, label: `${nameOf(f.alsoTell)} (access does not cover it)`, disabled: true }] : [])]} hint="Only people whose access covers this figure are told." />
          <fieldset className="di-fieldset inline">
            <legend>How</legend>
            {CHANNELS.map((c) => (
              <Checkbox key={c.value} label={c.label} checked={f.channels.includes(c.value)} onChange={(e) => set({ channels: e.target.checked ? [...f.channels, c.value] : f.channels.filter((x) => x !== c.value) })} />
            ))}
          </fieldset>
          <p className="di-small di-muted">Messages carry names and a direction, never the figure. You are told once two loads agree, and not again until it recovers.</p>
          {error && !/number/.test(error) ? <p className="di-alert" role="alert">{error}</p> : null}
        </>
      )}
    </Sheet>
  );
}
