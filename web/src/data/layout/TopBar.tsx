import { Search, Sparkles } from 'lucide-react';
import { useState } from 'react';
import { useLocation } from 'react-router-dom';
import { SearchBox } from '../ask/SearchBox';
import { Sheet } from '../common/Sheet';
import { sectionOfPath } from '../paths';
import { useRepos } from '../context';
import { usePersona } from '../persona/usePersona';
import { useSheets } from '../sheets/useSheets';
import { Bell } from './Bell';
import type { DataTheme } from './prefs';
import { PreviewAs } from './PreviewAs';
import { ThemeToggle } from './ThemeToggle';

/** Crumb, search (Enter asks; on a narrow screen it opens from its own button), "Ask the data", theme, bell, and the avatar with "Preview as". */
export function TopBar({ page, theme, onTheme }: { page: string | null; theme: DataTheme; onTheme: (t: DataTheme) => void }) {
  const { pathname } = useLocation();
  const sheets = useSheets();
  const repos = useRepos();
  const { access, me } = usePersona();
  const [searching, setSearching] = useState(false);
  const section = sectionOfPath(pathname);
  const initials = me?.initials ?? '··';
  return (
    <header className="di-top">
      <nav className="di-crumb" aria-label="You are here">
        <span className="di-org" aria-hidden="true">
          FD
        </span>
        <span>Data Intelligence</span>
        <span aria-hidden="true">/</span>
        <b>{section}</b>
        {page ? (
          <>
            <span aria-hidden="true">/</span>
            <span>{page}</span>
          </>
        ) : null}
      </nav>
      <SearchBox />
      <button type="button" className="di-iconbtn di-search-open" aria-label="Search" onClick={() => setSearching(true)}>
        <Search size={17} aria-hidden="true" />
      </button>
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
      {searching ? (
        <Sheet open onOpenChange={setSearching} title="Search or ask">
          <SearchBox autoFocus onDone={() => setSearching(false)} />
        </Sheet>
      ) : null}
    </header>
  );
}
