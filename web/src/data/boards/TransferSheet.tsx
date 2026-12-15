import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import type { Board } from '../../features/data/types';
import { Button } from '../common/Button';
import { useConfirm } from '../common/confirm';
import { SelectField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { usePeople } from '../useData';
import { transferChoices } from './boardRules';
import type { BoardWrite } from './useBoards';

/**
 * Transfer ownership: the new owner may rename, arrange and delete it (a certified board stays deletable only by its
 * certifier). Followers keep following. It asks first: the person loses the right to change it, and a board in My
 * boards leaves their list. Nobody is notified yet (no notification exists for it), so the copy does not claim so.
 */
export function TransferSheet({ board: b, write, onClose }: { board: Board; write: BoardWrite; onClose: () => void }) {
  const { boards } = useRepos();
  const toast = useToast();
  const confirm = useConfirm();
  const navigate = useNavigate();
  const { me } = usePersona();
  const { people, nameOf } = usePeople();
  const choices = transferChoices(people, b, me?.id);
  const [to, setTo] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const leaves = b.scope === 'mine';

  const transfer = async () => {
    if (!to) return setError('Choose the new owner.');
    const ok = await confirm({
      title: `Transfer “${b.title}” to ${nameOf(to)}?`,
      body: `${nameOf(to)} owns it from now on. You cannot undo this yourself: only the new owner or a data administrator can transfer it back.`,
      lost: [
        ...(b.owner === me?.id ? ['You can no longer rename, arrange or delete it'] : []),
        ...(leaves ? ['It is in My boards, seen only by its owner: you will no longer see it'] : ['Its followers keep following it']),
      ],
      confirmLabel: 'Transfer',
      danger: leaves,
    });
    if (!ok) return;
    setBusy(true);
    const done = await write((v) => boards.transfer(b.id, to, v));
    setBusy(false);
    if (!done) return;
    toast.show(`${nameOf(to)} owns “${b.title}” now.`);
    onClose();
    /* A board only its owner sees leaves the person's list once it is someone else's. */
    if (leaves) navigate(dataPaths.boards);
  };

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Transfer ownership"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={busy} onClick={() => void transfer()}>
            {busy ? 'Transferring…' : 'Transfer…'}
          </Button>
        </>
      }
    >
      <p className="di-muted">
        “{b.title}” is owned by {b.owner === me?.id ? 'you' : nameOf(b.owner)}. The new owner can rename, arrange and delete it, and followers keep following.
        {b.certified ? ' It stays certified, and only its certifying owner can delete it.' : ''}
      </p>
      <SelectField label="New owner" value={to} error={error} options={[{ value: '', label: 'Choose a person' }, ...choices.map((p) => ({ value: p.id, label: p.title ? `${p.name} · ${p.title}` : p.name }))]} onChange={(e) => setTo(e.target.value)} />
      {b.owner !== me?.id ? <span className="di-note">As an administrator you pass it to someone else; you do not take it yourself.</span> : null}
      {leaves ? <span className="di-note">It is in My boards: once transferred it leaves your list, unless they share it.</span> : null}
    </Sheet>
  );
}
