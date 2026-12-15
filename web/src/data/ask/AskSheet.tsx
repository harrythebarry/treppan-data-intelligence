import { Mic, Square } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { describeError, isDataError } from '../../features/data/errors';
import type { AskAnswer, AskProgress } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { Button } from '../common/Button';
import { TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useRepos } from '../context';
import { usePersona } from '../persona/usePersona';
import { useSheets, type SheetRequest } from '../sheets/useSheets';
import { useDataResource } from '../useData';
import { Answer } from './Answer';
import { PostToRoom } from './PostToRoom';
import { hush, listen, listensHere, say } from './speech';
import '../styles/ask.css';

type Req = Extract<SheetRequest, { type: 'ask' }>;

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
 * Ask the data, with the page's context, by typing or by speaking. The card says how it was reached (Certified, Composed
 * or Exploratory) and can go on a board, become an alert, open its evidence or go to a room.
 */
export function AskSheet({ request, onClose }: { request: Req; onClose: () => void }) {
  const repos = useRepos();
  const sheets = useSheets();
  const { can } = usePersona();
  const { context } = request;
  const at = context?.widget ?? context?.room ?? context?.case ?? context?.board ?? '';
  const suggestions = useDataResource(`ask:suggestions:${at}`, () => repos.ask.suggestions(context));
  const [q, setQ] = useState(request.question ?? '');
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
      setPosting(false);
      setProgress({});
      try {
        const a = await repos.ask.ask(question, context, { signal: mine.signal, onProgress: (p) => asking.current === mine && setProgress((was) => ({ ...was, ...p })) });
        if (asking.current !== mine) return;
        setAnswer(a);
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
    <Sheet open onOpenChange={(o) => !o && onClose()} title="Ask the data">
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
      <p className="di-note">Each answer says how it was reached: Certified (an existing KPI), Composed (built from catalogue measures) or Exploratory (a lead to check). Figures are computed in code; the model only writes the words.</p>
    </Sheet>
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
