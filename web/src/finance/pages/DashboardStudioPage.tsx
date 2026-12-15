/* oxlint-disable react/only-export-components, react-hooks/exhaustive-deps -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  BookmarkPlus,
  Briefcase,
  Building2,
  CalendarCheck,
  Check,
  Eye,
  HandCoins,
  Info,
  Landmark,
  LayoutDashboard,
  LayoutTemplate,
  Maximize2,
  Minimize2,
  Network,
  PencilLine,
  Percent,
  Receipt,
  Save,
  Search,
  Sparkles,
  Tags,
  Trash2,
  TrendingUp,
  Wand2,
} from "lucide-react";
import { z } from "zod";
import { api, ApiError, isModelUnavailable, jsonPatch, jsonPost, nothing, queryString } from "../lib/api";
import {
  dashboardListSchema,
  dashboardRenderSchema,
  dashboardRevisionsSchema,
  dashboardSchema,
  librarySchema,
  renderedDashboardSchema,
  type LibraryTemplate,
  type PageFilters,
} from "../lib/contracts";
import { formatDate } from "../lib/format";
import { useJobs, terminal } from "../lib/jobs";
import { usePageFilters, useWorkspace } from "../lib/workspace";
import { FilterBar } from "../components/Filters";
import { DashboardView, drawnFilters, type ElementRef, type MenuAction } from "../components/DashboardView";
import { ElementEditor, type EditTarget } from "../components/ElementEditor";
import { withFilters } from "../lib/slicing";
import { Button } from "../components/ui/button";
import { usePageTitle } from "../../data/layout/pageTitle";
import {
  DashboardSkeleton,
  DownloadButton,
  EmptyState,
  ErrorNotice,
  JobProgress,
  Loading,
  ModelNotice,
  PageHeading,
} from "../components/common";

const EXAMPLES = [
  "Receivables for the Development business by project, show what is over 90 days, and add collections against plan by month",
  "Cash position by bank account, with escrow shown apart from free cash, and the unreconciled lines by age",
  "Which projects carry the largest cash exposure, with cost to complete and escrow beside it",
  "Payables due in the next 30 days by vendor, and overdue payables by business",
  "Net result by business this quarter, with revenue and margin by month",
];

const REVISION_EXAMPLES = ["Make ageing a table", "Split by unit type", "Drop VAT", "Only the last two quarters"];

const NO_MODEL =
  "Building or changing a dashboard needs a model endpoint, and none is configured here. Saved dashboards and the standard views still open.";

function useDashboards() {
  return useQuery({
    queryKey: ["dashboards"],
    queryFn: () => api("/dashboards", dashboardListSchema),
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 1,
  });
}

const CATEGORY_ICONS: Record<string, typeof LayoutDashboard> = {
  standard: LayoutDashboard,
  executive: Briefcase,
  cash: Landmark,
  receivables: HandCoins,
  sales: Tags,
  payables: Receipt,
  performance: TrendingUp,
  projects: Building2,
  tax: Percent,
  close: CalendarCheck,
  business: Network,
};

export function useLibrary() {
  return useQuery({ queryKey: ["dashboard-library"], queryFn: () => api("/dashboards/library", librarySchema), staleTime: 60000 });
}

/** Open a template as the person's own dashboard: drawn at once, no model call. */
function useStartFromTemplate() {
  const navigate = useNavigate();
  const client = useQueryClient();
  const [opening, setOpening] = useState<string | null>(null);
  const [error, setError] = useState<unknown>();
  async function start(templateId: string, filters: PageFilters = {}) {
    setOpening(templateId);
    setError(undefined);
    try {
      const made = await api(
        "/dashboards/from-template",
        z.object({ dashboard_id: z.string() }).passthrough(),
        jsonPost({ template_id: templateId, filters }),
      );
      void client.invalidateQueries({ queryKey: ["dashboards"] });
      navigate("/data/finance/studio/" + made.dashboard_id);
    } catch (e) {
      setError(e);
    } finally {
      setOpening(null);
    }
  }
  return { start, opening, error };
}

function TemplateCard({
  template,
  onUse,
  opening,
  canCustomise,
}: {
  template: LibraryTemplate;
  onUse: () => void;
  opening: boolean;
  canCustomise: boolean;
}) {
  const Icon = CATEGORY_ICONS[template.category] ?? LayoutTemplate;
  return (
    <article className="template-card" aria-label={template.title}>
      <span className="card-kicker">
        <span className="card-icon">
          <Icon size={15} />
        </span>
        {template.category_label}
      </span>
      <h3>{template.title}</h3>
      {template.description && <p>{template.description}</p>}
      <span className="template-meta">
        {template.tiles} figure{template.tiles === 1 ? "" : "s"} · {template.charts} chart{template.charts === 1 ? "" : "s"}
        {template.audience.length > 0 && ` · For ${template.audience.join(", ")}`}
      </span>
      <div className="template-actions">
        <Button size="sm" onClick={onUse} disabled={opening} aria-label={`Use template ${template.title}`}>
          {opening ? "Opening…" : "Use template"}
        </Button>
        <Button size="sm" variant="outline" asChild>
          <Link to={"/data/finance/studio/templates/" + template.id} aria-label={`Preview ${template.title}`}>
            <Eye /> Preview
          </Link>
        </Button>
        {canCustomise && (
          <Button size="sm" variant="ghost" asChild>
            <Link to={"/data/finance/studio/new" + queryString({ template_id: template.id })} aria-label={`Customise ${template.title} with a prompt`}>
              <Wand2 /> Customise
            </Link>
          </Button>
        )}
      </div>
    </article>
  );
}

export function DashboardsLibrary() {
  usePageTitle("Dashboard studio");
  const library = useLibrary();
  const dashboards = useDashboards();
  const client = useQueryClient();
  const { modelReady, readyKnown } = useWorkspace();
  const { start, opening, error: startError } = useStartFromTemplate();
  const [category, setCategory] = useState("all");
  const [search, setSearch] = useState("");
  const [error, setError] = useState<unknown>();
  const saved = dashboards.data?.dashboards ?? [];
  const own = saved.filter((d) => d.mine !== false && !d.is_template);
  const templates = library.data?.templates ?? [];
  const words = search.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const shown = templates.filter(
    (t) =>
      (category === "all" || t.category === category) &&
      words.every((w) =>
        [t.title, t.description ?? "", t.category_label, ...t.audience, ...t.tags].join(" ").toLowerCase().includes(w),
      ),
  );
  const made = (library.data?.saved ?? []).filter(
    (t) => !words.length || words.every((w) => [t.title, t.instruction ?? "", t.owner_name ?? ""].join(" ").toLowerCase().includes(w)),
  );
  async function remove(id: string, title: string) {
    if (!window.confirm(`Delete “${title}” and its revisions?`)) return;
    try {
      await api(`/dashboards/${id}`, nothing, { method: "DELETE" });
      await client.invalidateQueries({ queryKey: ["dashboards"] });
      await client.invalidateQueries({ queryKey: ["dashboard-library"] });
    } catch (e) {
      setError(e);
    }
  }
  const label = library.data?.categories.find((c) => c.id === category)?.label;
  return (
    <div className="page">
      <PageHeading
        eyebrow="Dashboards"
        title="Dashboard library"
        description="Finance templates ready to use, templates made from prompts by you and your colleagues, and your own dashboards. A template opens as your own dashboard at once: change any figure in it, or describe a change in words."
        actions={
          <Button asChild size="sm">
            <Link to="/data/finance/studio/new">
              <Wand2 /> New from a prompt
            </Link>
          </Button>
        }
      />
      {readyKnown && !modelReady && <ModelNotice>{NO_MODEL}</ModelNotice>}
      <div className="library-tools">
        <label className="library-search">
          <Search size={15} aria-hidden />
          <input
            type="search"
            aria-label="Search templates"
            placeholder="Search templates: escrow, DSO, hospitality, board…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </label>
        <div className="library-chips" role="group" aria-label="Category">
          <button aria-pressed={category === "all"} onClick={() => setCategory("all")}>
            All <small>{templates.length}</small>
          </button>
          {library.data?.categories.map((c) => (
            <button key={c.id} aria-pressed={category === c.id} onClick={() => setCategory(c.id)}>
              {c.label} <small>{c.count}</small>
            </button>
          ))}
        </div>
      </div>
      <ErrorNotice error={startError ?? library.error} />
      <div className="section-title">
        <h2>{category === "all" ? "Finance templates" : label}</h2>
        <span>
          {shown.length} template{shown.length === 1 ? "" : "s"}
          {words.length ? ` matching “${search.trim()}”` : ""}
        </span>
      </div>
      {library.isPending ? (
        <Loading label="Reading the template library" />
      ) : shown.length ? (
        <div className="template-grid">
          {shown.map((t) => (
            <TemplateCard key={t.id} template={t} onUse={() => void start(t.id)} opening={opening === t.id} canCustomise={modelReady} />
          ))}
        </div>
      ) : (
        <EmptyState icon={Search} title="No template matches">
          Try another word, or describe the dashboard you want with “New from a prompt”.
        </EmptyState>
      )}
      <div className="section-title">
        <h2>Made from prompts</h2>
        <span>Dashboards saved as templates in the studio, by you and your colleagues</span>
      </div>
      {made.length ? (
        <div className="template-grid">
          {made.map((t) => (
            <article className="template-card" key={t.id} aria-label={t.title}>
              <span className="card-kicker">
                <span className="card-icon">
                  <BookmarkPlus size={15} />
                </span>
                {t.mine ? "Your template" : `By ${t.owner_name ?? "a colleague"}`}
              </span>
              <h3>{t.title}</h3>
              {t.instruction && <p className="template-prompt">“{t.instruction}”</p>}
              <span className="template-meta">
                {t.tiles} figures · {t.charts} charts · updated {formatDate(t.updated_at ?? t.created_at)}
              </span>
              <div className="template-actions">
                <Button size="sm" onClick={() => void start(t.id)} disabled={opening === t.id} aria-label={`Use template ${t.title}`}>
                  {opening === t.id ? "Opening…" : "Use template"}
                </Button>
                <Button size="sm" variant="outline" asChild>
                  <Link to={"/data/finance/studio/" + t.id} aria-label={`Open ${t.title}`}>
                    <Eye /> Open
                  </Link>
                </Button>
              </div>
            </article>
          ))}
        </div>
      ) : (
        <p className="small-muted">
          None yet. Build a dashboard from a prompt, then choose Save as template in the studio; it appears here for everyone.
        </p>
      )}
      <div className="section-title">
        <h2>Your dashboards</h2>
        <span>{own.length ? `${own.length} saved` : ""}</span>
      </div>
      <ErrorNotice error={error} />
      {dashboards.isPending ? (
        <Loading label="Reading your dashboards" />
      ) : dashboards.error ? (
        dashboards.error instanceof ApiError && dashboards.error.status === 404 ? (
          <p className="small-muted">Saved dashboards are not available on this server yet.</p>
        ) : (
          <ErrorNotice error={dashboards.error} />
        )
      ) : !own.length ? (
        <EmptyState icon={LayoutDashboard} title="No dashboards yet">
          Use a template above, or describe one with “New from a prompt”.
        </EmptyState>
      ) : (
        <div className="list">
          {own.map((d) => (
            <div className="list-row" key={d.id}>
              <LayoutDashboard size={17} />
              <Link to={"/data/finance/studio/" + d.id}>
                <b>{d.title}</b>
                <small>
                  {d.saved ? "Saved" : "Draft"}
                  {d.revision ? ` · revision ${d.revision}` : ""} · updated {formatDate(d.updated_at ?? d.created_at, true)}
                </small>
              </Link>
              {d.mine !== false && (
                <Button variant="ghost" size="icon-sm" aria-label={`Delete ${d.title}`} onClick={() => void remove(d.id, d.title)}>
                  <Trash2 />
                </Button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** One template drawn on the current load before it is used. */
export function TemplatePreview() {
  usePageTitle("Template");
  const { templateId = "" } = useParams();
  const [filters, setFilters] = usePageFilters();
  const library = useLibrary();
  const { modelReady } = useWorkspace();
  const { start, opening, error } = useStartFromTemplate();
  const meta = library.data?.templates.find((t) => t.id === templateId);
  const drawn = useQuery({
    queryKey: ["template-preview", templateId, filters],
    queryFn: () => api(`/dashboards/standard/${templateId}` + queryString(filters), renderedDashboardSchema),
    placeholderData: keepPreviousData,
  });
  const d = drawn.data;
  return (
    <div className="page">
      <Link to="/data/finance/studio" className="link-button">
        <ArrowLeft size={14} /> Dashboard library
      </Link>
      <PageHeading
        eyebrow={meta ? `Template · ${meta.category_label}` : "Template"}
        title={meta?.title ?? d?.title ?? "Template"}
        description={meta?.description ?? d?.description ?? undefined}
        actions={
          <>
            <Button size="sm" onClick={() => void start(templateId, filters)} disabled={opening === templateId || !d}>
              {opening === templateId ? "Opening…" : "Use template"}
            </Button>
            {modelReady && (
              <Button size="sm" variant="outline" asChild>
                <Link to={"/data/finance/studio/new" + queryString({ template_id: templateId })}>
                  <Wand2 /> Customise with a prompt
                </Link>
              </Button>
            )}
          </>
        }
      />
      {meta && meta.audience.length > 0 && <p className="small-muted">For {meta.audience.join(", ")}. Using it makes your own copy; the template stays as it is.</p>}
      <ErrorNotice error={error ?? drawn.error} />
      <FilterBar
        filters={filters}
        onChange={setFilters}
        controls={d?.controls}
        ignored={d?.ignored_filters}
        defaultPeriod={d?.controls?.time.default_label ?? null}
      />
      {d ? (
        <div className={drawn.isPlaceholderData ? "is-updating" : ""}>
          <DashboardView dashboard={d} pageFilters={drawnFilters(d, filters)} onPageFilter={(patch) => setFilters(withFilters(filters, patch))} />
        </div>
      ) : drawn.isPending ? (
        <DashboardSkeleton />
      ) : null}
    </div>
  );
}

export function DashboardNew() {
  usePageTitle("New dashboard");
  const [params, setParams] = useSearchParams();
  const [filters, setFilters] = usePageFilters();
  const navigate = useNavigate();
  const library = useLibrary();
  const dashboards = useDashboards();
  const { submit, jobs } = useJobs();
  const { modelReady, readyKnown } = useWorkspace();
  const [instruction, setInstruction] = useState("");
  const [error, setError] = useState<unknown>();
  const [sending, setSending] = useState(false);
  const [pending, setPending] = useState<string | null>(null);
  const template = params.get("template_id") ?? "";
  const savedTemplates = (dashboards.data?.dashboards ?? []).filter((d) => d.is_template);
  const job = pending ? jobs[pending] : undefined;
  useEffect(() => {
    const id = job?.job?.result?.dashboard_id;
    if (id) navigate("/data/finance/studio/" + id);
  }, [job?.job?.result?.dashboard_id, navigate]);
  function choose(id: string) {
    const next = new URLSearchParams(params);
    if (id) next.set("template_id", id);
    else next.delete("template_id");
    setParams(next, { replace: true });
  }
  async function build(text = instruction) {
    if (!text.trim()) return;
    setSending(true);
    setError(undefined);
    try {
      const scope = "dashboard-new:" + Date.now();
      const accepted = await submit(
        "/dashboards",
        { instruction: text.trim(), ...(template ? { template_id: template } : {}), filters },
        (a) => (a.resources.dashboard_id ? "dashboard:" + a.resources.dashboard_id : scope),
      );
      if (accepted.resources.dashboard_id) navigate("/data/finance/studio/" + accepted.resources.dashboard_id);
      else setPending(scope);
    } catch (e) {
      setError(e);
    } finally {
      setSending(false);
    }
  }
  const starts = library.data?.templates ?? [];
  const chosen = starts.find((t) => t.id === template) ?? savedTemplates.find((d) => d.id === template);
  return (
    <div className="page">
      <Link to="/data/finance/studio" className="link-button">
        <ArrowLeft size={14} /> Dashboards
      </Link>
      <PageHeading
        eyebrow="New dashboard"
        title="Describe the dashboard you want"
        description="The model chooses catalogue KPIs and chart forms in a closed schema; the server checks each element and computes every figure. Anything the catalogue cannot serve is left out, and you are told why."
      />
      {readyKnown && !modelReady && <ModelNotice>{NO_MODEL}</ModelNotice>}
      <div className="new-dashboard">
        <div className="prompt-box">
          <label className="form">
            <span>Instruction{chosen ? ` · starting from ${"title" in chosen ? chosen.title : ""}` : ""}</span>
            <textarea
              aria-label="Dashboard instruction"
              value={instruction}
              maxLength={4000}
              onChange={(e) => setInstruction(e.target.value)}
              placeholder="e.g. Receivables for the Development business by project, show what is over 90 days, and add collections against plan by month"
              onKeyDown={(e) => {
                if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) void build();
              }}
            />
          </label>
          <div className="prompt-examples" aria-label="Examples">
            {EXAMPLES.map((e) => (
              <button key={e} type="button" onClick={() => setInstruction(e)}>
                <Wand2 size={14} />
                {e}
              </button>
            ))}
          </div>
          <FilterBar filters={filters} onChange={setFilters} />
          <ErrorNotice error={isModelUnavailable(error) ? undefined : error} />
          {isModelUnavailable(error) && <ModelNotice>{NO_MODEL}</ModelNotice>}
          {pending && <JobProgress scope={pending} />}
          <div className="form-actions">
            <Button onClick={() => void build()} disabled={!instruction.trim() || sending || !modelReady || (!!job && !terminal(job.job?.status))}>
              <Sparkles /> Build dashboard
            </Button>
          </div>
        </div>
        <aside className="panel">
          <h2>Starting point</h2>
          <div className="template-picker" role="group" aria-label="Template">
            <button aria-pressed={!template} onClick={() => choose("")}>
              <b>Let the model choose</b>
              <small>The nearest standard view is used as the start</small>
            </button>
            {library.data?.categories.map((c) => (
              <div key={c.id} className="picker-group" role="group" aria-label={c.label}>
                <h3>{c.label}</h3>
                {starts
                  .filter((t) => t.category === c.id)
                  .map((t) => (
                    <button key={t.id} aria-pressed={template === t.id} onClick={() => choose(t.id)}>
                      <b>{t.title}</b>
                      <small>{t.description}</small>
                    </button>
                  ))}
              </div>
            ))}
            {savedTemplates.map((d) => (
              <button key={d.id} aria-pressed={template === d.id} onClick={() => choose(d.id)}>
                <b>{d.title}</b>
                <small>Saved template{d.owner_name ? ` · ${d.owner_name}` : ""}</small>
              </button>
            ))}
          </div>
        </aside>
      </div>
    </div>
  );
}

export function DashboardStudio() {
  usePageTitle("Dashboard");
  const { dashboardId } = useParams();
  const [params, setParams] = useSearchParams();
  const [filters, setFilters] = usePageFilters();
  const navigate = useNavigate();
  const client = useQueryClient();
  const { submit, jobs, track } = useJobs();
  const { modelReady, readyKnown } = useWorkspace();
  const [instruction, setInstruction] = useState("");
  const [error, setError] = useState<unknown>();
  const [sending, setSending] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [editing, setEditing] = useState<EditTarget | null>(null);
  const [editError, setEditError] = useState<unknown>();
  const composer = useRef<HTMLTextAreaElement>(null);
  const selected = params.get("revision") ?? "";
  const scope = "dashboard:" + dashboardId;
  const dashboard = useQuery({
    queryKey: ["dashboard", dashboardId],
    queryFn: () => api("/dashboards/" + dashboardId, dashboardSchema),
  });
  const revisions = useQuery({
    queryKey: ["dashboard-revisions", dashboardId],
    queryFn: () => api(`/dashboards/${dashboardId}/revisions`, dashboardRevisionsSchema),
  });
  const latestId = dashboard.data?.latest_revision?.id;
  const render = useQuery({
    queryKey: ["dashboard-render", dashboardId, selected || latestId, filters],
    queryFn: () =>
      api(
        `/dashboards/${dashboardId}/render` + queryString({ revision_id: selected || undefined, ...filters }),
        dashboardRenderSchema,
      ),
    enabled: !!dashboard.data && (!!latestId || !!selected),
    placeholderData: keepPreviousData,
  });
  const job = jobs[scope];
  const running = sending || (!!job && !terminal(job.job?.status)) || (!!dashboard.data?.latest_job && !terminal(dashboard.data.latest_job.status));
  useEffect(() => {
    const latest = dashboard.data?.latest_job;
    if (latest && !terminal(latest.status) && jobs[scope]?.id !== latest.id) track(scope, latest.id);
  }, [dashboard.data]);
  function refreshed() {
    void client.invalidateQueries({ queryKey: ["dashboard", dashboardId] });
    void client.invalidateQueries({ queryKey: ["dashboard-revisions", dashboardId] });
    void client.invalidateQueries({ queryKey: ["dashboard-render", dashboardId] });
    void client.invalidateQueries({ queryKey: ["dashboards"] });
  }
  async function revise(text = instruction) {
    if (!text.trim() || running) return;
    setSending(true);
    setError(undefined);
    try {
      await submit(`/dashboards/${dashboardId}/revisions`, { instruction: text.trim(), filters }, scope);
      setInstruction("");
      const next = new URLSearchParams(params);
      next.delete("revision");
      setParams(next, { replace: true });
      void client.invalidateQueries({ queryKey: ["dashboard", dashboardId] });
    } catch (e) {
      setError(e);
    } finally {
      setSending(false);
    }
  }
  async function patch(body: Record<string, unknown>) {
    setError(undefined);
    try {
      await api("/dashboards/" + dashboardId, nothing, jsonPatch(body));
      refreshed();
    } catch (e) {
      setError(e);
    }
  }
  async function remove() {
    if (!window.confirm("Delete this dashboard and its revisions?")) return;
    try {
      await api("/dashboards/" + dashboardId, nothing, { method: "DELETE" });
      await client.invalidateQueries({ queryKey: ["dashboards"] });
      navigate("/data/finance/studio");
    } catch (e) {
      setError(e);
    }
  }
  const d = dashboard.data;
  const mine = d?.mine !== false;
  const rendered = render.data?.dashboard;
  const revision = render.data?.revision;
  const notes = revision?.notes ?? [];
  const pageFilters: PageFilters = filters;
  // Only the owner edits, and only the latest revision: an older one is read as it was.
  const editable = !!d && mine && !!revision && revision.id === latestId && !running;
  const field = (ref: ElementRef) => (ref.kind === "tile" ? "tiles" : "charts");
  const specOf = (ref: ElementRef) =>
    ((rendered?.spec as { sections?: Record<string, Record<string, unknown>[]>[] } | undefined)?.sections?.[ref.section]?.[field(ref)]?.[
      ref.index
    ] ?? null) as Record<string, unknown> | null;
  const nameOf = (ref: ElementRef) => {
    const section = rendered?.sections[ref.section];
    return (ref.kind === "tile" ? section?.tiles[ref.index]?.label : section?.charts[ref.index]?.title) ?? "this figure";
  };
  async function edit(ref: ElementRef, action: string, element?: Record<string, unknown>) {
    await api(
      `/dashboards/${dashboardId}/edits`,
      z.object({ revision_id: z.string(), revision: z.number() }).passthrough(),
      jsonPost({
        revision_id: revision?.id,
        element: { section: ref.section, kind: ref.kind, index: ref.index },
        action,
        ...(element ? { [ref.kind]: element } : {}),
      }),
    );
    const next = new URLSearchParams(params);
    next.delete("revision");
    setParams(next, { replace: true });
    refreshed();
  }
  function quick(ref: ElementRef, action: string) {
    setEditError(undefined);
    edit(ref, action).catch(setEditError);
  }
  function describe(ref: ElementRef) {
    setEditing(null);
    setInstruction(`Change the ${ref.kind} “${nameOf(ref)}”: `);
    setTimeout(() => {
      const box = composer.current;
      box?.focus();
      box?.setSelectionRange(box.value.length, box.value.length);
    });
  }
  const menuFor = (ref: ElementRef): MenuAction[] => {
    if (!editable) return [];
    const noun = ref.kind === "tile" ? "tile" : "chart";
    const spec = specOf(ref);
    return [
      {
        icon: PencilLine,
        label: `Edit ${noun}`,
        hidden: !spec,
        onSelect: () => spec && setEditing({ ref, spec, name: nameOf(ref) }),
      },
      { icon: Wand2, label: "Change with words", hidden: !modelReady, onSelect: () => describe(ref) },
      { icon: ArrowLeft, label: "Move earlier", hidden: ref.index === 0, onSelect: () => quick(ref, "move_earlier") },
      { icon: ArrowRight, label: "Move later", hidden: ref.index >= ref.count - 1, onSelect: () => quick(ref, "move_later") },
      {
        icon: Trash2,
        label: `Remove ${noun}`,
        onSelect: () => {
          if (window.confirm(`Remove “${nameOf(ref)}”? Earlier revisions keep it.`)) quick(ref, "remove");
        },
      },
    ];
  };
  return (
    <div className={"studio" + (expanded ? " expanded" : "")}>
      <aside className="studio-side" aria-label="Instructions">
        <div className="studio-side-head">
          <Link to="/data/finance/studio">
            <ArrowLeft size={13} /> Dashboards
          </Link>
          <b>Dashboard studio</b>
          <span className="small-muted">Each instruction makes a new revision. Earlier revisions stay.</span>
        </div>
        <div className="studio-side-scroll">
          {readyKnown && !modelReady && <ModelNotice>{NO_MODEL}</ModelNotice>}
          {dashboard.isPending && <Loading label="Opening the dashboard" />}
          {d?.turns.map((turn) => (
            <div className="studio-turn" key={turn.job_id}>
              <div className="user-message">{turn.instruction}</div>
              <span className="turn-status">
                {turn.status === "succeeded" ? (
                  <>
                    <Check size={13} className="tone-good" /> Built
                    {turn.result?.revision ? ` revision ${String(turn.result.revision)}` : ""}
                  </>
                ) : turn.status === "failed" ? (
                  <span className="tone-bad">Could not be built{turn.error ? `: ${(turn.error as { message?: string }).message ?? ""}` : ""}</span>
                ) : turn.status === "needs_clarification" ? (
                  <span>{turn.result?.clarification ?? "Needs more detail"}</span>
                ) : (
                  "Working…"
                )}
              </span>
            </div>
          ))}
          <JobProgress scope={scope} onComplete={refreshed} />
          {(revisions.data?.revisions.length ?? 0) > 0 && (
            <div className="revision-list" aria-label="Revisions">
              <h3>Revisions</h3>
              {revisions.data!.revisions.map((r) => {
                const current = (selected || latestId) === r.id;
                return (
                  <button
                    key={r.id}
                    aria-current={current}
                    onClick={() => {
                      const next = new URLSearchParams(params);
                      if (r.id === latestId) next.delete("revision");
                      else next.set("revision", r.id);
                      setParams(next);
                    }}
                  >
                    <b>
                      Revision {r.revision}
                      {r.id === latestId ? " · latest" : ""}
                    </b>
                    <small>{r.instruction ?? "From the template"}</small>
                  </button>
                );
              })}
            </div>
          )}
          <ErrorNotice error={revisions.error && !(revisions.error instanceof ApiError && revisions.error.status === 404) ? revisions.error : undefined} />
        </div>
        <form
          className="studio-composer"
          onSubmit={(e) => {
            e.preventDefault();
            void revise();
          }}
        >
          <div className="suggestions">
            {REVISION_EXAMPLES.map((x) => (
              <button type="button" key={x} onClick={() => setInstruction(x)} disabled={!modelReady}>
                {x}
              </button>
            ))}
          </div>
          <textarea
            ref={composer}
            aria-label="Revise the dashboard"
            rows={2}
            placeholder={selected && selected !== latestId ? "Return to the latest revision to change it" : "Change it: “make ageing a table”"}
            value={instruction}
            maxLength={4000}
            disabled={!modelReady || (!!selected && selected !== latestId)}
            onChange={(e) => setInstruction(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void revise();
              }
            }}
          />
          {isModelUnavailable(error) ? <ModelNotice>{NO_MODEL}</ModelNotice> : <ErrorNotice error={error} />}
          <div className="studio-composer-row">
            <span>{modelReady ? "Catalogue KPIs only; no SQL is written" : "Needs a model endpoint"}</span>
            <Button type="submit" size="icon-sm" aria-label="Send instruction" disabled={!instruction.trim() || running || !modelReady}>
              <ArrowUp />
            </Button>
          </div>
        </form>
      </aside>
      <section className="studio-main" aria-label="Dashboard">
        <header className="studio-main-head">
          <div className="studio-title">
            {renaming !== null ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  if (renaming.trim()) void patch({ title: renaming.trim() }).then(() => setRenaming(null));
                }}
                className="field-row"
              >
                <input aria-label="Dashboard title" value={renaming} maxLength={160} onChange={(e) => setRenaming(e.target.value)} autoFocus />
                <Button type="submit" size="sm">
                  Rename
                </Button>
                <Button type="button" size="sm" variant="ghost" onClick={() => setRenaming(null)}>
                  Cancel
                </Button>
              </form>
            ) : (
              <>
                <h1>{d?.title ?? rendered?.title ?? "Dashboard"}</h1>
                {d && mine && (
                  <Button variant="ghost" size="icon-sm" aria-label="Rename" onClick={() => setRenaming(d.title)}>
                    <PencilLine />
                  </Button>
                )}
                <span className="studio-badges">
                  <span className={"count-badge " + (d?.saved ? "good" : "neutral")}>{d?.saved ? "Saved" : "Draft"}</span>
                  {d?.is_template && <span className="count-badge neutral">Template</span>}
                  {d && !mine && d.owner_name && <span className="count-badge neutral">By {d.owner_name}</span>}
                  {revision && <span className="count-badge neutral">Revision {revision.revision}</span>}
                </span>
              </>
            )}
          </div>
          <div className="page-actions">
            {d && mine && !d.saved && (
              <Button size="sm" onClick={() => void patch({ saved: true })}>
                <Save /> Save
              </Button>
            )}
            {d && mine && !d.is_template && (
              <Button size="sm" variant="outline" onClick={() => void patch({ is_template: true, saved: true })}>
                <BookmarkPlus /> Save as template
              </Button>
            )}
            {dashboardId && revision && (
              <>
                <DownloadButton
                  path={`/dashboards/${dashboardId}/exports`}
                  body={{ format: "pdf", revision_id: revision.id, filters }}
                  scope={`export:dashboard:pdf:${revision.id}:${JSON.stringify(filters)}`}
                />
                <DownloadButton
                  path={`/dashboards/${dashboardId}/exports`}
                  body={{ format: "xlsx", revision_id: revision.id, filters }}
                  scope={`export:dashboard:xlsx:${revision.id}:${JSON.stringify(filters)}`}
                  label="Excel"
                  readyLabel="Excel ready"
                />
              </>
            )}
            {mine && (
              <Button size="sm" variant="ghost" onClick={() => void remove()} aria-label="Delete dashboard">
                <Trash2 />
              </Button>
            )}
            <Button size="icon-sm" variant="ghost" aria-label={expanded ? "Show instructions" : "Expand dashboard"} onClick={() => setExpanded(!expanded)}>
              {expanded ? <Minimize2 /> : <Maximize2 />}
            </Button>
          </div>
        </header>
        <div className="studio-body">
          <FilterBar
            filters={filters}
            onChange={setFilters}
            controls={rendered?.controls}
            ignored={rendered?.ignored_filters}
            defaultPeriod={rendered?.controls?.time.default_label ?? null}
          />
          {notes.length > 0 && (
            <div className="notes-callout" role="note">
              <h3>
                <Info size={15} /> Left out of this dashboard
              </h3>
              <ul>
                {notes.map((n) => (
                  <li key={n}>
                    <span>{n}</span>
                    <Link to={"/data/ask" + queryString({ ...pageFilters, question: n })}>Ask this instead</Link>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {dashboard.error ? (
            <ErrorNotice error={dashboard.error} />
          ) : render.error ? (
            <ErrorNotice error={render.error} />
          ) : rendered ? (
            <div className={render.isPlaceholderData ? "is-updating" : ""}>
              <ErrorNotice error={editError} />
              <DashboardView
                dashboard={rendered}
                pageFilters={drawnFilters(rendered, pageFilters)}
                onPageFilter={(patch) => setFilters(withFilters(filters, patch))}
                menuFor={menuFor}
              />
            </div>
          ) : running ? (
            <DashboardSkeleton />
          ) : (
            !dashboard.isPending && (
              <EmptyState icon={LayoutDashboard} title="Nothing drawn yet">
                The first revision appears here when the instruction has been built.
              </EmptyState>
            )
          )}
        </div>
      </section>
      {editing && (
        <ElementEditor
          key={`${editing.ref.section}-${editing.ref.kind}-${editing.ref.index}`}
          target={editing}
          onClose={() => setEditing(null)}
          onSave={async (element) => {
            await edit(editing.ref, "update", element);
            setEditing(null);
          }}
          onDescribe={modelReady ? () => describe(editing.ref) : undefined}
        />
      )}
    </div>
  );
}
