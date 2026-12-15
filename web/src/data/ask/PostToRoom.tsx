import { useState } from 'react';
import type { AskAnswer } from '../../features/data/types';
import { Button } from '../common/Button';
import { SelectField } from '../common/Field';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { useDataResource } from '../useData';

/** Posts an answer to one of the person's open rooms. The engine takes it by its id, and cuts it for each reader. */
export function PostToRoom({ answer, onDone }: { answer: AskAnswer; onDone: () => void }) {
  const { rooms } = useRepos();
  const toast = useToast();
  const list = useDataResource('ask:rooms', async () => (await rooms.list()).filter((r) => r.state !== 'closed' && r.state !== 'archived'));
  const [room, setRoom] = useState('');
  const [busy, setBusy] = useState(false);
  const open = list.data ?? [];
  const chosen = room || open[0]?.id || '';

  const post = async () => {
    setBusy(true);
    const { route, title, value, note, widget } = answer;
    try {
      await rooms.post(chosen, answer.id ? { answer: answer.id, evidence: [] } : { card: { route, title, value, note, widget }, evidence: answer.kpi ? [{ kind: 'figure', ref: answer.kpi, label: title }] : [] });
      toast.show(`Answer posted to ${open.find((r) => r.id === chosen)?.title ?? 'the room'}`);
      onDone();
    } catch (e) {
      toast.error(e);
      setBusy(false);
    }
  };

  if (list.error) return <p className="di-note">Your rooms could not be read. Try again.</p>;
  if (!list.data) return <div className="di-skel" style={{ height: 40 }} aria-hidden="true" />;
  if (!open.length) return <p className="di-note">You are in no open Dataroom.</p>;
  return (
    <div className="di-row tight di-ask-post">
      <SelectField label="Room" value={chosen} onChange={(e) => setRoom(e.target.value)} options={open.map((r) => ({ value: r.id, label: r.title }))} />
      <Button size="sm" variant="primary" disabled={busy} onClick={() => void post()}>
        {busy ? 'Posting…' : 'Post'}
      </Button>
    </div>
  );
}
