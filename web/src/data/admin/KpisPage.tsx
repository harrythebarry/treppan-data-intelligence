import { useState } from 'react';
import type { AdminKpi, SignoffState, Tone } from '../../features/data/types';
import { Button } from '../common/Button';
import { EmptyState } from '../common/EmptyState';
import { Tag } from '../common/Tag';
import { useRepos } from '../context';
import { LoadError } from '../evidence/LoadError';
import { whenLabel } from '../evidence/labels';
import { usePageTitle } from '../layout/pageTitle';
import { useDataResource, usePeople } from '../useData';
import { DOMAIN_NAME } from './access';
import { AdminPanel } from './AdminPanel';
import { ReasonAction } from './ReasonAction';

const STATE: Record<SignoffState, { label: string; tone: Tone }> = {
  certified: { label: 'Certified', tone: 'green' },
  reconciled: { label: 'Reconciled, awaiting sign-off', tone: 'blue' },
  draft: { label: 'Draft', tone: 'gray' },
  projection: { label: 'Projection', tone: 'gray' },
  under_review: { label: 'Under review', tone: 'amber' },
};

/**
 * KPIs and sign-off: the catalogue with owner, domain and where each definition stands with finance. A KPI that does
 * not reconcile is under review, whoever signed it off, and cannot be signed off until it does. Source changes are
 * explained here, with a reason.
 */
export function KpisPage() {
  usePageTitle('KPIs and sign-off');
  const { access } = useRepos();
  const { nameOf } = usePeople();
  const kpis = useDataResource('admin:kpis', () => access.kpiCatalogue());
  const changes = useDataResource('admin:source-changes', () => access.sourceChanges());
  const [open, setOpen] = useState<string | null>(null);
  const refresh = () => {
    void kpis.reload();
    void changes.reload();
  };
  const open_ = changes.data?.filter((c) => c.status === 'open') ?? [];
  return (
    <>
      <AdminPanel current="kpis" />
      <main className="di-main" id="di-main">
        <div className="di-page">
          <h1>KPIs and sign-off</h1>
          <p className="di-muted">Who owns each definition and whether finance has signed it off. A figure that no longer reconciles shows as under review until its source change is explained.</p>

          <section className="di-card" aria-label="Source changes">
            <div className="di-cardhead">
              <h2 className="di-grow">Source changes</h2>
              <span className="di-small di-muted">{changes.data ? `${open_.length} to explain` : ''}</span>
            </div>
            {changes.error ? (
              <div className="di-ev-qpad">
                <LoadError error={changes.error} onRetry={() => void changes.reload()} what="Source changes" />
              </div>
            ) : !changes.data ? (
              <div className="di-skel" style={{ height: 60, margin: 12 }} aria-hidden="true" />
            ) : open_.length ? (
              <ul className="di-list">
                {open_.map((c) => (
                  <li key={c.id} className="di-li di-ad-maprow">
                    <div className="di-grow di-stack" style={{ gap: 2 }}>
                      <b>{c.subject}</b>
                      <span className="di-small">{c.detail}</span>
                      <span className="di-small di-muted">Affects {c.kpis.join(', ') || 'no KPI'} · {whenLabel(c.at)}</span>
                    </div>
                    <ReasonAction label="Explain" done="Explained: its KPIs leave review" run={(reason) => access.explainSourceChange(c.id, reason)} onDone={refresh} />
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState title="Nothing to explain">Every change in the sources on this load has been explained.</EmptyState>
            )}
          </section>

          <section className="di-card" aria-label="KPI catalogue">
            {kpis.error ? (
              <div className="di-ev-qpad">
                <LoadError error={kpis.error} onRetry={() => void kpis.reload()} what="The KPI catalogue" />
              </div>
            ) : !kpis.data ? (
              <div className="di-skel" style={{ height: 240, margin: 12 }} aria-hidden="true" />
            ) : (
              <div className="di-tw">
                <table className="di-table">
                  <caption className="di-sr">KPIs with owner, domain and sign-off state</caption>
                  <thead>
                    <tr>
                      <th scope="col">KPI</th>
                      <th scope="col">Domain</th>
                      <th scope="col">Owner</th>
                      <th scope="col">Sign-off</th>
                      <th scope="col">
                        <span className="di-sr">Sign off</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {kpis.data.map((k) => (
                      <KpiRow key={k.id} k={k} nameOf={nameOf} open={open === k.id} onOpen={() => setOpen(open === k.id ? null : k.id)} onDone={() => { setOpen(null); refresh(); }} />
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      </main>
    </>
  );
}

function KpiRow({ k, nameOf, open, onOpen, onDone }: { k: AdminKpi; nameOf: (id: string) => string; open: boolean; onOpen: () => void; onDone: () => void }) {
  const { access } = useRepos();
  const s = STATE[k.signoffState];
  return (
    <>
      <tr>
        <td>
          <b>{k.label}</b>
          <div className="di-small di-muted">{k.definition}</div>
        </td>
        <td>{DOMAIN_NAME[k.domain]}</td>
        <td>{k.owner}</td>
        <td>
          <Tag tone={s.tone}>{s.label}</Tag>
          {k.signedOffBy ? (
            <div className="di-small di-muted">
              {nameOf(k.signedOffBy)}
              {k.signedOffAt ? ` · ${whenLabel(k.signedOffAt)}` : ''}
            </div>
          ) : null}
          {k.reasons.map((r) => (
            <div key={r} className="di-small di-muted">
              {r}
            </div>
          ))}
        </td>
        <td>
          {k.canCertify ? (
            <Button onClick={onOpen} aria-expanded={open}>
              Sign off
            </Button>
          ) : null}
        </td>
      </tr>
      {open ? (
        <tr>
          <td colSpan={5}>
            <ReasonAction label={`Sign off ${k.label}`} done={`${k.label} is certified`} run={(reason) => access.certifyKpi(k.id, reason)} onDone={onDone} />
          </td>
        </tr>
      ) : null}
    </>
  );
}
