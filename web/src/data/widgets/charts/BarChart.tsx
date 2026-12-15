import type { WidgetDataOf } from '../../../features/data/types';
import { fmt } from '../format';
import { barColour } from './colors';

const pct = (v: number) => `${Math.max(0, Math.min(100, v * 100))}%`;

/**
 * Horizontal bars with a target line. Selectable bars are buttons (aria-pressed): selecting one cross-filters the page
 * through `onSelect` (selecting it again clears it).
 */
export function BarChart({ data, summary, selected, onSelect }: { data: WidgetDataOf<'bar'>; summary: string; selected?: string | null; onSelect?: (label: string | null) => void }) {
  if (!data.rows.length) return <div className="di-empty">No rows match the filters.</div>;
  const all = [0, ...data.rows.flatMap((r) => [r.value, r.compare ?? 0]), data.target ?? 0];
  /* Zero sits at the start of the track until a value is negative (a loss), which is drawn back from zero. */
  const lo = Math.min(...all);
  const hi = data.unit === 'pct' && lo === 0 ? 100 : Math.max(...all);
  const at = (v: number) => pct((v - lo) / (hi - lo || 1));
  const from = (v: number) => ({ insetInlineStart: at(Math.min(0, v)), width: pct(Math.abs(v) / (hi - lo || 1)) });
  const selectable = data.selectable && !!onSelect;
  /* An amount needs a wider column than a percentage to stay on one line. */
  const columns = data.unit === 'aed' ? { gridTemplateColumns: 'minmax(80px, 130px) minmax(0, 1fr) 76px' } : undefined;
  return (
    <>
      <div className="di-bars" role={selectable ? 'group' : 'img'} aria-label={summary}>
        {data.rows.map((r) => {
          const inner = (
            <>
              <span>{r.label}</span>
              <span className="di-tr" aria-hidden="true">
                <span className="di-fill" style={{ ...from(r.value), background: barColour(r.value, data.target) }} />
                {r.compare !== undefined ? <span className="di-ly" style={from(r.compare)} /> : null}
                {data.target !== undefined ? <span className="di-tgt" style={{ insetInlineStart: at(data.target) }} /> : null}
              </span>
              <span className="di-num" style={{ textAlign: 'end' }}>
                {fmt(r.value, data.unit)}
              </span>
            </>
          );
          const dim = selected && selected !== r.label ? ' dim' : '';
          return selectable ? (
            <button key={r.label} type="button" className={`di-bar${dim}`} style={columns} aria-pressed={selected === r.label} onClick={() => onSelect?.(selected === r.label ? null : r.label)}>
              {inner}
            </button>
          ) : (
            <div key={r.label} className={`di-bar${dim}`} style={columns}>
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
