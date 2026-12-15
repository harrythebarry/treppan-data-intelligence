import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import type { Signal, Widget } from '../../features/data/types';
import { Button } from '../common/Button';
import { TextArea, TextField } from '../common/Field';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { useSheets } from '../sheets/useSheets';
import { day, signalActions, snoozeUntil, tomorrowInput } from './signals';

type Mode = 'idle' | 'dismiss' | 'snooze';

/**
 * Acting on a signal: Open a Dataroom, Raise task, Evidence, and by its state Acknowledge, Dismiss with a reason,
 * Snooze until a date, or Reopen. A dismissal needs its reason; a snooze needs a day after today.
 *
 * Focus: Cancel on a form returns to the button that opened it. After an action the button the person used is gone
 * (the state changed), so `onDone` is where focus goes (the signal's heading). Buttons stay enabled while busy
 * (`aria-busy`, and a second press is ignored), so focus never drops to the page.
 */
export function SignalActions({ signal, widget, onDone }: { signal: Signal; widget?: Widget; onDone?: () => void }) {
  const { lens, rooms } = useRepos();
  const toast = useToast();
  const sheets = useSheets();
  const navigate = useNavigate();
  const { can } = usePersona();
  const [mode, setMode] = useState<Mode>('idle');
  const [reason, setReason] = useState('');
  const [until, setUntil] = useState(tomorrowInput());
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const reasonRef = useRef<HTMLTextAreaElement>(null);
  const untilRef = useRef<HTMLInputElement>(null);
  const group = useRef<HTMLDivElement>(null);
  /** The button a form was opened from: focus goes back to it when the form closes. */
  const returnTo = useRef<Mode | null>(null);
  const acts = signalActions(signal.state);

  /* The detail is keyed by the signal, so another signal starts with fresh forms. */
  useEffect(() => {
    if (mode === 'dismiss') reasonRef.current?.focus();
    else if (mode === 'snooze') untilRef.current?.focus();
    else if (returnTo.current) {
      group.current?.querySelector<HTMLElement>(`[data-act="${returnTo.current}"]`)?.focus();
      returnTo.current = null;
    }
  }, [mode]);

  const openForm = (m: Mode) => {
    returnTo.current = m;
    setMode(m);
  };
  const close = () => {
    setMode('idle');
    setError(null);
  };
  const act = async (write: () => Promise<unknown>, done: string) => {
    if (busy) return;
    setBusy(true);
    try {
      await write();
      toast.show(done);
      returnTo.current = null;
      setMode('idle');
      setReason('');
      setError(null);
      onDone?.();
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };
  const dismiss = () => {
    if (!reason.trim()) return setError('Say why: the reason is kept for the audit.');
    void act(() => lens.dismiss(signal.id, reason.trim()), 'Signal dismissed. This slice stays quiet for 30 days');
  };
  const snooze = () => {
    const iso = snoozeUntil(until);
    if (!iso || until < tomorrowInput()) return setError('Choose a day after today.');
    void act(() => lens.snooze(signal.id, iso), `Signal snoozed until ${day(iso)}`);
  };
  const openRoom = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const list = await rooms.list();
      const existing = list.find((r) => r.subject.kind === 'signal' && r.subject.ref === signal.id && r.state !== 'archived');
      const room = existing ?? (await rooms.create({ title: signal.headline, subject: { kind: 'signal', ref: signal.id }, kpi: signal.kpi, slice: signal.slice }));
      toast.show(existing ? 'This signal already has a room: opened it' : 'Room opened on this signal');
      navigate(dataPaths.room(room.id));
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };

  if (signal.state === 'lens_removed' || signal.state === 'resolved') {
    return (
      <div className="di-stack">
        <p className="di-note">{signal.state === 'lens_removed' ? 'Its lens was removed. The signal is closed and its history is kept.' : 'The objective holds again on two loads. The signal is closed.'}</p>
        <div className="di-row tight">
          <Button size="sm" onClick={() => sheets.open({ type: 'evidence', kpi: signal.kpi, slice: signal.slice })}>
            Evidence
          </Button>
        </div>
      </div>
    );
  }

  if (mode === 'dismiss') {
    return (
      <form
        className="di-stack di-sig-form"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          dismiss();
        }}
      >
        <TextArea ref={reasonRef} label="Why dismiss it? The reason is kept, and this slice stays quiet for 30 days" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="For example: known, the broker plan covers it" error={error} required aria-required="true" />
        <div className="di-row tight">
          <Button type="submit" variant="primary" aria-busy={busy || undefined}>
            Dismiss
          </Button>
          <Button onClick={close}>Cancel</Button>
        </div>
      </form>
    );
  }
  if (mode === 'snooze') {
    return (
      <form
        className="di-stack di-sig-form"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          snooze();
        }}
      >
        <TextField ref={untilRef} type="date" label="Snooze until. It comes back on that day’s first load, or sooner if it gets worse" value={until} min={tomorrowInput()} onChange={(e) => setUntil(e.target.value)} error={error} required />
        <div className="di-row tight">
          <Button type="submit" variant="primary" aria-busy={busy || undefined}>
            Snooze
          </Button>
          <Button onClick={close}>Cancel</Button>
        </div>
      </form>
    );
  }

  return (
    <div className="di-row tight" role="group" aria-label="Act on this signal" ref={group}>
      {can('rooms') ? (
        <Button variant="primary" size="sm" aria-busy={busy || undefined} onClick={() => void openRoom()}>
          Open a Dataroom
        </Button>
      ) : null}
      <Button size="sm" disabled={!widget} title={widget ? undefined : 'No widget shows this KPI yet'} onClick={() => widget && sheets.open({ type: 'raiseTask', widget: widget.id, slice: signal.slice, signal: signal.id })}>
        Raise task
      </Button>
      <Button size="sm" onClick={() => sheets.open({ type: 'evidence', kpi: signal.kpi, slice: signal.slice })}>
        Evidence
      </Button>
      {acts.acknowledge ? (
        <Button size="sm" aria-busy={busy || undefined} onClick={() => void act(() => lens.acknowledge(signal.id), 'Acknowledged: you are on it')}>
          Acknowledge
        </Button>
      ) : null}
      {acts.reopen ? (
        <Button size="sm" aria-busy={busy || undefined} onClick={() => void act(() => lens.reopen(signal.id), 'Signal reopened')}>
          Reopen
        </Button>
      ) : null}
      {acts.dismiss ? (
        <Button size="sm" variant="ghost" data-act="dismiss" onClick={() => openForm('dismiss')}>
          Dismiss…
        </Button>
      ) : null}
      {acts.snooze ? (
        <Button size="sm" variant="ghost" data-act="snooze" onClick={() => openForm('snooze')}>
          Snooze until…
        </Button>
      ) : null}
    </div>
  );
}
