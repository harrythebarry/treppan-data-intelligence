import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import type { Board, Id, WidgetSize } from '../../features/data/types';
import type { Resource } from '../../features/data/useResource';
import { Button } from '../common/Button';
import { EmptyState } from '../common/EmptyState';
import { useToast } from '../common/toast';
import { useSoftDelete } from '../common/useSoftDelete';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { download, usePeople } from '../useData';
import { BoardHeader } from './BoardHeader';
import { canEditBoard, currentPage, editBlockedReason, filtersFor, joinExports, plural, slicersFromParams, withFilters } from './boardRules';
import type { BoardSheet } from './boardSheet';
import { BoardSheets } from './BoardSheets';
import { BoardTile } from './BoardTile';
import { PageTabs } from './PageTabs';
import { SidePane } from './SidePane';
import { Slicers } from './Slicers';
import { useBoardActions, useBoardWrite, useLibrary, useReturnFocus } from './useBoards';
import { useExtended } from './useExtended';

/** Focus after a tile is removed: the next tile's control (the one used, in edit mode), else the previous, else Add tiles, else the title. */
function focusAfterRemoval(grid: HTMLElement | null, index: number, editing: boolean) {
  const tiles = grid ? [...grid.children] : [];
  const t = tiles[Math.min(index, tiles.length - 1)];
  const target =
    (editing ? t?.querySelector<HTMLElement>('.di-bdel') : null) ??
    t?.querySelector<HTMLElement>('button[aria-label^="More options"]') ??
    document.querySelector<HTMLElement>('.di-board .di-hint button, .di-board .di-card .di-btn') ??
    document.querySelector<HTMLElement>('.di-board h1');
  target?.focus();
}

/**
 * A board's report view: header (certification, data date, toolbar, board menu), slicers, the page's tiles, page tabs,
 * and the Ask-or-shape / Filters pane. The page and the slicers live in the address (names only); a selection on a chart
 * (`cross`) narrows the page until it is cleared or the page changes.
 */
export function BoardView({ board: b, resource }: { board: Board; resource: Resource<Board> }) {
  const repos = useRepos();
  const toast = useToast();
  const navigate = useNavigate();
  const softDelete = useSoftDelete();
  const { me, canExport, sees } = usePersona();
  const location = useLocation();
  const grid = useRef<HTMLDivElement>(null);
  const { nameOf } = usePeople();
  const library = useLibrary();
  const write = useBoardWrite(resource);
  const actions = useBoardActions();
  const x = useExtended();
  const [params, setParams] = useSearchParams();
  const [cross, setCross] = useState<string | null>(null);
  const [editMode, setEditing] = useState(false);
  const [sheet, setSheetNow] = useState<BoardSheet | null>(null);
  /*
   * Panels open on the next tick: a menu first closes and hands focus back to its button, so the panel's dialog
   * returns focus there when it closes (not to a menu item that is gone).
   */
  const returnTo = useReturnFocus();
  const setSheet = useCallback(
    (s: BoardSheet | null) => {
      if (s) window.setTimeout(() => setSheetNow(s), 0);
      else {
        setSheetNow(null);
        returnTo();
      }
    },
    [returnTo],
  );

  const { page, index } = currentPage(b, params.get('page'));
  const slicers = slicersFromParams(params);
  const editable = canEditBoard(b, me?.id);
  /* Edit mode ends by itself when the person may no longer change the board (Preview as another role). */
  const editing = editMode && editable;
  const blocked = editBlockedReason(b, me?.id, nameOf(b.owner));
  const defOf = (w: Id) => library.data?.find((x) => x.id === w);
  /* Whether any tile on the page opens for the viewer (the same test each tile locks itself with). */
  const anyOpen = page.widgets.some((r) => {
    const d = defOf(r.widget);
    return !d || sees({ id: d.kpi, domain: d.domain }, d.request.groupBy ? 'Group' : (d.request.slice ?? 'Group'));
  });

  /* Arriving from New board, Duplicate or a template: focus goes to the new board's title, not the page body. */
  const arrivedNew = !!(location.state as { focusTitle?: boolean } | null)?.focusTitle;
  useEffect(() => {
    if (!arrivedNew) return;
    const t = window.setTimeout(() => document.querySelector<HTMLElement>('.di-board h1.di-btitle')?.focus(), 80);
    return () => window.clearTimeout(t);
  }, [arrivedNew, b.id]);

  const goPage = (id: string) => {
    const next = new URLSearchParams(params);
    next.set('page', id);
    setParams(next, { replace: false });
    setCross(null);
  };
  const setSlicers = (next: URLSearchParams) => {
    setParams(next, { replace: true });
    setCross(null);
  };

  const removeTile = async (refId: Id, title: string) => {
    const at = page.widgets.findIndex((w) => w.id === refId);
    const done = await softDelete({
      confirm: {
        title: `Remove “${title}” from this board?`,
        body: 'The figure itself is not touched, and the same tile on other boards stays. You can undo this now, or restore it for 30 days from Recently deleted on All boards.',
        confirmLabel: 'Remove tile',
      },
      remove: () => {
        const cur = resource.data ?? b;
        const next = { ...cur, pages: cur.pages.map((p) => (p.id === page.id ? { ...p, widgets: p.widgets.filter((w) => w.id !== refId) } : p)) };
        return resource.mutate(next, () => write.removal((v) => repos.boards.removeWidget(b.id, page.id, refId, v)).then(() => undefined));
      },
      restore: () => repos.boards.restoreWidget(b.id, refId),
      done: `Removed “${title}” from this board`,
    });
    /* The control that removed it went with the tile: focus moves to its neighbour once the dialog has closed. */
    if (done) window.setTimeout(() => focusAfterRemoval(grid.current, at, editing), 80);
  };
  const moveTile = (refId: Id, delta: -1 | 1) => void write((v) => repos.boards.moveWidget(b.id, page.id, refId, delta, v));
  const resizeTile = (refId: Id, size: WidgetSize) => void write((v) => repos.boards.resizeWidget(b.id, page.id, refId, size, v), size === 'wide' ? 'Tile set to the full width' : 'Tile set to half width');

  const exportPage = async () => {
    if (x) {
      setSheet({ type: 'export', pageId: page.id, filters: { ...slicers, ...(cross ? { cross } : {}) } });
      return;
    }
    const parts: { title: string; content: string }[] = [];
    let skipped = 0;
    for (const r of page.widgets) {
      const def = defOf(r.widget);
      if (!def || !canExport({ domain: def.domain })) {
        skipped += 1;
        continue;
      }
      try {
        const file = await repos.figures.exportWidget(r.widget, filtersFor(r, slicers, cross));
        parts.push({ title: def.title, content: file.content });
      } catch {
        skipped += 1;
      }
    }
    if (!parts.length) {
      toast.show('Nothing to export: these tiles need View and export access on their figures.', { tone: 'error' });
      return;
    }
    download(`board-${b.id}-${new Date().toISOString().slice(0, 10)}.csv`, 'text/csv', joinExports(b, page, parts));
    toast.show(skipped ? 'Exported this page, watermarked with your name and the date. Tiles outside your export access were left out.' : 'Exported this page, watermarked with your name and the date');
  };

  const deleteBoard = async () => {
    if (await actions.remove(b)) navigate(dataPaths.boards);
  };

  return (
    <>
      <main className="di-main di-board" id="di-main" aria-label={b.title}>
        <BoardHeader
          board={b}
          editable={editable}
          blocked={blocked}
          editing={editing}
          onEdit={() => setEditing((v) => !v)}
          onExport={() => void exportPage()}
          onSheet={setSheet}
          onDelete={() => void deleteBoard()}
          write={write}
        >
          <Slicers params={params} cross={cross} onChange={setSlicers} onClearCross={() => setCross(null)} />
        </BoardHeader>
        <div className="di-page" role="tabpanel" aria-labelledby={`tab-${page.id}`}>
          {editing ? (
            <div className="di-hint di-row center between" role="status">
              <span className="di-small">Editing “{page.name}”: move, resize or remove tiles, or add tiles from the library. Changes save as you make them.</span>
              <span className="di-row center tight">
                <Button size="sm" onClick={() => setSheet({ type: 'widgets', pageId: page.id })}>
                  Add tiles
                </Button>
                <Button size="sm" variant="primary" onClick={() => setEditing(false)}>
                  Done
                </Button>
              </span>
            </div>
          ) : null}
          {page.widgets.length ? (
            <div className="di-wgrid" ref={grid} aria-label={`Tiles on ${page.name}`}>
              {page.widgets.map((r, i) => (
                <BoardTile
                  key={r.id}
                  tile={r}
                  def={defOf(r.widget)}
                  filters={filtersFor(r, slicers, cross)}
                  index={i}
                  count={page.widgets.length}
                  editable={editable}
                  blocked={blocked}
                  editing={editing}
                  onCross={setCross}
                  onRow={(row) => setSheet({ type: 'drill', widget: r.widget, row, filters: filtersFor(r, slicers, cross) })}
                  onFocus={() => setSheet({ type: 'focus', widget: r.widget, filters: filtersFor(r, slicers, cross) })}
                  onMove={(d) => moveTile(r.id, d)}
                  onResize={(s) => resizeTile(r.id, s)}
                  onRemove={(title) => void removeTile(r.id, title)}
                />
              ))}
            </div>
          ) : (
            <div className="di-card">
              <EmptyState
                title="This page is empty"
                action={
                  editable ? (
                    <Button size="sm" variant="primary" onClick={() => setSheet({ type: 'widgets', pageId: page.id })}>
                      Add tiles
                    </Button>
                  ) : undefined
                }
              >
                {editable ? 'Add tiles from the library, from any figure’s menu (Add to a dashboard), or shape it with a sentence.' : `Only its owner, ${nameOf(b.owner)}, can add tiles to it.`}
              </EmptyState>
            </div>
          )}
          {page.widgets.length && !editing ? (
            <p className="di-note">
              {anyOpen
                ? `${plural(page.widgets.length, 'tile')} · select a bar to filter the page; open a table row for its transactions.`
                : 'These tiles are outside your data access; colleagues with access see them. Duplicate the board to build your own.'}
            </p>
          ) : null}
        </div>
        <PageTabs board={b} page={page} index={index} editable={editable} blocked={blocked} write={write} onPage={goPage} onSheet={setSheet} />
      </main>
      <SidePane board={b} page={page} editable={editable} blocked={blocked} slicers={slicers} cross={cross} write={write} onClear={() => setSlicers(new URLSearchParams(params.get('page') ? { page: params.get('page') as string } : {}))} onFilters={(f) => setSlicers(withFilters(params, f))} />
      <BoardSheets board={b} sheet={sheet} onClose={() => setSheet(null)} write={write} onPage={goPage} />
    </>
  );
}
