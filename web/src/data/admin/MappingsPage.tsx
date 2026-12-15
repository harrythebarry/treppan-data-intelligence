import { useState } from 'react';
import type { Mapping, MappingKind, MappingSuggestion } from '../../features/data/types';
import { Button } from '../common/Button';
import { EmptyState } from '../common/EmptyState';
import { TextField } from '../common/Field';
import { Tag } from '../common/Tag';
import { useRepos } from '../context';
import { LoadError } from '../evidence/LoadError';
import { usePageTitle } from '../layout/pageTitle';
import { useDataResource } from '../useData';
import { AdminPanel } from './AdminPanel';
import { ReasonAction } from './ReasonAction';

const KIND: Record<MappingKind, string> = { company: 'Company', department: 'Department', project: 'Project' };
const codes = (text: string): string[] | null => {
  const list = text.split(/[,\s]+/).filter(Boolean);
  return list.length ? list : null;
};

/**
 * Mappings: Brain's companies, departments and projects against the data's businesses and project codes. A name that
 * matches is a suggestion until a person accepts it, with a reason; what is not mapped is visible only at the group.
 */
export function MappingsPage() {
  usePageTitle('Mappings');
  const { access } = useRepos();
  const mapped = useDataResource('access:mappings', () => access.mappings());
  const suggestions = useDataResource('access:mappings:suggestions', () => access.mappingSuggestions());
  const [editing, setEditing] = useState<string | null>(null);
  const reload = () => {
    void mapped.reload();
    void suggestions.reload();
  };
  const accept = (s: MappingSuggestion) => (
    <ReasonAction
      label="Accept"
      done={`${s.name} is mapped`}
      run={(reason) => access.setMapping(s.kind, s.brainId, [s.suggestion as NonNullable<typeof s.suggestion>], reason)}
      onDone={reload}
    />
  );
  return (
    <>
      <AdminPanel current="mappings" />
      <main className="di-main" id="di-main">
        <div className="di-page">
          <h1>Mappings</h1>
          <p className="di-muted">
            Brain’s companies and projects, against the businesses and project codes in the data. A person sees the rows of the places they hold in Brain, through these mappings. A place that is not mapped here is visible only at the group.
          </p>
          <section className="di-card" aria-label="Suggested mappings">
            <div className="di-cardhead">
              <h2 className="di-grow">Not mapped yet</h2>
            </div>
            {suggestions.error ? (
              <div className="di-ev-qpad">
                <LoadError error={suggestions.error} onRetry={() => void suggestions.reload()} what="Suggestions" />
              </div>
            ) : !suggestions.data ? (
              <div className="di-skel" style={{ height: 80, margin: 12 }} aria-hidden="true" />
            ) : suggestions.data.length ? (
              <ul className="di-list">
                {suggestions.data.map((s) => (
                  <li key={`${s.kind}:${s.brainId}`} className="di-li di-ad-maprow">
                    <div className="di-grow di-stack" style={{ gap: 2 }}>
                      <b>{s.name}</b>
                      <span className="di-small di-muted">
                        {KIND[s.kind]} · {s.brainId}
                      </span>
                      {s.suggestion ? (
                        <span className="di-small">
                          <Tag tone="amber">Suggestion</Tag> {s.suggestion.business}
                          {s.suggestion.projects?.length ? `, ${s.suggestion.projects.join(', ')}` : ''}. Nothing changes until you accept it.
                        </span>
                      ) : (
                        <span className="di-small di-muted">No name matches. Map it by hand below, or leave it: it is seen only at the group.</span>
                      )}
                    </div>
                    {s.suggestion ? accept(s) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState title="Everything in Brain is mapped">Companies and projects that appear in Brain will be listed here.</EmptyState>
            )}
          </section>
          <section className="di-card" aria-label="Mapped places">
            <div className="di-cardhead">
              <h2 className="di-grow">Mapped</h2>
            </div>
            {mapped.error ? (
              <div className="di-ev-qpad">
                <LoadError error={mapped.error} onRetry={() => void mapped.reload()} what="Mappings" />
              </div>
            ) : !mapped.data ? (
              <div className="di-skel" style={{ height: 120, margin: 12 }} aria-hidden="true" />
            ) : mapped.data.length ? (
              <div className="di-tw">
                <table className="di-table">
                  <caption className="di-sr">Brain places and what they map to in the data</caption>
                  <thead>
                    <tr>
                      <th scope="col">Brain</th>
                      <th scope="col">Business</th>
                      <th scope="col">Project codes</th>
                      <th scope="col">
                        <span className="di-sr">Change</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {mapped.data.map((m) => (
                      <MappingRow key={m.id} m={m} open={editing === m.id} onOpen={() => setEditing(editing === m.id ? null : m.id)} onSaved={() => { setEditing(null); reload(); }} />
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState title="Nothing is mapped">Until places are mapped, only the group sees the data.</EmptyState>
            )}
          </section>
        </div>
      </main>
    </>
  );
}

function MappingRow({ m, open, onOpen, onSaved }: { m: Mapping; open: boolean; onOpen: () => void; onSaved: () => void }) {
  const { access } = useRepos();
  const [business, setBusiness] = useState(m.business);
  const [projects, setProjects] = useState((m.projects ?? []).join(', '));
  return (
    <>
      <tr>
        <td>
          <b>{m.brainId}</b>
          <div className="di-small di-muted">{KIND[m.kind]}</div>
        </td>
        <td>{m.business}</td>
        <td>{m.projects?.length ? m.projects.join(', ') : <span className="di-muted">Whole business</span>}</td>
        <td>
          <Button onClick={onOpen} aria-expanded={open}>
            Change
          </Button>
        </td>
      </tr>
      {open ? (
        <tr>
          <td colSpan={4}>
            <ReasonAction label="Save mapping" done="Mapping changed" onDone={onSaved} run={(reason) => access.setMapping(m.kind, m.brainId, [{ business: business.trim(), projects: codes(projects) }], reason)}>
              <TextField label="Business" value={business} onChange={(e) => setBusiness(e.target.value)} />
              <TextField label="Project codes" hint="Separated by commas; empty is the whole business" value={projects} onChange={(e) => setProjects(e.target.value)} />
            </ReasonAction>
            <ReasonAction label="Unmap" variant="default" done="Unmapped: seen only at the group" onDone={onSaved} run={(reason) => access.setMapping(m.kind, m.brainId, [], reason)} />
          </td>
        </tr>
      ) : null}
    </>
  );
}
