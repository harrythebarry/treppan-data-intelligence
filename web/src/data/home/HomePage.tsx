import { useState } from 'react';
import { Link } from 'react-router-dom';
import type { ModuleId, Tone } from '../../features/data/types';
import { Card } from '../common/Card';
import { EmptyState } from '../common/EmptyState';
import { Stale } from '../common/Stale';
import { Tag } from '../common/Tag';
import { useRepos } from '../context';
import { usePageTitle } from '../layout/pageTitle';
import { dataPaths, MODULE_NAMES } from '../paths';
import { LoadError } from '../evidence/LoadError';
import { usePersona } from '../persona/usePersona';
import { useDataResource } from '../useData';
import { Widget } from '../widgets/Widget';
import { fmt } from '../widgets/format';
import { dueLabel } from '../rooms/rules';
import { greeting } from './greeting';

type Mod = Exclude<ModuleId, 'admin'>;
const CARDS: { id: Mod; to: string; tone: Tone; blurb: string }[] = [
  { id: 'boards', to: dataPaths.boards, tone: 'gold', blurb: 'Reports on your data, from a template or a prompt, followed and shared.' },
  { id: 'lens', to: dataPaths.lens, tone: 'red', blurb: 'Monitors on your boards and the raw data that tell the right people.' },
  { id: 'rooms', to: dataPaths.rooms, tone: 'amber', blurb: 'Discussions where every point rests on the data.' },
  { id: 'evidence', to: dataPaths.evidence, tone: 'purple', blurb: 'Whether a task is done or a claim is true, from the records.' },
];
const MODULE_TONE: Record<ModuleId, Tone> = { boards: 'gold', lens: 'red', rooms: 'amber', evidence: 'purple', admin: 'gray' };

/** "4 open rooms": the engine counts, and some modules leave the number out of their words. */
const counted = ({ count, label }: { count: number; label: string }): string => (/^[a-z]/.test(label) ? `${count || 'No'} ${label}` : label);

/**
 * Home (Today): the greeting and data date, the modules with what waits in each, the figures the person follows, what
 * needs them, and today's data items (at most five). Four reads (architecture 7).
 */
export default function HomePage() {
  usePageTitle(null);
  const repos = useRepos();
  const { me, mayUse, access, accessError, reloadAccess } = usePersona();
  const summary = useDataResource('home:summary', () => repos.home.summary());
  const followed = useDataResource('home:followed', () => repos.home.followed());
  const needs = useDataResource('home:needs', () => repos.home.needsYou());
  const daily = useDataResource('home:daily', () => repos.home.daily());
  const s = summary.data;
  const n = needs.data?.length ?? 0;
  const first = me?.name.split(' ')[0] ?? '';
  /* A read that failed with nothing to show: the page says so and asks again, never "Loading…" for good. */
  const failed = [summary, followed, needs, daily].filter((r) => r.error && !r.data && !r.loading);
  const noAccess = !access && accessError;
  const retry = () => {
    if (noAccess) reloadAccess?.();
    failed.forEach((r) => void r.reload());
  };
  const [hour] = useState(() => new Date().getHours());

  return (
    <main className="di-main" id="di-main">
      <div className="di-page">
        <div className="di-row between" style={{ alignItems: 'flex-end' }}>
          <div className="di-grow di-stack" style={{ gap: 6 }}>
            <h1>
              {greeting(hour)}
              {first ? `, ${first}` : ''}
            </h1>
            <p className="di-muted">
              {s?.headline ? (
                <>
                  Free cash is <b style={{ color: 'var(--foreground)', fontWeight: 500 }}>{fmt(s.headline.value, s.headline.unit)}</b>, {s.headline.change < 0 ? 'down' : 'up'} {fmt(Math.abs(s.headline.change), s.headline.unit)} on the last load.{' '}
                </>
              ) : null}
              {needs.data ? `${n} ${n === 1 ? 'thing needs' : 'things need'} you.` : ''}
            </p>
          </div>
          {s ? <Stale load={s.load}>{`${s.certified} KPIs certified, ${s.underReview} under review${s.awaiting ? `, ${s.awaiting} awaiting sign-off` : ''}`}</Stale> : null}
        </div>
        {noAccess || failed.length ? <LoadError error={noAccess ? accessError : failed[0].error} onRetry={retry} what="This page" /> : null}

        <div className="di-grid di-g-cards">
          {CARDS.filter((c) => mayUse(c.id)).map((c) => (
            <Link key={c.id} to={c.to} className="di-card pad link">
              <span className="di-row between center">
                <b style={{ fontSize: 14, fontWeight: 600 }}>{MODULE_NAMES[c.id]}</b>
                {s ? <Tag tone={s.modules[c.id].count ? c.tone : 'gray'}>{counted(s.modules[c.id])}</Tag> : null}
              </span>
              <span className="di-small di-muted">{c.blurb}</span>
              {s ? <span className="di-small">{s.modules[c.id].headline}</span> : null}
              <span className="di-small" style={{ color: 'var(--primary)', fontWeight: 500 }}>
                Open {MODULE_NAMES[c.id]} →
              </span>
            </Link>
          ))}
        </div>

        <div className="di-row between center">
          <h2>Figures you follow</h2>
          <span className="di-small di-muted">Every figure has the same menu: add it to a dashboard, alert, lens, watch conversations</span>
        </div>
        {followed.data?.length ? (
          <div className="di-wgrid">
            {followed.data.map((id) => (
              <Widget key={id} widgetId={id} />
            ))}
          </div>
        ) : followed.data ? (
          <div className="di-card">
            <EmptyState title="No figures are open to you yet.">Ask your data administrator, or follow a board.</EmptyState>
          </div>
        ) : failed.includes(followed) ? null : (
          <div className="di-skel" style={{ height: 110 }} aria-hidden="true" />
        )}

        <div className="di-grid di-g-auto">
          <Card title="Needs you" meta={needs.data ? `${n} · by due date` : undefined}>
            <div className="di-tw">
              <table className="di-table">
                <caption className="di-sr">What needs you</caption>
                <thead>
                  <tr>
                    <th scope="col">Module</th>
                    <th scope="col">Item</th>
                    <th scope="col">Due</th>
                    <th scope="col">
                      <span className="di-sr">Open</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {needs.data?.length ? (
                    needs.data.map((x) => (
                      <tr key={x.id}>
                        <td>
                          <Tag tone={MODULE_TONE[x.module]}>{x.module === 'evidence' ? 'Evidence' : MODULE_NAMES[x.module]}</Tag>
                        </td>
                        <td>
                          {x.title}
                          <div className="di-small di-muted">{x.detail}</div>
                        </td>
                        <td className={x.urgent ? 'di-down' : undefined}>{dueLabel(x.due)}</td>
                        <td className="r">
                          <Link to={x.to} aria-label={`Open: ${x.title}`}>
                            Open
                          </Link>
                        </td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan={4} className="di-empty">
                        {needs.data ? 'Nothing waits on you.' : failed.includes(needs) ? 'Could not be read.' : 'Loading…'}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </Card>
          <Card title="From the data today" meta="at most 5 a day">
            <div className="di-list">
              {daily.data?.length ? (
                daily.data.map((d) => (
                  <Link key={d.id} to={d.to} className="di-li">
                    <Tag tone={d.tone}>{d.kind}</Tag>
                    <span className="di-grow">{d.text}</span>
                    <span className="di-muted" aria-hidden="true">
                      ›
                    </span>
                  </Link>
                ))
              ) : (
                <EmptyState title={daily.data ? 'Nothing new from the data today.' : failed.includes(daily) ? 'Could not be read.' : 'Loading…'} />
              )}
            </div>
          </Card>
        </div>
      </div>
    </main>
  );
}
