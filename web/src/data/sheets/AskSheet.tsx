import { useState } from 'react';
import type { AskAnswer } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { Button } from '../common/Button';
import { TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { isDataError, describeError } from '../../features/data/errors';
import { useRepos } from '../context';
import { useDataResource } from '../useData';
import { AnswerCard } from './AnswerCard';
import { useSheets, type SheetRequest } from './useSheets';

type Req = Extract<SheetRequest, { type: 'ask' }>;

/**
 * Ask the data, with the page's context. The answer card says how it was reached (Certified, Composed or Exploratory)
 * and can go on a board, become an alert, or open its evidence.
 */
export function AskSheet({ request, onClose }: { request: Req; onClose: () => void }) {
  const repos = useRepos();
  const sheets = useSheets();
  const suggestions = useDataResource('ask:suggestions', () => repos.ask.suggestions());
  const [q, setQ] = useState(request.question ?? '');
  const [answer, setAnswer] = useState<AskAnswer | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const ask = async (question = q) => {
    if (!question.trim()) return;
    setQ(question);
    setBusy(true);
    setError(null);
    try {
      setAnswer(await repos.ask.ask(question, request.context));
    } catch (e) {
      setAnswer(null);
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet open onOpenChange={(o) => !o && onClose()} title="Ask the data">
      <form
        className="di-stack"
        onSubmit={(e) => {
          e.preventDefault();
          void ask();
        }}
      >
        <TextField label="Your question" value={q} onChange={(e) => setQ(e.target.value)} placeholder="For example: what is our collections rate?" autoFocus />
        <Button type="submit" variant="primary" disabled={busy || !q.trim()} style={{ alignSelf: 'flex-start' }}>
          {busy ? 'Asking…' : 'Ask'}
        </Button>
      </form>
      <div aria-live="polite" className="di-stack">
        {error ? isDataError(error, 'out_of_scope') ? <AccessLock>{describeError(error)}</AccessLock> : <p className="di-alert">{describeError(error)}</p> : null}
        {answer ? (
          <>
            <AnswerCard card={answer} />
            {answer.widget ? (
              <div className="di-row tight">
                <Button size="sm" onClick={() => sheets.open({ type: 'addToDashboard', widget: answer.widget as string })}>
                  Add to a dashboard
                </Button>
                <Button size="sm" onClick={() => sheets.open({ type: 'alert', widget: answer.widget as string })}>
                  Set an alert
                </Button>
                {answer.kpi ? (
                  <Button size="sm" onClick={() => sheets.open({ type: 'evidence', kpi: answer.kpi as string, widget: answer.widget })}>
                    Evidence
                  </Button>
                ) : null}
              </div>
            ) : null}
          </>
        ) : null}
      </div>
      <h3>Try</h3>
      <div className="di-stack" style={{ gap: 2 }}>
        {(suggestions.data ?? []).map((s) => (
          <Button key={s} variant="ghost" size="sm" onClick={() => void ask(s)} style={{ justifyContent: 'flex-start' }}>
            {s}
          </Button>
        ))}
      </div>
      <p className="di-note">Each answer says how it was reached: Certified (an existing KPI), Composed (built from certified measures) or Exploratory (a lead to check). Figures are computed in code; the model only writes the words.</p>
    </Sheet>
  );
}
