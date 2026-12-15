import type { WidgetDataOf } from '../../../features/data/types';

/** Columns, the latest one in the accent. */
export function ColumnsChart({ data, summary }: { data: WidgetDataOf<'columns'>; summary: string }) {
  if (!data.values.length) return <div className="di-empty">No figures for this period.</div>;
  const max = Math.max(...data.values) || 1;
  return (
    <>
      <div className="di-cols" role="img" aria-label={summary}>
        {data.values.map((v, i) => (
          <div className="di-col" key={data.labels[i]}>
            <span className="di-num" aria-hidden="true">
              {v}
            </span>
            <i style={{ height: `${Math.round((v / max) * 105)}px`, background: i === data.values.length - 1 ? 'var(--series-1)' : 'var(--ord-1)' }} />
          </div>
        ))}
      </div>
      <div className="di-collabels" aria-hidden="true">
        {data.labels.map((l) => (
          <span key={l}>{l}</span>
        ))}
      </div>
    </>
  );
}
