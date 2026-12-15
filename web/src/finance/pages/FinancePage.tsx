/* oxlint-disable react/only-export-components -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { useQuery } from "@tanstack/react-query";
import { Link, NavLink, useParams, useSearchParams } from "react-router-dom";
import { CalendarRange, Clock3, LayoutDashboard, LoaderCircle, ShieldCheck } from "lucide-react";
import { api, queryString } from "../lib/api";
import { renderedDashboardSchema, templatesSchema } from "../lib/contracts";
import { formatDate } from "../lib/format";
import { useFilterLabels } from "../lib/catalog";
import { usePageFilters } from "../lib/workspace";
import { FilterBar, periodSummary } from "../components/Filters";
import { DashboardView, drawnFilters } from "../components/DashboardView";
import { withFilters } from "../lib/slicing";
import { ControlsPanel, WatchPanel } from "../components/DataPanels";
import { Button } from "../components/ui/button";
import { DashboardSkeleton, DownloadButton, EmptyState, ErrorNotice } from "../components/common";
import { usePageTitle } from "../../data/layout/pageTitle";
import { financePaths } from "../paths";

export function useTemplates() {
  return useQuery({
    queryKey: ["templates"],
    queryFn: () => api("/dashboards/templates", templatesSchema),
    staleTime: 300000,
    select: (d) => [...d.templates].sort((a, b) => a.order - b.order),
  });
}

/** The tabs scroll sideways on a phone: the one that is open stays in sight. */
const intoView = (tab: HTMLAnchorElement | null) => {
  const bar = tab?.parentElement;
  if (tab && bar) bar.scrollLeft = tab.offsetLeft - (bar.clientWidth - tab.offsetWidth) / 2;
};

export function FinancePage() {
  const { view } = useParams();
  const [params] = useSearchParams();
  const [filters, setFilters] = usePageFilters();
  const templates = useTemplates();
  const labelFor = useFilterLabels();
  const list = templates.data ?? [];
  const id = view ?? list[0]?.id;
  const dashboard = useQuery({
    queryKey: ["standard", id, filters],
    queryFn: () => api(`/dashboards/standard/${id}` + queryString(filters), renderedDashboardSchema),
    // A named view is asked for only once the list of views says it exists.
    enabled: !!id && (!view || list.some((t) => t.id === view)),
    placeholderData: (previous, query) => (query?.queryKey[1] === id ? previous : undefined),
  });
  const d = dashboard.data;
  const template = list.find((t) => t.id === id);
  usePageTitle(template?.title);
  if (view && templates.data && !template)
    return (
      <div className="page finance-page">
        <EmptyState icon={LayoutDashboard} title="There is no finance view with that name">
          <Link to={financePaths.home}>Open the Group overview</Link>
        </EmptyState>
      </div>
    );
  const search = params.toString() ? "?" + params.toString() : "";
  const defaultPeriod = (d?.spec as { default_period?: string } | undefined)?.default_period;
  return (
    <div className="page finance-page">
      <nav className="view-tabs" aria-label="Finance views">
        {templates.isPending
          ? Array.from({ length: 9 }, (_, i) => <span key={i} className="skeleton skeleton-tab" />)
          : list.map((t) => (
              <NavLink key={t.id} ref={t.id === id ? intoView : undefined} to={`/data/finance/${t.id}${search}`} className={() => (t.id === id ? "active" : "")} aria-current={t.id === id ? "page" : undefined}>
                {t.title}
              </NavLink>
            ))}
      </nav>
      <ErrorNotice error={templates.error} />
      <header className="page-heading">
        <div className="page-heading-text">
          <h1>{d?.title ?? template?.title ?? "Finance"}</h1>
          <p>{d?.description ?? template?.description}</p>
          {d && (
            <div className="view-meta">
              {d.period && (
                <span>
                  <CalendarRange size={13} aria-hidden="true" />
                  {periodSummary(d.period)}
                </span>
              )}
              {d.provenance?.as_of && (
                <span>
                  <Clock3 size={13} aria-hidden="true" />
                  As of {formatDate(d.provenance.as_of)}
                </span>
              )}
              {d.provenance?.controls && (
                <Link to="/data/admin/sources#controls" className={d.provenance.controls.passed === d.provenance.controls.total ? "meta-good" : "meta-bad"}>
                  <ShieldCheck size={13} />
                  {d.provenance.controls.passed} of {d.provenance.controls.total} checks passed
                </Link>
              )}
              {dashboard.isFetching && !dashboard.isPending && (
                <span className="updating">
                  <LoaderCircle className="spin" size={13} /> Updating
                </span>
              )}
            </div>
          )}
        </div>
        <div className="page-actions">
          {id && (
            <>
              <DownloadButton
                path={`/dashboards/standard/${id}/exports`}
                body={{ format: "pdf", filters }}
                scope={`export:standard:pdf:${id}:${d?.provenance?.publication_id ?? ""}:${JSON.stringify(filters)}`}
                disabled={!d}
              />
              <DownloadButton
                path={`/dashboards/standard/${id}/exports`}
                body={{ format: "xlsx", filters }}
                scope={`export:standard:xlsx:${id}:${d?.provenance?.publication_id ?? ""}:${JSON.stringify(filters)}`}
                disabled={!d}
                label="Excel"
                readyLabel="Excel ready"
              />
            </>
          )}
          {id && (
            <Button asChild size="sm">
              <Link to={"/data/finance/studio/new" + queryString({ template_id: id, ...filters })}>
                <LayoutDashboard />
                New dashboard from this view
              </Link>
            </Button>
          )}
        </div>
      </header>
      <FilterBar
        filters={filters}
        onChange={setFilters}
        defaultPeriod={defaultPeriod ? labelFor("period", defaultPeriod) : null}
        controls={d?.controls}
        ignored={d?.ignored_filters}
      />
      {dashboard.isPending && !!id ? (
        <DashboardSkeleton />
      ) : dashboard.error ? (
        <ErrorNotice error={dashboard.error} />
      ) : (
        d && (
          <div className={dashboard.isPlaceholderData ? "is-updating" : ""}>
            <DashboardView
              dashboard={d}
              pageFilters={drawnFilters(d, filters)}
              onPageFilter={(patch) => setFilters(withFilters(filters, patch))}
            />
            {(d.panels.includes("controls") || d.panels.includes("watch")) && (
              <div className="panels">
                {d.panels.includes("controls") && <ControlsPanel />}
                {d.panels.includes("watch") && <WatchPanel />}
              </div>
            )}
          </div>
        )
      )}
    </div>
  );
}
