/** The Data repositories over the product API (`docs/ARCHITECTURE.md`, section 5), served by the engine through Brain. */
import type { DataRepositories } from '../repositories';
import type { PersonaId } from '../types';
import { createHttpAccessRepository } from './access';
import { createHttpAskRepository } from './ask';
import { createHttpBoardsRepository } from './boards';
import { createHttpEvidenceRepository } from './evidence';
import { createHttpFiguresRepository } from './figures';
import { createHttpHomeRepository } from './home';
import { createHttpLensRepository } from './lens';
import { createDataHttp } from './request';
import { createHttpRoomsRepository } from './rooms';

export function createHttpDataRepositories(opts: { fetcher?: Parameters<typeof createDataHttp>[0]['fetcher'] } = {}): DataRepositories {
  let preview: PersonaId | null = null;
  const listeners = new Set<() => void>();
  const changed = () => listeners.forEach((l) => l());
  const http = createDataHttp({ preview: () => preview, changed, fetcher: opts.fetcher });
  return {
    kind: 'http',
    boards: createHttpBoardsRepository(http),
    lens: createHttpLensRepository(http),
    rooms: createHttpRoomsRepository(http),
    evidence: createHttpEvidenceRepository(http),
    access: createHttpAccessRepository(http),
    ask: createHttpAskRepository(http, { preview: () => preview, fetcher: opts.fetcher }),
    figures: createHttpFiguresRepository(http),
    home: createHttpHomeRepository(http),
    setPreviewAs(persona) {
      if (preview === persona) return;
      preview = persona;
      changed();
    },
    onChange(listener) {
      listeners.add(listener);
      return () => void listeners.delete(listener);
    },
  };
}

export { createDataHttp, toDataError, DATA_BASE, ENGINE_BASE } from './request';
