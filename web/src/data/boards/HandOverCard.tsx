import { useState } from 'react';
import type { BoardsExtended } from '../../features/data/http/boards';
import type { BoardSummary } from '../../features/data/types';
import { Button } from '../common/Button';
import { Card } from '../common/Card';
import { useConfirm } from '../common/confirm';
import { SelectField } from '../common/Field';
import { useToast } from '../common/toast';
import { usePersona } from '../persona/usePersona';
import { useDataResource, usePeople } from '../useData';

/** For an administrator: other people's boards by name, to hand over when somebody leaves. They are not opened here. */
export function HandOverCard({ x }: { x: BoardsExtended }) {
  const list = useDataResource('boards:others', () => x.others());
  const toast = useToast();
  const confirm = useConfirm();
  const { me } = usePersona();
  const { people, nameOf } = usePeople();
  const [open, setOpen] = useState<string | null>(null);
  const [to, setTo] = useState('');
  if (!list.data?.length) return null;

  const hand = async (b: BoardSummary) => {
    if (!to) return;
    const ok = await confirm({
      title: `Transfer “${b.title}” to ${nameOf(to)}?`,
      body: `${nameOf(b.owner)} can no longer change it, and no longer sees it unless it is published to them. ${nameOf(to)} is told they own it.`,
      confirmLabel: 'Transfer',
    });
    if (!ok) return;
    try {
      await x.transfer(b.id, to, b.version);
      toast.show(`${nameOf(to)} owns “${b.title}” now`);
      setOpen(null);
      setTo('');
      await list.reload();
    } catch (e) {
      toast.error(e);
    }
  };
  return (
    <Card title="Other people’s boards" meta="Administrators hand them over; they do not open or edit them" label="Boards to hand over">
      <div className="di-list">
        {list.data.map((b) => (
          <div key={b.id} className="di-li di-handover">
            <span className="di-grow">
              {b.title}
              <div className="di-small di-muted">{nameOf(b.owner)}</div>
            </span>
            {open === b.id ? (
              <span className="di-row center tight">
                <SelectField
                  label="New owner"
                  value={to}
                  options={[{ value: '', label: 'Choose a person' }, ...people.filter((p) => p.id !== b.owner && p.id !== me?.id).map((p) => ({ value: p.id, label: p.title ? `${p.name} · ${p.title}` : p.name }))]}
                  onChange={(e) => setTo(e.target.value)}
                />
                <Button size="sm" variant="primary" disabled={!to} onClick={() => void hand(b)} className="di-self-end">
                  Transfer…
                </Button>
              </span>
            ) : (
              <Button size="sm" aria-label={`Transfer ${b.title}`} onClick={() => { setOpen(b.id); setTo(''); }}>
                Transfer…
              </Button>
            )}
          </div>
        ))}
      </div>
    </Card>
  );
}
