import { useState } from 'react';
import { DOMAINS, type Domain } from '../../features/data/types';
import { EmptyState } from '../common/EmptyState';
import { SelectField } from '../common/Field';
import { Tag } from '../common/Tag';
import { useRepos } from '../context';
import { LoadError } from '../evidence/LoadError';
import { usePageTitle } from '../layout/pageTitle';
import { useDataResource, usePeople } from '../useData';
import { DOMAIN_NAME, LEVEL, SCOPE_NAME } from './access';
import { AdminPanel } from './AdminPanel';

/** Who can see this? Pick a domain, or a KPI (its domain), and get every role and person who can see it. */
export function WhoPage() {
  usePageTitle('Who can see this?');
  const { access, figures } = useRepos();
  const { nameOf } = usePeople();
  const kpis = useDataResource('kpis', () => figures.kpis());
  const roles = useDataResource('access:roles', () => access.roles());
  const [domain, setDomain] = useState<Domain>('receivables');
  const [kpi, setKpi] = useState('');
  const who = useDataResource(`access:who:${domain}`, () => access.whoCanSee(domain));
  const k = kpis.data?.find((x) => x.id === kpi);

  return (
    <>
      <AdminPanel current="who" />
      <main className="di-main" id="di-main">
        <div className="di-page">
          <h1>Who can see this?</h1>
          <p className="di-muted">Every role and person who can see a data domain. A KPI belongs to one domain, so it is covered by that domain’s grants.</p>
          <div className="di-grid di-g-2" style={{ maxWidth: 660 }}>
            <SelectField
              label="Domain"
              value={domain}
              onChange={(e) => {
                setDomain(e.target.value as Domain);
                setKpi('');
              }}
              options={DOMAINS.map((d) => ({ value: d, label: DOMAIN_NAME[d] }))}
            />
            <SelectField
              label="Or a KPI"
              value={kpi}
              onChange={(e) => {
                setKpi(e.target.value);
                const next = kpis.data?.find((x) => x.id === e.target.value);
                if (next) setDomain(next.domain);
              }}
              options={[{ value: '', label: 'Any KPI in the domain' }, ...(kpis.data ?? []).map((x) => ({ value: x.id, label: `${x.label} · ${DOMAIN_NAME[x.domain]}` }))]}
            />
          </div>
          {k ? <p className="di-small di-muted">{`${k.label} is in ${DOMAIN_NAME[k.domain]}, owned by ${k.owner}.`}</p> : null}
          <section className="di-card">
            {who.error ? (
              <div className="di-ev-qpad">
                <LoadError error={who.error} onRetry={() => void who.reload()} what="This domain" />
              </div>
            ) : !who.data ? (
              <div className="di-skel" style={{ height: 160, margin: 12 }} aria-hidden="true" />
            ) : who.data.entries.length ? (
              <div className="di-tw">
                <table className="di-table">
                  <caption className="di-sr">{`Who can see ${DOMAIN_NAME[domain]}`}</caption>
                  <thead>
                    <tr>
                      <th scope="col">Role</th>
                      <th scope="col">Level</th>
                      <th scope="col">People</th>
                    </tr>
                  </thead>
                  <tbody>
                    {who.data.entries.map((e) => {
                      const r = roles.data?.find((x) => x.id === e.role);
                      return (
                        <tr key={e.role}>
                          <th scope="row" style={{ fontWeight: 500 }}>
                            {r?.name ?? e.role} <span className="di-small di-muted">· {r ? SCOPE_NAME[r.scope] : ''}</span>
                          </th>
                          <td>
                            <Tag tone={LEVEL[e.level].tone}>{LEVEL[e.level].label}</Tag>
                          </td>
                          <td>
                            {e.people.map(nameOf).join(', ') || 'Nobody yet'}
                            {e.level === 'tracked' ? <span className="di-small di-muted"> (only figures on tasks they own, raised or watch)</span> : null}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState title="Nobody can see this domain">No role has a level on it. Grant one under Roles and access.</EmptyState>
            )}
          </section>
        </div>
      </main>
    </>
  );
}
