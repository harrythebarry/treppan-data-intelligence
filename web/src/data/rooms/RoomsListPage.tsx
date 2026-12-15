import { Plus } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import { isDataError } from '../../features/data/errors';
import type { Room } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { Button } from '../common/Button';
import { DataUnavailable } from '../common/DataUnavailable';
import { EmptyState } from '../common/EmptyState';
import { Stale } from '../common/Stale';
import { Tabs } from '../common/Tabs';
import { Tag } from '../common/Tag';
import { useRepos } from '../context';
import { usePageTitle } from '../layout/pageTitle';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { useDataResource, usePeople } from '../useData';
import { RoomsPanel } from './RoomsPanel';
import { isClosed, isMember, OUTCOME_LABEL, shortDate, STATE_LABEL, STATE_TONE } from './rules';

type View = 'mine' | 'department' | 'closed';
const VIEWS: View[] = ['mine', 'department', 'closed'];

function RoomRow({ room, me }: { room: Room; me: string | undefined }) {
  const { nameOf } = usePeople();
  const member = isMember(room, me);
  /* A room I am not in comes as a summary: its member count, not its members. */
  const n = room.memberCount ?? room.members.length;
  const meta = [room.filedUnder ? `Filed under ${room.filedUnder.ref}` : 'Not filed yet', `Owner ${nameOf(room.owner)}`, `${n} ${n === 1 ? 'member' : 'members'}`, isClosed(room) && room.closedAt ? `Closed ${shortDate(room.closedAt)}` : `Updated ${shortDate(room.updatedAt)}`];
  const body = (
    <>
      <span className="di-grow">
        <span className="di-room-row-t">{room.title}</span>
        <span className="di-small di-muted" style={{ display: 'block' }}>
          {meta.join(' · ')}
        </span>
      </span>
      {room.unread && member ? <Tag tone="blue">{`${room.unread} unread`}</Tag> : null}
      {room.outcome ? <Tag tone="gray">{OUTCOME_LABEL[room.outcome]}</Tag> : null}
      <Tag tone={STATE_TONE[room.state]}>{STATE_LABEL[room.state]}</Tag>
    </>
  );
  if (member) {
    return (
      <li>
        <Link className="di-li" to={dataPaths.room(room.id)}>
          {body}
        </Link>
      </li>
    );
  }
  return (
    <li>
      <div className="di-li">
        {body}
        <span className="di-small di-muted">Not a member: ask {nameOf(room.owner)} to invite you</span>
      </div>
    </li>
  );
}

/** Datarooms: my open rooms, my departments' rooms, and closed rooms (filed), with "Open a room". */
export function RoomsListPage() {
  usePageTitle('Rooms');
  const repos = useRepos();
  const { me } = usePersona();
  const [params, setParams] = useSearchParams();
  const view: View = VIEWS.includes(params.get('view') as View) ? (params.get('view') as View) : 'mine';
  const all = useDataResource('rooms:all', () => repos.rooms.list());
  const dept = useDataResource(view === 'department' ? 'rooms:department' : null, () => repos.rooms.list('department'));
  const summary = useDataResource('home:summary', () => repos.home.summary());

  const mine = (all.data ?? []).filter((r) => !isClosed(r));
  const closed = (all.data ?? []).filter(isClosed);
  const res = view === 'department' ? dept : all;
  const rows = view === 'mine' ? mine : view === 'closed' ? closed : (dept.data ?? []);
  const setView = (v: View) =>
    setParams(
      (p) => {
        const n = new URLSearchParams(p);
        if (v === 'mine') n.delete('view');
        else n.set('view', v);
        return n;
      },
      { replace: true },
    );

  let content;
  if (res.error) {
    content = isDataError(res.error, 'forbidden') || isDataError(res.error, 'out_of_scope') ? <AccessLock title="Your role does not include these rooms." /> : <DataUnavailable onRetry={() => void res.reload()} />;
  } else if (!res.data) {
    content = (
      <div className="di-stack" style={{ padding: 14 }} aria-busy="true" aria-label="Loading rooms">
        <div className="di-skel" style={{ height: 34 }} />
        <div className="di-skel" style={{ height: 34 }} />
      </div>
    );
  } else if (!rows.length) {
    content =
      view === 'mine' ? (
        <EmptyState title="No open rooms" action={<Link to={{ search: '?open=figure' }}>Open a room</Link>}>
          Open one from a figure, a signal, or blank. Rooms you are invited to show here too.
        </EmptyState>
      ) : view === 'department' ? (
        <EmptyState title="No rooms filed under your departments">A room is filed under a department or project when it is set up or closed.</EmptyState>
      ) : (
        <EmptyState title="No closed rooms yet">A room closes with an outcome (a decision, tasks, or no action) and is kept here as the record.</EmptyState>
      );
  } else if (view === 'closed') {
    const groups = new Map<string, Room[]>();
    rows.forEach((r) => groups.set(r.filedUnder?.ref ?? 'Not filed', [...(groups.get(r.filedUnder?.ref ?? 'Not filed') ?? []), r]));
    content = (
      <div className="di-stack" style={{ gap: 0 }}>
        {[...groups.entries()].map(([g, rs]) => (
          <section key={g} aria-label={`Filed under ${g}`}>
            <h3 className="di-room-group">{g}</h3>
            <ul className="di-list di-room-list">
              {rs.map((r) => (
                <RoomRow key={r.id} room={r} me={me?.id} />
              ))}
            </ul>
          </section>
        ))}
      </div>
    );
  } else {
    content = (
      <ul className="di-list di-room-list">
        {rows.map((r) => (
          <RoomRow key={r.id} room={r} me={me?.id} />
        ))}
      </ul>
    );
  }

  return (
    <>
      <RoomsPanel />
      <main className="di-main" id="di-main" aria-busy={res.loading && !res.data ? true : undefined}>
        <div className="di-page">
          <div className="di-row center between">
            <div className="di-stack" style={{ gap: 4 }}>
              <h1>Datarooms</h1>
              <p className="di-muted">Discussions where every point rests on the data. A decision needs evidence attached, and a closed room is kept as the record.</p>
            </div>
            <div className="di-row center tight">
              {summary.data ? <Stale load={summary.data.load} /> : null}
              <Button variant="primary" icon={<Plus size={15} aria-hidden="true" />} onClick={() => setParams((p) => new URLSearchParams([...p.entries(), ['open', 'figure']]))}>
                Open a room
              </Button>
            </div>
          </div>
          <Tabs
            label="Rooms"
            value={view}
            onChange={setView}
            tabs={[
              { id: 'mine', label: 'Mine', ...(all.data ? { count: mine.length } : {}) },
              { id: 'department', label: 'My department’s', ...(dept.data ? { count: dept.data.length } : {}) },
              { id: 'closed', label: 'Closed and filed', ...(all.data ? { count: closed.length } : {}) },
            ]}
          />
          <section className="di-card" role="tabpanel" aria-labelledby={`tab-${view}`}>
            {content}
          </section>
        </div>
      </main>
    </>
  );
}
