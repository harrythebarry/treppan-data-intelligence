import { Route, Routes } from 'react-router-dom';
import { AuditPage } from './AuditPage';
import { DeletedPage } from './DeletedPage';
import { PeoplePage } from './PeoplePage';
import { RolesPage } from './RolesPage';
import { WhoPage } from './WhoPage';

/**
 * Admin (`data.access:manage`), `/data/admin/*`: roles and access (the roles × domains matrix, a role's parts and
 * finance controls, Preview as), effective access by person, who can see a domain or KPI, recently deleted (restore
 * within 30 days), and the change log / audit.
 */
export default function AdminModule() {
  return (
    <Routes>
      <Route index element={<RolesPage />} />
      <Route path="people" element={<PeoplePage />} />
      <Route path="who" element={<WhoPage />} />
      <Route path="deleted" element={<DeletedPage />} />
      <Route path="audit" element={<AuditPage />} />
      <Route path="*" element={<RolesPage />} />
    </Routes>
  );
}
