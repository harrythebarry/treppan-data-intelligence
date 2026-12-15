import type { Cell, TableColumn, WidgetDataOf } from '../../../features/data/types';
import { aed, fmt } from '../format';

function cell(v: Cell, c: TableColumn) {
  if (v === null || v === undefined) return <span className="di-muted">–</span>;
  if (typeof v === 'number') {
    if (c.format === 'aed_exact') return aed(v, true);
    if (c.format === 'days_tag') return <span className={`di-days di-t-${v > 30 ? 'red' : v > 10 ? 'amber' : 'gray'}`}>{v}</span>;
    if (c.format) return fmt(v, c.format);
    return v;
  }
  return v;
}

/** A table that scrolls inside its box. Rows are activatable (Enter) when `onRow` is given. */
export function DataTable({ data, caption, onRow, selected }: { data: WidgetDataOf<'table'>; caption: string; onRow?: (key: string) => void; selected?: string | null }) {
  return (
    <>
      <div className="di-tw">
        <table className="di-table">
          <caption className="di-sr">{caption}</caption>
          <thead>
            <tr>
              {data.columns.map((c) => (
                <th key={c.key} scope="col" className={c.align === 'end' ? 'r' : undefined}>
                  {c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.rows.length ? (
              data.rows.map((r) => {
                const key = String(r[data.rowKey]);
                return (
                  <tr
                    key={key}
                    className={[onRow ? 'click' : '', selected === key ? 'sel' : ''].filter(Boolean).join(' ') || undefined}
                    tabIndex={onRow ? 0 : undefined}
                    onClick={onRow ? () => onRow(key) : undefined}
                    onKeyDown={onRow ? (e) => e.key === 'Enter' && onRow(key) : undefined}
                  >
                    {data.columns.map((c) => (
                      <td key={c.key} className={[c.align === 'end' ? 'r' : '', c.format === 'aed_exact' || c.format === 'aed' ? 'di-num' : ''].filter(Boolean).join(' ') || undefined}>
                        {cell(r[c.key], c)}
                      </td>
                    ))}
                  </tr>
                );
              })
            ) : (
              <tr>
                <td colSpan={data.columns.length} className="di-empty">
                  No rows match the filters.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {data.note ? <div className="di-wfoot">{data.note}</div> : null}
    </>
  );
}
