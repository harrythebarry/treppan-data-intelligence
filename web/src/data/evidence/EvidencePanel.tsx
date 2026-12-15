import { Link } from 'react-router-dom';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { useDataResource } from '../useData';

/** Evidence's left panel on the tracked tasks, playbooks and task pages: To review, Tracked tasks, Playbooks (for people with Evidence). */
export function EvidencePanel({ current }: { current: 'review' | 'tracked' | 'playbooks' | 'task' }) {
  const { evidence } = useRepos();
  const { mayUse } = usePersona();
  const allowed = mayUse('evidence');
  const queue = useDataResource(allowed ? 'evidence:cases:review' : null, () => evidence.cases('review'));
  const tracked = useDataResource(allowed ? 'evidence:tracked' : null, () => evidence.trackedTasks());
  const playbooks = useDataResource(allowed ? 'evidence:playbooks' : null, () => evidence.playbooks());
  const item = (to: string, label: string, on: boolean, n?: number) => (
    <Link to={to} className={`di-navitem${on ? ' on' : ''}`} aria-current={on ? 'page' : undefined}>
      {label}
      {n !== undefined ? <span className="di-n">{n}</span> : null}
    </Link>
  );
  /* A task's owner without Evidence rights opens only their task's page: no panel. */
  if (!allowed) return null;
  return (
    <nav className="di-panel" aria-label="Evidence">
      <h4>Evidence</h4>
      {item(dataPaths.evidence, 'To review', current === 'review', queue.data?.filter((c) => !c.roadmap).length)}
      {item(dataPaths.tracked, 'Tracked tasks', current === 'tracked', tracked.data?.length)}
      {item(dataPaths.playbooks, 'Playbooks', current === 'playbooks', playbooks.data?.length)}
    </nav>
  );
}
