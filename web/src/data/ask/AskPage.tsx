import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import type { AskAnswer, AskContext } from '../../features/data/types';
import { Button } from '../common/Button';
import { ClaimSheet } from '../evidence/ClaimSheet';
import { usePersona } from '../persona/usePersona';
import { AnswerCard } from '../sheets/AnswerCard';
import { AskPanel } from './AskPanel';
import '../styles/ask.css';

/** The finance screens' filters in an address, as what a question leaves out: its place and its period. */
function contextOf(params: URLSearchParams): AskContext | undefined {
  const company = params.get('entity') ?? params.get('business');
  const filters = { ...(company ? { company } : {}), ...(params.get('project') ? { project: params.get('project') as string } : {}), ...(params.get('period') ? { period: params.get('period') as string } : {}) };
  return Object.keys(filters).length ? { filters } : undefined;
}

/**
 * Ask, as a page: the same Ask as "Ask the data" in the top bar, with room for the answers so far. `?question=` fills the
 * box and is not asked until the person does. Answers stay on the page until it is left; nothing is kept in the browser.
 */
export function AskPage() {
  const [params] = useSearchParams();
  const { mayUse } = usePersona();
  const [answers, setAnswers] = useState<AskAnswer[]>([]);
  /** Whether the last answer is the one in the panel, and so not yet an earlier one. */
  const [showing, setShowing] = useState(false);
  const [claiming, setClaiming] = useState(false);
  const question = params.get('question') ?? '';
  const earlier = [...(showing ? answers.slice(0, -1) : answers)].reverse();
  const take = (a: AskAnswer | null) => {
    setShowing(!!a);
    if (a) setAnswers((was) => [...was, a]);
  };
  return (
    <main className="di-main" id="di-main">
      <div className="di-page di-ask-page">
        <div className="di-row center">
          <h1 className="di-grow">Ask</h1>
          {mayUse('evidence') ? <Button onClick={() => setClaiming(true)}>Check a claim</Button> : null}
        </div>
        <p className="di-muted">Ask about the finance data in plain words. The answer is cut to your own access and shows its load, its owner and its sign-off.</p>
        <section className="di-card pad di-stack" aria-label="Question and answer">
          <AskPanel key={params.toString()} question={question} context={contextOf(params)} onAnswer={take} />
        </section>
        {earlier.length ? (
          <section className="di-stack" aria-label="Asked before on this page">
            <h2>Asked before on this page</h2>
            {earlier.map((a, i) => (
              <div key={a.id ?? i} className="di-card pad di-stack">
                <b>{a.question}</b>
                <AnswerCard card={a} />
              </div>
            ))}
          </section>
        ) : null}
        {claiming ? <ClaimSheet open onOpenChange={setClaiming} /> : null}
      </div>
    </main>
  );
}
