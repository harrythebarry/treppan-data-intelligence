import { Route, Routes } from 'react-router-dom';
import { AlertsPage } from './AlertsPage';
import { LensesPage } from './LensesPage';
import { SignalsPage } from './SignalsPage';
import { WatchesPage } from './WatchesPage';

/**
 * Data Lens: `/data/lens` (signals, filtered by `?show=`), `/data/lens/:signalId` (one signal beside the list),
 * `/data/lens/lenses` (every lens drawn on its KPI; `/lenses/:lensId` points at one), `/data/lens/alerts` and
 * `/data/lens/watches`. My alerts and My watches open for everyone (they are the person's own); the rest needs
 * "Data Lens: receive signals" (`ModuleRoute`).
 */
export default function LensModule() {
  return (
    <Routes>
      <Route index element={<SignalsPage />} />
      <Route path="lenses" element={<LensesPage />} />
      <Route path="lenses/:lensId" element={<LensesPage />} />
      <Route path="alerts" element={<AlertsPage />} />
      <Route path="watches" element={<WatchesPage />} />
      <Route path=":signalId" element={<SignalsPage />} />
    </Routes>
  );
}
