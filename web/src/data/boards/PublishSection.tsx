import { useState } from 'react';
import { describeError } from '../../features/data/errors';
import type { BoardsExtended } from '../../features/data/http/boards';
import type { Board } from '../../features/data/types';
import { Button } from '../common/Button';
import { SelectField } from '../common/Field';
import { useConfirm } from '../common/confirm';
import { Tag } from '../common/Tag';
import { useToast } from '../common/toast';
import { useDataResource } from '../useData';
import { audienceWords, placeKey, placeLabel } from './extendedRules';
import { useCopies } from './useExtended';

const when = (iso: string) => new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });

/** Publish a copy of a board to a place, see where it is published, and keep the copies current. The owner only. */
export function PublishSection({ board: b, x }: { board: Board; x: BoardsExtended }) {
  const toast = useToast();
  const confirm = useConfirm();
  const places = useDataResource('boards:places', () => x.places());
  const copies = useCopies(x, b);
  const [chosen, setChosen] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState('');
  const open = places.data ?? [];
  const place = open.find((p) => placeKey(p) === chosen) ?? open[0];
  const key = place ? placeKey(place) : '';

  const counted = useDataResource(key ? `board:${b.id}:audience:${key}:${b.version}` : null, () => (place ? x.audience(b.id, place) : Promise.reject(new Error('No place'))));
  const audience = counted.data;

  const act = async (name: string, step: () => Promise<unknown>, done: string) => {
    setBusy(name);
    setError(null);
    try {
      await step();
      toast.show(done);
      await copies.reload();
    } catch (e) {
      setError(describeError(e));
    } finally {
      setBusy('');
    }
  };
  const held = (copies.data ?? []).find((c) => placeKey({ scope: c.scope as 'group', ref: c.scopeRef }) === key);

  return (
    <>
      <section className="di-box pad" aria-labelledby="pub-h">
        <h3 id="pub-h">Publish a copy</h3>
        {places.data && !open.length ? (
          <span className="di-small di-muted">Your role does not publish boards. Share the link, or ask your department head to publish one.</span>
        ) : place ? (
          <>
            <SelectField label="To" value={key} options={open.map((p) => ({ value: placeKey(p), label: placeLabel(p) }))} onChange={(e) => setChosen(e.target.value)} />
            <p className="di-small" role="status">
              {audience ? audienceWords(audience) : counted.error ? describeError(counted.error) : 'Counting who would see it…'}
            </p>
            {audience ? <span className="di-note">Counted from: {audience.basis.toLowerCase()}.</span> : null}
            <Button size="sm" variant="primary" className="di-self-start" disabled={!!busy || !audience} onClick={() => void act('publish', () => x.publish(b.id, place, b.version), `“${b.title}” is published to ${place.name}`)}>
              {busy === 'publish' ? 'Publishing…' : held ? 'Update the copy there' : 'Publish'}
            </Button>
            <span className="di-note">People there open it with their own access. They cannot change it, and they see your later changes only when you update it.</span>
          </>
        ) : (
          <div className="di-skel" style={{ height: 80 }} aria-busy="true" />
        )}
        {error ? (
          <p className="di-alert" role="alert">
            {error}
          </p>
        ) : null}
      </section>
      {copies.data?.length ? (
        <section aria-labelledby="pub-where">
          <h3 id="pub-where">Where it is published</h3>
          <ul className="di-copies">
            {copies.data.map((c) => {
              const at = open.find((p) => placeKey(p) === placeKey({ scope: c.scope as 'group', ref: c.scopeRef }));
              return (
                <li key={c.id}>
                  <span className="di-grow">
                    {c.place} {c.isDefault ? <Tag tone="blue">Default there</Tag> : null} {c.behind ? <Tag tone="amber">Behind your board</Tag> : <Tag tone="green">Up to date</Tag>}
                    <div className="di-small di-muted">
                      Updated {when(c.publishedAt ?? c.updatedAt)} · {c.followers} following
                    </div>
                  </span>
                  <span className="di-row center tight">
                    {at && c.behind ? (
                      <Button size="sm" disabled={!!busy} onClick={() => void act(c.id, () => x.publish(b.id, at, b.version), `The copy at ${c.place} is up to date`)} aria-label={`Update the copy at ${c.place}`}>
                        Update
                      </Button>
                    ) : null}
                    {at ? (
                      <Button
                        size="sm"
                        disabled={!!busy}
                        aria-pressed={!!c.isDefault}
                        on={!!c.isDefault}
                        onClick={() => void act(c.id, () => x.setDefault(c.id, !c.isDefault, c.version), c.isDefault ? `${c.place} has no default board now` : `People at ${c.place} see it first`)}
                        aria-label={`Default board at ${c.place}`}
                      >
                        Default
                      </Button>
                    ) : null}
                    <Button
                      size="sm"
                      variant="danger"
                      disabled={!!busy}
                      aria-label={`Unpublish it from ${c.place}`}
                      onClick={() =>
                        void (async () => {
                          const ok = await confirm({
                            title: `Unpublish it from ${c.place}?`,
                            body: 'People there can no longer open it, and its followers are told. Your own board stays. Publishing there again brings back the same link and followers.',
                            confirmLabel: 'Unpublish',
                            danger: true,
                          });
                          if (ok) await act(c.id, () => x.unpublish(c.id, c.version), `It is no longer published to ${c.place}`);
                        })()
                      }
                    >
                      Unpublish
                    </Button>
                  </span>
                </li>
              );
            })}
          </ul>
        </section>
      ) : null}
    </>
  );
}
