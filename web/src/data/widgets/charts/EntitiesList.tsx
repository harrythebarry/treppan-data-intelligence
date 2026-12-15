import type { WidgetDataOf } from '../../../features/data/types';
import { Tag } from '../../common/Tag';

/** A list of entities with their state (the close by entity): a progress bar, then each entity. */
export function EntitiesList({ data, summary }: { data: WidgetDataOf<'list'>; summary: string }) {
  const pct = data.total ? Math.round((data.done / data.total) * 100) : 0;
  return (
    <>
      <div className="di-progress" role="img" aria-label={summary}>
        <span style={{ width: `${pct}%` }} />
      </div>
      <div className="di-small di-muted">
        {data.done} of {data.total} done{data.note ? ` · ${data.note}` : ''}
      </div>
      <ul className="di-stack" style={{ listStyle: 'none', gap: 6 }}>
        {data.items.map((e) => (
          <li key={e.name} className="di-row center" style={{ flexWrap: 'nowrap' }}>
            <Tag tone={e.tone}>{e.state}</Tag>
            <span className="di-grow">{e.name}</span>
            {e.note ? <span className="di-small di-muted">{e.note}</span> : null}
          </li>
        ))}
      </ul>
    </>
  );
}
