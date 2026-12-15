/* oxlint-disable react/only-export-components -- lazy page chunks are declared next to the routes
/**
 * The finance screens' routes, mounted by `DataApp` inside the frame (`docs/ARCHITECTURE.md` D5; paths are in
 * `paths.ts`). One layout route draws the shared providers once; each page is its own lazy chunk (ECharts and the
 * studio are heavy). Static paths come before `finance/:view`.
 */
import { lazy, type ReactNode } from "react";
import { Route } from "react-router-dom";
import { ModuleRoute } from "../data/ModuleRoute";
import { RequireControls } from "./Refusal";

const FinanceLayout = lazy(() => import("./FinanceLayout").then((m) => ({ default: m.FinanceLayout })));
const FinancePage = lazy(() => import("./pages/FinancePage").then((m) => ({ default: m.FinancePage })));
const Library = lazy(() => import("./pages/DashboardStudioPage").then((m) => ({ default: m.DashboardsLibrary })));
const StudioNew = lazy(() => import("./pages/DashboardStudioPage").then((m) => ({ default: m.DashboardNew })));
const Template = lazy(() => import("./pages/DashboardStudioPage").then((m) => ({ default: m.TemplatePreview })));
const Studio = lazy(() => import("./pages/DashboardStudioPage").then((m) => ({ default: m.DashboardStudio })));
const AskPage = lazy(() => import("./pages/AskPage").then((m) => ({ default: m.AskPage })));
const ReportsPage = lazy(() => import("./pages/ReportsPage").then((m) => ({ default: m.ReportsPage })));
const ReportBuilder = lazy(() => import("./pages/ReportsPage").then((m) => ({ default: m.ReportBuilder })));
const BriefPage = lazy(() => import("./pages/BriefPage").then((m) => ({ default: m.BriefPage })));
const DataPage = lazy(() => import("./pages/DataPage").then((m) => ({ default: m.DataPage })));
const IntegrationsPage = lazy(() => import("./pages/IntegrationsPage").then((m) => ({ default: m.IntegrationsPage })));
const ConnectionPage = lazy(() => import("./pages/IntegrationsPage").then((m) => ({ default: m.ConnectionPage })));

const boards = (page: ReactNode) => <ModuleRoute module="boards">{page}</ModuleRoute>;

export const financeRoutes = (
  <Route element={<FinanceLayout />}>
    <Route path="finance" element={boards(<FinancePage />)} />
    <Route path="finance/studio" element={boards(<Library />)} />
    <Route path="finance/studio/new" element={boards(<StudioNew />)} />
    <Route path="finance/studio/templates/:templateId" element={boards(<Template />)} />
    <Route path="finance/studio/:dashboardId" element={boards(<Studio />)} />
    <Route path="finance/:view" element={boards(<FinancePage />)} />
    <Route path="ask" element={<AskPage />} />
    <Route path="ask/:conversationId" element={<AskPage />} />
    <Route path="reports" element={<ReportsPage />} />
    <Route path="reports/new" element={<ReportBuilder />} />
    <Route path="reports/:reportId" element={<ReportBuilder />} />
    <Route path="brief" element={<BriefPage />} />
    <Route path="admin/sources" element={<RequireControls><DataPage /></RequireControls>} />
    <Route path="admin/integrations" element={<IntegrationsPage />} />
    <Route path="admin/integrations/:connectionId" element={<ConnectionPage />} />
  </Route>
);
