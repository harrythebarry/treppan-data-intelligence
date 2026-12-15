/**
 * Who the Data app is drawn for: the signed-in person, or the persona chosen in "Preview as".
 * Everything that hides, locks or disables does it through this (`sees`, `can`, `mayUse`, `canExport`), so a
 * previewed persona sees exactly what that role would. The server still cuts the data; this only draws.
 */
import { createContext, useContext } from 'react';
import type { Kpi, ModuleId, MyAccess, Part, Persona, PersonaId, Person } from '../../features/data/types';

export interface PersonaValue {
  /** The persona the app is drawn as. */
  persona: PersonaId;
  /** Switch "Preview as" (only when `canPreview`). */
  setPersona(persona: PersonaId): void;
  /** Back to the person's own access. */
  endPreview?: () => void;
  personas: Persona[];
  /** Data admins and the CFO may preview; on the mocks everyone may. */
  canPreview: boolean;
  /** The access of `persona`; null while it loads. */
  access: MyAccess | null;
  /** Why `access` could not be read (data engine down, no access, ...); null while loading or once it loaded. */
  accessError?: unknown;
  /** Asks again for `access` (the "Try again" of a failed load). */
  reloadAccess?: () => void;
  me: Person | null;
  /** Whether a KPI's figure (on a slice) is visible: View/Export, or a tracked task's own figure. */
  sees(kpi: Pick<Kpi, 'id' | 'domain'>, slice?: string): boolean;
  canExport(kpi: Pick<Kpi, 'domain'>): boolean;
  can(part: Part): boolean;
  mayUse(module: ModuleId): boolean;
  isAdmin: boolean;
}

export const PersonaContext = createContext<PersonaValue | null>(null);

export function usePersona(): PersonaValue {
  const v = useContext(PersonaContext);
  if (!v) throw new Error('usePersona outside <PersonaProvider>.');
  return v;
}
