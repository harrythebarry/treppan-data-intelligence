import type { Role } from '../../features/data/types';
import { dataPaths } from '../paths';

/** The Admin pages this module adds to `dataPaths`. */
export const adminPaths = {
  mappings: `${dataPaths.admin}/mappings`,
  kpis: `${dataPaths.admin}/kpis`,
  loads: `${dataPaths.admin}/loads`,
} as const;

/** Where Admin opens for a person: roles for an administrator, else the page of the finance control they hold. */
export function adminHome(role: Pick<Role, 'parts' | 'certify' | 'sources'> | undefined): string {
  if (role?.parts.admin || !role) return dataPaths.admin;
  return role.certify ? adminPaths.kpis : adminPaths.loads;
}
