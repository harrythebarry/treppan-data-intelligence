import { useContext } from "react";
import { PersonaContext } from "../../data/persona/usePersona";

/** The finance controls a role may hold: `sources` (loads, connectors), `certify` (sign-off) and the `admin` part. */
export function useFinanceControls(): { known: boolean; sources: boolean; certify: boolean; admin: boolean } {
  const role = useContext(PersonaContext)?.access?.role;
  return { known: !!role, sources: !!role?.sources, certify: !!role?.certify, admin: !!role?.parts.admin };
}

/** Whether the person's role holds the finance `sources` control: connections to source systems are the data administrator's. */
export function useCanManageSources(): boolean {
  const c = useFinanceControls();
  return c.sources || c.admin;
}

/** Who may open Data and meaning: whoever holds `sources`, `certify` or `admin`. */
export const mayOpenSources = (c: { sources: boolean; certify: boolean; admin: boolean }): boolean => c.sources || c.certify || c.admin;

/**
 * Whether the person's role holds `export` on any domain. The engine decides each export (a 403 when not), this only
 * explains in advance; with no persona to ask (a test without the frame) it does not get in the way.
 */
export function useMayExport(): boolean {
  const persona = useContext(PersonaContext);
  if (!persona) return true;
  const levels = persona.access?.role.levels;
  if (!levels) return true;
  return Object.values(levels).some((level) => level === "export");
}
