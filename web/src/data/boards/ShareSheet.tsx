import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import type { Board } from '../../features/data/types';
import { Button } from '../common/Button';
import { Checkbox, TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { canEditBoard, scopeName, shareSearch } from './boardRules';
import { PublishSection } from './PublishSection';
import { useExtended } from './useExtended';

/**
 * Share: the board's link (ids only, never a figure), and publishing a copy to a department, a company or the group.
 * Whoever opens either sees it cut to their own access. A board in My boards opens for its owner only, so its link is
 * for the owner until a copy is published.
 */
export function ShareSheet({ board: b, onClose }: { board: Board; onClose: () => void }) {
  const toast = useToast();
  const x = useExtended();
  const { me } = usePersona();
  const [params] = useSearchParams();
  /* The open page and its slicers (names only); a selection on a chart is left out, as it is passing. */
  const search = shareSearch(params);
  const [here, setHere] = useState(true);
  const link = `${window.location.origin}${dataPaths.board(b.id)}${here && search ? `?${search}` : ''}`;
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(link);
      setCopied(true);
      toast.show('Link copied. Each person sees the board cut to their own access.');
    } catch {
      toast.show('Could not copy. Select the link and copy it yourself.', { tone: 'error' });
    }
  };
  return (
    <Sheet open onOpenChange={(o) => !o && onClose()} title="Share this board" footer={<Button onClick={onClose}>Close</Button>}>
      <p className="di-muted">
        Shared with: <b>{scopeName(b)}</b>.{' '}
        {x && b.scope === 'mine' ? 'This link opens for you only. Publish a copy for others, and share the copy’s link.' : 'Anyone who opens the link sees only what their own access covers; tiles outside it stay locked for them.'}
      </p>
      {search ? <Checkbox label="Open on this page, with its filters" checked={here} onChange={(e) => { setHere(e.target.checked); setCopied(false); }} /> : null}
      <TextField label="Link" value={link} readOnly onFocus={(e) => e.currentTarget.select()} />
      <Button variant="primary" className="di-self-start" onClick={() => void copy()}>
        {copied ? 'Copied' : 'Copy link'}
      </Button>
      {x && canEditBoard(b, me?.id) ? <PublishSection board={b} x={x} /> : null}
      {!x ? <span className="di-note">Publishing a copy to a department, a company or the group, and setting it as a department’s default, come in stage two.</span> : null}
    </Sheet>
  );
}
