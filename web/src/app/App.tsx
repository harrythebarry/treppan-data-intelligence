import { lazy, Suspense } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { SessionGate, BootLoading } from './SessionGate';

const DataApp = lazy(() => import('../data/DataApp'));

/** `/data/*` is the app (the build's base is `/data/`); anything else goes there. */
export function App() {
  return (
    <BrowserRouter>
      <SessionGate>
        <Suspense fallback={<BootLoading />}>
          <Routes>
            <Route path="/data/*" element={<DataApp />} />
            <Route path="*" element={<Navigate to="/data" replace />} />
          </Routes>
        </Suspense>
      </SessionGate>
    </BrowserRouter>
  );
}
