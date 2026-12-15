/**
 * Data Intelligence: the application at `/data/*`, a `<Route>` tree with its own layout. Rendered by `src/app/App.tsx`
 * behind `SessionGate` (Brain's sign-in).
 *
 * Providers, outermost first: the `.di-app` root (theme, sidebar state, portal target) → repositories → persona
 * ("Preview as") → toasts → confirm → sheets → routes. Module pages are lazy, one chunk per module.
 */
import { lazy, useEffect, useMemo, useState } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { createDataRepositories } from '../features/data';
import type { DataRepositories } from '../features/data/repositories';
import { revalidateAll } from '../features/data/useResource';
import { env } from '../shared/config/env';
import { ConfirmProvider } from './common/ConfirmDialog';
import { ToastProvider } from './common/Toaster';
import { DataContext } from './context';
import HomePage from './home/HomePage';
import { financeRoutes } from '../finance/routes';
import { DataLayout } from './layout/DataLayout';
import { useDataTheme, useSideState } from './layout/prefs';
import { ModuleRoute } from './ModuleRoute';
import { dataPaths } from './paths';
import { PersonaProvider } from './persona/PersonaProvider';
import { SheetHost } from './sheets/SheetHost';
import './styles/data.css';

const AskModule = lazy(() => import('./ask'));
const BoardsModule = lazy(() => import('./boards'));
const LensModule = lazy(() => import('./lens'));
const RoomsModule = lazy(() => import('./rooms'));
const EvidenceModule = lazy(() => import('./evidence'));
const AdminModule = lazy(() => import('./admin'));

export default function DataApp({ repositories }: { repositories?: DataRepositories } = {}) {
  const repos = useMemo(() => repositories ?? createDataRepositories(env), [repositories]);
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const [theme, setTheme] = useDataTheme();
  const [side, toggleSide] = useSideState();
  const ctx = useMemo(() => ({ repos, root }), [repos, root]);

  /* Any write, or a new preview, and every read on screen asks again (later also on the `load:changed` live event). */
  useEffect(() => repos.onChange(() => void revalidateAll()), [repos]);

  return (
    <div className="di-app" data-theme={theme} data-side={side} ref={setRoot}>
      <DataContext.Provider value={ctx}>
        <PersonaProvider>
          <ToastProvider>
            <ConfirmProvider>
              <SheetHost>
                <Routes>
                  <Route element={<DataLayout theme={theme} onTheme={setTheme} side={side} onToggleSide={toggleSide} />}>
                    <Route index element={<HomePage />} />
                    <Route path="ask" element={<AskModule />} />
                    {/* Conversations of the first version's Ask: there is one Ask now. */}
                    <Route path="ask/:conversation" element={<Navigate to={dataPaths.ask} replace />} />
                    {financeRoutes}
                    <Route path="boards/*" element={<ModuleRoute module="boards"><BoardsModule /></ModuleRoute>} />
                    <Route path="lens/*" element={<ModuleRoute module="lens"><LensModule /></ModuleRoute>} />
                    <Route path="rooms/*" element={<ModuleRoute module="rooms"><RoomsModule /></ModuleRoute>} />
                    <Route path="evidence/*" element={<ModuleRoute module="evidence"><EvidenceModule /></ModuleRoute>} />
                    <Route path="admin/*" element={<ModuleRoute module="admin"><AdminModule /></ModuleRoute>} />
                    <Route path="*" element={<Navigate to="/data" replace />} />
                  </Route>
                </Routes>
              </SheetHost>
            </ConfirmProvider>
          </ToastProvider>
        </PersonaProvider>
      </DataContext.Provider>
    </div>
  );
}
