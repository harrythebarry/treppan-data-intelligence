import { Search, Sparkles } from 'lucide-react';
import { useState } from 'react';
import { useLocation } from 'react-router-dom';
import { MODULE_NAMES, moduleOfPath } from '../paths';
import { useRepos } from '../context';
import { usePersona } from '../persona/usePersona';
import { useSheets } from '../sheets/useSheets';
import { Bell } from './Bell';
import type { DataTheme } from './prefs';
import { PreviewAs } from './PreviewAs';
import { ThemeToggle } from './ThemeToggle';

/** Crumb, search (Enter asks), "Ask the data", theme, bell, and the avatar with "Preview as". */
export function TopBar({ page, theme, onTheme }: { page: string | null; theme: DataTheme; onTheme: (t: DataTheme) => void }) {
  const { pathname } = useLocation();
  const sheets = useSheets();
  const repos = useRepos();
  const { access, me } = usePersona();
  const [q, setQ] = useState('');
  const mod = MODULE_NAMES[moduleOfPath(pathname)];
  const initials = me?.initials ?? '··';
  return (
    <header className="di-top">
      <nav className="di-crumb" aria-label="You are here">
        <span className="di-org" aria-hidden="true">
          FD
        </span>
        <span>Data Intelligence</span>
        <span aria-hidden="true">/</span>
        <b>{mod === 'Home' ? 'Today' : mod}</b>
        {page ? (
          <>
            <span aria-hidden="true">/</span>
            <span>{page}</span>
          </>
        ) : null}
      </nav>
      <form
        role="search"
        className="di-search"
        onSubmit={(e) => {
          e.preventDefault();
          if (!q.trim()) return;
          sheets.open({ type: 'ask', question: q.trim() });
          setQ('');
        }}
      >
        <Search size={15} aria-hidden="true" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search or ask: boards, signals, rooms, evidence" aria-label="Search or ask" />
      </form>
      <button type="button" className="di-btn sm" onClick={() => sheets.open({ type: 'ask' })}>
        <Sparkles size={14} aria-hidden="true" />
        <span>Ask the data</span>
      </button>
      {repos.kind === 'mock' ? (
        <span className="di-sample-flag" role="status">
          Sample data, not connected
        </span>
      ) : null}
      <ThemeToggle theme={theme} onChange={onTheme} />
      <Bell />
      <PreviewAs
        trigger={
          <button type="button" className="di-avatar" aria-label={me ? `Account and preview as: ${me.name}` : 'Account'} title={me ? `${me.name} · ${access?.role.name ?? ''}` : undefined}>
            {initials}
          </button>
        }
      />
    </header>
  );
}
