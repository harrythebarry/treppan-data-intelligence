import type { WidgetDataOf } from '../../../features/data/types';
import { fmt } from '../format';
import { barColour } from './colors';

const width = (v: number, max: number) => `${Math.max(0, Math.min(100, (v / max) * 100))}%`;

/**
 * Horizontal bars with a target line. Selectable bars are buttons (aria-pressed): selecting one cross-filters the page
 * through `onSelect` (selecting it again clears it).
 */
export function BarChart({ data, summary, selected, onSelect }: { data: WidgetDataOf<'bar'>; summary: string; selected?: string | null; onSelect?: (label: string | null) => void }) {
  if (!data.rows.length) return <div className="di-empty">No rows match the filters.</div>;
  const max = data.unit === 'pct' ? 100 : Math.max(...data.rows.map((r) => Math.max(r.value, r.compare ?? 0)), data.target ?? 0) || 1;
  const selectable = data.selectable && !!onSelect;
  return (
    <>
      <div className="di-bars" role={selectable ? 'group' : 'img'} aria-label={summary}>
        {data.rows.map((r) => {
          const inner = (
            <>
              <span>{r.label}</span>
              <span className="di-tr" aria-hidden="true">
                <span className="di-fill" style={{ width: width(r.value, max), background: barColour(r.value, data.target) }} />
                {r.compare !== undefined ? <span className="di-ly" style={{ width: width(r.compare, max) }} /> : null}
                {data.target !== undefined ? <span className="di-tgt" style={{ insetInlineStart: width(data.target, max) }} /> : null}
              </span>
              <span className="di-num" style={{ textAlign: 'end' }}>
                {fmt(r.value, data.unit)}
              </span>
            </>
          );
          const dim = selected && selected !== r.label ? ' dim' : '';
          return selectable ? (
            <button key={r.label} type="button" className={`di-bar${dim}`} aria-pressed={selected === r.label} onClick={() => onSelect?.(selected === r.label ? null : r.label)}>
              {inner}
            </button>
          ) : (
            <div key={r.label} className={`di-bar${dim}`}>
              {inner}
            </div>
          );
        })}
      </div>
      <div className="di-wfoot">
        {data.target !== undefined ? `Line: target ${fmt(data.target, data.unit)}. ` : ''}
        {data.note ? `${data.note} ` : ''}
        {selectable ? 'Select a bar to filter the page.' : ''}
      </div>
    </>
  );
}
