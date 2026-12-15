import { ChartColumn, Paperclip, X } from 'lucide-react';
import { useRef, useState } from 'react';
import type { DataAttachment, DataAttachmentInput, EvidenceRef } from '../../features/data/types';
import { Button } from '../common/Button';
import { TextArea } from '../common/Field';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { AddDataSheet } from './AddDataSheet';
import { DataCard } from './DataCard';
import { EvidenceSheet } from './EvidenceSheet';
import { ProposeSheet } from './ProposeSheet';
import { useRoom } from './roomContext';
import { evidenceKey, wouldBeHeld } from './rules';

type Open = 'evidence' | 'data' | 'propose' | null;

/**
 * The reply box: write, attach evidence, add data (a snapshot or a live figure), propose the text as the decision,
 * and post. A reply stating a figure without evidence is posted held, and says so before it is posted.
 */
export function Composer() {
  const { room } = useRoom();
  const { rooms } = useRepos();
  const toast = useToast();
  const [text, setText] = useState('');
  const [evidence, setEvidence] = useState<EvidenceRef[]>([]);
  const [data, setData] = useState<{ input: DataAttachmentInput; preview: DataAttachment } | null>(null);
  const [sheet, setSheet] = useState<Open>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  /* Holds within the same tick too: Ctrl/⌘+Enter pressed twice must post once. */
  const inFlight = useRef(false);
  const { choices } = useRoom();
  const held = wouldBeHeld(text, evidence.length, !!data);
  /* A recorded decision (the room was reopened) can be superseded by a new proposal; a proposed one cannot. */
  const decisionOpen = !!room.decision && !room.decision.withdrawnAt && !room.decision.recordedAt;

  const post = async () => {
    if (inFlight.current) return;
    if (!text.trim() && !data) return setError('Write something, or add data, first.');
    inFlight.current = true;
    setError(null);
    setBusy(true);
    try {
      const m = await rooms.post(room.id, { ...(text.trim() ? { text: text.trim() } : {}), evidence, ...(data ? { data: data.input } : {}) });
      setText('');
      setEvidence([]);
      setData(null);
      if (m.held) toast.show('Posted and held: it states a figure. Attach evidence or check the claim to release it');
    } catch (e) {
      toast.error(e);
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };

  return (
    <div className="di-room-composer">
      <TextArea
        label="Reply"
        rows={2}
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          setError(null);
        }}
        placeholder="Write to the room"
        error={error}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
            e.preventDefault();
            void post();
          }
        }}
      />
      {data ? (
        <div className="di-room-att">
          <span className="di-row center between">
            <span className="di-small di-muted">Data in this message</span>
            <Button size="sm" variant="ghost" icon={<X size={14} aria-hidden="true" />} onClick={() => setData(null)}>
              Remove data
            </Button>
          </span>
          <DataCard data={data.preview} />
        </div>
      ) : null}
      {evidence.length ? (
        <div className="di-chips" aria-label="Evidence attached to this reply">
          {evidence.map((e) => (
            <span key={evidenceKey(e)} className="di-chip">
              {e.label}
              <button type="button" className="di-wbtn" aria-label={`Remove evidence: ${e.label}`} onClick={() => setEvidence((xs) => xs.filter((x) => evidenceKey(x) !== evidenceKey(e)))}>
                <X size={12} aria-hidden="true" />
              </button>
            </span>
          ))}
        </div>
      ) : null}
      {held ? (
        <p className="di-warn" role="status">
          This reply states a figure. Attach evidence or add data, or it is held until you do (or check the claim).
        </p>
      ) : null}
      <div className="di-row center tight">
        <Button size="sm" on={!!evidence.length} icon={<Paperclip size={14} aria-hidden="true" />} onClick={() => setSheet('evidence')}>
          {evidence.length ? `Evidence attached (${evidence.length})` : 'Attach evidence'}
        </Button>
        <Button size="sm" on={!!data} icon={<ChartColumn size={14} aria-hidden="true" />} onClick={() => setSheet('data')}>
          {data ? 'Change data' : 'Add data'}
        </Button>
        <Button size="sm" disabled={decisionOpen} title={decisionOpen ? 'A decision is already proposed' : undefined} onClick={() => setSheet('propose')}>
          Propose as the decision
        </Button>
        <span className="di-grow" />
        <span className="di-note">Ctrl or ⌘ + Enter posts</span>
        <Button variant="primary" disabled={busy} onClick={() => void post()}>
          Post
        </Button>
      </div>
      {decisionOpen ? <span className="di-note">A decision is proposed. Its proposer can withdraw it before another is proposed.</span> : null}
      {sheet === 'evidence' ? (
        <EvidenceSheet
          title="Attach evidence"
          choices={choices}
          selected={evidence}
          confirmLabel="Attach"
          onClose={() => setSheet(null)}
          onDone={(picked) => {
            setEvidence(picked);
            setSheet(null);
          }}
        />
      ) : null}
      {sheet === 'data' ? (
        <AddDataSheet
          room={room}
          initial={data?.input ?? null}
          onClose={() => setSheet(null)}
          onAdd={(input, preview) => {
            setData({ input, preview });
            setSheet(null);
          }}
        />
      ) : null}
      {sheet === 'propose' ? <ProposeSheet room={room} choices={choices} initialText={text} onClose={() => setSheet(null)} onProposed={() => setText('')} /> : null}
    </div>
  );
}
