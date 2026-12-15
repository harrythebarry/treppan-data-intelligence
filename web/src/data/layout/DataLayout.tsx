import { Suspense, useEffect, useState } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import { sectionOfPath } from '../paths';
import { PageTitleContext } from './pageTitle';
import type { DataTheme, SideState } from './prefs';
import { PreviewStrip } from './PreviewStrip';
import { Sidebar } from './Sidebar';
import { TopBar } from './TopBar';

/** The frame every Data page sits in: sidebar, top bar, and the page. Sets the document title (names only). */
export function DataLayout({ theme, onTheme, side, onToggleSide }: { theme: DataTheme; onTheme: (t: DataTheme) => void; side: SideState; onToggleSide: () => void }) {
  const [page, setPage] = useState<string | null>(null);
  const { pathname } = useLocation();
  const section = sectionOfPath(pathname);
  useEffect(() => {
    document.title = [page, section, 'Data Intelligence'].filter(Boolean).join(' · ');
  }, [page, section]);
  return (
    <PageTitleContext.Provider value={setPage}>
      <Sidebar side={side} onToggle={onToggleSide} />
      <div className="di-shell">
        <TopBar page={page} theme={theme} onTheme={onTheme} />
        <PreviewStrip />
        <div className="di-body">
          <Suspense fallback={<PageLoading />}>
            <Outlet />
          </Suspense>
        </div>
      </div>
    </PageTitleContext.Provider>
  );
}

export function PageLoading() {
  return (
    <main className="di-main" aria-busy="true">
      <div className="di-page">
        <div className="di-skel" style={{ width: 220, height: 22 }} />
        <div className="di-skel" style={{ height: 120 }} />
      </div>
    </main>
  );
}
