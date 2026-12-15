import type { ChecklistItem, Id, Tone, WidgetDataOf } from '../../../features/data/types';
import { Button } from '../../common/Button';
import { Tag } from '../../common/Tag';

const TONE: Record<ChecklistItem['state'], Tone> = { done: 'green', late: 'amber', blocked: 'red', open: 'gray' };
const LABEL: Record<ChecklistItem['state'], string> = { done: 'Done', late: 'Late', blocked: 'Blocked', open: 'Open' };

/** A checklist of chores: the owner may mark theirs done; anyone may remind the owner. */
export function Checklist({ data, me, nameOf, onDone, onRemind }: { data: WidgetDataOf<'checklist'>; me?: Id; nameOf: (id: Id) => string; onDone?: (item: ChecklistItem) => void; onRemind?: (item: ChecklistItem) => void }) {
  return (
    <ul className="di-list" style={{ listStyle: 'none' }}>
      {data.items.map((c) => (
        <li key={c.id} className="di-row center" style={{ padding: '7px 0', flexWrap: 'nowrap' }}>
          <span style={{ minWidth: 58, textAlign: 'center' }}>
            <Tag tone={TONE[c.state]}>{LABEL[c.state]}</Tag>
          </span>
          <span className="di-grow">
            <b style={{ fontWeight: 500 }}>{c.title}</b>
            <div className="di-small di-muted">
              {c.area} · {c.owner === me ? 'You' : nameOf(c.owner)} · {c.due}
            </div>
          </span>
          {c.state === 'done' ? null : c.owner === me ? (
            onDone ? (
              <Button size="sm" variant="primary" onClick={() => onDone(c)}>
                Mark done
              </Button>
            ) : null
          ) : onRemind ? (
            <Button size="sm" onClick={() => onRemind(c)}>
              Remind
            </Button>
          ) : null}
        </li>
      ))}
    </ul>
  );
}
