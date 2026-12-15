import '../styles/lens.css';
import { Navigate, Route, Routes } from 'react-router-dom';
import { dataPaths } from '../paths';
import { AlertsPage } from './AlertsPage';
import { LensesPage } from './LensesPage';
import { MondayPage } from './MondayPage';
import { SignalsPage } from './SignalsPage';
import { WatchesPage } from './WatchesPage';

/**
 * Data Lens: `/data/lens` (signals, filtered by `?show=`), `/data/lens/:signalId` (one signal beside the list),
 * `/data/lens/monday` (the week: what moved, what is open, tasks awaiting their figure), `/data/lens/lenses` (every lens drawn on its KPI; `/lenses/:lensId` points at one), `/data/lens/alerts` and
 * `/data/lens/watches`. My alerts and My watches open for everyone (they are the person's own); the rest needs
 * "Data Lens: receive signals" (`ModuleRoute`).
 */
export default function LensModule() {
  return (
    <Routes>
      <Route index element={<SignalsPage />} />
      <Route path="monday" element={<MondayPage />} />
      <Route path="lenses" element={<LensesPage />} />
      <Route path="lenses/:lensId" element={<LensesPage />} />
      <Route path="alerts" element={<AlertsPage />} />
      <Route path="watches" element={<WatchesPage />} />
      <Route path=":signalId" element={<SignalsPage />} />
      <Route path="*" element={<Navigate to={dataPaths.lens} replace />} />
    </Routes>
  );
}
