import type { AccessRepository } from './access.repository';
import type { AskRepository } from './ask.repository';
import type { BoardsRepository } from './boards.repository';
import type { EvidenceRepository } from './evidence.repository';
import type { FiguresRepository } from './figures.repository';
import type { HomeRepository } from './home.repository';
import type { LensRepository } from './lens.repository';
import type { RoomsRepository } from './rooms.repository';
import type { PersonaId } from './types';

/** Every repository the Data app uses, plus the two app-wide hooks a screen needs. */
export interface DataRepositories {
  /** `mock`: the in-memory sample data (mocks mode only). `http`: the planned API. */
  readonly kind: 'mock' | 'http';
  boards: BoardsRepository;
  lens: LensRepository;
  rooms: RoomsRepository;
  evidence: EvidenceRepository;
  access: AccessRepository;
  ask: AskRepository;
  figures: FiguresRepository;
  home: HomeRepository;
  /**
   * "Preview as": later reads answer as that persona would see them. On a backend this is a header the server honours
   * only for data administrators and the CFO; null previews nobody.
   */
  setPreviewAs(persona: PersonaId | null): void;
  /** Told after every successful write (and on a preview change), so open screens revalidate. Returns unsubscribe. */
  onChange(listener: () => void): () => void;
}
