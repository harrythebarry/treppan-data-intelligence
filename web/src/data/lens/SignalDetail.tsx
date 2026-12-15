import { useEffect, useRef } from 'react';
import { Link } from 'react-router-dom';
import type { Kpi, Lens, LensGoal, Load, Signal, SignalEvent, Widget } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { Tag } from '../common/Tag';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { audienceText, breachCount, escalateText, goalHasLine, kindLabel, monthLabels, STATUS } from './goal';
import { LensChart } from './LensChart';
import { LensKpi } from './LensKpi';
import { SignalActions } from './SignalActions';
import { day, SEVERITY, signalNumber, STATE } from './signals';

/** The slice's own goal: the signal's objective on the lens's side of the line, or the lens's trend rule. */
function sliceGoal(signal: Signal, lens?: Lens): LensGoal {
  if (signal.objective !== undefined) return { op: lens?.goal.op === 'max' ? 'max' : 'min', value: signal.objective };
  return lens?.goal.op === 'norise' ? { op: 'norise' } : { op: 'none' };
}

const EVENT_LABEL: Record<SignalEvent['action'], string> = {
  escalated: 'Escalated',
  acknowledged: 'Acknowledged',
  dismissed: 'Dismissed',
  snoozed: 'Snoozed',
  reopened: 'Reopened',
  resolved: 'Resolved',
  lens_removed: 'Closed',
  lens_restored: 'Back',
};

/** What an event adds after its date and who did it. */
function eventDetail(e: SignalEvent, lens: Lens | undefined, source: boolean): string {
  switch (e.action) {
    case 'escalated':
      return lens ? (lens.escalateAfterDays ? ` after ${lens.escalateAfterDays} days open, to the owner’s head, then the CFO` : ', at once, to the owner’s head, then the CFO') : ', to the owner’s head, then the CFO';
    case 'dismissed':
      return e.reason ? `: “${e.reason}”` : '';
    case 'snoozed':
      return e.until ? ` until ${day(e.until)}` : '';
    case 'reopened':
      return `, back to ${STATE[e.state].label.toLowerCase()}`;
    case 'lens_removed':
      return ': its lens was deleted';
    case 'lens_restored':
      return `: its lens was restored, ${STATE[e.state].label.toLowerCase()} again`;
    case 'resolved':
      return source ? ': two loads no longer found it' : ': the objective held again on two loads';
    default:
      return '';
  }
}

/**
 * A signal: its state and history, its own KPI (with the lens drawn on it when the lens is on that KPI), the slice's
 * own trend against the objective, the actions, and the lens behind it. Figures show only when the person's access
 * covers them. A signal whose lens was removed shows its KPI as not running, never as holding.
 */
export function SignalDetail({
  signal,
  lens,
  kpi,
  kpis,
  widget,
  load,
  nameOf,
  autoFocus,
  onFocused,
  onActed,
}: {
  signal: Signal;
  lens?: Lens;
  kpi?: Kpi;
  kpis?: readonly Kpi[];
  widget?: Widget;
  load?: Load;
  nameOf: (id: string) => string;
  /** Focus the heading when drawn: an action moved the list on to this signal. */
  autoFocus?: boolean;
  onFocused?: () => void;
  onActed?: () => void;
}) {
  const { sees } = usePersona();
  const head = useRef<HTMLHeadingElement>(null);
  /* The page asks for focus when an action on the previous signal moved the selection here. */
  useEffect(() => {
    if (!autoFocus) return;
    head.current?.focus();
    onFocused?.();
  }, [autoFocus, onFocused]);
  const seesSlice = !!kpi && sees(kpi, signal.slice);
  const source = signal.about === 'source';
  /* A source change is told for the whole group when no one slice holds it: the source is then what to name. */
  const where = signal.slice === 'Group' ? 'a source of this KPI' : signal.slice;
  const goal = sliceGoal(signal, lens);
  const months = signal.seriesLabels?.length === signal.series?.length && signal.seriesLabels ? signal.seriesLabels : monthLabels(signal.series?.length ?? 0, load?.asOf ?? load?.at ?? signal.since);
  const f = (v: number) => signalNumber(v, kpi?.unit, signal.measure);
  const why = signal.state === 'snoozed' && signal.snoozedUntil ? `Snoozed until ${day(signal.snoozedUntil)}` : signal.state === 'dismissed' && signal.dismissedReason ? `Dismissed: “${signal.dismissedReason}”` : '';
  const kpiLabel = (id: string) => kpis?.find((k) => k.id === id)?.label ?? (id === kpi?.id ? kpi.label : 'a KPI');
  const lensOnKpi = !!lens && lens.kpi === signal.kpi;

  return (
    <article className="di-card pad di-sig" aria-labelledby="di-sig-h">
      <div className="di-row center tight">
        <Tag tone={STATE[signal.state].tone}>{STATE[signal.state].label}</Tag>
        <Tag tone={SEVERITY[signal.severity].tone}>{SEVERITY[signal.severity].label} severity</Tag>
        <span className="di-small di-muted">
          {signal.loads} {signal.loads === 1 ? 'load' : 'loads'} · since {day(signal.since)} · owner {nameOf(signal.owner)}
        </span>
      </div>
      <h2 id="di-sig-h" ref={head} tabIndex={-1}>
        {signal.headline}
      </h2>
      {why ? <p className="di-small di-muted">{why}</p> : null}
      {signal.clearing ? <p className="di-note">The last load no longer found it. It closes if the next load agrees.</p> : null}

      <section className="di-stack" aria-label="The KPI with its lens">
        {lens && lensOnKpi ? (
          <LensKpi lens={lens} variant="detail" />
        ) : (
          <LensKpi
            kpi={signal.kpi}
            goal={{ op: 'none' }}
            verdict={lens ? null : 'not_running'}
            caption={lens ? `“${lens.name}” watches this KPI’s sources and draws no objective on it` : 'Lens removed: no objective is drawn'}
            variant="detail"
          />
        )}
      </section>

      <section className="di-stack di-sig-slice" aria-label={source ? `What changed in ${where}` : 'The slice’s own trend'}>
        <h3>{source ? `What changed in ${where}` : `${signal.slice}: the slice’s own trend`}</h3>
        {source ? (
          <p className="di-note">A new value or column appeared in {where}. It should be explained before the KPI is certified again.</p>
        ) : !seesSlice ? (
          <AccessLock>the slice’s figures are not shown</AccessLock>
        ) : signal.series && signal.series.length > 1 ? (
          <>
            <LensChart
              values={signal.series}
              labels={months}
              goal={goal}
              mark={goalHasLine(goal) ? `${goal.op === 'min' ? '≥' : '≤'} ${f(goal.value)}` : undefined}
              summary={`${signal.slice}, ${months[0]} to ${months[months.length - 1]}: ${signal.clearing ? 'when last found' : 'now'} ${f(signal.series[signal.series.length - 1])}${goalHasLine(goal) ? `, objective ${f(goal.value)}` : ''}.${breachCount(goal, signal.series) ? ` ${breachCount(goal, signal.series)} months breach it.` : ''}`}
            />
            <span className="di-small di-muted">
              {signal.clearing ? 'When it was last found:' : 'Now'} {f(signal.series[signal.series.length - 1])}
              {goalHasLine(goal) ? ` against an objective of ${f(goal.value)}` : goal.op === 'norise' ? ', rising month on month' : ''}
            </span>
          </>
        ) : (
          <p className="di-note">No trend for this slice on this load.</p>
        )}
      </section>

      <SignalActions signal={signal} widget={widget} onDone={() => {
          onActed?.();
          head.current?.focus();
        }}
      />

      <section className="di-stack" aria-label="History">
        <h3>History over loads</h3>
        <ol className="di-sig-hist">
          <li>
            <b>Opened</b> {day(signal.since)} {source ? `when a new value appeared in ${where}` : `when the lens’s objective stopped holding for ${signal.slice}`}
          </li>
          {signal.loads > 1 ? (
            <li>
              <b>Seen again</b> on {signal.loads - 1} later {signal.loads - 1 === 1 ? 'load' : 'loads'}
            </li>
          ) : null}
          {signal.history
            ? signal.history.map((e, i) => (
                <li key={`${e.action}-${e.at}-${i}`}>
                  <b>{EVENT_LABEL[e.action]}</b> {day(e.at)}
                  {e.by ? ` by ${nameOf(e.by)}` : ''}
                  {eventDetail(e, lens, source)}
                </li>
              ))
            : !['new', 'persisting'].includes(signal.state) ? (
                <li>
                  <b>{STATE[signal.state].label}</b>
                  {signal.state === 'dismissed' && signal.dismissedReason ? `: “${signal.dismissedReason}”` : signal.state === 'snoozed' && signal.snoozedUntil ? ` until ${day(signal.snoozedUntil)}` : ''}
                </li>
              ) : null}
        </ol>
      </section>

      <section className="di-sig-lens" aria-label="The lens behind it">
        {lens ? (
          <>
            <div className="di-row between center">
              <b>
                Lens: {lens.name} {lens.status !== 'active' ? <Tag tone={STATUS[lens.status].tone}>{STATUS[lens.status].label}</Tag> : null}
              </b>
              <Link to={`${dataPaths.lenses}/${encodeURIComponent(lens.id)}`}>Open the lens</Link>
            </div>
            <dl className="di-dl">
              <dt>Objective</dt>
              <dd>{lens.objective}</dd>
              <dt>Kind</dt>
              <dd>{kindLabel(lens.kind)}</dd>
              <dt>Drawn on</dt>
              <dd>{kpiLabel(lens.kpi)}</dd>
              <dt>Watches</dt>
              <dd>{[...lens.watches.kpis.map(kpiLabel), ...lens.watches.tables.map((t) => (t === '*' ? 'every source' : t.replace(/_/g, ' ')))].join(' · ')}</dd>
              <dt>Rule</dt>
              <dd>{lens.rule.text}</dd>
              <dt>Tells</dt>
              <dd>{audienceText(lens.audience)}</dd>
              <dt>Escalates</dt>
              <dd>{escalateText(lens.escalateAfterDays)}</dd>
              <dt>Owner</dt>
              <dd>{lens.owner}</dd>
            </dl>
          </>
        ) : (
          <p className="di-note">Its lens was removed. Its history is kept with the signal.</p>
        )}
      </section>
    </article>
  );
}
