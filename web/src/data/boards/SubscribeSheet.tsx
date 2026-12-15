import { useState } from 'react';
import { describeError } from '../../features/data/errors';
import type { BoardsExtended } from '../../features/data/http/boards';
import type { Board, BoardSubscription, Cadence, SendChannel } from '../../features/data/types';
import { Button } from '../common/Button';
import { Checkbox, SelectField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { CADENCE, sendingWords, WEEKDAYS } from './extendedRules';
import { useSubscriptions } from './useExtended';

const HOURS = Array.from({ length: 24 }, (_, h) => ({ value: String(h), label: `${String(h).padStart(2, '0')}:00` }));

/** A board sent to the person on a schedule, or (with no board) their weekly brief: a link, and what went up or down. */
export function SubscribeSheet({ board, x, onClose }: { board: Board | null; x: BoardsExtended; onClose: () => void }) {
  const subs = useSubscriptions(x);
  const held = subs.data?.find((s) => (board ? s.board === board.id : s.kind === 'weekly_brief'));
  return (
    <Sheet open onOpenChange={(o) => !o && onClose()} title={board ? 'Subscribe to this board' : 'Your weekly brief'}>
      {subs.data ? (
        <Form key={held?.version ?? 0} board={board} held={held} x={x} reload={subs.reload} onClose={onClose} />
      ) : subs.error ? (
        <p className="di-alert" role="alert">
          {describeError(subs.error)}
        </p>
      ) : (
        <div className="di-skel" style={{ height: 160 }} aria-busy="true" />
      )}
    </Sheet>
  );
}

function Form({ board, held, x, reload, onClose }: { board: Board | null; held?: BoardSubscription; x: BoardsExtended; reload: () => Promise<unknown>; onClose: () => void }) {
  const toast = useToast();
  const [cadence, setCadence] = useState<Cadence>(held?.cadence ?? 'weekly');
  const [weekday, setWeekday] = useState(held?.weekday ?? 0);
  const [hour, setHour] = useState(held?.hour ?? 8);
  const [channels, setChannels] = useState<SendChannel[]>(held?.channels ?? ['app']);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const toggle = (c: SendChannel) => setChannels((now) => (now.includes(c) ? now.filter((k) => k !== c) : [...now, c]));

  const run = async (step: () => Promise<unknown>, done: string) => {
    setBusy(true);
    setError(null);
    try {
      await step();
      await reload();
      toast.show(done);
      onClose();
    } catch (e) {
      setError(describeError(e));
    } finally {
      setBusy(false);
    }
  };
  const input = { cadence, hour, channels, ...(cadence === 'weekly' ? { weekday } : {}) };
  return (
    <>
      <p className="di-muted">
        {board ? `“${board.title}”: a` : 'The boards you follow, in one message: a'} link, and which figures went up or down. It never says an amount; open the app for that.
      </p>
      {held?.status === 'stopped' ? (
        <p className="di-alert" role="alert">
          It stopped: {held.reason} Save to start it again.
        </p>
      ) : null}
      {board ? <SelectField label="How often" value={cadence} options={(Object.keys(CADENCE) as Cadence[]).map((c) => ({ value: c, label: CADENCE[c] }))} onChange={(e) => setCadence(e.target.value as Cadence)} /> : null}
      {cadence === 'weekly' ? <SelectField label="On" value={String(weekday)} options={WEEKDAYS.map((d, i) => ({ value: String(i), label: d }))} onChange={(e) => setWeekday(Number(e.target.value))} /> : null}
      <SelectField label="At (Dubai time)" value={String(hour)} options={HOURS} onChange={(e) => setHour(Number(e.target.value))} />
      <fieldset className="di-box pad">
        <legend className="di-small">Send it</legend>
        <Checkbox label="In the app" checked={channels.includes('app')} onChange={() => toggle('app')} />
        <Checkbox label="By email" checked={channels.includes('email')} onChange={() => toggle('email')} />
        <Checkbox label="By WhatsApp" checked={channels.includes('whatsapp')} onChange={() => toggle('whatsapp')} />
      </fieldset>
      {error ? (
        <p className="di-alert" role="alert">
          {error}
        </p>
      ) : null}
      <span className="di-note">{channels.length ? sendingWords(input) : 'Choose at least one way to receive it.'}</span>
      <div className="di-row center tight">
        <Button variant="primary" disabled={busy || !channels.length} onClick={() => void run(() => x.subscribe(board?.id ?? null, input), held ? 'Saved' : 'Subscribed')}>
          {held ? 'Save' : 'Subscribe'}
        </Button>
        {held ? (
          <Button disabled={busy} onClick={() => void run(() => x.unsubscribe(held.id, held.version), 'It is no longer sent to you')}>
            Stop sending
          </Button>
        ) : null}
      </div>
    </>
  );
}
