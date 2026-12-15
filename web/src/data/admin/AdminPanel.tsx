import { Link } from 'react-router-dom';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { useDataResource } from '../useData';
import { adminPaths } from './adminPaths';

type Current = 'roles' | 'people' | 'who' | 'mappings' | 'kpis' | 'loads' | 'deleted' | 'audit';

/** Admin's left panel. What a person cannot open is not listed: sign-off and loads need their own finance controls. */
export function AdminPanel({ current }: { current: Current }) {
  const { access } = useRepos();
  const me = useDataResource('access:me', () => access.me());
  const role = me.data?.role;
  const admin = !!role?.parts.admin;
  const roles = useDataResource(admin ? 'access:roles' : null, () => access.roles());
  const deleted = useDataResource(admin ? 'access:deleted' : null, () => access.deleted());
  const item = (id: Current, to: string, label: string, n?: number) => (
    <Link key={id} to={to} className={`di-navitem${current === id ? ' on' : ''}`} aria-current={current === id ? 'page' : undefined}>
      {label}
      {n !== undefined ? <span className="di-n">{n}</span> : null}
    </Link>
  );
  return (
    <nav className="di-panel" aria-label="Admin">
      {admin ? (
        <>
          <h4>Access</h4>
          {item('roles', dataPaths.admin, 'Roles and access', roles.data?.length)}
          {item('people', dataPaths.adminPeople, 'Effective access')}
          {item('who', dataPaths.adminWho, 'Who can see this?')}
          {item('mappings', adminPaths.mappings, 'Mappings')}
        </>
      ) : null}
      {role?.certify || role?.sources ? <h4>Data</h4> : null}
      {role?.certify ? item('kpis', adminPaths.kpis, 'KPIs and sign-off') : null}
      {role?.sources ? item('loads', adminPaths.loads, 'Loads and schedule') : null}
      {admin ? (
        <>
          <h4>Governance</h4>
          {item('deleted', dataPaths.adminDeleted, 'Recently deleted', deleted.data?.length)}
          {item('audit', dataPaths.adminAudit, 'Change log and audit')}
        </>
      ) : null}
    </nav>
  );
}
