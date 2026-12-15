import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { DOMAINS, type EffectiveAccess } from '../../features/data/types';
import '../styles/boards.css';
import { HandOverCard } from '../boards/HandOverCard';
import { useExtended } from '../boards/useExtended';
import { Button } from '../common/Button';
import { SelectField } from '../common/Field';
import { Tag } from '../common/Tag';
import { useRepos } from '../context';
import { LoadError } from '../evidence/LoadError';
import { usePageTitle } from '../layout/pageTitle';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { useDataResource, usePeople } from '../useData';
import { DOMAIN_NAME, LEVEL, PARTS, PART_NAME, SCOPE_NAME } from './access';
import { AdminPanel } from './AdminPanel';

const OPENED = { role: 'their role', brain: 'a Brain permission' };

/** Where a domain is open, when that is less than everywhere they hold a role. */
function places(opens: EffectiveAccess['opens'], d: keyof NonNullable<EffectiveAccess['opens']>): string {
  const rows = opens?.[d];
  if (!rows || rows === '*' || rows.length === 0) return '';
  return ` · in ${rows.map((r) => (r.projects ? `${r.business} (${r.projects.join(', ')})` : r.business)).join(', ')}`;
}

/** Effective access by person: what each domain shows them and why (their roles and scope), and the parts they hold. */
export function PeoplePage() {
  usePageTitle('Effective access');
  const { access } = useRepos();
  const boards = useExtended();
  const { people } = usePeople();
  const { personas, setPersona, canPreview } = usePersona();
  const navigate = useNavigate();
  const roles = useDataResource('access:roles', () => access.roles());
  const [chosen, setChosen] = useState('');
  const person = chosen || people[0]?.id || '';
  const eff = useDataResource(person ? `access:effective:${person}` : null, () => access.effective(person));
  const e = eff.data;
  const roleNames = (ids: string[]) => ids.map((id) => roles.data?.find((r) => r.id === id)?.name ?? id).join(', ');
  const persona = personas.find((p) => p.person === person);

  return (
    <>
      <AdminPanel current="people" />
      <main className="di-main" id="di-main">
        <div className="di-page">
          <h1>Effective access, by person</h1>
          <p className="di-muted">What a person sees in each data domain, from all the roles they hold, and why. A grant never reaches past the role’s own reach.</p>
          <div className="di-row center">
            <div style={{ width: 320, maxWidth: '100%' }}>
              <SelectField label="Person" value={person} onChange={(ev) => setChosen(ev.target.value)} options={people.map((p) => ({ value: p.id, label: `${p.name} · ${p.title}` }))} />
            </div>
            {persona && canPreview ? (
              <Button
                style={{ alignSelf: 'flex-end' }}
                onClick={() => {
                  setPersona(persona.id);
                  navigate(dataPaths.home);
                }}
              >
                Preview as {persona.name}
              </Button>
            ) : null}
          </div>
          {eff.error ? (
            <div className="di-card pad">
              <LoadError error={eff.error} onRetry={() => void eff.reload()} what="This person" />
            </div>
          ) : !e ? (
            <div className="di-skel" style={{ height: 240 }} aria-hidden="true" />
          ) : (
            <>
              <p className="di-small di-muted">
                {e.roles.length ? `Roles: ${roleNames(e.roles)} · reach: ${SCOPE_NAME[e.scope]}` : 'Holds no role with Data access: sees no figures.'}
              </p>
              <section className="di-card di-tw">
                <table className="di-table">
                  <caption className="di-sr">{`${e.person.name}'s level in each data domain`}</caption>
                  <thead>
                    <tr>
                      <th scope="col">Domain</th>
                      <th scope="col">Can see</th>
                      <th scope="col">Because</th>
                    </tr>
                  </thead>
                  <tbody>
                    {DOMAINS.map((d) => (
                      <tr key={d}>
                        <th scope="row" style={{ fontWeight: 500 }}>
                          {DOMAIN_NAME[d]}
                        </th>
                        <td>
                          <Tag tone={LEVEL[e.levels[d]].tone}>{LEVEL[e.levels[d]].label}</Tag>
                        </td>
                        <td className="di-muted">
                          {e.levels[d] === 'none'
                            ? 'No role grants it'
                            : `${roleNames(e.roles.filter((r) => roles.data?.find((x) => x.id === r)?.levels[d] === e.levels[d]))} · ${SCOPE_NAME[e.scope]}${places(e.opens, d)}`}
                          {e.levels[d] === 'tracked' ? ' · only the figure on a task they own, raised or watch' : ''}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
              <section className="di-card pad di-stack" aria-label="Parts">
                <h3>Modules and rights</h3>
                <ul className="di-chips">
                  {PARTS.map((p) => (
                    <li key={p}>
                      <Tag tone={e.parts[p] ? 'green' : 'gray'}>
                        {e.parts[p] ? 'Yes' : 'No'} · {PART_NAME[p]}
                        {e.parts[p] && e.openedBy?.[p]?.length ? ` · by ${e.openedBy[p]!.map((x) => OPENED[x]).join(' and ')}` : ''}
                      </Tag>
                    </li>
                  ))}
                </ul>
              </section>
            </>
          )}
          {boards ? <HandOverCard x={boards} /> : null}
        </div>
      </main>
    </>
  );
}
