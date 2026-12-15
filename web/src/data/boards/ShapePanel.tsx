import { useState } from 'react';
import { describeError } from '../../features/data/errors';
import type { Board, Page, ShapeChange } from '../../features/data/types';
import { Button } from '../common/Button';
import { TextArea } from '../common/Field';
import { Tag } from '../common/Tag';
import { useRepos } from '../context';
import { ROUTE_NAMES, SHAPE_KIND, SHAPE_TONE } from './boardRules';
import { useBoardActions, type useBoardWrite } from './useBoards';

const EXAMPLE = 'Split collections by company and add the ageing';

/**
 * Shape by prompt: a sentence becomes a list of tiles added, changed and removed. Nothing changes until the person
 * applies it; Discard leaves the page as it is. Each new tile says how it was built (its route).
 */
export function ShapePanel({ board: b, page, editable, blocked, write }: { board: Board; page: Page; editable: boolean; blocked: string | null; write: ReturnType<typeof useBoardWrite> }) {
  const { boards } = useRepos();
  const { duplicate } = useBoardActions();
  const [text, setText] = useState('');
  const [preview, setPreview] = useState<ShapeChange[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (!editable) {
    return (
      <div className="di-box pad">
        <b className="di-small">Shape this page</b>
        <span className="di-small di-muted">{blocked ?? 'Only its owner can change it'}. Duplicate it to shape your own copy.</span>
        <Button size="sm" className="di-self-start" onClick={() => void duplicate(b)}>
          Duplicate to shape it
        </Button>
      </div>
    );
  }

  const ask = async () => {
    if (!text.trim()) {
      setError('Say how this page should change.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      setPreview(await boards.shapePreview(b.id, page.id, text));
    } catch (e) {
      setError(describeError(e));
    } finally {
      setBusy(false);
    }
  };
  /* Certification holds only while every tile is on a certified KPI by the certified route. */
  const uncertifies = !!preview?.some((c) => c.kind !== 'remove' && c.route !== 'certified');
  const apply = async () => {
    if (!preview?.length) return;
    setBusy(true);
    const done = await write(
      (v) => boards.shapeApply(b.id, page.id, preview, v),
      b.certified && uncertifies ? 'Applied. The board is no longer certified: a new tile is not a certified KPI' : 'Applied. Each new tile shows how it was built',
    );
    setBusy(false);
    if (done) {
      setPreview(null);
      setText('');
    }
  };

  return (
    <section className="di-stack" aria-label="Shape this page">
      <TextArea label="Say how this page should change" rows={3} value={text} placeholder={EXAMPLE} error={error} onChange={(e) => setText(e.target.value)} />
      <Button variant="primary" disabled={busy} onClick={() => void ask()}>
        {busy && !preview ? 'Reading…' : 'Preview the change'}
      </Button>
      {preview ? (
        preview.length ? (
          <div className="di-stack" role="region" aria-label="Proposed changes">
            <span className="di-small di-muted">Nothing changes until you apply it:</span>
            <ul className="di-shape">
              {preview.map((c) => (
                <li key={`${c.kind}-${c.widget}`} className="di-box pad">
                  <span className="di-row center tight">
                    <Tag tone={SHAPE_TONE[c.kind]}>{SHAPE_KIND[c.kind]}</Tag>
                    <span className="di-small">{c.text}</span>
                  </span>
                  <span className="di-note">{ROUTE_NAMES[c.route]}</span>
                </li>
              ))}
            </ul>
            {b.certified && uncertifies ? (
              <p className="di-note" role="note">
                Applying this ends the board’s certification: a new tile is not a certified KPI.
              </p>
            ) : null}
            <div className="di-row tight">
              <Button variant="primary" size="sm" disabled={busy} onClick={() => void apply()}>
                Apply
              </Button>
              <Button size="sm" disabled={busy} onClick={() => setPreview(null)}>
                Discard
              </Button>
            </div>
          </div>
        ) : (
          <div className="di-box pad" role="status">
            <b className="di-small">No change recognised</b>
            <span className="di-small di-muted">Try: by company, add last year, ageing, cash, or remove a tile by its name.</span>
          </div>
        )
      ) : (
        <span className="di-note">For example: “{EXAMPLE}”, “compare with last year”, “remove the collections trend”.</span>
      )}
    </section>
  );
}
