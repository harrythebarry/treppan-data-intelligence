import { useContext } from "react";
import { useNavigate } from "react-router-dom";
import { Bell, Eye, ListTodo, MessageCircleQuestion, MessagesSquare, Aperture } from "lucide-react";
import type { AskContext } from "../../features/data/types";
import { dataPaths } from "../../data/paths";
import { PersonaContext } from "../../data/persona/usePersona";
import { SheetsContext } from "../../data/sheets/useSheets";
import { queryString } from "../lib/api";
import { useFilterLabels } from "../lib/catalog";
import type { Filters, PageFilters } from "../lib/contracts";
import { financePaths } from "../paths";
import type { MenuAction } from "./DashboardView";

/** The library's tile of a whole KPI, which alerts, lenses and tasks are made on. */
export const tileOf = (measure: string) => `w-${measure.toLowerCase().replaceAll("_", "-")}`;

/** A finance page's filters as the context of a question: the place and the period its words may leave out. */
export function askContext(filters: PageFilters | undefined): AskContext | undefined {
  const company = filters?.entity || filters?.business;
  const said = { ...(company ? { company } : {}), ...(filters?.project ? { project: filters.project } : {}), ...(filters?.period ? { period: filters.period } : {}) };
  return Object.keys(said).length ? { filters: said } : undefined;
}

/** Opens Ask over the page, with its filters; or goes to the Ask page where no sheet can be drawn. */
export function useAskSheet(): (question: string, filters?: PageFilters) => void {
  const sheets = useContext(SheetsContext);
  const navigate = useNavigate();
  return (question, filters) => {
    const context = askContext(filters);
    if (sheets) sheets.open({ type: "ask", question, ...(context ? { context } : {}) });
    else navigate(financePaths.ask + queryString({ ...filters, question }));
  };
}

/**
 * What the four modules offer on a finance figure: the same as every other figure's menu. Alert, lens, watch, room and
 * task are made on the whole KPI at the page's place, so a figure with filters of its own (only disputed invoices, say)
 * offers Ask alone.
 */
export function useFigureItems(label: string, measure: string | null | undefined, own: Filters | undefined, page: PageFilters): MenuAction[] {
  const sheets = useContext(SheetsContext);
  const persona = useContext(PersonaContext);
  const ask = useAskSheet();
  const navigate = useNavigate();
  const nameOf = useFilterLabels();
  if (!sheets || !persona || !measure) return [];
  const widget = tileOf(measure);
  const place = (["project", "entity", "business"] as const).find((k) => page[k]);
  const slice = place ? nameOf(place, page[place] as string) : "Group";
  const several = slice.includes(",");
  const whole = !several && !Object.values(own ?? {}).some((v) => (Array.isArray(v) ? v.length : v));
  return [
    { icon: MessageCircleQuestion, label: "Ask about this", onSelect: () => ask(`Why did ${label.charAt(0).toLowerCase()}${label.slice(1)} change?`, page) },
    { icon: Bell, label: "Set an alert…", hidden: !whole, onSelect: () => sheets.open({ type: "alert", widget }) },
    { icon: Aperture, label: "Watch with a lens…", hidden: !whole || !persona.can("lens"), onSelect: () => sheets.open({ type: "lens", widget }) },
    { icon: Eye, label: "Watch conversations…", hidden: !whole, onSelect: () => sheets.open({ type: "watch", widget }) },
    {
      icon: MessagesSquare,
      label: "Open a Dataroom",
      hidden: !whole || !persona.can("rooms"),
      onSelect: () => navigate(`${dataPaths.rooms}?${new URLSearchParams({ open: "figure", kpi: measure, slice })}`),
    },
    { icon: ListTodo, label: "Raise task", hidden: !whole, onSelect: () => sheets.open({ type: "raiseTask", widget, slice }) },
  ];
}
