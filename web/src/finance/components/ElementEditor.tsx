/* oxlint-disable react/only-export-components -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { useState } from "react";
import { PencilLine, Wand2 } from "lucide-react";
import { useCatalog, useFilterOptions } from "../lib/catalog";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "./ui/dialog";
import { Button } from "./ui/button";
import { ErrorNotice } from "./common";
import { entityOptions, periodGroups, projectOptions } from "./Filters";
import type { ElementRef } from "./DashboardView";

type Spec = Record<string, unknown>;
type FilterValue = string | string[];
export type EditTarget = { ref: ElementRef; spec: Spec; name: string };

/** The scope filters the form edits. Any other filter on the element is kept as it is. */
const SCOPE = ["business", "entity", "project"] as const;
/** A filter that holds several values keeps them unless another choice is made. */
const KEEP = "__keep__";

export const CHART_KINDS: [string, string][] = [
  ["bar", "Bar"],
  ["column", "Column"],
  ["stacked_bar", "Stacked bar"],
  ["line", "Line"],
  ["area", "Area"],
  ["combo", "Bars with a line"],
  ["waterfall", "Waterfall"],
  ["donut", "Donut"],
  ["pie", "Pie"],
  ["treemap", "Treemap"],
  ["heatmap", "Heatmap"],
  ["table", "Table"],
];

function initial(value: FilterValue | undefined) {
  if (Array.isArray(value)) return value.length === 1 ? value[0] : value.length ? KEEP : "";
  return value ?? "";
}

/**
 * The studio's direct edit of one tile or chart. A tile takes its figure, label, period and
 * scope; a chart its title, type, period and scope. Saving makes a new revision, which the
 * server checks against the KPI catalogue as it checks a generated dashboard.
 */
export function ElementEditor({
  target,
  onClose,
  onSave,
  onDescribe,
}: {
  target: EditTarget;
  onClose: () => void;
  onSave: (element: Spec) => Promise<void>;
  /** Hand the change to the instruction box instead, for what the form cannot say. */
  onDescribe?: () => void;
}) {
  const { kind } = target.ref;
  const spec = target.spec;
  const original = (spec.filters ?? {}) as Record<string, FilterValue>;
  const catalog = useCatalog(kind === "tile");
  const options = useFilterOptions();
  const [measure, setMeasure] = useState(String(spec.measure ?? ""));
  const [label, setLabel] = useState(String((kind === "tile" ? spec.label : spec.title) ?? ""));
  const [chartKind, setChartKind] = useState(String(spec.kind ?? "bar"));
  const [period, setPeriod] = useState(String(spec.period ?? ""));
  const [business, setBusiness] = useState(initial(original.business));
  const [entity, setEntity] = useState(initial(original.entity));
  const [project, setProject] = useState(initial(original.project));
  const [error, setError] = useState<unknown>();
  const [saving, setSaving] = useState(false);

  const data = options.data;
  const scoped = business === KEEP ? undefined : business || undefined;
  const entityCode = data?.entities.find((e) => e.label === entity)?.value;
  const entities = entityOptions(data, scoped);
  const projects = projectOptions(data, scoped, entityCode);
  const periods = periodGroups(data?.periods);
  const knownPeriod = !period || (data?.periods ?? []).some((p) => p.value === period);
  const others = Object.entries(original).filter(([k]) => !(SCOPE as readonly string[]).includes(k));
  const measureLabel = catalog.data?.measures.find((m) => m.id === measure)?.label;

  function filters() {
    const next: Record<string, FilterValue> = Object.fromEntries(others);
    const put = (key: (typeof SCOPE)[number], value: string) => {
      if (value === KEEP && original[key] !== undefined) next[key] = original[key];
      else if (value && value !== KEEP) next[key] = [value];
    };
    put("business", business);
    put("entity", entity);
    put("project", project);
    return next;
  }

  async function save() {
    setSaving(true);
    setError(undefined);
    const common = { period: period || undefined, filters: filters() };
    try {
      await onSave(
        kind === "tile"
          ? { ...spec, ...common, measure, label: label.trim() || undefined }
          : { ...spec, ...common, kind: chartKind, title: label.trim() || undefined },
      );
    } catch (e) {
      setError(e);
    } finally {
      setSaving(false);
    }
  }

  const several = (key: (typeof SCOPE)[number]) =>
    Array.isArray(original[key]) && (original[key] as string[]).length > 1 ? (
      <option value={KEEP}>Several: {(original[key] as string[]).join(", ")}</option>
    ) : null;

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="form-dialog element-editor">
        <DialogTitle>
          <PencilLine size={16} /> Edit {kind === "tile" ? "tile" : "chart"}
        </DialogTitle>
        <DialogDescription>
          Saving makes a new revision; earlier revisions stay. The figures still come from the KPI catalogue.
        </DialogDescription>
        <form
          className="form"
          onSubmit={(e) => {
            e.preventDefault();
            void save();
          }}
        >
          {kind === "tile" ? (
            <>
              <label>
                Figure
                <select value={measure} onChange={(e) => setMeasure(e.target.value)} required>
                  {!catalog.data && <option value={measure}>{target.name}</option>}
                  {catalog.data?.measures.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Label
                <input value={label} maxLength={80} onChange={(e) => setLabel(e.target.value)} placeholder={measureLabel ?? target.name} />
              </label>
            </>
          ) : (
            <>
              <label>
                Title
                <input value={label} maxLength={120} onChange={(e) => setLabel(e.target.value)} placeholder={target.name} />
              </label>
              <label>
                Chart type
                <select value={chartKind} onChange={(e) => setChartKind(e.target.value)}>
                  {CHART_KINDS.map(([value, text]) => (
                    <option key={value} value={value}>
                      {text}
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}
          <label>
            Period
            <select value={period} onChange={(e) => setPeriod(e.target.value)}>
              <option value="">The dashboard's period</option>
              {!knownPeriod && <option value={period}>{period}</option>}
              {periods.map((group) => (
                <optgroup key={group.label} label={group.label}>
                  {group.options.map((p) => (
                    <option key={p.value} value={p.value}>
                      {p.label}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
          </label>
          <div className="editor-scope">
            <label>
              Business
              <select
                value={business}
                onChange={(e) => {
                  setBusiness(e.target.value);
                  setEntity("");
                  setProject("");
                }}
              >
                <option value="">All</option>
                {several("business")}
                {(data?.businesses ?? []).map((b) => (
                  <option key={b} value={b}>
                    {b}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Legal entity
              <select
                value={entity}
                onChange={(e) => {
                  setEntity(e.target.value);
                  setProject("");
                }}
              >
                <option value="">All</option>
                {several("entity")}
                {entities.map((e) => (
                  <option key={e.value} value={e.label}>
                    {e.label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Project
              <select value={project} onChange={(e) => setProject(e.target.value)}>
                <option value="">All</option>
                {several("project")}
                {projects.map((p) => (
                  <option key={p.value} value={p.label}>
                    {p.label}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {others.length > 0 && (
            <p className="small-muted">
              Also filtered, kept as it is:{" "}
              {others.map(([k, v]) => `${k.replace(/_/g, " ")}: ${Array.isArray(v) ? v.join(", ") : v}`).join("; ")}
            </p>
          )}
          <ErrorNotice error={error ?? catalog.error ?? options.error} />
          <div className="form-actions">
            {onDescribe && (
              <Button type="button" variant="ghost" className="editor-describe" onClick={onDescribe}>
                <Wand2 /> Describe the change instead
              </Button>
            )}
            <Button type="button" variant="ghost" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={saving || (kind === "tile" && !measure)}>
              {saving ? "Saving…" : "Save"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
