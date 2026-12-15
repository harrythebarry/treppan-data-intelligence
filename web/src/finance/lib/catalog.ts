import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import { catalogSchema, filterOptionsSchema } from "./contracts";

export function useCatalog(enabled = true) {
  return useQuery({
    queryKey: ["catalog"],
    queryFn: () => api("/catalog", catalogSchema),
    staleTime: 300000,
    enabled,
  });
}

export function useFilterOptions() {
  return useQuery({
    queryKey: ["filters"],
    queryFn: () => api("/filters", filterOptionsSchema),
    staleTime: 60000,
  });
}

/** Display names for page-filter codes (an entity or project code becomes its name). */
export function useFilterLabels() {
  const options = useFilterOptions();
  const entities = new Map(options.data?.entities.map((e) => [e.value, e.label]) ?? []);
  const projects = new Map(options.data?.projects.map((p) => [p.value, p.label]) ?? []);
  const periods = new Map(options.data?.periods.map((p) => [p.value, p.label]) ?? []);
  return (key: string, value: string) =>
    key === "entity"
      ? (entities.get(value) ?? value)
      : key === "project"
        ? (projects.get(value) ?? value)
        : key === "period"
          ? (periods.get(value) ?? value)
          : value;
}
