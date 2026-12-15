import { Ellipsis } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import type { Filters, Widget } from '../../features/data/types';
import { useRepos } from '../context';
import { Menu, type MenuItem } from '../common/Menu';
import { useToast } from '../common/toast';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { useSheets } from '../sheets/useSheets';
import { download, useDataResource } from '../useData';

/**
 * The one menu on every figure, chart and table (features, section 0): Add to a dashboard · Set an alert · Watch with
 * a lens · Watch conversations · Evidence · Ask about this · Open a Dataroom · Raise task · Export.
 * `extraItems` adds the board's own items (Move earlier/later, Remove from this board); give the first a `section`.
 */
export function WidgetMenu({ widget, slice, filters, extraItems = [] }: { widget: Widget; slice?: string; filters?: Filters; extraItems?: MenuItem[] }) {
  const repos = useRepos();
  const sheets = useSheets();
  const toast = useToast();
  const navigate = useNavigate();
  const { can, canExport } = usePersona();
  const watches = useDataResource('lens:watches', () => repos.lens.watches());
  const watch = watches.data?.find((w) => w.widget === widget.id);
  const at = slice ?? widget.request.slice ?? 'Group';
  const exportable = canExport({ domain: widget.domain });
  /* The filters "Add to a dashboard" may keep on the new tile: the page's slicers, when any is set (a passing selection is left out). */
  const { cross: _cross, ...slicers } = filters ?? {};
  const keepable = Object.values(slicers).some(Boolean) ? slicers : undefined;

  /* Opens Datarooms' "Open a Dataroom" on this figure, which offers a room already open on it before making another. */
  const openRoom = () => navigate(`${dataPaths.rooms}?${new URLSearchParams({ open: 'figure', kpi: widget.kpi, slice: at }).toString()}`);
  const exportData = async () => {
    try {
      const file = await repos.figures.exportWidget(widget.id, filters);
      download(file.filename, file.mime, file.content);
      toast.show('Exported, watermarked with your name and the date');
    } catch (e) {
      toast.error(e);
    }
  };

  const items: MenuItem[] = [
    { id: 'pin', label: 'Add to a dashboard…', hint: can('boards') ? 'Place it on a board you choose' : 'Needs Databoards', disabled: !can('boards'), onSelect: () => sheets.open({ type: 'addToDashboard', widget: widget.id, ...(keepable ? { filters: keepable } : {}) }) },
    { id: 'alert', label: 'Set an alert…', hint: 'Tell me when a condition is met', onSelect: () => sheets.open({ type: 'alert', widget: widget.id }) },
    ...(can('lens') ? [{ id: 'lens', label: 'Watch with a lens…', hint: 'A shared monitor with an owner', onSelect: () => sheets.open({ type: 'lens', widget: widget.id }) }] : []),
    { id: 'watch', label: watch ? 'Edit what you watch…' : 'Watch conversations…', hint: 'Rooms, meetings, mail and chats about it', onSelect: () => sheets.open({ type: 'watch', widget: widget.id, ...(watch ? { watchId: watch.id } : {}) }) },
    { id: 'evidence', label: 'Evidence', section: true, onSelect: () => sheets.open({ type: 'evidence', kpi: widget.kpi, slice: at, widget: widget.id }) },
    { id: 'ask', label: 'Ask about this', onSelect: () => sheets.open({ type: 'ask', question: `Why did ${widget.title.toLowerCase()} change?`, context: { widget: widget.id, ...(keepable ? { filters: keepable } : {}) } }) },
    ...(can('rooms') ? [{ id: 'room', label: 'Open a Dataroom', hint: 'A discussion on this figure', onSelect: () => void openRoom() }] : []),
    { id: 'task', label: 'Raise task', hint: 'In Brain, tracked to this figure', onSelect: () => sheets.open({ type: 'raiseTask', widget: widget.id, slice: at }) },
    { id: 'export', label: exportable ? 'Export data' : 'Export data (needs Export access)', disabled: !exportable, onSelect: () => void exportData() },
    ...extraItems,
  ];

  return (
    <Menu
      label={`Actions for ${widget.title}`}
      items={items}
      trigger={
        <button type="button" className="di-wbtn" aria-label={`More options for ${widget.title}`} title="More options">
          <Ellipsis size={16} aria-hidden="true" />
        </button>
      }
    />
  );
}
