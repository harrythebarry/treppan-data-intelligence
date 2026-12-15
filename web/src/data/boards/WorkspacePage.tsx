import { Plus } from 'lucide-react';
import { Link } from 'react-router-dom';
import { isDataError } from '../../features/data/errors';
import { AccessLock } from '../common/AccessLock';
import { Button } from '../common/Button';
import { Card } from '../common/Card';
import { DataUnavailable } from '../common/DataUnavailable';
import { EmptyState } from '../common/EmptyState';
import { Stale } from '../common/Stale';
import { useRepos } from '../context';
import { usePageTitle } from '../layout/pageTitle';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { useDataResource } from '../useData';
import { groupBoards, sectionEmpty, SECTION_NAMES, type BoardGroups } from './boardRules';
import { BoardRow } from './BoardRow';
import { HandOverCard } from './HandOverCard';
import { SendingCard } from './SendingCard';
import { useBoardActions, useBoardList, useBoardsOutlet, useLoad } from './useBoards';
import { useExtended } from './useExtended';

const ORDER: (keyof BoardGroups)[] = ['following', 'mine', 'department', 'group', 'finance'];

const day = (iso: string) => new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });

const KIND: Record<string, string> = { board: 'Board', page: 'Page', widget_ref: 'Tile' };

/**
 * `/data/boards`: every board the person may open, by section, and what they deleted (boards, and pages and tiles of
 * their boards), restorable for 30 days.
 */
export function WorkspacePage() {
  usePageTitle('Boards');
  const { access: accessRepo } = useRepos();
  const list = useBoardList();
  const load = useLoad();
  const { me, isAdmin } = usePersona();
  const x = useExtended();
  const { openNew } = useBoardsOutlet();
  const { restore, restorePart } = useBoardActions();
  const deleted = useDataResource('boards:deleted', () => (x ? x.deletedHere() : accessRepo.deleted()));
  const mine = (deleted.data ?? []).filter((d) => d.deletedBy === me?.id && (d.type === 'board' || ((d.type === 'page' || d.type === 'widget_ref') && !!d.parent)));
  const groups = groupBoards(list.data ?? [], me?.id);

  let body;
  if (list.error && !list.data) {
    body = isDataError(list.error, 'forbidden') || isDataError(list.error, 'out_of_scope') ? (
      <Card pad>
        <AccessLock title="Your role does not include Databoards." />
      </Card>
    ) : (
      <Card pad>
        <DataUnavailable onRetry={() => void list.reload()} />
      </Card>
    );
  } else if (!list.data) {
    body = (
      <div className="di-stack" aria-busy="true" aria-label="Loading boards">
        <div className="di-skel" style={{ height: 120 }} />
        <div className="di-skel" style={{ height: 120 }} />
      </div>
    );
  } else if (!list.data.length) {
    body = (
      <Card>
        <EmptyState title="No boards yet" action={<Button variant="primary" onClick={openNew}>New board</Button>}>
          Start one from a template, from a sentence, or restore one you deleted below.
        </EmptyState>
      </Card>
    );
  } else {
    /* The finance views are a section only for somebody who has them. */
    body = ORDER.filter((k) => k !== 'finance' || groups.finance.length).map((k) => (
      <Card key={k} title={SECTION_NAMES[k]} meta={groups[k].length ? `${groups[k].length}` : undefined} label={SECTION_NAMES[k]}>
        {groups[k].length ? (
          <div className="di-tw">
            <table className="di-table di-btable">
              <caption className="di-sr">{SECTION_NAMES[k]}</caption>
              <thead>
                <tr>
                  <th scope="col">Board</th>
                  <th scope="col">Status</th>
                  <th scope="col">Owner</th>
                  <th scope="col">Shared with</th>
                  <th scope="col" className="r">
                    Pages
                  </th>
                  <th scope="col" className="r">
                    Followers
                  </th>
                  <th scope="col">
                    <span className="di-sr">Follow</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {groups[k].map((b) => (
                  <BoardRow key={b.id} board={b} />
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="di-note" style={{ padding: '12px 14px' }}>
            {sectionEmpty(k, groups, me?.id)}
          </p>
        )}
      </Card>
    ));
  }

  return (
    <main className="di-main" id="di-main">
      <div className="di-page">
        <div className="di-row center between">
          <div className="di-stack" style={{ gap: 4 }}>
            <h1>Databoards</h1>
            <p className="di-muted">Reports on your data, from a template or a sentence, followed and shared. Each tile is drawn again on every load, for each viewer, with their own access.</p>
          </div>
          <div className="di-row center tight">
            {load ? <Stale load={load} /> : null}
            <Link className="di-btn" to={dataPaths.templates}>
              Templates
            </Link>
            <Button variant="primary" icon={<Plus size={15} aria-hidden="true" />} onClick={openNew}>
              New board
            </Button>
          </div>
        </div>
        {body}
        {x && list.data ? <SendingCard boards={list.data} x={x} /> : null}
        {x && isAdmin ? <HandOverCard x={x} /> : null}
        {mine.length ? (
          <Card title="Recently deleted" meta="Restorable for 30 days" label="Recently deleted boards, pages and tiles">
            <div className="di-list">
              {mine.map((d) => (
                <div key={d.id} className="di-li">
                  <span className="di-grow">
                    {d.name}
                    <div className="di-small di-muted">
                      {KIND[d.type]} · deleted {day(d.deletedAt)} · restorable until {day(d.restoreUntil)}
                    </div>
                  </span>
                  <Button
                    size="sm"
                    onClick={() => void (d.type === 'board' ? restore(d.id, d.name) : restorePart(d.type as 'page' | 'widget_ref', d.parent as string, d.id, d.name))}
                    aria-label={`Restore ${KIND[d.type].toLowerCase()} ${d.name}`}
                  >
                    Restore
                  </Button>
                </div>
              ))}
            </div>
          </Card>
        ) : null}
      </div>
    </main>
  );
}
