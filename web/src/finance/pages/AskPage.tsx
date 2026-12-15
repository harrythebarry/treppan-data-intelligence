/* oxlint-disable react/only-export-components, react/set-state-in-effect, react-hooks/exhaustive-deps -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { z } from "zod";
import {
  ArrowUp,
  BadgeCheck,
  Compass,
  History,
  Layers,
  MessageSquare,
  Plus,
  RefreshCw,
  Scale,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  Lock,
} from "lucide-react";
import { api, ApiError, isModelUnavailable, jsonPost } from "../lib/api";
import { acceptedSchema, conversationSchema, conversationsSchema } from "../lib/contracts";
import { readFilters, useWorkspace, FILTER_KEYS } from "../lib/workspace";
import { useJobs, terminal } from "../lib/jobs";
import { useFilterLabels } from "../lib/catalog";
import { Button } from "../components/ui/button";
import { Results } from "../components/Results";
import { FilterBar } from "../components/Filters";
import {
  ErrorNotice,
  FilterChips,
  jobErrorCode,
  jobErrorText,
  JobProgress,
  Loading,
  ModelNotice,
  NarrativeView,
} from "../components/common";

/** The questions finance people asked, from the design (R8). */
export const FINANCE_QUESTIONS = [
  "Which project has the highest cash exposure?",
  "Where are we losing money this quarter?",
  "How do this month's sales compare with the last ten months?",
  "What is our VAT position: paid, refunds pending, variance and blocked?",
  "Which bank lines are still unreconciled, and how old are they?",
  "Who drives cash in and out this year?",
];

/** Statements to check against the ledger, including one that changes between loads. */
export const FINANCE_CLAIMS = [
  "Treppan Tower collected at least 90% of its October instalments.",
  "Only Hospitality lost money this quarter.",
  "Collections against plan fell in October because of Treppan Tower.",
  "Net cash fell in October because payments rose.",
  "Why did receivables overdue change since the last load?",
  "Lake Central has more receivables outstanding than Treppan Tower.",
];

type Mode = "ask" | "claim";

const summary = (title: string) => (title.length > 64 ? title.slice(0, 61).trimEnd() + "…" : title);

export function AskPage() {
  const { conversationId } = useParams();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const { modelReady, readyKnown } = useWorkspace();
  const { submit, track, jobs, forget } = useJobs();
  const labelFor = useFilterLabels();
  const [question, setQuestion] = useState(params.get("question") ?? "");
  const [mode, setMode] = useState<Mode>(params.get("mode") === "claim" ? "claim" : "ask");
  const [history, setHistory] = useState(() => window.innerWidth >= 1100);
  const [showFilters, setShowFilters] = useState(false);
  const [sending, setSending] = useState(false);
  const [historySearch, setHistorySearch] = useState("");
  const [error, setError] = useState<unknown>();
  const newId = useRef<string | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const filters = readFilters(params);
  const conversations = useQuery({
    queryKey: ["conversations"],
    queryFn: () => api("/conversations", conversationsSchema),
  });
  const conversation = useQuery({
    queryKey: ["conversation", conversationId],
    queryFn: () => api("/conversations/" + conversationId, conversationSchema),
    enabled: !!conversationId,
  });
  const scope = "chat:" + conversationId;
  const active = !!jobs[scope] && !terminal(jobs[scope].job?.status);
  const tracked = jobs[scope];
  useEffect(() => {
    const prompt = params.get("question");
    if (prompt) {
      setQuestion(prompt);
      const next = new URLSearchParams(params);
      next.delete("question");
      setParams(next, { replace: true });
    }
  }, [params]);
  useEffect(() => {
    newId.current = null;
    setError(undefined);
  }, [conversationId]);
  // The latest unfinished turn is tracked, also when the jobs map loses it (a workspace reset on
  // a browser's first load clears it).
  useEffect(() => {
    const running = (conversation.data?.messages ?? []).filter((m) => m.job_id && !terminal(m.status ?? undefined)).at(-1);
    if (running?.job_id && jobs[scope]?.id !== running.job_id) track(scope, running.job_id);
  }, [conversation.data, jobs[scope]?.id]);
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" });
  }, [conversation.data?.messages.length, jobs[scope]?.preview]);
  function setFilters(next: Record<string, string>) {
    const merged = new URLSearchParams(params);
    for (const k of FILTER_KEYS) merged.delete(k);
    for (const [k, v] of Object.entries(next)) if (v) merged.set(k, v);
    setParams(merged, { replace: true });
  }
  /** Typed text goes as the composer's mode; a clicked reply is a question unless it says so. */
  async function send(reply?: string, selected: Record<string, string> = {}, replyMode: Mode = "ask") {
    const prompt = (reply ?? question).trim();
    const sendMode = reply === undefined ? mode : replyMode;
    if (!prompt || sending || active) return;
    setSending(true);
    setError(undefined);
    const requestFilters = { ...filters, ...selected };
    let id = conversationId ?? newId.current;
    try {
      if (!id) {
        const created = await api(
          "/conversations",
          z.object({ id: z.string() }).passthrough(),
          jsonPost({ assistant_type: "analytics", title: prompt.slice(0, 90) }),
        );
        id = created.id;
        newId.current = id;
      }
      await submit(`/conversations/${id}/messages`, { question: prompt, filters: requestFilters, mode: sendMode }, "chat:" + id);
      setQuestion("");
      await client.invalidateQueries({ queryKey: ["conversation", id] });
      void client.invalidateQueries({ queryKey: ["conversations"] });
      if (id !== conversationId)
        navigate("/data/ask/" + id + (Object.keys(requestFilters).length ? "?" + new URLSearchParams(requestFilters) : ""));
    } catch (e) {
      setError(e);
    } finally {
      setSending(false);
    }
  }
  async function remove(id: string, title: string) {
    if (!window.confirm(`Delete the conversation “${summary(title)}”?`)) return;
    try {
      await api("/conversations/" + id, z.unknown(), { method: "DELETE" });
      forget("chat:" + id);
      client.removeQueries({ queryKey: ["conversation", id] });
      await client.invalidateQueries({ queryKey: ["conversations"] });
      if (id === conversationId) navigate("/data/ask", { replace: true });
    } catch (e) {
      setError(e);
    }
  }
  const messages = conversation.data?.messages ?? [];
  /**
   * Retry a failed turn. The last one is retried in place (the same question, filters and mode);
   * a later turn cannot be rewritten (409 later_turn_exists), so an earlier one is asked again.
   */
  async function retryTurn(message: (typeof messages)[number]) {
    if (message !== messages.at(-1) || !message.job_id) return void send(message.question);
    if (sending || active) return;
    setSending(true);
    setError(undefined);
    try {
      await api(`/jobs/${message.job_id}/retry`, acceptedSchema, jsonPost({}));
      track(scope, message.job_id);
      await client.invalidateQueries({ queryKey: ["job", message.job_id] });
      await client.invalidateQueries({ queryKey: ["conversation", conversationId] });
    } catch (e) {
      setError(e);
    } finally {
      setSending(false);
    }
  }
  // Once the conversation shows the tracked job's failure, its turn says why and offers Retry.
  const failureInTurn =
    tracked?.job?.status === "failed" && messages.some((m) => m.job_id === tracked.id && m.status === "failed");
  const list = (conversations.data?.conversations ?? []).filter(
    (c) => c.assistant_type === "analytics" && c.title.toLowerCase().includes(historySearch.toLowerCase()),
  );
  return (
    <div className={"ask-page" + (history ? " show-history" : " no-history")}>
      <aside className="conversation-history" aria-label="Conversations">
        <h3>Conversations</h3>
        <Button
          variant="outline"
          size="sm"
          onClick={() => {
            navigate("/data/ask");
            setQuestion("");
            if (window.innerWidth < 900) setHistory(false);
          }}
        >
          <Plus /> New conversation
        </Button>
        <input aria-label="Search conversations" placeholder="Find a conversation…" value={historySearch} onChange={(e) => setHistorySearch(e.target.value)} />
        {list.map((c) => (
          <div className="history-row" key={c.id}>
            <button
              className={c.id === conversationId ? "active" : ""}
              onClick={() => {
                navigate("/data/ask/" + c.id);
                if (window.innerWidth < 900) setHistory(false);
              }}
            >
              <MessageSquare size={14} />
              <span title={c.title}>{summary(c.title)}</span>
            </button>
            <button className="history-delete" aria-label={`Delete conversation: ${c.title}`} onClick={() => void remove(c.id, c.title)}>
              <Trash2 size={14} />
            </button>
          </div>
        ))}
        {conversations.data && !list.length && <p className="small-muted">Your conversations appear here.</p>}
        <ErrorNotice error={conversations.error} />
      </aside>
      <section className="conversation-main">
        <header className="ask-top">
          <div>
            <button
              className="icon-button"
              aria-label={history ? "Hide conversations" : "Show conversations"}
              aria-expanded={history}
              onClick={() => setHistory(!history)}
            >
              <History size={17} />
            </button>
            <b>Ask</b>
            <span className="small-muted">Answers say how they were produced; claims get a verdict from the ledger</span>
          </div>
          <Button variant="ghost" size="sm" onClick={() => navigate("/data/ask")}>
            <Plus /> New
          </Button>
        </header>
        <div className="conversation-scroll">
          <div className="conversation-inner">
            {!conversationId && !messages.length ? (
              <div className="ask-welcome">
                <div className="eyebrow">
                  <Sparkles size={13} /> Ask
                </div>
                <h1>Ask a finance question in plain words</h1>
                <p>Each answer comes with its figures, a chart where it helps, the source of every number and how it was produced.</p>
                <div className="ask-routes">
                  <div>
                    <span className="route-badge route-certified">
                      <BadgeCheck size={13} /> Certified KPI
                    </span>
                    <p>A catalogue KPI with its filters. The server writes the query, so the same question gives the same figure.</p>
                  </div>
                  <div>
                    <span className="route-badge route-composed">
                      <Layers size={13} /> Composed
                    </span>
                    <p>Catalogue measures in a cut nobody saved before. Still compiled by the server.</p>
                  </div>
                  <div>
                    <span className="route-badge route-exploratory">
                      <Compass size={13} /> Exploratory
                    </span>
                    <p>The model writes a query on the approved views, through the guard. Labelled, with the query shown.</p>
                  </div>
                </div>
                {readyKnown && !modelReady && (
                  <ModelNotice>
                    Ask needs a model endpoint, and none is configured here. The finance views, Source, pins, tasks and rooms
                    work without one.
                  </ModelNotice>
                )}
                <div className="welcome-questions">
                  {FINANCE_QUESTIONS.map((q) => (
                    <button key={q} onClick={() => (modelReady ? void send(q) : setQuestion(q))}>
                      <MessageSquare size={15} />
                      {q}
                    </button>
                  ))}
                </div>
                <div className="claim-examples">
                  <h2>
                    <Scale size={15} /> Or check a claim
                  </h2>
                  <p>
                    State something you heard or believe. Each part is tested on certified figures, causes are traced to the
                    segments and components that moved the total, and the verdict can be tested on every load.
                  </p>
                  <div className="welcome-questions">
                    {FINANCE_CLAIMS.map((q) => (
                      <button
                        key={q}
                        onClick={() => {
                          if (modelReady) void send(q, {}, "claim");
                          else {
                            setMode("claim");
                            setQuestion(q);
                          }
                        }}
                      >
                        <Scale size={15} />
                        {q}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            ) : conversation.isPending ? (
              <Loading label="Opening the conversation" />
            ) : conversation.error ? (
              <ErrorNotice error={conversation.error} />
            ) : (
              messages.map((message) => (
                <article className="turn" key={message.id}>
                  <div className="user-message">{message.question}</div>
                  <div className="assistant-message">
                    {message.response ? (
                      <Results
                        conversational
                        result={message.response}
                        pageFilters={filters}
                        suggestions={message === messages.at(-1)}
                        onReply={(reply, selected) => void send(reply, selected)}
                      />
                    ) : message.hidden ? (
                      <p className="closed-note" role="note">
                        <Lock size={15} aria-hidden="true" />
                        <span>This answer was worked out with data access you no longer have. Ask again to see it.</span>
                      </p>
                    ) : jobs[scope]?.id === message.job_id && jobs[scope]?.preview ? (
                      <div className="streaming-answer" aria-live="polite" aria-busy="true">
                        <NarrativeView
                          result={{
                            status: "streaming",
                            narrative: jobs[scope].preview,
                            options: [],
                            choices: [],
                            cards: [],
                            charts: [],
                            datasets: [],
                            requests: [],
                            notes: [],
                          }}
                        />
                      </div>
                    ) : message.status === "failed" && !(tracked?.id === message.job_id && tracked.job?.status !== "failed") ? (
                      <div className="job-failure">
                        <ErrorNotice
                          title="This question could not be answered"
                          error={new ApiError(jobErrorCode(message.error),jobErrorText(message.error) ?? "The request did not complete.")}
                        />
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={sending || active || !modelReady}
                          onClick={() => void retryTurn(message)}
                        >
                          <RefreshCw />
                          {message === messages.at(-1) && message.job_id ? "Retry" : "Ask again"}
                        </Button>
                      </div>
                    ) : null}
                  </div>
                </article>
              ))
            )}
            {!failureInTurn && (
              <JobProgress
                showClarification={false}
                scope={scope}
                onComplete={() => void client.invalidateQueries({ queryKey: ["conversation", conversationId] })}
              />
            )}
            {isModelUnavailable(error) ? <ModelNotice /> : <ErrorNotice error={error} />}
            <div ref={bottom} />
          </div>
        </div>
        <div className="composer-wrap">
          <div className="composer-meta">
            <Button variant="ghost" size="sm" onClick={() => setShowFilters(!showFilters)} aria-expanded={showFilters}>
              <SlidersHorizontal /> Filters
            </Button>
            <FilterChips
              filters={Object.fromEntries(Object.entries(filters).map(([k, v]) => [k, labelFor(k, v)]))}
              onRemove={(key) => {
                const next = { ...filters };
                delete next[key];
                setFilters(next);
              }}
            />
          </div>
          {showFilters && (
            <div className="composer-meta">
              <FilterBar filters={filters} onChange={setFilters} />
            </div>
          )}
          <form
            className="composer"
            onSubmit={(e) => {
              e.preventDefault();
              void send();
            }}
          >
            <div className="ask-mode" role="group" aria-label="What to send">
              <button type="button" aria-pressed={mode === "ask"} onClick={() => setMode("ask")}>
                <MessageSquare size={14} /> Ask a question
              </button>
              <button type="button" aria-pressed={mode === "claim"} onClick={() => setMode("claim")}>
                <Scale size={14} /> Check a claim
              </button>
            </div>
            <textarea
              aria-label={mode === "claim" ? "State a claim to check" : "Ask a question"}
              placeholder={
                !modelReady
                  ? "Ask needs a model endpoint"
                  : mode === "claim"
                    ? "State a claim, e.g. “Collections fell in October because of Treppan Tower”…"
                    : "Ask about cash, receivables, payables, projects or VAT…"
              }
              value={question}
              maxLength={4000}
              rows={2}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  void send();
                }
              }}
            />
            <div className="composer-bottom">
              <span>{modelReady ? "Enter to send · Shift + Enter for a new line" : "No model is configured"}</span>
              <Button
                type="submit"
                size="icon-sm"
                disabled={!question.trim() || sending || active || !modelReady}
                aria-label={mode === "claim" ? "Check claim" : "Send question"}
              >
                <ArrowUp />
              </Button>
            </div>
          </form>
        </div>
      </section>
    </div>
  );
}
