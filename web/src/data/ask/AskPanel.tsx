import { Mic, Square } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { describeError, isDataError } from '../../features/data/errors';
import type { AskAnswer, AskContext, AskProgress } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { Button } from '../common/Button';
import { TextField } from '../common/Field';
import { useRepos } from '../context';
import { usePersona } from '../persona/usePersona';
import { useSheets } from '../sheets/useSheets';
import { useDataResource } from '../useData';
import { Answer } from './Answer';
import { PostToRoom } from './PostToRoom';
import { hush, listen, listensHere, say } from './speech';
import '../styles/ask.css';

/** What Ask does with no language model set up. The engine says the same of a question that needs one. */
export const WITHOUT_MODEL =
  'No language model is set up here. Ask answers one figure at a time: its value for a place and a period, how it moved, and what it means. Lists, comparisons and reasons need a model.';

const STAGES: Record<string, string> = {
  reading: 'Reading the question',
  queued: 'Working out which figures answer it',
  explaining_results: 'Writing it down',
};

/** Questions that do have an answer, sent with a refusal. */
function optionsOf(error: unknown): string[] {
  const found = isDataError(error) ? (error.current as { options?: unknown } | undefined)?.options : undefined;
  return Array.isArray(found) ? found.filter((o): o is string => typeof o === 'string') : [];
}

/** A preview is for looking: the engine answers questions for the person signed in only. */
const why = (error: unknown) => (isDataError(error, 'forbidden') ? 'Asking is off while you preview a role. Go back to your own view to ask.' : describeError(error));

/**
 * Ask, the one place a question is put: the sheet (AskSheet) and the page (AskPage) are frames around it. By typing or by
 * speaking, with the page's context. The card says how it was reached (Certified, Composed or Exploratory) and can go on
 * a board, become an alert, open its evidence or go to a room.
 *
 * `now` asks `question` at once: somebody already pressed Enter on it. `onAnswer` gets each answer as it arrives, and
 * null when the next question takes its place.
 */
export function AskPanel({ question = '', context, now = false, onAnswer }: { question?: string; context?: AskContext; now?: boolean; onAnswer?: (answer: AskAnswer | null) => void }) {
  const repos = useRepos();
  const sheets = useSheets();
  const { can } = usePersona();
  const at = context?.widget ?? context?.room ?? context?.case ?? context?.board ?? '';
  const suggestions = useDataResource(`ask:suggestions:${at}`, () => repos.ask.suggestions(context));
  const model = useDataResource('ask:model', () => repos.ask.model());
  const [q, setQ] = useState(question);
  const [answer, setAnswer] = useState<AskAnswer | null>(null);
  const [progress, setProgress] = useState<AskProgress>({});
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [posting, setPosting] = useState(false);
  const [hears, setHears] = useState<string | null>(null);
  const [listening, setListening] = useState(false);
  const [unheard, setUnheard] = useState('');
  const asking = useRef<AbortController | null>(null);
  const stopListening = useRef<(() => void) | null>(null);
  const told = useRef(onAnswer);
  useEffect(() => {
    told.current = onAnswer;
  }, [onAnswer]);

  useEffect(() => {
    let here = true;
    void listensHere().then((lang) => here && setHears(lang));
    return () => {
      here = false;
      asking.current?.abort();
      stopListening.current?.();
      hush();
    };
  }, []);

  const ask = useCallback(
    async (question: string, aloud = false) => {
      if (!question.trim()) return;
      asking.current?.abort();
      const mine = new AbortController();
      asking.current = mine;
      hush();
      setQ(question);
      setBusy(true);
      setError(null);
      setAnswer(null);
      told.current?.(null);
      setPosting(false);
      setProgress({});
      try {
        const a = await repos.ask.ask(question, context, { signal: mine.signal, onProgress: (p) => asking.current === mine && setProgress((was) => ({ ...was, ...p })) });
        if (asking.current !== mine) return;
        setAnswer(a);
        told.current?.(a);
        /* Asked aloud, answered aloud: the spoken line only. */
        if (aloud && a.spoken) say(a.spoken);
      } catch (e) {
        if (asking.current === mine) setError(e);
      } finally {
        if (asking.current === mine) setBusy(false);
      }
    },
    [repos, context],
  );

  const first = useRef(now ? question : '');
  useEffect(() => {
    if (!first.current) return;
    /* Waits a tick, so that an effect run twice in development asks once. */
    const t = setTimeout(() => {
      const asked = first.current;
      first.current = '';
      void ask(asked);
    });
    return () => clearTimeout(t);
  }, [ask]);

  const speak = () => {
    if (listening) {
      stopListening.current?.();
      return;
    }
    if (!hears) return;
    hush();
    setUnheard('');
    setListening(true);
    stopListening.current = listen(hears, {
      words: (words, done) => {
        setQ(words);
        if (done) void ask(words, true);
      },
      failed: setUnheard,
      end: () => setListening(false),
    });
  };

  const next = answer ? (answer.options ?? []) : optionsOf(error);
  const words = progress.words ?? [];
  return (
    <>
      <form
        className="di-stack"
        onSubmit={(e) => {
          e.preventDefault();
          void ask(q);
        }}
      >
        <TextField label="Your question" value={q} maxLength={500} onChange={(e) => setQ(e.target.value)} placeholder="For example: what is our collections rate?" autoFocus />
        <div className="di-row tight">
          <Button type="submit" variant="primary" disabled={busy || !q.trim()}>
            {busy ? 'Asking…' : 'Ask'}
          </Button>
          {hears ? (
            <Button on={listening} aria-pressed={listening} icon={listening ? <Square size={14} aria-hidden="true" /> : <Mic size={14} aria-hidden="true" />} onClick={speak}>
              {listening ? 'Stop listening' : 'Speak'}
            </Button>
          ) : null}
        </div>
        {unheard ? <p className="di-note">{unheard}</p> : null}
      </form>
      <div aria-live="polite" aria-busy={busy} className="di-stack">
        {busy ? (
          <div className="di-ask-wait">
            <span className="di-small di-muted">{STAGES[progress.stage ?? 'reading'] ?? 'Working it out'}…</span>
            {words.map((w) => (
              <p key={w} className="di-small">
                {w}
              </p>
            ))}
          </div>
        ) : null}
        {error ? isDataError(error, 'out_of_scope') ? <AccessLock>{why(error)}</AccessLock> : <p className="di-alert">{why(error)}</p> : null}
        {answer ? (
          <>
            <Answer answer={answer} />
            <div className="di-row tight di-ask-do">
              {answer.widget && can('boards') ? (
                <Button size="sm" onClick={() => sheets.open({ type: 'addToDashboard', widget: answer.widget as string })}>
                  Add to a dashboard
                </Button>
              ) : null}
              {answer.widget ? (
                <Button size="sm" onClick={() => sheets.open({ type: 'alert', widget: answer.widget as string })}>
                  Set an alert
                </Button>
              ) : null}
              {answer.kpi && answer.kind !== 'definition' ? (
                <Button size="sm" onClick={() => sheets.open({ type: 'evidence', kpi: answer.kpi as string, ...(answer.slice ? { slice: answer.slice } : {}), widget: answer.widget })}>
                  Evidence
                </Button>
              ) : null}
              {can('rooms') ? (
                <Button size="sm" on={posting} aria-expanded={posting} onClick={() => setPosting((p) => !p)}>
                  Post to a room
                </Button>
              ) : null}
            </div>
            {posting ? <PostToRoom answer={answer} onDone={() => setPosting(false)} /> : null}
          </>
        ) : null}
      </div>
      {next.length ? <Questions title={answer ? 'Ask next' : 'These have an answer'} items={next} onAsk={(s) => void ask(s)} /> : null}
      {!next.length && suggestions.data?.length ? <Questions title="Try" items={suggestions.data} onAsk={(s) => void ask(s)} /> : null}
      <p className="di-note">Each answer says how it was reached: Certified (an existing KPI), Composed (built from catalogue measures) or Exploratory (a lead to check). Figures are computed in code; a model only writes the words.</p>
      {model.data === false ? <p className="di-note">{WITHOUT_MODEL}</p> : null}
    </>
  );
}

function Questions({ title, items, onAsk }: { title: string; items: string[]; onAsk: (question: string) => void }) {
  return (
    <>
      <h3>{title}</h3>
      <div className="di-stack di-ask-try">
        {items.map((s) => (
          <Button key={s} variant="ghost" size="sm" onClick={() => onAsk(s)}>
            {s}
          </Button>
        ))}
      </div>
    </>
  );
}
