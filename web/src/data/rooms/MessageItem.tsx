import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import type { Message } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { Button } from '../common/Button';
import { TextArea } from '../common/Field';
import { Tag } from '../common/Tag';
import { useToast } from '../common/toast';
import { useSoftDelete } from '../common/useSoftDelete';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { AnswerCard } from '../sheets/AnswerCard';
import { usePeople } from '../useData';
import { ClaimVerdict } from './ClaimVerdict';
import { DataCard } from './DataCard';
import { EvidenceSheet } from './EvidenceSheet';
import { useRoom } from './roomContext';
import { dateTime, evidenceKey } from './rules';

/**
 * One message in the thread. Its author may edit or delete it while the room is open (a deleted message keeps its
 * place: "Message deleted"). A message stating a figure without evidence is held: its author sees why and can attach
 * evidence or check the claim; others see that it is held.
 */
export function MessageItem({ message: m }: { message: Message }) {
  const { room, me, open, choices } = useRoom();
  const { rooms } = useRepos();
  const { can } = usePersona();
  const { nameOf, personOf } = usePeople();
  const toast = useToast();
  const softDelete = useSoftDelete();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(m.text ?? '');
  const [error, setError] = useState<string | null>(null);
  const [attach, setAttach] = useState(false);
  const [busy, setBusy] = useState(false);
  const editBtn = useRef<HTMLButtonElement>(null);
  const wasEditing = useRef(false);
  const mine = m.author === me && !m.deletedAt;
  const p = personOf(m.author);

  /* Focus goes back to Edit once the edit is saved or cancelled. */
  useEffect(() => {
    if (wasEditing.current && !editing) editBtn.current?.focus();
    wasEditing.current = editing;
  }, [editing]);

  const save = async () => {
    if (!text.trim() && !m.card && !m.data) return setError('A message cannot be empty: delete it instead.');
    setBusy(true);
    try {
      const out = await rooms.editMessage(room.id, m.id, text);
      setEditing(false);
      setError(null);
      toast.show(out.held ? 'Message edited. It states a figure, so it is held until it has evidence' : 'Message edited');
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };
  const remove = () =>
    softDelete({
      confirm: { title: 'Delete your message?', body: 'It is removed for everyone; the thread shows “Message deleted” in its place.', confirmLabel: 'Delete message' },
      remove: () => rooms.deleteMessage(room.id, m.id),
      restore: () => rooms.restoreMessage(room.id, m.id),
      done: 'Message deleted',
    });
  const check = async () => {
    setBusy(true);
    try {
      const out = await rooms.checkClaim(room.id, m.id);
      /* The data engine answers with a check that is running; the mocks send the claim to a case at once. */
      if (out.check) return toast.show('Checking the claim against the data. The result appears on your message');
      toast.show('Claim sent to Evidence Intelligence. The message is released', can('evidence') && out.claim ? { link: { label: 'See the case', to: dataPaths.evidenceCase(out.claim) } } : {});
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };

  const meta: string[] = [dateTime(m.at)];
  if (m.card || m.cardHidden) meta.push('posted from a private Ask');
  if (m.evidence.length && !m.deletedAt) meta.push(`evidence attached (${m.evidence.length})`);
  if (m.editedAt && !m.deletedAt) meta.push('edited');

  let body;
  if (m.deletedAt) body = <span className="di-room-gone">Message deleted</span>;
  else if (editing) {
    body = (
      <form
        className="di-stack"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <TextArea
          label="Edit your message"
          rows={2}
          value={text}
          onChange={(e) => setText(e.target.value)}
          error={error}
          autoFocus
          onKeyDown={(e) => {
            if (e.key === 'Escape') {
              e.stopPropagation();
              setEditing(false);
            }
          }}
        />
        <div className="di-row tight">
          <Button size="sm" variant="primary" type="submit" disabled={busy}>
            Save
          </Button>
          <Button size="sm" onClick={() => setEditing(false)}>
            Cancel
          </Button>
        </div>
      </form>
    );
  } else {
    body = (
      <>
        {m.text ? <p className="di-room-text">{m.text}</p> : null}
        {m.textHidden ? <AccessLock>A message stating figures outside your data access.</AccessLock> : null}
        {m.held && !mine ? <p className="di-note">{open ? 'A message here is held: it states a figure and waits for evidence or a claim check.' : 'A message here was still held when the room closed: it stated a figure without evidence.'}</p> : null}
        {m.held && mine ? (
          <div className="di-warn di-room-held" role="note">
            <span className="di-grow">{!open ? 'Held when the room closed: it states a figure without evidence, so the others never saw it.' : m.check?.state === 'done' ? 'Still held: the data could not settle this figure. Attach evidence, or say it another way.' : 'Held: it states a figure without evidence. Others see it once you attach evidence or check the claim.'}</span>
            {open && m.check?.state !== 'checking' ? (
              <>
                <Button size="sm" onClick={() => setAttach(true)} disabled={busy}>
                  Attach evidence
                </Button>
                <Button size="sm" onClick={() => void check()} disabled={busy}>
                  {m.check ? 'Check again' : 'Check the claim'}
                </Button>
              </>
            ) : null}
          </div>
        ) : null}
        {m.card ? <AnswerCard card={m.card} /> : null}
        {m.cardHidden ? <AccessLock>An answer card was posted here, on figures your role does not include.</AccessLock> : null}
        {m.data ? <DataCard data={m.data} /> : null}
        {m.evidence.length ? (
          <div className="di-chips" aria-label="Evidence">
            {m.evidence.map((e, i) => (
              <Tag key={`${i}:${evidenceKey(e)}`} tone="gray">{e.hidden ? e.label : `Evidence: ${e.label}`}</Tag>
            ))}
          </div>
        ) : null}
        {m.check ? <ClaimVerdict check={m.check} /> : null}
        {m.claim && m.check ? (
          <Link className="di-small" to={dataPaths.evidenceCase(m.claim)}>
            See the Evidence case
          </Link>
        ) : m.claim ? (
          <span className="di-small di-muted">
            Claim check started ·{' '}
            {can('evidence') ? <Link to={dataPaths.evidenceCase(m.claim)}>see the case</Link> : 'in Evidence Intelligence'}
          </span>
        ) : null}
      </>
    );
  }

  return (
    <li className="di-room-msg" aria-label={`Message from ${nameOf(m.author)}`}>
      <span className="di-av" aria-hidden="true">
        {p?.initials ?? '?'}
      </span>
      <div className="di-grow di-stack" style={{ gap: 4 }}>
        <span className="di-row center tight di-small di-muted">
          <b className="di-room-who">{nameOf(m.author)}</b>
          <span>{meta.join(' · ')}</span>
          {m.held ? <Tag tone="amber">Held</Tag> : null}
          {mine && open && !editing ? (
            <span className="di-room-tools">
              {m.text !== undefined ? (
                <button
                  ref={editBtn}
                  type="button"
                  className="di-btn ghost sm"
                  onClick={() => {
                    setText(m.text ?? '');
                    setError(null);
                    setEditing(true);
                  }}
                  aria-label="Edit your message"
                >
                  Edit
                </button>
              ) : null}
              <button type="button" className="di-btn ghost sm" onClick={() => void remove()} aria-label="Delete your message">
                Delete
              </button>
            </span>
          ) : null}
        </span>
        {body}
      </div>
      {attach ? (
        <EvidenceSheet
          title="Attach evidence to your message"
          choices={choices}
          selected={m.evidence}
          confirmLabel="Attach and release"
          busy={busy}
          onClose={() => setAttach(false)}
          onDone={async (picked) => {
            setBusy(true);
            try {
              await rooms.attachEvidence(room.id, m.id, picked);
              toast.show('Evidence attached. The message is released');
              setAttach(false);
            } catch (e) {
              toast.error(e);
            } finally {
              setBusy(false);
            }
          }}
        />
      ) : null}
    </li>
  );
}
