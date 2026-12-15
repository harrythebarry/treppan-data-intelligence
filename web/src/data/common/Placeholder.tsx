import type { ReactNode } from 'react';
import { useLocation } from 'react-router-dom';
import { usePageTitle } from '../layout/pageTitle';

/**
 * A clearly labelled stand-in for a module page the module agents have not built yet. Replace it; do not style it.
 */
export function Placeholder({ module, page, folder, children }: { module: string; page: string; folder: string; children?: ReactNode }) {
  usePageTitle(page);
  const { pathname } = useLocation();
  return (
    <main className="di-main" id="di-main">
      <div className="di-page">
        <h1>{page}</h1>
        <section className="di-placeholder" aria-label={`${module} placeholder`}>
          <b>
            {module} · {page}: placeholder
          </b>
          <span className="di-small di-muted">
            This page belongs to the {module} module and is built in <code>{folder}</code>. The frame, widgets, sheets and
            repositories it uses are ready (see <code>src/data/README.md</code>).
          </span>
          <span className="di-small">
            Address: <code>{pathname}</code>
          </span>
          {children}
        </section>
      </div>
    </main>
  );
}
