import type { WidgetDataOf } from '../../../features/data/types';
import { fmt, known } from '../format';

const HEIGHT = 105;
/** With more columns than this, only the latest, and the highest and lowest where they do not collide with it, carry their value. */
const ROOMY = 6;

/** Columns, the latest one in the accent. A negative column hangs below the zero line. */
export function ColumnsChart({ data, summary }: { data: WidgetDataOf<'columns'>; summary: string }) {
  if (!data.values.length) return <div className="di-empty">No figures for this period.</div>;
  const values = data.values.filter(known);
  const lo = Math.min(0, ...values);
  const span = Math.max(0, ...values) - lo || 1;
  const px = (v: number) => Math.round((Math.abs(v) / span) * HEIGHT);
  const below = px(lo);
  const last = data.values.length - 1;
  const dense = last >= ROOMY;
  const named = new Set([last, data.values.indexOf(Math.max(...values)), data.values.indexOf(Math.min(...values))]);
  /* Neighbours would collide: the latest wins, then the higher. */
  const shows = (i: number) => !dense || i === last || (named.has(i) && !named.has(i + 1) && i !== last - 1);
  const gap = dense ? { gap: 4 } : undefined;
  return (
    <>
      <div className="di-cols" style={gap} role="img" aria-label={summary}>
        {data.values.map((v, i) => (
          <div className="di-col" style={{ minWidth: 0 }} key={data.labels[i]}>
            {shows(i) ? (
              <span className="di-num" style={{ textAlign: 'center', whiteSpace: dense ? 'nowrap' : undefined }} aria-hidden="true">
                {dense ? fmt(v, data.unit).replace('AED ', '') : fmt(v, data.unit)}
              </span>
            ) : null}
            {known(v) ? (
              <i
                style={{
                  height: `${px(v)}px`,
                  marginBottom: below ? `${v < 0 ? below - px(v) : below}px` : undefined,
                  background: i === data.values.length - 1 ? 'var(--series-1)' : 'var(--ord-1)',
                }}
              />
            ) : null}
          </div>
        ))}
      </div>
      <div className="di-collabels" style={gap} aria-hidden="true">
        {data.labels.map((l, i) => (
          <span key={l} style={{ minWidth: 0 }}>
            {dense && (last - i) % 2 ? '' : l}
          </span>
        ))}
      </div>
      {dense && data.unit === 'aed' ? <div className="di-wfoot">In AED.</div> : null}
    </>
  );
}
