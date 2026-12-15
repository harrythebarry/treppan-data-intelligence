import { useState } from 'react';
import type { EvidenceRef } from '../../features/data/types';
import { Button } from '../common/Button';
import { Checkbox, TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { evidenceKey } from './rules';

/**
 * Choose evidence: the room's figure, the transactions behind it, answer cards and figures posted in the room, or a
 * document named by the person. Used to attach evidence to a reply or to a held message.
 */
export function EvidenceSheet({ title, choices, selected, confirmLabel, onDone, onClose, busy }: { title: string; choices: EvidenceRef[]; selected: EvidenceRef[]; confirmLabel: string; onDone: (picked: EvidenceRef[]) => void; onClose: () => void; busy?: boolean }) {
  const [picked, setPicked] = useState<Set<string>>(() => new Set(selected.map(evidenceKey)));
  const [doc, setDoc] = useState(() => selected.find((e) => e.kind === 'document')?.label ?? '');
  const toggle = (k: string) =>
    setPicked((s) => {
      const n = new Set(s);
      if (n.has(k)) n.delete(k);
      else n.add(k);
      return n;
    });
  const result = (): EvidenceRef[] => [...choices.filter((c) => picked.has(evidenceKey(c))), ...(doc.trim() ? [{ kind: 'document' as const, ref: doc.trim(), label: doc.trim() }] : [])];
  const count = result().length;
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={title}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={!count || busy} onClick={() => onDone(result())}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      <p className="di-muted">Evidence is what a reader can check the point against. A message that states a figure is held until it has some.</p>
      <fieldset className="di-fieldset">
        <legend>From this room</legend>
        {choices.map((c) => (
          <Checkbox key={evidenceKey(c)} label={c.label} checked={picked.has(evidenceKey(c))} onChange={() => toggle(evidenceKey(c))} />
        ))}
      </fieldset>
      <TextField label="A document (optional)" value={doc} onChange={(e) => setDoc(e.target.value)} placeholder="For example: the broker agreement, signed copy" hint="Name the document so readers can find it." />
      <span className="di-small di-muted" aria-live="polite">
        {count ? `${count} attached` : 'Nothing chosen yet'}
      </span>
    </Sheet>
  );
}
