import { Ellipsis } from 'lucide-react';
import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import type { Board } from '../../features/data/types';
import { Button } from '../common/Button';
import { Menu, type MenuItem } from '../common/Menu';
import { Stale } from '../common/Stale';
import { Tag } from '../common/Tag';
import { useToast } from '../common/toast';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { usePeople } from '../useData';
import { canTransferBoard, deleteRule, scopeName } from './boardRules';
import type { BoardSheet } from './boardSheet';
import { useBoardActions, useLoad, type BoardWrite } from './useBoards';
import { useExtended } from './useExtended';

/**
 * The board's header: title, certification, owner and data date; the toolbar (Follow · Edit · Export · Subscribe ·
 * Share) and the board menu (settings, duplicate, add a page, transfer, delete). What the person may not do stays in
 * the menu, disabled, with the reason.
 */
export function BoardHeader({
  board: b,
  editable,
  blocked,
  editing,
  onEdit,
  onExport,
  onSheet,
  onDelete,
  write,
  children,
}: {
  board: Board;
  editable: boolean;
  blocked: string | null;
  editing: boolean;
  onEdit: () => void;
  onExport: () => void;
  onSheet: (s: BoardSheet) => void;
  onDelete: () => void;
  write: BoardWrite;
  children?: ReactNode;
}) {
  const load = useLoad();
  const toast = useToast();
  const { me, isAdmin, access } = usePersona();
  const x = useExtended();
  const { nameOf } = usePeople();
  const { toggleFollow, duplicate } = useBoardActions();
  const owner = b.standard ? 'Finance' : b.owner === me?.id ? 'you' : nameOf(b.owner);
  const del = deleteRule(b, me?.id, nameOf(b.owner), nameOf(b.certifiedBy ?? b.owner));
  const transferable = canTransferBoard(b, me?.id, isAdmin);

  const items: MenuItem[] = [
    { id: 'settings', label: 'Rename and settings…', hint: blocked ?? 'Title, description, default page', disabled: !editable, onSelect: () => onSheet({ type: 'settings' }) },
    { id: 'page', label: 'Add a page…', hint: blocked ?? 'Empty, or from a template', disabled: !editable, onSelect: () => onSheet({ type: 'page', mode: 'add' }) },
    { id: 'dup', label: 'Duplicate', hint: 'A copy you own, in My boards', onSelect: () => void duplicate(b) },
    ...(x && editable
      ? [
          { id: 'history', label: 'Version history…', hint: 'See earlier layouts, and put one back', onSelect: () => onSheet({ type: 'history' }) },
          { id: 'template', label: 'Make a template…', hint: 'Keep its tiles to start other boards from', onSelect: () => onSheet({ type: 'template' }) },
        ]
      : []),
    ...(x && editable && access?.role.certify && !b.certified
      ? [{ id: 'certify', label: 'Certify this board', hint: 'Only when every tile is a certified KPI', onSelect: () => void write((v) => x.certify(b.id, v), 'The board is certified') }]
      : []),
    ...(x && b.certified && b.certifiedBy === me?.id
      ? [{ id: 'uncertify', label: 'End certification', hint: 'For this board and its published copies', onSelect: () => void write((v) => x.uncertify(b.id, v), 'It is no longer certified') }]
      : []),
    { id: 'transfer', label: 'Transfer ownership…', hint: transferable ? 'When someone leaves or changes role' : 'Owners and administrators transfer boards', disabled: !transferable, onSelect: () => onSheet({ type: 'transfer' }) },
    { id: 'delete', label: 'Delete board', hint: del.reason, danger: true, disabled: !del.allowed, section: true, onSelect: onDelete },
  ];

  return (
    <header className="di-bhead">
      <div className="di-row center tight">
        <h1 className="di-btitle" tabIndex={-1}>
          {b.title}
        </h1>
        {b.certified ? <Tag tone="green">Certified</Tag> : <Tag>Not certified</Tag>}
        {!editable ? <Tag tone="gray">View only</Tag> : null}
        <span className="di-small di-muted di-grow">
          Owner {owner} · {scopeName(b)}
          {b.isDefault ? ' · the default board there' : ''}
        </span>
        {load ? <Stale load={load} /> : null}
      </div>
      <div className="di-row center tight di-btools" role="toolbar" aria-label="Board actions">
        <Button size="sm" on={b.following} aria-pressed={b.following} onClick={() => void toggleFollow(b)}>
          {b.following ? 'Following' : 'Follow'}
        </Button>
        <Button size="sm" on={editing} aria-pressed={editing} disabled={!editable} title={blocked ?? 'Move, resize or remove tiles'} onClick={onEdit}>
          {editing ? 'Done editing' : 'Edit'}
        </Button>
        <Button size="sm" onClick={onExport} title="Exports this page, cut to your access">
          Export
        </Button>
        <Button size="sm" onClick={() => (x ? onSheet({ type: 'subscribe' }) : toast.show('Scheduled summaries arrive in stage two: a link and a summary in names and directions, never figures.'))}>
          Subscribe
        </Button>
        <Button size="sm" onClick={() => onSheet({ type: 'share' })}>
          Share
        </Button>
        <Menu
          label="Board options"
          width={290}
          items={items}
          trigger={
            <button type="button" className="di-btn sm" aria-label={`Board options for ${b.title}`} title="Board options">
              <Ellipsis size={15} aria-hidden="true" />
            </button>
          }
        />
        {b.opens ? (
          <Link className="di-btn sm" to={b.opens}>
            Open the finance screen
          </Link>
        ) : null}
        {!editable && blocked ? (
          <span className="di-note">
            {blocked}.{' '}
            {b.publishedFrom ? <Link to={dataPaths.board(b.publishedFrom)}>Open the original</Link> : 'Duplicate it to make your own.'}
          </span>
        ) : null}
      </div>
      {b.description ? <p className="di-small di-muted">{b.description}</p> : null}
      {children}
    </header>
  );
}
