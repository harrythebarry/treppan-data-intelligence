import { createContext, useContext } from "react";
import type { Filters, PageFilters } from "../lib/contracts";

/**
 * What a figure on a finance screen can open: its source, or an explanation. Pinning, raising a task and opening a
 * room are the Databoards, Evidence and Datarooms modules' own, so they are not here.
 */
export type SourceTarget = {
  measure: string;
  label?: string;
  filters?: Filters;
  period?: string | null;
  pageFilters?: PageFilters;
  drillPath?: string[];
};
export type ExplainTarget = {
  kind: "tile" | "chart";
  title: string;
  element: Record<string, unknown>;
  filters: PageFilters;
  measure?: string;
  value?: string;
};

export type Actions = {
  source: (t: SourceTarget) => void;
  explain: (t: ExplainTarget) => void;
};

export const ActionsContext = createContext<Actions | null>(null);

export function useActions(): Actions {
  const actions = useContext(ActionsContext);
  if (!actions) throw new Error("Missing actions provider");
  return actions;
}

export const useOptionalActions = () => useContext(ActionsContext);
