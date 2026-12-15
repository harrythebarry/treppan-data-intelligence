import type { Board } from '../../features/data/types';
import { AddTilesSheet } from './AddTilesSheet';
import { BoardSettingsSheet } from './BoardSettingsSheet';
import type { BoardSheet } from './boardSheet';
import { DrillSheet } from './DrillSheet';
import { FocusSheet } from './FocusSheet';
import { PageSheet } from './PageSheet';
import { ShareSheet } from './ShareSheet';
import { TransferSheet } from './TransferSheet';
import type { useBoardWrite } from './useBoards';

/** Draws the board panel that is open (one at a time). */
export function BoardSheets({ board, sheet, onClose, write, onPage }: { board: Board; sheet: BoardSheet | null; onClose: () => void; write: ReturnType<typeof useBoardWrite>; onPage: (id: string) => void }) {
  if (!sheet) return null;
  switch (sheet.type) {
    case 'settings':
      return <BoardSettingsSheet board={board} write={write} onClose={onClose} />;
    case 'transfer':
      return <TransferSheet board={board} write={write} onClose={onClose} />;
    case 'share':
      return <ShareSheet board={board} onClose={onClose} />;
    case 'page':
      return <PageSheet board={board} pageId={sheet.mode === 'rename' ? sheet.pageId : null} write={write} onClose={onClose} onPage={onPage} />;
    case 'widgets':
      return <AddTilesSheet board={board} pageId={sheet.pageId} onClose={onClose} />;
    case 'drill':
      return <DrillSheet widget={sheet.widget} row={sheet.row} filters={sheet.filters} onClose={onClose} />;
    case 'focus':
      return <FocusSheet widget={sheet.widget} filters={sheet.filters} onClose={onClose} />;
  }
}
