import { ArrowLeft, ArrowRight, Trash2 } from 'lucide-react';
import type { Filters, Widget as WidgetDef, WidgetRef, WidgetSize } from '../../features/data/types';
import type { MenuItem } from '../common/Menu';
import { Widget } from '../widgets/Widget';
import { useExtended } from './useExtended';
import { isWorkTile } from './extendedRules';
import { WorkTile } from './WorkTile';

/**
 * One tile on a board: the foundation's `Widget`, with the board's own menu items (Focus, Move earlier / later,
 * Remove from this board) and, in edit mode, a strip to move, resize and remove it without the menu.
 */
export function BoardTile({
  tile,
  def,
  filters,
  index,
  count,
  editable,
  blocked,
  editing,
  onCross,
  onRow,
  onFocus,
  onMove,
  onResize,
  onRemove,
}: {
  tile: WidgetRef;
  def: WidgetDef | undefined;
  filters: Filters;
  index: number;
  count: number;
  editable: boolean;
  blocked: string | null;
  editing: boolean;
  onCross: (label: string | null) => void;
  onRow: (row: string) => void;
  onFocus: () => void;
  onMove: (delta: -1 | 1) => void;
  onResize: (size: WidgetSize) => void;
  onRemove: (title: string) => void;
}) {
  const x = useExtended();
  const work = isWorkTile(tile.widget);
  const title = def?.title ?? tile.title ?? 'this tile';
  const why = editable ? undefined : (blocked ?? 'Only the board’s owner can change it');
  const extraItems: MenuItem[] = [
    ...(work ? [] : [{ id: 'focus', label: 'Focus on this tile', hint: 'Larger, or as a table', section: 'On this board', onSelect: onFocus }]),
    { id: 'up', label: 'Move earlier', hint: why, disabled: !editable || index === 0, onSelect: () => onMove(-1) },
    { id: 'down', label: 'Move later', hint: why, disabled: !editable || index === count - 1, onSelect: () => onMove(1) },
    { id: 'remove', label: 'Remove from this board', hint: why ?? 'You can undo it', danger: true, disabled: !editable, onSelect: () => onRemove(title) },
  ];
  const resizable = work || (def ? def.type !== 'kpi' && !def.wide : tile.size !== 'kpi');
  const wide = tile.size === 'wide';
  const widget = work ? <WorkTile id={tile.widget} title={tile.title} items={extraItems} wide={wide} x={x} /> : <Widget widgetId={tile.widget} filters={filters} extraItems={extraItems} onCross={onCross} onRow={onRow} wide={wide} />;
  if (!editing) return widget;
  const span = def?.type === 'kpi' || tile.size === 'kpi' ? 'kpi' : wide || def?.wide ? 'wide' : 'half';
  return (
    <div className={`di-btile ${span}`}>
      {widget}
      <div className="di-bedit" role="group" aria-label={`Arrange ${title}`}>
        <button type="button" className="di-wbtn" aria-label={`Move ${title} earlier`} title="Move earlier" disabled={index === 0} onClick={() => onMove(-1)}>
          <ArrowLeft size={14} aria-hidden="true" />
        </button>
        <button type="button" className="di-wbtn" aria-label={`Move ${title} later`} title="Move later" disabled={index === count - 1} onClick={() => onMove(1)}>
          <ArrowRight size={14} aria-hidden="true" />
        </button>
        {resizable ? (
          <button type="button" className="di-btn sm ghost" aria-pressed={wide} onClick={() => onResize(wide ? 'half' : 'wide')}>
            Full width
          </button>
        ) : null}
        <span className="di-grow" />
        <button type="button" className="di-btn sm ghost di-bdel" onClick={() => onRemove(title)} aria-label={`Remove ${title} from this board`}>
          <Trash2 size={13} aria-hidden="true" />
          Remove
        </button>
      </div>
    </div>
  );
}
