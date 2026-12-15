/** What the engine adds to Databoards (publishing, sending, history...). Null on the mocks: its screens are not offered. */
import { extendedBoards, type BoardsExtended } from '../../features/data/http/boards';
import type { Board, BoardSubscription, FilterSet } from '../../features/data/types';
import { useRepos } from '../context';
import { useDataResource } from '../useData';

export function useExtended(): BoardsExtended | null {
  return extendedBoards(useRepos().boards);
}

const NONE: never[] = [];

/** These read only when the engine answers; on the mocks they are empty. */
export function useCopies(x: BoardsExtended, b: Board) {
  return useDataResource(`board:${b.id}:copies`, () => x.copies(b.id));
}
export function useSubscriptions(x: BoardsExtended | null) {
  return useDataResource<BoardSubscription[]>('boards:subscriptions', () => (x ? x.subscriptions() : Promise.resolve(NONE)));
}
export function useFilterSets(x: BoardsExtended | null, id: string) {
  return useDataResource<FilterSet[]>(`board:${id}:filter-sets`, () => (x ? x.filterSets(id) : Promise.resolve(NONE)));
}
