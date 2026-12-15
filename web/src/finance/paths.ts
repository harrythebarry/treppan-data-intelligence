/**
 * Where the finance screens live in the app (base `/data/`). Ids and page filters only, never a figure.
 *
 * | Screen | Address |
 * |---|---|
 * | The nine finance views | `/data/finance` and `/data/finance/:view` |
 * | The dashboard studio | `/data/finance/studio`, `/new`, `/templates/:id`, `/:dashboardId` |
 * | Ask, reports, the brief | `/data/ask[/:conversationId]`, `/data/reports[/new|/:id]`, `/data/brief` |
 * | Data and meaning, connectors | `/data/admin/sources`, `/data/admin/integrations[/:id]` |
 */
const BASE = "/data";

export const financePaths = {
  home: `${BASE}/finance`,
  view: (id: string) => `${BASE}/finance/${encodeURIComponent(id)}`,
  studio: `${BASE}/finance/studio`,
  studioNew: `${BASE}/finance/studio/new`,
  template: (id: string) => `${BASE}/finance/studio/templates/${encodeURIComponent(id)}`,
  dashboard: (id: string) => `${BASE}/finance/studio/${encodeURIComponent(id)}`,
  ask: `${BASE}/ask`,
  conversation: (id: string) => `${BASE}/ask/${encodeURIComponent(id)}`,
  reports: `${BASE}/reports`,
  reportNew: `${BASE}/reports/new`,
  report: (id: string) => `${BASE}/reports/${encodeURIComponent(id)}`,
  brief: `${BASE}/brief`,
  sources: `${BASE}/admin/sources`,
  integrations: `${BASE}/admin/integrations`,
  connection: (id: string) => `${BASE}/admin/integrations/${encodeURIComponent(id)}`,
} as const;
