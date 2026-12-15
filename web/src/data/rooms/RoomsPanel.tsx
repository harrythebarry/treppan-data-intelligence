import { Plus } from 'lucide-react';
import { Link, NavLink } from 'react-router-dom';
import type { Room } from '../../features/data/types';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { useDataResource } from '../useData';
import { isClosed, STATE_LABEL } from './rules';

function Item({ room }: { room: Room }) {
  return (
    <NavLink to={dataPaths.room(room.id)} className={({ isActive }) => `di-navitem di-room-nav${isActive ? ' on' : ''}`}>
      <span className="di-room-nav-t">{room.title}</span>
      <span className="di-n">
        {STATE_LABEL[room.state]}
        {room.unread ? ` · ${room.unread} unread` : ''}
      </span>
    </NavLink>
  );
}

/** The rooms panel: Open a room, my open rooms, and closed ones (filed). */
export function RoomsPanel() {
  const { rooms } = useRepos();
  const list = useDataResource('rooms:all', () => rooms.list());
  const open = (list.data ?? []).filter((r) => !isClosed(r));
  const closed = (list.data ?? []).filter(isClosed);
  return (
    <nav className="di-panel di-rooms-panel" aria-label="Rooms">
      <Link className="di-btn primary" to={{ search: '?open=figure' }} style={{ marginBottom: 6 }}>
        <Plus size={15} aria-hidden="true" />
        Open a room
      </Link>
      <Link className="di-navitem" to={dataPaths.rooms}>
        All rooms
      </Link>
      <h4>My rooms</h4>
      {list.loading && !list.data ? <div className="di-skel" style={{ margin: '4px 9px', height: 28 }} aria-hidden="true" /> : null}
      {list.error ? <span className="di-small di-muted" style={{ padding: '4px 9px' }}>Rooms could not be loaded.</span> : null}
      {open.map((r) => (
        <Item key={r.id} room={r} />
      ))}
      {list.data && !open.length ? <span className="di-small di-muted" style={{ padding: '4px 9px' }}>No open rooms.</span> : null}
      <h4>Closed and filed</h4>
      {closed.map((r) => (
        <Item key={r.id} room={r} />
      ))}
      {list.data && !closed.length ? <span className="di-small di-muted" style={{ padding: '4px 9px' }}>None yet.</span> : null}
    </nav>
  );
}
