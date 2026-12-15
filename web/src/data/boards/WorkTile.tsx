import { Ellipsis } from 'lucide-react';
import { isDataError } from '../../features/data/errors';
import type { BoardsExtended } from '../../features/data/http/boards';
import { AccessLock } from '../common/AccessLock';
import { DataUnavailable } from '../common/DataUnavailable';
import { Menu, type MenuItem } from '../common/Menu';
import { useDataResource } from '../useData';

/** Open tasks from Brain, asked live as whoever looks. Not a finance figure: no drill, no evidence, no export. */
export function WorkTile({ id, title, items, wide, x }: { id: string; title?: string; items: MenuItem[]; wide: boolean; x: BoardsExtended | null }) {
  const data = useDataResource(`boards:work:${id}`, () => (x ? x.workData(id) : Promise.reject(new Error('Work tiles need the engine'))));
  const d = data.data;
  const name = d?.title ?? title ?? 'Open work';
  const most = Math.max(1, ...(d?.rows ?? []).map((r) => r.value));
  return (
    <section className={`di-w${wide ? ' wide' : ''} di-worktile`} aria-label={name}>
      <div className="di-whead">
        <h2>{name}</h2>
        <Menu
          label={`More options: ${name}`}
          items={items}
          trigger={
            <button type="button" className="di-wbtn" aria-label={`More options: ${name}`}>
              <Ellipsis size={15} aria-hidden="true" />
            </button>
          }
        />
      </div>
      {data.error && !d ? (
        isDataError(data.error, 'out_of_scope') || isDataError(data.error, 'forbidden') ? (
          <AccessLock title="Work outside your access">Brain does not open this work for you.</AccessLock>
        ) : isDataError(data.error, 'not_found') ? (
          <p className="di-small di-muted">This project or department is no longer in Brain.</p>
        ) : (
          <DataUnavailable onRetry={() => void data.reload()} />
        )
      ) : !d ? (
        <div className="di-skel" style={{ height: 120 }} aria-busy="true" />
      ) : d.rows.length ? (
        <ul className="di-workbars">
          {d.rows.map((r) => (
            <li key={r.label}>
              <span className="di-ellipsis" title={r.label}>
                {r.label}
              </span>
              <span className="di-workbar" aria-hidden="true">
                <i style={{ width: `${(r.value / most) * 100}%` }} />
              </span>
              <b>
                {r.value}
                <span className="di-sr"> open tasks</span>
              </b>
            </li>
          ))}
        </ul>
      ) : (
        <p className="di-small di-muted">Nobody has work here yet.</p>
      )}
      {d?.note ? <span className="di-note">Open tasks. {d.note}</span> : null}
    </section>
  );
}
