/**
 * The mocks' repositories: every Data repository over one in-memory store, seeded from the prototype's sample data.
 * Used only in mocks mode (empty `VITE_API_BASE_URL`); see `../index.ts`.
 */
import type { DataRepositories } from '../repositories';
import { createMockAccessRepository } from './access';
import { createMockBoardsRepository } from './boards';
import { createMockEvidenceRepository } from './evidence';
import { createMockFiguresRepository } from './figures';
import { createMockAskRepository } from './ask';
import { createMockHomeRepository } from './home';
import { createMockLensRepository } from './lens';
import { createMockRoomsRepository } from './rooms';
import { getSessionStore, MockStore, type MockOptions } from './store';

/**
 * Repositories over the session's store (one per app session), or over a fresh store when `fresh` is set (tests).
 */
export function createMockDataRepositories(opts: MockOptions & { fresh?: boolean } = {}): DataRepositories & { store: MockStore } {
  const store = opts.fresh ? new MockStore(opts) : getSessionStore(opts);
  return {
    kind: 'mock',
    store,
    boards: createMockBoardsRepository(store),
    lens: createMockLensRepository(store),
    rooms: createMockRoomsRepository(store),
    evidence: createMockEvidenceRepository(store),
    access: createMockAccessRepository(store),
    ask: createMockAskRepository(store),
    figures: createMockFiguresRepository(store),
    home: createMockHomeRepository(store),
    setPreviewAs(persona) {
      const next = persona ?? 'cfo';
      if (store.viewer === next) return;
      store.viewer = next;
      store.changed();
    },
    onChange: (listener) => store.onChange(listener),
  };
}

export { MockStore, resetSessionStore } from './store';
export type { MockOptions } from './store';
