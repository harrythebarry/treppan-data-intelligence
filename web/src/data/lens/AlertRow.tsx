import { useEffect, useRef, useState } from 'react';
import type { Alert, AlertOp, Channel, Kpi, Person, Widget } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { Button } from '../common/Button';
import { Checkbox, SelectField, TextField } from '../common/Field';
import { Tag } from '../common/Tag';
import { useToast } from '../common/toast';
import { useSoftDelete } from '../common/useSoftDelete';
import { useRepos } from '../context';
import { usePersona } from '../persona/usePersona';
import { useDataResource } from '../useData';
import { fmt } from '../widgets/format';
import { fromInput, toInput } from './goal';

const OP_LABEL: Record<AlertOp, string> = { below: 'below', above: 'above', changes_by: 'changes by more than' };
const CHANNEL_LABEL: Record<Channel, string> = { app: 'In the app', email: 'Email', whatsapp: 'WhatsApp' };
const FREQ_LABEL: Record<Alert['frequency'], string> = { first_load: 'First load of the day', every_load: 'Every load' };

/** "Any project" on an alert is the group's figure. */
const accessSlice = (slice: string) => (slice === 'Any project' ? 'Group' : slice);

/**
 * One of the person's alerts, edited in place: the slice, the condition, the value, how often and how they are
 * told. Pause and resume; delete with Undo. A condition on a figure the person no longer sees is not shown.
 * "For" offers only slices the person sees; "Also tell" only people whose access covers the figure on that slice
 * (the repository refuses anyone else). After a delete, `onRemoved` says where focus goes.
 */
export function AlertRow({ alert, kpi, widget, slices, people, nameOf, onRemoved }: { alert: Alert; kpi?: Kpi; widget?: Widget; slices: string[]; people: Person[]; nameOf: (id: string) => string; onRemoved?: () => void }) {
  const { lens } = useRepos();
  const toast = useToast();
  const softDelete = useSoftDelete();
  const { sees } = usePersona();
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const unit = kpi?.unit ?? 'count';
  const [form, setForm] = useState(() => ({ slice: alert.slice, op: alert.op, value: toInput(alert.value, unit), frequency: alert.frequency, alsoTell: alert.alsoTell[0] ?? '', channels: alert.channels }));
  const [error, setError] = useState<string | null>(null);
  const first = useRef<HTMLSelectElement>(null);
  const editBtn = useRef<HTMLButtonElement>(null);
  const wasEditing = useRef(false);
  /* The server leaves the value out when its owner no longer sees the figure. */
  const visible = !!kpi && Number.isFinite(alert.value) && sees(kpi, accessSlice(alert.slice));
  const title = widget?.title ?? kpi?.label ?? 'a figure';
  const forSlices = [...new Set([form.slice, ...slices])].filter((v) => !!kpi && sees(kpi, accessSlice(v)));
  const recipients = useDataResource(editing ? `lens:recipients:${alert.widget}:${form.slice}` : null, () => lens.alertRecipients(alert.widget, form.slice));
  const tellable = people.filter((p) => recipients.data?.includes(p.id));
  const cannotTell = !!form.alsoTell && !!recipients.data && !recipients.data.includes(form.alsoTell);

  useEffect(() => {
    if (editing) first.current?.focus();
    else if (wasEditing.current) editBtn.current?.focus();
    wasEditing.current = editing;
  }, [editing]);

  const startEdit = () => {
    setForm({ slice: alert.slice, op: alert.op, value: toInput(alert.value, unit), frequency: alert.frequency, alsoTell: alert.alsoTell[0] ?? '', channels: alert.channels });
    setError(null);
    setEditing(true);
  };
  const save = async () => {
    const value = fromInput(form.value, unit);
    if (value === undefined) return setError('Give the value as a number.');
    if (!form.channels.length) return setError('Choose at least one way to be told.');
    if (cannotTell) return setError(`${nameOf(form.alsoTell)}’s access does not cover this figure${form.slice === 'Any project' ? '' : ` on ${form.slice}`}: choose someone else.`);
    if (busy) return;
    setBusy(true);
    try {
      await lens.updateAlert(alert.id, { slice: form.slice, op: form.op, value, frequency: form.frequency, alsoTell: form.alsoTell ? [form.alsoTell] : [], channels: form.channels }, alert.version);
      toast.show(`Alert on “${title}” saved`);
      setEditing(false);
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };
  const toggle = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await lens.updateAlert(alert.id, { status: alert.status === 'on' ? 'paused' : 'on' }, alert.version);
      toast.show(alert.status === 'on' ? `Alert on “${title}” paused` : `Alert on “${title}” resumed`);
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    const done = await softDelete({
      confirm: { title: 'Delete this alert?', body: `You will no longer be told about “${title}”. You can undo this, or restore it from Recently deleted for 30 days.`, lost: ['The condition, who else is told and how'], confirmLabel: 'Delete alert' },
      remove: () => lens.removeAlert(alert.id, alert.version),
      restore: () => lens.restoreAlert(alert.id),
      done: `Alert on “${title}” deleted`,
    });
    if (done) onRemoved?.();
  };

  if (editing) {
    return (
      <tr className="di-editrow">
        <td>
          <b className="di-strong">{kpi?.label ?? title}</b>
          <div className="di-small di-muted">on {title}</div>
        </td>
        <td colSpan={5}>
          <form
            className="di-stack"
            aria-label={`Edit the alert on ${title}`}
            onSubmit={(e) => {
              e.preventDefault();
              void save();
            }}
          >
            <div className="di-grid di-alert-edit">
              <SelectField ref={first} label="For" value={form.slice} onChange={(e) => setForm({ ...form, slice: e.target.value })} options={forSlices.map((v) => ({ value: v, label: v }))} />
              <SelectField label="Is" value={form.op} onChange={(e) => setForm({ ...form, op: e.target.value as AlertOp })} options={(Object.keys(OP_LABEL) as AlertOp[]).map((o) => ({ value: o, label: OP_LABEL[o] }))} />
              <TextField label={`Value${unit === 'aed' ? ' (AED M)' : unit === 'pct' ? ' (%)' : ''}`} inputMode="decimal" value={form.value} onChange={(e) => setForm({ ...form, value: e.target.value })} error={error && /number/.test(error) ? error : null} />
              <SelectField label="Check" value={form.frequency} onChange={(e) => setForm({ ...form, frequency: e.target.value as Alert['frequency'] })} options={(Object.keys(FREQ_LABEL) as Alert['frequency'][]).map((f) => ({ value: f, label: FREQ_LABEL[f] }))} />
              <SelectField
                label="Also tell"
                value={form.alsoTell}
                onChange={(e) => setForm({ ...form, alsoTell: e.target.value })}
                options={[
                  { value: '', label: 'Nobody else' },
                  ...tellable.map((p) => ({ value: p.id, label: p.name })),
                  ...(cannotTell ? [{ value: form.alsoTell, label: `${nameOf(form.alsoTell)} (access does not cover it)`, disabled: true }] : []),
                ]}
                hint="Only people whose access covers this figure."
              />
            </div>
            <fieldset className="di-fieldset inline">
              <legend>How</legend>
              {(['app', 'email', 'whatsapp'] as Channel[]).map((c) => (
                <Checkbox key={c} label={CHANNEL_LABEL[c]} checked={form.channels.includes(c)} onChange={(e) => setForm({ ...form, channels: e.target.checked ? [...form.channels, c] : form.channels.filter((x) => x !== c) })} />
              ))}
            </fieldset>
            {error && !/number/.test(error) ? (
              <p className="di-alert" role="alert">
                {error}
              </p>
            ) : null}
            <div className="di-row tight">
              <Button type="submit" variant="primary" size="sm" aria-busy={busy || undefined}>
                Save
              </Button>
              <Button size="sm" onClick={() => setEditing(false)}>
                Cancel
              </Button>
            </div>
          </form>
        </td>
      </tr>
    );
  }

  return (
    <tr>
      <td>
        <b className="di-strong">{kpi?.label ?? title}</b>
        <div className="di-small di-muted">on {title}</div>
      </td>
      <td>{visible ? `${alert.slice}, ${OP_LABEL[alert.op]} ${fmt(alert.value, unit)}` : <AccessLock>condition not shown</AccessLock>}</td>
      <td className="di-muted">{FREQ_LABEL[alert.frequency]}</td>
      <td>{['You', ...alert.alsoTell.map(nameOf)].join(' · ')}</td>
      <td className="di-muted">{alert.channels.map((c) => CHANNEL_LABEL[c]).join(' · ')}</td>
      <td>
        <Tag tone={alert.status === 'on' ? 'green' : 'gray'}>{alert.status === 'on' ? 'On' : 'Paused'}</Tag>
      </td>
      <td className="r">
        <div className="di-row tight end" role="group" aria-label={`Actions on the alert on ${title}`}>
          <Button ref={editBtn} size="sm" disabled={!visible} onClick={startEdit}>
            Edit
          </Button>
          <Button size="sm" aria-busy={busy || undefined} onClick={() => void toggle()}>
            {alert.status === 'on' ? 'Pause' : 'Resume'}
          </Button>
          <Button size="sm" variant="danger" onClick={() => void remove()}>
            Delete
          </Button>
        </div>
      </td>
    </tr>
  );
}
