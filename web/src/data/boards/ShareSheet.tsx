import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import type { Board } from '../../features/data/types';
import { Button } from '../common/Button';
import { Checkbox, TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { dataPaths } from '../paths';
import { scopeName, shareSearch } from './boardRules';

/**
 * Share: the board's link (ids only, never a figure). Whoever opens it sees it cut to their own access. Publishing a
 * copy to a department, company or the group is stage two and is not offered here.
 */
export function ShareSheet({ board: b, onClose }: { board: Board; onClose: () => void }) {
  const toast = useToast();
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
        Shared with: <b>{scopeName(b)}</b>. Anyone who opens the link sees only what their own access covers; tiles outside it stay locked for them.
      </p>
      {search ? <Checkbox label="Open on this page, with its filters" checked={here} onChange={(e) => { setHere(e.target.checked); setCopied(false); }} /> : null}
      <TextField label="Link" value={link} readOnly onFocus={(e) => e.currentTarget.select()} />
      <Button variant="primary" className="di-self-start" onClick={() => void copy()}>
        {copied ? 'Copied' : 'Copy link'}
      </Button>
      <span className="di-note">Publishing a copy to a department, a company or the group, and setting it as a department’s default, come in stage two.</span>
    </Sheet>
  );
}
