import { Ellipsis, Plus } from 'lucide-react';
import type { Board, Page } from '../../features/data/types';
import { Menu, type MenuItem } from '../common/Menu';
import { Tabs } from '../common/Tabs';
import { useSoftDelete } from '../common/useSoftDelete';
import { useRepos } from '../context';
import { pageDeleteReason, plural } from './boardRules';
import type { BoardSheet } from './boardSheet';
import type { useBoardWrite } from './useBoards';

/** The board's pages as tabs, the open page's ⋯ menu (rename, move, default, delete) and Add page. */
export function PageTabs({
  board: b,
  page,
  index,
  editable,
  blocked,
  write,
  onPage,
  onSheet,
}: {
  board: Board;
  page: Page;
  index: number;
  editable: boolean;
  blocked: string | null;
  write: ReturnType<typeof useBoardWrite>;
  onPage: (id: string) => void;
  onSheet: (s: BoardSheet) => void;
}) {
  const { boards } = useRepos();
  const softDelete = useSoftDelete();
  const why = editable ? undefined : (blocked ?? 'Only the board’s owner can change its pages');
  const delWhy = pageDeleteReason(b, editable, blocked);
  const isDefault = b.defaultPage === index;

  const remove = async () => {
    const neighbour = b.pages[index === 0 ? 1 : index - 1];
    const done = await softDelete({
      confirm: {
        title: `Delete the page “${page.name}”?`,
        body: 'The same tiles on other pages stay. You can undo this now, or restore it for 30 days from Recently deleted on All boards.',
        lost: [plural(page.widgets.length, 'tile'), ...(isDefault ? ['It is the default page: the first remaining page becomes the default'] : [])],
        confirmLabel: 'Delete page',
      },
      remove: () => write.removal((v) => boards.removePage(b.id, page.id, v)),
      restore: () => boards.restorePage(b.id, page.id),
      done: `Page “${page.name}” deleted`,
    });
    if (done && neighbour) onPage(neighbour.id);
  };

  const items: MenuItem[] = [
    { id: 'rename', label: 'Rename page…', hint: why, disabled: !editable, onSelect: () => onSheet({ type: 'page', mode: 'rename', pageId: page.id }) },
    { id: 'left', label: 'Move left', hint: why, disabled: !editable || index === 0, onSelect: () => void write((v) => boards.movePage(b.id, page.id, -1, v)) },
    { id: 'right', label: 'Move right', hint: why, disabled: !editable || index === b.pages.length - 1, onSelect: () => void write((v) => boards.movePage(b.id, page.id, 1, v)) },
    {
      id: 'default',
      label: isDefault ? 'This is the default page' : 'Make it the default page',
      hint: why ?? 'The page the board opens on',
      disabled: !editable || isDefault,
      onSelect: () => void write((v) => boards.update(b.id, { defaultPage: index }, v), `“${page.name}” is now the page the board opens on`),
    },
    { id: 'delete', label: 'Delete page', hint: delWhy ?? 'You can undo it', danger: true, disabled: !!delWhy, section: true, onSelect: () => void remove() },
  ];

  return (
    <nav className="di-pagebar" aria-label="Report pages">
      <Tabs label="Pages" tabs={b.pages.map((p) => ({ id: p.id, label: p.name }))} value={page.id} onChange={onPage} />
      <Menu
        label={`Page options: ${page.name}`}
        width={270}
        align="start"
        items={items}
        trigger={
          <button type="button" className="di-wbtn" aria-label={`Page options: ${page.name}`} title="Page options">
            <Ellipsis size={15} aria-hidden="true" />
          </button>
        }
      />
      {editable ? (
        <button type="button" className="di-btn sm ghost" onClick={() => onSheet({ type: 'page', mode: 'add' })}>
          <Plus size={14} aria-hidden="true" />
          Add page
        </button>
      ) : null}
    </nav>
  );
}
