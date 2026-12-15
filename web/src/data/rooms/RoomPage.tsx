import { useEffect, useMemo, type ReactNode } from 'react';
import { Link, useParams } from 'react-router-dom';
import { isDataError } from '../../features/data/errors';
import { AccessLock } from '../common/AccessLock';
import { Card } from '../common/Card';
import { DataUnavailable } from '../common/DataUnavailable';
import { EmptyState } from '../common/EmptyState';
import { useRepos } from '../context';
import { usePageTitle } from '../layout/pageTitle';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { useDataResource, usePeople } from '../useData';
import { Composer } from './Composer';
import { DecisionCard } from './DecisionCard';
import { MessageItem } from './MessageItem';
import { RoomContext, type RoomValue } from './roomContext';
import { RoomHeader } from './RoomHeader';
import { RoomSide } from './RoomSide';
import { useRoomFeed, type FeedState } from './useRoomFeed';
import { RoomsPanel } from './RoomsPanel';
import { evidenceChoices, isClosed, kpiOf, mainWidget } from './rules';
import { SharedChart } from './SharedChart';

function Shell({ children, busy }: { children: ReactNode; busy?: boolean }) {
  return (
    <>
      <RoomsPanel />
      <main className="di-main" id="di-main" aria-busy={busy || undefined}>
        <div className="di-page">{children}</div>
      </main>
    </>
  );
}

/** How many messages there are, and whether new ones appear by themselves. */
function Posted({ count, feed }: { count: number; feed: FeedState }) {
  return (
    <span className="di-room-posted">
      {count} {count === 1 ? 'message' : 'messages'}
      {feed === 'live' ? (
        <span className="di-room-live" title="New messages, decisions and changes appear here as they happen">
          <i aria-hidden="true" />
          Live
        </span>
      ) : feed === 'waiting' ? (
        <span className="di-room-live off" role="status" title="New messages will appear once the connection is back. Reloading the page also brings them.">
          <i aria-hidden="true" />
          Reconnecting
        </span>
      ) : null}
    </span>
  );
}

/** A Dataroom: header and progress, the shared chart, the thread with the decision and the reply box, and the side pane. */
export function RoomPage() {
  const { id = '' } = useParams();
  const repos = useRepos();
  const { me, sees } = usePersona();
  const { nameOf } = usePeople();
  const room = useDataResource(`room:${id}`, () => repos.rooms.get(id));
  const messages = useDataResource(room.data ? `room:${id}:messages` : null, () => repos.rooms.messages(id));
  const kpis = useDataResource('kpis', () => repos.figures.kpis(), { maxAge: 5 * 60_000 });
  const widgets = useDataResource('widgets', () => repos.figures.widgets(), { maxAge: 5 * 60_000 });
  usePageTitle(room.data?.title ?? 'Room');

  const r = room.data;
  const reloadRoom = room.reload;
  /* A lost right or a deleted room takes the page away at once; a read that only failed leaves what was read. */
  const lost = isDataError(room.error, 'forbidden') || isDataError(room.error, 'out_of_scope') || isDataError(room.error, 'not_found');
  const feed = useRoomFeed(r && !lost ? id : undefined);
  const value = useMemo<RoomValue | null>(() => {
    if (!r) return null;
    const kpi = kpiOf(kpis.data, r.kpi);
    /* In time order, whatever order the server answers in. */
    const msgs = [...(messages.data ?? [])].sort((a, b) => a.at.localeCompare(b.at));
    return {
      room: r,
      messages: msgs,
      kpi,
      widget: widgets.data ? mainWidget(r.kpi, widgets.data) : undefined,
      widgetsLoaded: !!widgets.data,
      kpiLabels: (kpis.data ?? []).map((k) => k.label),
      me: me?.id,
      isOwner: r.owner === me?.id,
      ownerName: nameOf(r.owner),
      open: !isClosed(r),
      choices: evidenceChoices(r, msgs, kpi?.label ?? 'the figure', !!kpi && sees(kpi, r.slice)),
      reload: () => void reloadRoom(),
    };
  }, [r, kpis.data, widgets.data, messages.data, me?.id, nameOf, reloadRoom, sees]);

  /* Opening the room reads it: the reader's unread count and notices about it are cleared. */
  const unread = r?.unread ?? 0;
  const roomId = r?.id;
  const { rooms } = repos;
  useEffect(() => {
    if (roomId && unread > 0) rooms.markRead(roomId).catch(() => undefined);
  }, [roomId, unread, rooms]);

  if (room.error && (lost || !r)) {
    const e = room.error;
    return (
      <Shell>
        <h1>Room</h1>
        <div className="di-card pad di-stack">
          {isDataError(e, 'out_of_scope') ? (
            <AccessLock title="Your data access does not cover this room.">A room is open only to people who see the figure it is about. An admin sets what you can see.</AccessLock>
          ) : isDataError(e, 'forbidden') ? (
            <AccessLock title="You are not a member of this room.">Ask its owner to invite you.</AccessLock>
          ) : isDataError(e, 'not_found') ? (
            <EmptyState title="This room is no longer here">It may have been deleted. A deleted room can be restored for 30 days from Admin › Recently deleted.</EmptyState>
          ) : (
            <DataUnavailable onRetry={() => void room.reload()} />
          )}
          <Link to={dataPaths.rooms}>Back to rooms</Link>
        </div>
      </Shell>
    );
  }
  if (!value) {
    return (
      <Shell busy>
        <div className="di-skel" style={{ width: 320, height: 24 }} />
        <div className="di-skel" style={{ height: 90 }} />
        <div className="di-skel" style={{ height: 180 }} />
      </Shell>
    );
  }

  const visible = value.messages;
  const posted = visible.filter((m) => !m.deletedAt).length;
  return (
    <RoomContext.Provider value={value}>
      <RoomsPanel />
      <main className="di-main" id="di-main">
        <div className="di-page">
          <RoomHeader />
          <SharedChart />
          <Card title="Discussion" meta={messages.data ? <Posted count={posted} feed={feed} /> : undefined}>
            <div className="di-room-thread">
              {messages.error && !messages.data ? (
                <DataUnavailable onRetry={() => void messages.reload()} />
              ) : !messages.data ? (
                <div className="di-skel" style={{ height: 80 }} aria-hidden="true" />
              ) : visible.length ? (
                <ol className="di-room-msgs" aria-label="Messages" aria-live="polite" aria-relevant="additions">
                  {visible.map((m) => (
                    <MessageItem key={m.id} message={m} />
                  ))}
                </ol>
              ) : (
                <EmptyState title="No messages yet">{value.open ? 'Start with a question about the figure, or ask the data privately and post the answer card.' : 'The room closed without messages.'}</EmptyState>
              )}
              <DecisionCard />
              {value.open ? <Composer /> : <p className="di-note">The room is closed: its thread is kept as the record.</p>}
            </div>
          </Card>
        </div>
      </main>
      <RoomSide />
    </RoomContext.Provider>
  );
}
