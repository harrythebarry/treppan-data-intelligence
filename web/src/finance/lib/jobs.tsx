/* oxlint-disable react/only-export-components, react-hooks/exhaustive-deps -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { z } from "zod";
import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { authorizedFetch, streamLines } from "../../shared/api/client";
import { api, ApiError, jsonPost, API } from "./api";
import {
  acceptedSchema,
  jobSchema,
  narrativeSchema,
  type Accepted,
  type Job,
} from "./contracts";

export const terminal = (status?: string) =>
  ["succeeded", "failed", "needs_clarification"].includes(status ?? "");
type TrackedJob = {
  id: string;
  job?: Job;
  stage?: string;
  connectionError?: string;
  preview?: z.infer<typeof narrativeSchema>;
};
type JobMap = Record<string, TrackedJob>;

const answerEventSchema = z.object({ detail: z.object({ attempt: z.number(), narrative: narrativeSchema }) });

/**
 * The events of a job's stream: `event:` names the next `data:` line (server-sent shape, read through `streamLines`,
 * which has already removed the `data:` prefix and passes `event:` and `id:` lines on).
 */
export async function* jobEvents(response: Response, signal?: AbortSignal): AsyncGenerator<{ name: string; data: unknown }> {
  let name = "message";
  for await (const line of streamLines(response, signal)) {
    if (line.startsWith("event:")) {
      name = line.slice(6).trim();
    } else if (line.startsWith("id:") || line.startsWith(":")) {
      continue;
    } else {
      let data: unknown = null;
      try {
        data = JSON.parse(line);
      } catch {
        /* a payload that is not JSON is passed on as null */
      }
      yield { name, data };
      name = "message";
    }
  }
}

const STORAGE = "syncra.jobs.v1";
const load = (): JobMap => {
  try {
    return Object.fromEntries(
      Object.entries(JSON.parse(localStorage.getItem(STORAGE) ?? "{}"))
        .filter(
          ([key, value]) =>
            key.length < 300 &&
            typeof value === "string" &&
            /^[a-f\d-]{36}$/.test(value as string),
        )
        .slice(-20)
        .map(([key, id]) => [key, { id: id as string }]),
    );
  } catch {
    return {};
  }
};
const stages: Record<string, string> = {
  queued: "Waiting to begin",
  running: "Starting",
  routing: "Reading the question",
  routing_question: "Reading the question",
  retrieving_context: "Finding the right KPIs",
  planning_query: "Preparing the calculation",
  planning_queries: "Preparing the calculation",
  executing_query: "Reading the ledger",
  executing_queries: "Reading the ledger",
  repairing_query: "Checking the query",
  explaining_results: "Writing the answer",
  planning_claim: "Splitting the claim into parts that can be tested",
  gathering_evidence: "Testing each part against the ledger",
  reading_template: "Reading the template",
  drafting_dashboard: "Drafting the dashboard",
  repairing_dashboard: "Checking each element against the catalogue",
  rendering_dashboard: "Drawing the dashboard",
  collecting_figures: "Collecting the figures",
  collecting_evidence: "Reading the supporting figures",
  writing_brief: "Writing the brief",
  evaluating: "Checking the lens on every level",
  explaining: "Locating and explaining findings",
  narrating: "Writing up the findings",
  collecting_registered_metrics: "Collecting the figures",
  collecting_registered_evidence: "Reading the supporting figures",
  rendering_pdf: "Preparing the PDF",
  rendering_xlsx: "Preparing the Excel file",
  retry_requested: "Retry requested",
  succeeded: "Ready",
  failed: "Could not complete",
};
export const stageLabel = (stage?: string) =>
  stages[stage ?? ""] ?? "Working on your request";
type JobContextType = {
  jobs: JobMap;
  submit: (
    path: string,
    body: unknown,
    scope: string | ((accepted: Accepted) => string),
  ) => Promise<Accepted>;
  track: (scope: string, id: string) => void;
  retry: (scope: string) => Promise<void>;
  forget: (scope: string) => void;
};
const JobContext = createContext<JobContextType | null>(null);
function Monitor({
  scope,
  task,
  update,
}: {
  scope: string;
  task: TrackedJob;
  update: (scope: string, value: Partial<TrackedJob>) => void;
}) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["job", task.id],
    queryFn: () => api("/jobs/" + task.id, jobSchema),
    refetchInterval: (q) =>
      terminal(q.state.data?.status) ||
      (q.state.error instanceof ApiError && q.state.error.status === 404)
        ? false
        : 2000,
    retry: 1,
  });
  useEffect(() => {
    if (query.data)
      update(scope, {
        job: query.data,
        connectionError: undefined,
        ...(["failed", "needs_clarification"].includes(query.data.status)
          ? { preview: undefined }
          : {}),
      });
  }, [query.data, scope]);
  useEffect(() => {
    if (query.error instanceof ApiError && query.error.status === 404) {
      update(scope, {
        job: {
          id: task.id,
          kind: "unavailable",
          status: "failed",
          result: null,
          error: {
            code: "job_unavailable",
            message:
              "This earlier request is no longer available. Start a new one; saved work is kept.",
          },
          publication_id: "",
        },
        connectionError: undefined,
      });
    } else if (query.error)
      update(scope, { connectionError: query.error.message });
  }, [query.error, scope]);
  useEffect(() => {
    if (
      terminal(query.data?.status) ||
      (query.error instanceof ApiError && query.error.status === 404)
    )
      return;
    const controller = new AbortController();
    void (async () => {
      try {
        // `fetch`, not `EventSource`: the person's token must be sent. The long-timeout Accept is for Brain's forwarder.
        const response = await authorizedFetch(API + "/jobs/" + task.id + "/events", {
          headers: { Accept: "application/x-ndjson, text/event-stream" },
          signal: controller.signal,
        });
        if (!response.ok) return;
        for await (const event of jobEvents(response, controller.signal)) {
          if (event.name === "progress") {
            const stage = (event.data as { stage?: unknown } | null)?.stage;
            if (typeof stage === "string") update(scope, { stage });
          } else if (event.name === "answer") {
            const parsed = answerEventSchema.safeParse(event.data);
            if (parsed.success && parsed.data.detail.attempt >= (query.data?.attempts ?? 0))
              update(scope, { preview: parsed.data.detail.narrative, stage: "explaining_results" });
          } else if (event.name === "done") {
            void client.invalidateQueries({ queryKey: ["job", task.id] });
            return;
          }
        }
      } catch {
        /* Status polling remains authoritative; an interrupted stream is not an error to show. */
      }
    })();
    return () => controller.abort();
  }, [
    task.id,
    query.data?.status,
    query.data?.attempts,
    query.error,
    scope,
    client,
  ]);
  return null;
}
export function JobsProvider({ children }: { children: ReactNode }) {
  const [jobs, setJobs] = useState<JobMap>(load);
  const client = useQueryClient();
  useEffect(() => {
    const reset = () => setJobs({});
    window.addEventListener("syncra-workspace-reset", reset);
    return () => {
      window.removeEventListener("syncra-workspace-reset", reset);
    };
  }, []);
  const forget = (scope: string) =>
    setJobs((previous) =>
      Object.fromEntries(
        Object.entries(previous).filter(([key]) => key !== scope),
      ),
    );
  const update = (scope: string, value: Partial<TrackedJob>) =>
    setJobs((previous) => ({
      ...previous,
      [scope]: { ...previous[scope], ...value },
    }));
  const track = (scope: string, id: string) =>
    setJobs((previous) => ({ ...previous, [scope]: { id } }));
  useEffect(() => {
    localStorage.setItem(
      STORAGE,
      JSON.stringify(
        Object.fromEntries(
          Object.entries(jobs)
            .slice(-20)
            .map(([key, value]) => [key, value.id]),
        ),
      ),
    );
  }, [
    Object.entries(jobs)
      .map(([k, t]) => k + t.id)
      .join("|"),
  ]);
  async function submit(
    path: string,
    body: unknown,
    scope: string | ((accepted: Accepted) => string),
  ) {
    const digest = Array.from(
      new Uint8Array(
        await crypto.subtle.digest(
          "SHA-256",
          new TextEncoder().encode(path + JSON.stringify(body)),
        ),
      ),
    )
      .map((b) => b.toString(16).padStart(2, "0"))
      .join("");
    const storage = "syncra.request." + digest;
    const key = localStorage.getItem(storage) ?? crypto.randomUUID();
    localStorage.setItem(storage, key);
    try {
      const accepted = await api(path, acceptedSchema, jsonPost(body, key));
      track(
        typeof scope === "string" ? scope : scope(accepted),
        accepted.job_id,
      );
      localStorage.removeItem(storage);
      return accepted;
    } catch (error) {
      if (error instanceof ApiError && error.status > 0)
        localStorage.removeItem(storage);
      throw error;
    }
  }
  async function retry(scope: string) {
    const task = jobs[scope];
    if (!task) return;
    await api("/jobs/" + task.id + "/retry", acceptedSchema, jsonPost({}));
    update(scope, { job: undefined, preview: undefined, stage: "queued" });
    await client.invalidateQueries({ queryKey: ["job", task.id] });
  }
  return (
    <JobContext.Provider value={{ jobs, submit, track, retry, forget }}>
      {Object.entries(jobs).map(([scope, task]) => (
        <Monitor
          key={scope + task.id}
          scope={scope}
          task={task}
          update={update}
        />
      ))}
      {children}
    </JobContext.Provider>
  );
}
export function useJobs() {
  const context = useContext(JobContext);
  if (!context) throw new Error("Missing jobs provider");
  return context;
}
