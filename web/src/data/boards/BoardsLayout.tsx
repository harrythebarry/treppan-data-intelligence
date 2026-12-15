import { useMemo, useState } from 'react';
import { Outlet } from 'react-router-dom';
import { BoardsPanel } from './BoardsPanel';
import { NewBoardSheet } from './NewBoardSheet';
import type { BoardsOutlet } from './useBoards';

/** The boards panel (left), the page, and the "New board" sheet any page can open. */
export function BoardsLayout() {
  const [creating, setCreating] = useState(false);
  const outlet = useMemo<BoardsOutlet>(() => ({ openNew: () => setCreating(true) }), []);
  return (
    <>
      <BoardsPanel onNew={() => setCreating(true)} />
      <Outlet context={outlet} />
      {creating ? <NewBoardSheet onClose={() => setCreating(false)} /> : null}
    </>
  );
}
