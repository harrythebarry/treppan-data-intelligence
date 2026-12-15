import type { ContextItem, EvidenceLive } from '../../features/data/http/evidence';
import { Button } from '../common/Button';
import { Tag } from '../common/Tag';
import { useDataResource } from '../useData';
import { InsideLink } from './InsideLink';
import { dayLabel } from './labels';

const KIND: Record<ContextItem['kind'], string> = { meeting: 'Meeting', mail: 'Mail', whatsapp: 'WhatsApp', task: 'Task', document: 'Document' };

/**
 * What Brain holds around a figure, read as the person: what they may open, and how many more there are. It loads on
 * its own, so the figure stays when Brain does not answer, and then it says so: that is not the same as finding nothing.
 */
export function FigureContext({ live, kpi, slice, alsoHidden = 0, onOpen }: { live: EvidenceLive; kpi: string; slice: string; alsoHidden?: number; onOpen?: () => void }) {
  const around = useDataResource(`evidence:context:${kpi}:${slice}`, () => live.context(kpi, slice));
  const c = around.data;
  const hidden = alsoHidden + (c?.hiddenCount ?? 0);
  /* A number only: what kind of thing it is, its name or its date would say what the person may not know. */
  const more = hidden ? <span className="di-small di-muted">{hidden} more outside your access.</span> : null;
  if (!c && !around.error) {
    return (
      <span className="di-small di-muted" role="status">
        Looking in Brain’s meetings, mail, WhatsApp, tasks and documents…
      </span>
    );
  }
  if (c && !c.mapped) {
    return (
      <>
        <span className="di-small di-muted">No project in Brain is linked to this place, so its meetings, mail, WhatsApp, tasks and documents were not searched.</span>
        {more}
      </>
    );
  }
  const unread = !c || !c.read;
  return (
    <>
      {c?.items.length ? (
        <ul className="di-ev-around" aria-label="In Brain">
          {c.items.map((i) => (
            <li key={`${i.kind}-${i.id}`}>
              <Tag>{KIND[i.kind]}</Tag>
              <span className="di-grow">
                <InsideLink link={i.link} onClick={onOpen}>
                  {i.title}
                </InsideLink>
                {i.at ? <span className="di-small di-muted di-ev-at">{dayLabel(i.at)}</span> : null}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      {unread ? (
        <div className="di-row center tight" role="status">
          <span className="di-small di-muted di-grow">{c?.items.length ? 'Brain answered only in part, so there may be more.' : 'Brain did not answer, so its related meetings, mail, WhatsApp, tasks and documents could not be read.'}</span>
          <Button size="sm" disabled={around.loading} onClick={() => void around.reload()}>
            Try again
          </Button>
        </div>
      ) : c && !c.items.length && !hidden ? (
        <span className="di-small di-muted">
          Nothing found in Brain between {dayLabel(c.from)} and {dayLabel(c.to)}.
        </span>
      ) : null}
      {more}
    </>
  );
}
