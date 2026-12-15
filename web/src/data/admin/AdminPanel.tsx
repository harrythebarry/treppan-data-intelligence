import { Link } from 'react-router-dom';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { useDataResource } from '../useData';

type Current = 'roles' | 'people' | 'who' | 'deleted' | 'audit';

/** Admin's left panel. */
export function AdminPanel({ current }: { current: Current }) {
  const { access } = useRepos();
  const roles = useDataResource('access:roles', () => access.roles());
  const deleted = useDataResource('access:deleted', () => access.deleted());
  const item = (id: Current, to: string, label: string, n?: number) => (
    <Link key={id} to={to} className={`di-navitem${current === id ? ' on' : ''}`} aria-current={current === id ? 'page' : undefined}>
      {label}
      {n !== undefined ? <span className="di-n">{n}</span> : null}
    </Link>
  );
  return (
    <nav className="di-panel" aria-label="Admin">
      <h4>Access</h4>
      {item('roles', dataPaths.admin, 'Roles and access', roles.data?.length)}
      {item('people', dataPaths.adminPeople, 'Effective access')}
      {item('who', dataPaths.adminWho, 'Who can see this?')}
      <h4>Governance</h4>
      {item('deleted', dataPaths.adminDeleted, 'Recently deleted', deleted.data?.length)}
      {item('audit', dataPaths.adminAudit, 'Change log and audit')}
    </nav>
  );
}
