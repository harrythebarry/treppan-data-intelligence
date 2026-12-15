/* oxlint-disable react/only-export-components -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  type ReactNode,
} from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";
import { meSchema, statusSchema, type PageFilters } from "./contracts";
import { financePaths } from "../paths";
import { WHERE } from "./slicing";

export const FILTER_KEYS = ["business", "entity", "project", "period", "date_from", "date_to", "compare"] as const;
export type FilterKey = (typeof FILTER_KEYS)[number];
export { WHERE };
export const isFilterKey = (key: string) => (FILTER_KEYS as readonly string[]).includes(key) || key.startsWith(WHERE);

export function readFilters(params: URLSearchParams): PageFilters {
  return Object.fromEntries([...params.entries()].filter(([k, v]) => isFilterKey(k) && v));
}

/** Page filters live in the URL. Other parameters on the page are kept. */
export function usePageFilters(): [PageFilters, (next: PageFilters) => void] {
  const [params, setParams] = useSearchParams();
  const filters = useMemo(() => readFilters(params), [params]);
  const set = useCallback(
    (next: PageFilters) => {
      const merged = new URLSearchParams(params);
      for (const key of [...merged.keys()]) if (isFilterKey(key)) merged.delete(key);
      for (const [key, value] of Object.entries(next)) if (isFilterKey(key) && value) merged.set(key, value);
      setParams(merged);
    },
    [params, setParams],
  );
  return [filters, set];
}

function useWorkspaceData() {
  const client = useQueryClient();
  const navigate = useNavigate();
  const observedEpoch = useRef(localStorage.getItem("syncra.workspace.epoch"));
  const status = useQuery({
    queryKey: ["status"],
    queryFn: () => api("/data/status", statusSchema),
    refetchInterval: 30000,
    retry: 1,
  });
  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => api("/me", meSchema),
    staleTime: 300000,
  });
  // A workspace reset (new epoch) drops saved job ids and cached results.
  useEffect(() => {
    const epoch = status.data?.workspace_epoch;
    if (!epoch || observedEpoch.current === epoch) return;
    const previous = observedEpoch.current;
    observedEpoch.current = epoch;
    for (const key of Object.keys(localStorage))
      if (key === "syncra.jobs.v1" || key.startsWith("syncra.request.")) localStorage.removeItem(key);
    localStorage.setItem("syncra.workspace.epoch", epoch);
    window.dispatchEvent(new Event("syncra-workspace-reset"));
    if (previous) {
      void client.resetQueries();
      navigate(financePaths.home, { replace: true });
    }
  }, [status.data?.workspace_epoch, client, navigate]);
  // A new active load changes every figure: refetch what is on screen.
  const publication = status.data?.publication_id;
  const seenPublication = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (!publication) return;
    if (seenPublication.current && seenPublication.current !== publication)
      void client.invalidateQueries({ predicate: (q) => !["status"].includes(String(q.queryKey[0])) });
    seenPublication.current = publication;
  }, [publication, client]);
  // Brain forwards only routes that need a signed-in person, so `/health/ready` is not reachable: the status says the same.
  const ai = status.data?.ai;
  const ready = ai ? { status: "ready", chat_configured: ai.chat_configured, model_endpoint: ai.endpoint ?? null } : undefined;
  const modelReady = !!ready?.chat_configured;
  return {
    ready,
    readyKnown: !status.isPending,
    modelReady,
    status: status.data,
    error: status.error,
    loading: status.isPending,
    publication,
    asOf: status.data?.as_of ?? undefined,
    sample: !!status.data?.sample,
    me: me.data,
    meError: me.error,
  };
}

type Workspace = ReturnType<typeof useWorkspaceData>;
const Context = createContext<Workspace | null>(null);

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const value = useWorkspaceData();
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useWorkspace() {
  const value = useContext(Context);
  if (!value) throw new Error("Missing workspace provider");
  return value;
}

/** For components that render outside a provider in tests. */
export function useOptionalWorkspace() {
  return useContext(Context);
}

export function scopeText(businesses?: string[] | null, projects?: string[] | null) {
  if (!businesses) return "All businesses";
  return businesses.join(", ") + (projects?.length ? " · " + projects.join(", ") : "");
}
