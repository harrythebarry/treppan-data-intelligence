/* oxlint-disable react/only-export-components, react/set-state-in-effect -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { CalendarRange, Check, ChevronDown, ChevronLeft, ListFilter, RotateCcw, X } from "lucide-react";
import type { DashboardControls, FilterField, FilterOptions, IgnoredFilter, PageFilters } from "../lib/contracts";
import { filterValuesSchema } from "../lib/contracts";
import { api } from "../lib/api";
import { useFilterLabels, useFilterOptions } from "../lib/catalog";
import { formatDate } from "../lib/format";
import { filterKeyLabel, WHERE } from "../lib/slicing";
import { Popover, PopoverContent, PopoverTrigger } from "./ui/popover";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "./ui/command";
import { ErrorNotice } from "./common";

/** Keeps entity and project consistent with the business chosen. Pure, for tests. */
export function narrowFilters(next: PageFilters, options?: FilterOptions): PageFilters {
  const result = { ...next };
  if (!options) return result;
  if (result.business) {
    const entity = options.entities.find((e) => e.value === result.entity);
    if (entity && entity.business && entity.business !== result.business) delete result.entity;
    const project = options.projects.find((p) => p.value === result.project);
    if (project && project.business && project.business !== result.business) delete result.project;
  }
  if (result.entity) {
    const project = options.projects.find((p) => p.value === result.project);
    if (project && project.entity && project.entity !== result.entity) delete result.project;
  }
  if (result.date_from || result.date_to) delete result.period;
  return result;
}

export function entityOptions(options: FilterOptions | undefined, business?: string) {
  return (options?.entities ?? []).filter((e) => !business || e.business === business);
}

export function projectOptions(options: FilterOptions | undefined, business?: string, entity?: string) {
  return (options?.projects ?? []).filter(
    (p) => (!business || p.business === business) && (!entity || p.entity === entity),
  );
}

/** Periods grouped as the server lists them: relative to the load, then years, quarters, months. */
export function periodGroups(periods: FilterOptions["periods"] = []) {
  const groups: { label: string; options: FilterOptions["periods"] }[] = [];
  for (const p of periods) {
    const label = p.group ?? "Periods";
    const group = groups.find((g) => g.label === label);
    if (group) group.options.push(p);
    else groups.push({ label, options: [p] });
  }
  return groups;
}

/** Which scope selects to show: those the dashboard offers, or all three without a dashboard. */
export function scopeShown(controls: DashboardControls | null | undefined, id: "business" | "entity" | "project") {
  return !controls || controls.filters.some((f) => f.id === id);
}

/** Dimension filters set on the page (by a drill, say) that the dashboard does not list, and
 * that it has not set aside as applying to none of its figures. */
export function extraFilters(filters: PageFilters, fields: FilterField[], ignored: IgnoredFilter[] = []) {
  const listed = new Set([...fields.map((f) => f.key), ...ignored.map((i) => i.key)]);
  return Object.entries(filters).filter(([k, v]) => k.startsWith(WHERE) && v && !listed.has(k));
}

/** The words on the period button: the period chosen, the custom range, or the view's default. */
export function periodText(filters: PageFilters, labelFor: (k: string, v: string) => string, defaultPeriod?: string | null) {
  if (filters.date_from || filters.date_to)
    return [filters.date_from ? formatDate(filters.date_from) : "…", filters.date_to ? formatDate(filters.date_to) : "…"].join(" – ");
  if (filters.period) return labelFor("period", filters.period);
  return defaultPeriod ?? "View default";
}

const reach = (f: FilterField | undefined) =>
  f && f.of > 0 && f.applies_to < f.of ? `${f.applies_to} of ${f.of} figures` : null;

function useDimensionValues(fields: FilterField[], filters: PageFilters) {
  const dims = fields.map((f) => f.id);
  const scope = { business: filters.business, entity: filters.entity, project: filters.project };
  return useQuery({
    queryKey: ["filter-values", dims, scope],
    queryFn: () => {
      const params = new URLSearchParams();
      for (const d of dims) params.append("dimension", d);
      for (const [k, v] of Object.entries(scope)) if (v) params.set(k, v);
      return api("/filters/values?" + params.toString(), filterValuesSchema);
    },
    enabled: dims.length > 0,
    staleTime: 60000,
  });
}

/** The period picker: presets, years, quarters and months side by side, and a custom range. */
function PeriodPicker({
  filters,
  options,
  defaultPeriod,
  onPick,
}: {
  filters: PageFilters;
  options?: FilterOptions;
  defaultPeriod?: string | null;
  onPick: (patch: PageFilters) => void;
}) {
  const labelFor = useFilterLabels();
  const [open, setOpen] = useState(false);
  const [from, setFrom] = useState(filters.date_from ?? "");
  const [to, setTo] = useState(filters.date_to ?? "");
  useEffect(() => {
    setFrom(filters.date_from ?? "");
    setTo(filters.date_to ?? "");
  }, [filters.date_from, filters.date_to]);
  const text = periodText(filters, labelFor, defaultPeriod);
  const chosen = !!(filters.period || filters.date_from || filters.date_to);
  const pick = (patch: PageFilters) => {
    onPick(patch);
    setOpen(false);
  };
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button className={"pill-button period-trigger" + (chosen ? " set" : "")}>
          <CalendarRange size={15} aria-hidden="true" />
          <span className="sr-only">Period: </span>
          <span className="pill-text">{text}</span>
          {!chosen && <span className="pill-note">default</span>}
          <ChevronDown size={14} aria-hidden="true" />
        </button>
      </PopoverTrigger>
      <PopoverContent className="period-panel" align="start">
        <div className="period-columns">
          {periodGroups(options?.periods).map((g) => (
            <div className="period-column" role="group" aria-label={g.label} key={g.label}>
              <div className="period-column-label">{g.label === "Relative to the load" ? "Relative" : g.label}</div>
              <div className="period-options">
                {g.options.map((p) => (
                  <button
                    key={p.value}
                    aria-pressed={filters.period === p.value}
                    onClick={() => pick({ period: p.value, date_from: "", date_to: "" })}
                  >
                    {p.label}
                    {filters.period === p.value && <Check size={13} aria-hidden="true" />}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
        <form
          className="period-custom"
          onSubmit={(e) => {
            e.preventDefault();
            pick({ period: "", date_from: from, date_to: to });
          }}
        >
          <span>Custom range</span>
          <input type="date" aria-label="From" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} />
          <span aria-hidden="true">–</span>
          <input type="date" aria-label="To" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} />
          <button type="submit" className="pill-button small" disabled={!from && !to}>
            Apply
          </button>
        </form>
        {chosen && (
          <button className="link-button period-reset" onClick={() => pick({ period: "", date_from: "", date_to: "" })}>
            <RotateCcw size={13} /> Back to the view's default{defaultPeriod ? ` (${defaultPeriod})` : ""}
          </button>
        )}
      </PopoverContent>
    </Popover>
  );
}

/** "Filter": choose a dimension, then a value; the choice becomes a token on the bar. */
function AddFilter({
  fields,
  values,
  filters,
  onSet,
}: {
  fields: FilterField[];
  values: Record<string, string[]>;
  filters: PageFilters;
  onSet: (key: string, value: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [field, setField] = useState<FilterField | null>(null);
  const [search, setSearch] = useState("");
  const close = () => {
    setOpen(false);
    setField(null);
    setSearch("");
  };
  return (
    <Popover open={open} onOpenChange={(o) => (o ? setOpen(true) : close())}>
      <PopoverTrigger asChild>
        <button className="pill-button add-filter" aria-label="Add a filter">
          <ListFilter size={15} aria-hidden="true" />
          <span className="pill-text">Filter</span>
        </button>
      </PopoverTrigger>
      <PopoverContent className="filter-panel" align="start">
        <Command>
          {field && (
            <button className="filter-panel-back" onClick={() => (setField(null), setSearch(""))}>
              <ChevronLeft size={14} /> {field.label}
            </button>
          )}
          <CommandInput
            value={search}
            onValueChange={setSearch}
            placeholder={field ? `Search ${field.label.toLowerCase()}…` : "Filter by…"}
          />
          <CommandList>
            <CommandEmpty>Nothing matches.</CommandEmpty>
            {!field ? (
              <CommandGroup heading="Filter this view by">
                {fields.map((f) => (
                  <CommandItem key={f.key} value={f.label} onSelect={() => (setField(f), setSearch(""))}>
                    <span>{f.label}</span>
                    {filters[f.key] && <span className="cmd-current">{filters[f.key]}</span>}
                    {reach(f) && <span className="cmd-meta">{reach(f)}</span>}
                  </CommandItem>
                ))}
              </CommandGroup>
            ) : (
              <CommandGroup heading={field.label}>
                {(values[field.id] ?? []).map((v) => (
                  <CommandItem
                    key={v}
                    value={v}
                    onSelect={() => {
                      onSet(field.key, filters[field.key] === v ? "" : v);
                      close();
                    }}
                  >
                    <span>{v}</span>
                    {filters[field.key] === v && <Check size={14} className="cmd-check" />}
                  </CommandItem>
                ))}
              </CommandGroup>
            )}
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}

function PillSelect({
  label,
  value,
  onChange,
  disabled,
  title,
  children,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
  title?: string;
  children: ReactNode;
}) {
  return (
    <label className={"pill-select" + (value ? " set" : "")} title={title}>
      <span>{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)} disabled={disabled}>
        {children}
      </select>
    </label>
  );
}

export function FilterBar({
  filters,
  onChange,
  defaultPeriod,
  showPeriod = true,
  controls,
  ignored = [],
}: {
  filters: PageFilters;
  onChange: (filters: PageFilters) => void;
  /** The view's own period, shown when the page does not set one. */
  defaultPeriod?: string | null;
  showPeriod?: boolean;
  /** The filters and time controls a dashboard offers. Without them, business, entity, project and period. */
  controls?: DashboardControls | null;
  /** Page filters the dashboard set aside because they do not apply to it. */
  ignored?: IgnoredFilter[];
}) {
  const options = useFilterOptions();
  const labelFor = useFilterLabels();
  const o = options.data;
  const dimensionFields = useMemo(() => (controls?.filters ?? []).filter((f) => !f.scope), [controls]);
  const values = useDimensionValues(dimensionFields, filters);
  function apply(patch: PageFilters) {
    const next: PageFilters = { ...filters };
    for (const [key, value] of Object.entries(patch)) {
      if (value) next[key] = value;
      else delete next[key];
    }
    if (patch.period) {
      delete next.date_from;
      delete next.date_to;
    }
    onChange(narrowFilters(next, o));
  }
  const set = (key: string, value: string) => apply({ [key]: value });
  const entities = entityOptions(o, filters.business);
  const projects = projectOptions(o, filters.business, filters.entity);
  const singleBusiness = o?.businesses.length === 1;
  const time = controls?.time;
  const periodMatters = !time || time.period;
  const fieldOf = (id: string) => controls?.filters.find((f) => f.id === id);
  const tokens = [
    ...dimensionFields.filter((f) => filters[f.key]).map((f) => ({ key: f.key, label: f.label, value: filters[f.key] })),
    ...extraFilters(filters, controls?.filters ?? [], ignored).map(([key, value]) => ({ key, label: filterKeyLabel(key), value })),
  ];
  const valueLists = Object.fromEntries(Object.entries(values.data?.dimensions ?? {}).map(([k, v]) => [k, v.values]));
  return (
    <div className="filter-bar" role="group" aria-label="Page filters">
      <div className="filter-row">
        {showPeriod && periodMatters && <PeriodPicker filters={filters} options={o} defaultPeriod={defaultPeriod} onPick={apply} />}
        {showPeriod && !periodMatters && (
          <span className="pill-static" title="Every figure on this view is a balance as of the load date.">
            <CalendarRange size={15} aria-hidden="true" /> Balances as of the load date
          </span>
        )}
        {showPeriod && periodMatters && time?.compare && (
          <PillSelect label="Compare with" value={filters.compare ?? ""} onChange={(v) => set("compare", v)}>
            <option value="">The period before</option>
            {o?.compare
              .filter((c) => c.value !== "previous_period")
              .map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
          </PillSelect>
        )}
        {showPeriod && <span className="filter-sep" aria-hidden="true" />}
        {scopeShown(controls, "business") && (
          <PillSelect label="Business" value={filters.business ?? ""} onChange={(v) => set("business", v)}>
            <option value="">{singleBusiness ? o?.businesses[0] : "All"}</option>
            {!singleBusiness &&
              o?.businesses.map((b) => (
                <option key={b} value={b}>
                  {b}
                </option>
              ))}
          </PillSelect>
        )}
        {scopeShown(controls, "entity") && (
          <PillSelect label="Legal entity" value={filters.entity ?? ""} onChange={(v) => set("entity", v)}>
            <option value="">All</option>
            {entities.map((e) => (
              <option key={e.value} value={e.value}>
                {e.label}
              </option>
            ))}
          </PillSelect>
        )}
        {scopeShown(controls, "project") && (
          <PillSelect
            label="Project"
            value={filters.project ?? ""}
            onChange={(v) => set("project", v)}
            disabled={!projects.length}
            title={reach(fieldOf("project")) ? `Narrows ${reach(fieldOf("project"))}` : undefined}
          >
            <option value="">{projects.length ? "All" : "None"}</option>
            {projects.map((p) => (
              <option key={p.value} value={p.value}>
                {p.label}
              </option>
            ))}
          </PillSelect>
        )}
        {dimensionFields.length > 0 && <AddFilter fields={dimensionFields} values={valueLists} filters={filters} onSet={set} />}
        {Object.keys(filters).length > 0 && (
          <button className="link-button filter-reset" onClick={() => onChange({})}>
            <RotateCcw size={13} /> Reset
          </button>
        )}
      </div>
      {(tokens.length > 0 || ignored.length > 0) && (
        <div className="filter-tokens" aria-label="Filters on this view">
          {tokens.map((t) => (
            <span className="filter-token" key={t.key}>
              <span className="token-key">{t.label}</span>
              <span className="token-op">is</span>
              <b>{t.value}</b>
              {reach(controls?.filters.find((f) => f.key === t.key)) && (
                <span className="token-reach">{reach(controls?.filters.find((f) => f.key === t.key))}</span>
              )}
              <button aria-label={`Remove the ${t.label.toLowerCase()} filter`} onClick={() => set(t.key, "")}>
                <X size={12} />
              </button>
            </span>
          ))}
          {ignored.map((i) => (
            <span className="filter-token muted" key={i.key} title="This view does not hold its figures by this dimension, so the filter is not applied here.">
              <span className="token-key">{i.label}</span>
              <span className="token-op">is</span>
              <b>{Array.isArray(i.value) ? i.value.join(", ") : labelFor(i.key, i.value)}</b>
              <span className="token-reach">not used on this view</span>
              <button aria-label={`Remove the ${i.label.toLowerCase()} filter`} onClick={() => set(i.key, "")}>
                <X size={12} />
              </button>
            </span>
          ))}
        </div>
      )}
      <ErrorNotice error={options.error ?? values.error} />
    </div>
  );
}

export function periodSummary(period?: { label?: string | null; date_from?: string | null; date_to?: string | null } | null) {
  if (!period) return null;
  const range = period.date_from && period.date_to ? `${formatDate(period.date_from)} – ${formatDate(period.date_to)}` : null;
  return [period.label, range].filter(Boolean).join(" · ");
}
