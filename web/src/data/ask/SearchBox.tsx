import { Search } from 'lucide-react';
import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import type { AskContext, SearchHit } from '../../features/data/types';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { useSheets } from '../sheets/useSheets';
import '../styles/ask.css';

const KIND: Record<SearchHit['type'], string> = { kpi: 'Figure', board: 'Board', signal: 'Signal', lens: 'Lens', room: 'Room', case: 'Evidence' };
const WAIT = 180;

const pathOf = (hit: SearchHit): string | null =>
  hit.type === 'board' ? dataPaths.board(hit.id) : hit.type === 'signal' ? dataPaths.signal(hit.id) : hit.type === 'lens' ? dataPaths.lenses : hit.type === 'room' ? dataPaths.room(hit.id) : hit.type === 'case' ? dataPaths.evidenceCase(hit.id) : null;

/**
 * One box for finding and asking. What the words name shows under it; Enter asks, unless a result was chosen with the
 * arrow keys. Only what the person may open is listed, and nothing says that there is more.
 */
export function SearchBox({ context, autoFocus, onDone }: { context?: AskContext; autoFocus?: boolean; onDone?: () => void }) {
  const repos = useRepos();
  const sheets = useSheets();
  const navigate = useNavigate();
  const id = useId();
  const [q, setQ] = useState('');
  const [found, setFound] = useState<{ words: string; hits: SearchHit[] }>({ words: '', hits: [] });
  const [at, setAt] = useState(-1);
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLFormElement>(null);
  const words = q.trim();

  useEffect(() => {
    if (words.length < 2) return;
    let here = true;
    const t = setTimeout(() => {
      repos.ask
        .search(words)
        .catch(() => [])
        .then((hits) => {
          if (!here) return;
          setFound({ words, hits });
          setAt(-1);
        });
    }, WAIT);
    return () => {
      here = false;
      clearTimeout(t);
    };
  }, [words, repos]);

  const hits = words.length < 2 ? [] : found.hits;
  const settled = found.words === words;
  const shown = open && words.length >= 2 && (settled || hits.length > 0);

  const leave = () => {
    setQ('');
    setOpen(false);
    setAt(-1);
    onDone?.();
  };
  const ask = (question: string) => {
    leave();
    sheets.open({ type: 'ask', question, now: true, ...(context ? { context } : {}) });
  };
  const go = (hit: SearchHit) => {
    const to = pathOf(hit);
    if (!to) return ask(hit.ask ?? `What is ${hit.title}?`);
    leave();
    void navigate(to);
  };
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      if (!hits.length) return;
      e.preventDefault();
      setOpen(true);
      /* -1 is the box itself, so going past either end comes back to asking. */
      setAt((i) => ((i + 1 + (e.key === 'ArrowDown' ? 1 : hits.length)) % (hits.length + 1)) - 1);
    } else if (e.key === 'Escape' && shown) {
      e.preventDefault();
      e.stopPropagation();
      setOpen(false);
      setAt(-1);
    }
  };

  return (
    <form
      ref={box}
      role="search"
      className="di-search"
      onSubmit={(e) => {
        e.preventDefault();
        const hit = shown ? hits[at] : undefined;
        if (hit) go(hit);
        else if (words) ask(words);
      }}
      onBlur={(e) => {
        if (!box.current?.contains(e.relatedTarget as Node | null)) setOpen(false);
      }}
    >
      <Search size={15} aria-hidden="true" />
      <input
        value={q}
        maxLength={500}
        autoFocus={autoFocus}
        autoComplete="off"
        onChange={(e) => {
          setQ(e.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={onKeyDown}
        placeholder="Search or ask: boards, signals, rooms, evidence"
        aria-label="Search or ask"
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={shown}
        aria-controls={`${id}-list`}
        aria-activedescendant={shown && at >= 0 ? `${id}-${at}` : undefined}
      />
      {shown ? (
        <div className="di-hits">
          <ul id={`${id}-list`} role="listbox" aria-label="Found">
            {hits.map((hit, i) => (
              <li
                key={`${hit.type}:${hit.id}`}
                id={`${id}-${i}`}
                role="option"
                aria-selected={i === at}
                /* The box keeps the focus, so the list does not close before the click lands. */
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => go(hit)}
              >
                <span className="di-hit-t">{hit.title}</span>
                <span className="di-hit-k">{KIND[hit.type]}</span>
              </li>
            ))}
          </ul>
          <button type="button" className="di-hits-ask" onMouseDown={(e) => e.preventDefault()} onClick={() => ask(words)}>
            {settled && !hits.length ? 'Nothing by that name. ' : ''}Press Enter to ask the data
          </button>
        </div>
      ) : null}
    </form>
  );
}
