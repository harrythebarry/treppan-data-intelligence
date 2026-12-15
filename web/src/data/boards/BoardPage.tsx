import { Link, useParams } from 'react-router-dom';
import { isDataError } from '../../features/data/errors';
import { AccessLock } from '../common/AccessLock';
import { Card } from '../common/Card';
import { DataUnavailable } from '../common/DataUnavailable';
import { EmptyState } from '../common/EmptyState';
import { usePageTitle } from '../layout/pageTitle';
import { dataPaths } from '../paths';
import { BoardView } from './BoardView';
import { useBoard } from './useBoards';

/** `/data/boards/:id`: loads the board, and says plainly when it is missing, not open to the person, or unreachable. */
export function BoardPage() {
  const { id = '' } = useParams();
  const board = useBoard(id);
  usePageTitle(board.data?.title ?? 'Board');

  if (board.error && !board.data) {
    const e = board.error;
    return (
      <main className="di-main" id="di-main">
        <div className="di-page">
          <h1>Board</h1>
          <Card pad>
            {isDataError(e, 'not_found') ? (
              <EmptyState title="This board is not here" action={<Link to={dataPaths.boards}>Back to all boards</Link>}>
                It may have been deleted, or it is not shared with you. Boards you deleted can be restored for 30 days from All boards.
              </EmptyState>
            ) : isDataError(e, 'forbidden') || isDataError(e, 'out_of_scope') ? (
              <AccessLock title="This board is not open to you">Ask its owner to share it.</AccessLock>
            ) : (
              <DataUnavailable onRetry={() => void board.reload()} />
            )}
          </Card>
        </div>
      </main>
    );
  }
  if (!board.data) {
    return (
      <main className="di-main" id="di-main" aria-busy="true" aria-label="Loading board">
        <div className="di-page">
          <div className="di-skel" style={{ width: 260, height: 22 }} />
          <div className="di-skel" style={{ height: 36 }} />
          <div className="di-wgrid">
            {[0, 1, 2, 3].map((i) => (
              <div key={i} className="di-skel" style={{ height: 96 }} />
            ))}
          </div>
        </div>
      </main>
    );
  }
  return <BoardView key={board.data.id} board={board.data} resource={board} />;
}
