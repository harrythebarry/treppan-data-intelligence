/**
 * Data Intelligence contracts and repositories (docs/data-intelligence-app-architecture.md, sections 3-5).
 *
 * `createDataRepositories(env)` answers the in-memory mocks only when mocks were switched on (`VITE_DATA_MOCKS=1`) and
 * the HTTP repositories otherwise, whatever the API base is (an empty base is the page's own origin). Demo data never
 * stands in for a real API.
 */
import { createHttpDataRepositories } from './http';
import { createMockDataRepositories } from './mock';
import type { DataRepositories } from './repositories';

export function createDataRepositories(env: { mocks: boolean }): DataRepositories {
  return env.mocks ? createMockDataRepositories() : createHttpDataRepositories();
}

export type { DataRepositories } from './repositories';
export type { BoardsRepository } from './boards.repository';
export type { LensRepository } from './lens.repository';
export type { RoomsRepository } from './rooms.repository';
export type { EvidenceRepository } from './evidence.repository';
export type { AccessRepository } from './access.repository';
export type { AskRepository } from './ask.repository';
export type { FiguresRepository } from './figures.repository';
export type { HomeRepository } from './home.repository';
export * from './types';
export * from './errors';
export * as access from './access';
export { useResource, invalidate, revalidateAll, resourceCache } from './useResource';
