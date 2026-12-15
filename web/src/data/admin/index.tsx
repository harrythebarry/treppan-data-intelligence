import type { ReactNode } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { usePersona } from '../persona/usePersona';
import { adminHome } from './adminPaths';
import { AuditPage } from './AuditPage';
import { DeletedPage } from './DeletedPage';
import '../styles/admin.css';
import { KpisPage } from './KpisPage';
import { LoadsPage } from './LoadsPage';
import { MappingsPage } from './MappingsPage';
import { PeoplePage } from './PeoplePage';
import { RolesPage } from './RolesPage';
import { WhoPage } from './WhoPage';

/**
 * Admin (`data.access:manage`), `/data/admin/*`: roles and access (the roles × domains matrix, a role's parts and
 * finance controls, Preview as), effective access by person, who can see a domain or KPI, recently deleted (restore
 * within 30 days), mappings, KPI sign-off, loads and the refresh schedule, and the change log / audit.
 */
export default function AdminModule() {
  const { access } = usePersona();
  const role = access?.role;
  const only = (allowed: boolean | undefined, page: ReactNode) => (allowed ? page : <Navigate to={adminHome(role)} replace />);
  const admin = role?.parts.admin;
  return (
    <Routes>
      <Route index element={only(admin, <RolesPage />)} />
      <Route path="people" element={only(admin, <PeoplePage />)} />
      <Route path="who" element={only(admin, <WhoPage />)} />
      <Route path="mappings" element={only(admin, <MappingsPage />)} />
      <Route path="kpis" element={<KpisPage />} />
      <Route path="loads" element={<LoadsPage />} />
      <Route path="deleted" element={only(admin, <DeletedPage />)} />
      <Route path="audit" element={only(admin, <AuditPage />)} />
      <Route path="*" element={only(admin, <RolesPage />)} />
    </Routes>
  );
}
