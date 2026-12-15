import { Plus } from 'lucide-react';
import { Link, NavLink, useLocation } from 'react-router-dom';
import { Button } from '../common/Button';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { canEditBoard, groupBoards, scopeName, SECTION_NAMES, type BoardGroups } from './boardRules';
import { useBoardList, useTemplates } from './useBoards';

const ORDER: (keyof BoardGroups)[] = ['following', 'mine', 'department', 'group', 'finance'];

/** The workspace panel: New board, the boards by section (each once), and Templates. */
export function BoardsPanel({ onNew }: { onNew: () => void }) {
  const list = useBoardList();
  const templates = useTemplates();
  const { me, can } = usePersona();
  const { pathname } = useLocation();
  const groups = groupBoards(list.data ?? [], me?.id);
  /* The board open now: the segment after /data/boards/ (decoded, as ids are encoded in addresses). */
  const seg = pathname.startsWith(`${dataPaths.boards}/`) ? pathname.slice(dataPaths.boards.length + 1).split('/')[0] : '';
  const current = seg ? decodeURIComponent(seg) : '';
  return (
    <nav className="di-panel di-bpanel" aria-label="Boards">
      {can('boards') ? (
        <Button variant="primary" icon={<Plus size={15} aria-hidden="true" />} onClick={onNew}>
          New board
        </Button>
      ) : null}
      <NavLink to={dataPaths.boards} end className={({ isActive }) => `di-navitem${isActive ? ' on' : ''}`}>
        All boards
        {list.data ? <span className="di-n">{list.data.length}</span> : null}
      </NavLink>
      {list.loading && !list.data ? <div className="di-skel" style={{ height: 80, margin: '8px 9px' }} aria-hidden="true" /> : null}
      {ORDER.map((k) =>
        groups[k].length ? (
          <div key={k} className="di-bgroup" role="group" aria-labelledby={`bp-${k}`}>
            <h4 id={`bp-${k}`}>{SECTION_NAMES[k]}</h4>
            {groups[k].map((b) => (
              <Link key={b.id} to={b.opens ?? dataPaths.board(b.id)} className={`di-navitem${current === b.id ? ' on' : ''}`} aria-current={current === b.id ? 'page' : undefined}>
                <span className="di-grow di-ellipsis">{b.title}</span>
                {!b.standard && !canEditBoard(b, me?.id) ? (
                  <span className="di-n" title={b.owner === me?.id ? `Your copy, published to ${scopeName(b)}` : 'View only: only its owner changes it'}>
                    {b.owner === me?.id ? 'your copy' : 'view'}
                    {b.owner === me?.id ? null : <span className="di-sr"> only</span>}
                  </span>
                ) : null}
              </Link>
            ))}
          </div>
        ) : null,
      )}
      <h4>Start from</h4>
      <NavLink to={dataPaths.templates} className={({ isActive }) => `di-navitem${isActive ? ' on' : ''}`}>
        Templates
        {templates.data ? <span className="di-n">{templates.data.length}</span> : null}
      </NavLink>
    </nav>
  );
}
