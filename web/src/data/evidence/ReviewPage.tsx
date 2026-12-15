import { Plus } from 'lucide-react';
import { useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { Button } from '../common/Button';
import { EmptyState } from '../common/EmptyState';
import { Tag } from '../common/Tag';
import { useRepos } from '../context';
import { usePageTitle } from '../layout/pageTitle';
import { dataPaths } from '../paths';
import { useDataResource } from '../useData';
import { CaseView } from './CaseView';
import { ClaimSheet } from './ClaimSheet';
import { CASE_FILTERS, CASE_KIND, caseCounts, caseStatus, filterCases, isCaseFilter, VERDICT } from './labels';
import { LoadError } from './LoadError';
import { useReturnFocus } from './useReturnFocus';

/**
 * To review: the queue of cases awaiting the person (their raised tasks marked done, claims about their figures, their
 * AI employees' work), filtered by kind, with decided cases a click away; the chosen case beside it.
 * Filters live in the address (`?kind=claims&show=decided`): ids and words only.
 */
export function ReviewPage() {
  const { id } = useParams();
  const { evidence } = useRepos();
  const [params, setParams] = useSearchParams();
  const kindParam = params.get('kind');
  const kind = isCaseFilter(kindParam) ? kindParam : 'all';
  const decided = params.get('show') === 'decided';
  const [claimOpen, setClaimOpen] = useState(false);
  const claimFocus = useReturnFocus();
  const openClaim = () => {
    claimFocus.remember();
    setClaimOpen(true);
  };
  const queue = useDataResource(decided ? 'evidence:cases:all' : 'evidence:cases:review', () => evidence.cases(decided ? 'all' : 'review'));
  const all = (queue.data ?? []).filter((c) => (decided ? !!c.decision : !c.decision));
  const list = filterCases(all, kind);
  /* One counting rule for the title and the chips: every case shown, roadmap (AI work) cases included and labelled. */
  const counts = caseCounts(all);
  const open = queue.data ? counts.all : undefined;
  const selected = id ?? list[0]?.id;
  usePageTitle(id ? 'Case' : 'To review');

  const setParam = (k: string, v: string | null) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v);
    else next.delete(k);
    setParams(next, { replace: true });
  };
  const search = params.toString() ? `?${params.toString()}` : '';

  return (
    <>
      <nav className="di-panel di-ev-queue" aria-label="Cases to review">
        <div className="di-ev-qhead">
          <div className="di-row center tight">
            <h1 className="di-grow di-ev-qtitle">{decided ? 'Decided' : `To review${open !== undefined ? ` · ${open}` : ''}`}</h1>
            <Button size="sm" variant="primary" icon={<Plus size={14} aria-hidden="true" />} onClick={openClaim}>
              Check a claim
            </Button>
          </div>
          <div className="di-chips" role="group" aria-label="Show cases of this kind">
            {CASE_FILTERS.map((f) => (
              <button key={f.id} type="button" className="di-chip" aria-pressed={kind === f.id} onClick={() => setParam('kind', f.id === 'all' ? null : f.id)}>
                {f.label}
                {queue.data ? <span className="di-small">{counts[f.id]}</span> : null}
              </button>
            ))}
          </div>
          <div className="di-chips" role="group" aria-label="Open or decided">
            <button type="button" className="di-chip" aria-pressed={!decided} onClick={() => setParam('show', null)}>
              Open
            </button>
            <button type="button" className="di-chip" aria-pressed={decided} onClick={() => setParam('show', 'decided')}>
              Decided
            </button>
          </div>
        </div>
        <div className="di-list di-ev-qlist" aria-busy={queue.loading && !queue.data ? true : undefined}>
          {queue.error ? (
            <div className="di-ev-qpad">
              <LoadError error={queue.error} onRetry={() => void queue.reload()} what="The queue" />
            </div>
          ) : !queue.data ? (
            [0, 1, 2].map((i) => <div key={i} className="di-skel" style={{ height: 52, margin: '8px 12px' }} aria-hidden="true" />)
          ) : list.length ? (
            list.map((c) => (
              <Link key={c.id} to={`${dataPaths.evidenceCase(c.id)}${search}`} className={`di-li di-ev-qi${c.id === selected ? ' on' : ''}`} aria-current={c.id === selected ? 'page' : undefined}>
                <span className="di-row center tight">
                  <span className="di-small di-muted">
                    {CASE_KIND[c.kind]}
                    {c.roadmap ? ' · roadmap' : ''}
                  </span>
                  <Tag tone={VERDICT[c.verdict].tone}>{VERDICT[c.verdict].label}</Tag>
                </span>
                <b>{c.subject}</b>
                <span className="di-small di-muted">
                  {c.meta} · {caseStatus(c)}
                </span>
              </Link>
            ))
          ) : (
            <EmptyState title={decided ? 'No decided cases here' : 'Nothing to review'}>
              {decided ? 'Cases you decide are kept here as the record.' : 'Cases come here when a task you raised is marked done, a claim is checked, or an AI employee reports done.'}
            </EmptyState>
          )}
        </div>
        <div className="di-ev-qfoot di-small">
          <Link to={dataPaths.tracked}>Tracked tasks</Link>
          <Link to={dataPaths.playbooks}>Playbooks</Link>
        </div>
      </nav>
      <main className="di-main" id="di-main">
        <div className="di-page">
          {selected ? (
            <CaseView id={selected} />
          ) : queue.data ? (
            <div className="di-card">
              {decided ? (
                <EmptyState title="No decided cases yet">When a case is decided, it is kept here as the record: it is never deleted.</EmptyState>
              ) : (
                <EmptyState title="Nothing to review" action={<Button onClick={openClaim}>Check a claim</Button>}>
                  When a task you raised is marked done, or a claim about your figures is checked, its case opens here.
                </EmptyState>
              )}
            </div>
          ) : (
            <div className="di-skel" style={{ height: 240 }} aria-hidden="true" />
          )}
        </div>
      </main>
      {claimOpen ? (
        <ClaimSheet
          open
          onOpenChange={(o) => {
            setClaimOpen(o);
            if (!o) claimFocus.restore();
          }}
        />
      ) : null}
    </>
  );
}
