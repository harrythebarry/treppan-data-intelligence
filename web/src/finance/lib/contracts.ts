import { z } from "zod";

/** Schemas for docs/API.md. Unknown extra fields pass through; missing required ones fail loudly. */

const text = z.string();
const maybeText = z.string().nullable().optional();
const value = z.union([z.string(), z.number(), z.null()]);

// Page filters. Older saved results carry explicit nulls for cleared filters.
export const filtersSchema = z
  .record(z.string(), z.union([z.string(), z.array(z.string()), z.null()]))
  .transform(
    (values): Record<string, string | string[]> =>
      Object.fromEntries(
        Object.entries(values).filter(
          (entry): entry is [string, string | string[]] => entry[1] !== null,
        ),
      ),
  );
export type Filters = Record<string, string | string[]>;
export type PageFilters = Record<string, string>;

export const signoffSchema = z
  .object({
    state: text,
    label: text,
    reasons: z.array(text).default([]),
    owner: maybeText,
    reconciles_to: maybeText,
  })
  .passthrough();
export type Signoff = z.infer<typeof signoffSchema>;

export const columnSchema = z
  .object({
    label: text,
    unit: maybeText,
    numeric: z.boolean().default(false),
    format: maybeText,
    dimension: maybeText,
    measure_id: maybeText,
    semantic_role: maybeText,
    good: maybeText,
    signoff: signoffSchema.nullable().optional(),
    source_columns: z.array(text).default([]),
  })
  .passthrough();
export type ColumnMeta = z.infer<typeof columnSchema>;

export const executedQuerySchema = z
  .object({ sql: text, parameters: z.record(z.string(), z.unknown()).default({}) })
  .passthrough();

export const periodSchema = z
  .object({
    preset: maybeText,
    label: maybeText,
    date_from: maybeText,
    date_to: maybeText,
  })
  .passthrough();
export type Period = z.infer<typeof periodSchema>;

export const kpiRequestSchema = z
  .object({
    measures: z.array(text).default([]),
    group_by: z.array(text).default([]),
    filters: filtersSchema.default({}),
    period: maybeText,
    sort: maybeText,
    limit: z.number().nullable().optional(),
  })
  .passthrough();
export type KpiRequest = z.infer<typeof kpiRequestSchema>;

/**
 * An element the person may not see carries `closed` (the engine's word: `reason` and `label`); an open one has no
 * such key. Decide by the key, never by a null value (an open figure can be null too). The schemas below refuse an
 * element that contradicts itself: a closed one with a value, rows or a query id, or an open one with `closed`.
 */
export const closedSchema = z.object({ reason: text, label: text }).passthrough();
export type Closed = z.infer<typeof closedSchema>;
export const isClosed = (element: { closed?: Closed | undefined }): boolean => element.closed !== undefined;

const present = (v: unknown) => v !== null && v !== undefined;

export const datasetSchema = z
  .object({
    columns: z.array(text),
    rows: z.array(z.record(z.string(), z.unknown())),
    column_metadata: z.record(z.string(), columnSchema).default({}),
    query_id: maybeText,
    query_ids: z.array(text).default([]),
    route: maybeText,
    row_count: z.number().optional(),
    truncated: z.boolean().optional(),
    request: kpiRequestSchema.nullable().optional(),
    period: periodSchema.nullable().optional(),
    as_of: maybeText,
    /** The month end the balances were read at, when the period ends before the load date. */
    as_at: maybeText,
    executed_queries: z.array(executedQuerySchema).default([]),
    source_references: z.unknown().optional(),
    /** Set on the data of a closed chart or table, and on the rows of a figure whose rows are closed. */
    closed: z.boolean().optional(),
  })
  .passthrough();
export type Dataset = z.infer<typeof datasetSchema>;

// The contract lists dimensions as ids; the server sends {id, label}. Accept both.
const dimensionRefSchema = z
  .union([text, z.object({ id: text, label: text }).passthrough()])
  .transform((d) => (typeof d === "string" ? { id: d, label: d } : { id: d.id, label: d.label }));
export type DimensionRef = { id: string; label: string };

export const compareSchema = z
  .object({
    kind: text,
    label: text,
    value: value.optional(),
    delta: value.optional(),
    delta_pct: z.number().nullable().optional(),
    favourable: z.boolean().nullable().optional(),
  })
  .passthrough();
export type Compare = z.infer<typeof compareSchema>;

export const tileSchema = z
  .object({
    id: text,
    label: text,
    value,
    unit: maybeText,
    format: maybeText,
    kind: maybeText,
    good: maybeText,
    definition: maybeText,
    formula: maybeText,
    owner: maybeText,
    reconciles_to: maybeText,
    view_label: maybeText,
    grain: maybeText,
    source_system: maybeText,
    dimensions: z.array(dimensionRefSchema).default([]),
    drill_path: z.array(text).default([]),
    signoff: signoffSchema.nullable().optional(),
    query_id: maybeText,
    period: periodSchema.nullable().optional(),
    as_of: maybeText,
    /** Set when a balance was read at the period's month end rather than the load date. */
    as_at: maybeText,
    request: kpiRequestSchema.nullable().optional(),
    compare: compareSchema.nullable().optional(),
    not_filtered_by: z.array(text).default([]),
    spec: z.record(z.string(), z.unknown()).nullable().optional(),
    closed: closedSchema.optional(),
    /** Twelve monthly points behind the figure, for its sparkline; null without monthly history. */
    trend: z
      .array(z.object({ month: text, value: z.union([text, z.number(), z.null()]), complete: z.boolean().default(true) }))
      .nullable()
      .optional(),
  })
  .passthrough()
  .superRefine((t, ctx) => {
    if (!t.closed) return;
    for (const key of ["value", "compare", "trend", "query_id"] as const)
      if (present(t[key]))
        ctx.addIssue({ code: "custom", path: [key], message: `A closed tile must have no ${key}.` });
  });
export type Tile = z.infer<typeof tileSchema>;

/** What a click on a chart point can do: drill in place, or filter the page to the value. */
export const drillInfoSchema = z
  .object({
    dimension: text,
    label: text,
    time: z.boolean().default(false),
    filter: maybeText,
    series_filter: maybeText,
    suggested: maybeText,
    options: z.array(z.object({ id: text, label: text, time: z.boolean().default(false) }).passthrough()).default([]),
  })
  .passthrough();
export type DrillInfo = z.infer<typeof drillInfoSchema>;

export const chartMeasureSchema = z
  .object({ id: text, label: text, unit: maybeText, signoff: signoffSchema.nullable().optional() })
  .passthrough();

export const chartSchema = z
  .object({
    id: text,
    title: text,
    kind: text,
    x: maybeText,
    y: z.array(text).default([]),
    series: maybeText,
    line: z.array(text).nullable().default([]),
    unit: maybeText,
    note: maybeText,
    data: datasetSchema,
    measures: z.array(chartMeasureSchema).default([]),
    request: kpiRequestSchema.nullable().optional(),
    spec: z.record(z.string(), z.unknown()).nullable().optional(),
    period: periodSchema.nullable().optional(),
    not_filtered_by: z.array(text).default([]),
    drill: drillInfoSchema.nullable().optional(),
    time_grains: z.array(z.object({ id: text, label: text })).default([]),
    closed: closedSchema.optional(),
  })
  .passthrough()
  .superRefine((c, ctx) => {
    const issue = (path: string, message: string) => ctx.addIssue({ code: "custom", path: [path], message });
    if (!c.closed) {
      if (c.data.closed === true) issue("data", "An open chart must not have closed data.");
      return;
    }
    if (c.data.closed !== true) issue("data", "A closed chart's data must say it is closed.");
    if (c.data.rows.length) issue("data", "A closed chart must have no rows.");
    if (present(c.data.query_id) || c.data.query_ids.length) issue("data", "A closed chart must have no query id.");
    if (present(c.drill)) issue("drill", "A closed chart must have no drill.");
  });
export type Chart = z.infer<typeof chartSchema>;
export const chartDrillSchema = z.object({ chart: chartSchema });

export const sectionSchema = z
  .object({
    title: text,
    description: maybeText,
    tiles: z.array(tileSchema).default([]),
    charts: z.array(chartSchema).default([]),
  })
  .passthrough();
export type Section = z.infer<typeof sectionSchema>;

export const provenanceSchema = z
  .object({
    publication_id: maybeText,
    as_of: maybeText,
    load_label: maybeText,
    loaded_at: maybeText,
    sample: z.boolean().optional(),
    filters: filtersSchema.optional(),
    controls: z.object({ passed: z.number(), total: z.number() }).passthrough().nullable().optional(),
  })
  .passthrough();
export type Provenance = z.infer<typeof provenanceSchema>;

/** A page filter this dashboard offers, and how many of its figures it narrows. */
export const filterFieldSchema = z
  .object({
    id: text,
    key: text,
    label: text,
    scope: z.boolean().default(false),
    applies_to: z.number().default(0),
    of: z.number().default(0),
  })
  .passthrough();
export type FilterField = z.infer<typeof filterFieldSchema>;

export const dashboardControlsSchema = z
  .object({
    filters: z.array(filterFieldSchema).default([]),
    time: z
      .object({
        period: z.boolean().default(true),
        compare: z.boolean().default(false),
        default_period: maybeText,
        default_label: maybeText,
        fixed: z.array(text).default([]),
      })
      .passthrough()
      .default({ period: true, compare: false, fixed: [] }),
  })
  .passthrough();
export type DashboardControls = z.infer<typeof dashboardControlsSchema>;

export const ignoredFilterSchema = z
  .object({ key: text, label: text, value: z.union([text, z.array(text)]) })
  .passthrough();
export type IgnoredFilter = z.infer<typeof ignoredFilterSchema>;

export const renderedDashboardSchema = z
  .object({
    id: maybeText,
    title: text,
    description: maybeText,
    panels: z.array(text).default([]),
    filters: filtersSchema.default({}),
    period: periodSchema.nullable().optional(),
    sections: z.array(sectionSchema),
    provenance: provenanceSchema.nullable().optional(),
    controls: dashboardControlsSchema.nullable().optional(),
    ignored_filters: z.array(ignoredFilterSchema).default([]),
    spec: z.unknown().optional(),
  })
  .passthrough();
export type RenderedDashboard = z.infer<typeof renderedDashboardSchema>;

export const filterValuesSchema = z.object({
  dimensions: z.record(
    z.string(),
    z.object({ label: text, values: z.array(text), truncated: z.boolean().default(false) }).passthrough(),
  ),
});

export const templatesSchema = z.object({
  templates: z.array(
    z.object({ id: text, title: text, description: maybeText, order: z.number().default(0) }).passthrough(),
  ),
});

// ---------------------------------------------------------------- people, filters, status

export const personSchema = z
  .object({
    id: text,
    name: text,
    title: maybeText,
    department: maybeText,
    businesses: z.array(text).nullable().optional(),
    projects: z.array(text).nullable().optional(),
  })
  .passthrough();
export type Person = z.infer<typeof personSchema>;
export const meSchema = z.object({ person: personSchema, people: z.array(personSchema) });

export const filterOptionsSchema = z.object({
  businesses: z.array(text),
  entities: z.array(z.object({ value: text, label: text, business: maybeText }).passthrough()),
  projects: z.array(
    z
      .object({ value: text, label: text, business: maybeText, entity: maybeText, status: maybeText })
      .passthrough(),
  ),
  periods: z.array(z.object({ value: text, label: text, group: maybeText })),
  compare: z.array(z.object({ value: text, label: text })).default([]),
  loads: z
    .array(z.object({ publication_id: text, as_of: text, label: text, active: z.boolean() }).passthrough())
    .default([]),
});
export type FilterOptions = z.infer<typeof filterOptionsSchema>;

export const readySchema = z
  .object({
    status: text,
    chat_configured: z.boolean().optional(),
    azure_chat_configured: z.boolean().optional(),
    model_endpoint: maybeText,
  })
  .passthrough();

export const statusSchema = z
  .object({
    workspace_epoch: maybeText,
    publication_id: text,
    as_of: maybeText,
    label: maybeText,
    loaded_at: maybeText,
    sample: z.boolean().optional(),
    ai: z.object({ chat_configured: z.boolean().optional(), endpoint: maybeText.optional() }).passthrough().optional(),
  })
  .passthrough();

// ---------------------------------------------------------------- catalogue, drill, loads

export const measureSchema = z
  .object({
    id: text,
    label: text,
    definition: maybeText,
    formula: maybeText,
    kind: maybeText,
    unit: maybeText,
    format: maybeText,
    good: maybeText,
    owner: maybeText,
    reconciles_to: maybeText,
    view_label: maybeText,
    grain: maybeText,
    source_system: maybeText,
    dimensions: z.array(dimensionRefSchema).default([]),
    drill_path: z.array(text).default([]),
    signoff: signoffSchema.nullable().optional(),
  })
  .passthrough();
export type Measure = z.infer<typeof measureSchema>;

export const catalogSchema = z
  .object({
    measures: z.array(measureSchema),
    dimensions: z.array(z.object({ id: text, label: text }).passthrough()).default([]),
    periods: z.array(z.object({ value: text, label: text })).default([]),
  })
  .passthrough();

export const drillSchema = z
  .object({
    measure: measureSchema,
    value,
    total: datasetSchema,
    breakdown: datasetSchema.nullable(),
    breakdown_dimension: maybeText,
    rows: datasetSchema,
    row_total: z.number(),
    limit: z.number(),
    offset: z.number(),
    filters: filtersSchema.default({}),
    dimensions: z.array(dimensionRefSchema).default([]),
    drill_path: z.array(text).default([]),
    period: periodSchema.nullable().optional(),
    as_of: maybeText,
    /** The figure is open but the rows behind it are not. */
    rows_closed: z.boolean().optional(),
  })
  .passthrough()
  .superRefine((d, ctx) => {
    if (d.rows_closed) {
      if (d.row_total !== 0 || d.rows.rows.length)
        ctx.addIssue({ code: "custom", path: ["rows"], message: "Closed rows must be empty." });
    } else if (d.rows.closed === true)
      ctx.addIssue({ code: "custom", path: ["rows"], message: "Rows are closed but the drill does not say so." });
  });
export type Drill = z.infer<typeof drillSchema>;

export const loadsSchema = z.object({
  loads: z.array(
    z
      .object({
        publication_id: text,
        as_of: text,
        label: text,
        loaded_at: maybeText,
        active: z.boolean(),
        sample: z.boolean().optional(),
        rows: z.record(z.string(), z.number()).default({}),
        controls_passed: z.number().nullable().optional(),
        controls_total: z.number().nullable().optional(),
        watch_items: z.number().nullable().optional(),
      })
      .passthrough(),
  ),
});

export const controlsSchema = z
  .object({
    as_of: maybeText,
    passed: z.number(),
    total: z.number(),
    controls: z.array(
      z
        .object({
          control_id: text,
          label: text,
          source_report: maybeText,
          expected_aed: value,
          actual_aed: value,
          difference_aed: value,
          status: text,
          measures: z.array(text).default([]),
          /** The person has no access to the domains this check reads: pass or fail stays, the amounts do not. */
          closed: z.boolean().optional(),
        })
        .passthrough()
        .superRefine((c, ctx) => {
          if (!c.closed) return;
          for (const key of ["expected_aed", "actual_aed", "difference_aed"] as const)
            if (present(c[key])) ctx.addIssue({ code: "custom", path: [key], message: "A closed check must hide its amounts." });
        }),
    ),
  })
  .passthrough();

export const watchSchema = z
  .object({
    as_of: maybeText,
    open: z.number().default(0),
    items: z.array(
      z
        .object({
          id: z.union([z.number(), text]),
          kind: text,
          subject: text,
          detail: text,
          measures: z.array(text).default([]),
          status: text,
        })
        .passthrough(),
    ),
  })
  .passthrough();

// ---------------------------------------------------------------- pins, alerts, tasks, rooms

export const alertRuleSchema = z
  .object({ op: z.enum(["above", "below", "change_pct"]), threshold: z.number() })
  .passthrough();
export type AlertRule = z.infer<typeof alertRuleSchema>;

export const alertStateSchema = z
  .object({
    triggered: z.boolean(),
    op: text,
    threshold: z.number(),
    value: value.optional(),
    message: text,
  })
  .passthrough();

export const pinSchema = z
  .object({
    id: text,
    title: text,
    kind: z.enum(["tile", "chart"]),
    element: z.record(z.string(), z.unknown()),
    filters: filtersSchema.default({}),
    page: text,
    position: z.number(),
    alert: alertRuleSchema.nullable().optional(),
    rendered: z.unknown().nullable().optional(),
    alert_state: alertStateSchema.nullable().optional(),
    error: maybeText,
  })
  .passthrough();
export type Pin = z.infer<typeof pinSchema>;
export const pinsSchema = z.object({ pages: z.array(text), pins: z.array(pinSchema) }).passthrough();

export const taskSchema = z
  .object({
    id: text,
    title: text,
    note: maybeText,
    measure_id: text,
    measure_label: text,
    unit: maybeText,
    good: maybeText,
    request: z.record(z.string(), z.unknown()).nullable().optional(),
    baseline_value: value.optional(),
    baseline_as_of: maybeText,
    target_op: text,
    target_value: value.optional(),
    current_value: value.optional(),
    current_as_of: maybeText,
    target_met: z.boolean().nullable().optional(),
    progress: z.number().nullable().optional(),
    owner_id: text,
    owner_name: text,
    watchers: z.array(text).default([]),
    watcher_names: z.array(text).default([]),
    created_by: maybeText,
    created_by_name: maybeText,
    due_date: maybeText,
    work_status: text,
    state: text,
    state_label: text,
    closed_at: maybeText,
    cancel_reason: maybeText,
    room_id: maybeText,
    created_at: maybeText,
  })
  .passthrough();
export type Task = z.infer<typeof taskSchema>;

export const tasksSchema = z
  .object({ as_of: maybeText, states: z.record(z.string(), text).default({}), tasks: z.array(taskSchema) })
  .passthrough();

export const taskDetailSchema = taskSchema.extend({
  events: z
    .array(
      z
        .object({
          id: z.union([z.number(), text]),
          actor: maybeText,
          actor_name: maybeText,
          kind: maybeText,
          event: maybeText,
          detail: z.unknown().optional(),
          created_at: maybeText,
        })
        .passthrough(),
    )
    .default([]),
  history: z.array(z.object({ as_of: text, label: maybeText, value }).passthrough()).default([]),
});
export type TaskDetail = z.infer<typeof taskDetailSchema>;

export const alertsSchema = z
  .object({
    as_of: maybeText,
    alerts: z.array(
      z
        .object({
          pin_id: text,
          title: text,
          page: text,
          triggered: z.boolean(),
          message: text,
        })
        .passthrough(),
    ),
    tasks: z.array(taskSchema).default([]),
  })
  .passthrough();

// The server names people {person_code, person_name} here, unlike /me ({id, name}).
const suggestedPersonSchema = z
  .object({
    id: maybeText,
    person_code: maybeText,
    name: maybeText,
    person_name: maybeText,
    title: maybeText,
    department: maybeText,
  })
  .passthrough()
  .transform((p) => ({
    id: p.id ?? p.person_code ?? "",
    name: p.name ?? p.person_name ?? p.id ?? p.person_code ?? "",
    title: p.title ?? null,
    department: p.department ?? null,
  }));
export type SuggestedPerson = z.infer<typeof suggestedPersonSchema>;

export const taskSuggestionSchema = z
  .object({
    measure: z
      .object({ id: text, label: text, unit: maybeText, good: maybeText, definition: maybeText })
      .passthrough(),
    request: z.unknown().optional(),
    value,
    as_of: maybeText,
    target_op: z.enum(["gte", "lte"]),
    target_value: z.number().nullable(),
    department: maybeText,
    owner: suggestedPersonSchema.nullable(),
    watchers: z.array(suggestedPersonSchema).default([]),
    people: z.array(suggestedPersonSchema).default([]),
    reason: maybeText,
  })
  .passthrough();

export const evidenceSchema = z
  .object({
    title: text,
    summary: maybeText,
    query_id: maybeText,
    value: maybeText,
    unit: maybeText,
    drill: z.record(z.string(), z.unknown()).nullable().optional(),
    message_id: maybeText,
  })
  .passthrough();
export type Evidence = z.infer<typeof evidenceSchema>;

export const roomMessageSchema = z
  .object({
    id: z.union([z.number(), text]),
    author_id: text,
    author_name: text,
    kind: text,
    body: text,
    evidence: evidenceSchema.nullable().optional(),
    anchor: z.object({ x: z.unknown(), series: z.unknown().optional() }).passthrough().nullable().optional(),
    pin_number: z.number().nullable().optional(),
    task_id: maybeText,
    created_at: maybeText,
  })
  .passthrough();
export type RoomMessage = z.infer<typeof roomMessageSchema>;

export const roomsSchema = z.object({
  rooms: z.array(
    z
      .object({
        id: text,
        title: text,
        created_by_name: maybeText,
        created_at: maybeText,
        messages: z.number().default(0),
        last_message_at: maybeText,
        members: z.array(text).nullable().default([]),
        member_names: z.array(text).default([]),
      })
      .passthrough(),
  ),
});

export const roomSchema = z
  .object({
    id: text,
    title: text,
    kind: z.enum(["tile", "chart"]),
    element: z.record(z.string(), z.unknown()),
    filters: filtersSchema.default({}),
    rendered: z.unknown().nullable().optional(),
    error: maybeText,
    load: z
      .object({
        publication_id: text,
        as_of: text,
        label: maybeText,
        is_latest: z.boolean(),
        latest_as_of: maybeText,
      })
      .passthrough(),
    members: z.array(z.object({ id: text, name: text, title: maybeText }).passthrough()),
    messages: z.array(roomMessageSchema),
    tasks: z.array(taskSchema).default([]),
    side_conversation_id: maybeText,
    created_by_name: maybeText,
  })
  .passthrough();
export type Room = z.infer<typeof roomSchema>;

// ---------------------------------------------------------------- jobs, results

export const narrativeSchema = z.object({
  headline: text,
  paragraphs: z.array(text).default([]),
  observations: z.array(text).default([]),
  suggested_questions: z.array(text).default([]),
  caveats: z.array(text).default([]),
});
export type Narrative = z.infer<typeof narrativeSchema>;

export const resultSchema = z
  .object({
    status: text,
    type: maybeText,
    title: maybeText,
    route: maybeText,
    route_label: maybeText,
    signoff: signoffSchema.nullable().optional(),
    clarification: maybeText,
    options: z.array(text).default([]),
    choices: z
      .array(
        z.object({
          label: text,
          reply: text,
          filters: z.record(z.string(), z.string()).default({}),
        }),
      )
      .default([]),
    narrative: narrativeSchema.nullable().optional(),
    cards: z.array(tileSchema).default([]),
    charts: z.array(chartSchema).default([]),
    datasets: z.array(datasetSchema).default([]),
    requests: z.array(z.unknown()).default([]),
    provenance: provenanceSchema.nullable().optional(),
    attention: z
      .object({
        alerts: z.array(z.record(z.string(), z.unknown())).default([]),
        tasks: z.array(z.record(z.string(), z.unknown())).default([]),
      })
      .passthrough()
      .nullable()
      .optional(),
    notes: z.array(text).default([]),
    dashboard_id: maybeText,
    rendered: renderedDashboardSchema.nullable().optional(),
    report_id: maybeText,
    download_url: maybeText,
    export_id: maybeText,
    evidence: z.unknown().optional(),
  })
  .passthrough();
export type AnalysisResult = z.infer<typeof resultSchema>;

export const acceptedSchema = z
  .object({
    job_id: text,
    kind: text,
    status: text,
    resources: z.record(z.string(), z.union([text, z.null()])).default({}),
  })
  .passthrough();
export type Accepted = z.infer<typeof acceptedSchema>;

export const jobSchema = z
  .object({
    id: text,
    kind: text,
    attempts: z.number().optional(),
    status: z.enum(["queued", "running", "retrying", "succeeded", "failed", "needs_clarification"]),
    result: resultSchema.nullable(),
    error: z.object({ code: text, message: text }).passthrough().nullable(),
    publication_id: maybeText,
    /** The result is no longer covered by the person's access. */
    hidden: z.string().optional(),
  })
  .passthrough()
  .superRefine((j, ctx) => {
    if (j.hidden && j.result !== null)
      ctx.addIssue({ code: "custom", path: ["result"], message: "A hidden job must have no result." });
  });
export type Job = z.infer<typeof jobSchema>;

export const messageSchema = z
  .object({
    id: text,
    question: text,
    response: resultSchema.nullable(),
    created_at: text,
    job_id: z.string().nullable(),
    status: z.string().nullable(),
    error: z.unknown().nullable(),
    /** The answer was worked out with access the reader no longer holds: the question stays, the answer is hidden. */
    hidden: z.string().optional(),
  })
  .passthrough();
export const conversationSchema = z
  .object({ id: text, title: text, assistant_type: text, messages: z.array(messageSchema) })
  .passthrough();
export const conversationsSchema = z.object({
  conversations: z.array(
    z.object({ id: text, title: text, assistant_type: text, created_at: text }).passthrough(),
  ),
});

export const briefSchema = z
  .object({ id: text, day: text, revision: z.number(), created_at: text, content: resultSchema })
  .passthrough();
export type Brief = z.infer<typeof briefSchema>;

// Reports (studio mechanics unchanged)
export const reportTemplatesSchema = z
  .object({
    templates: z.array(z.object({ id: text, name: text, description: maybeText }).passthrough()),
  })
  .passthrough();
export const revisionSchema = z
  .object({
    id: text,
    revision: z.number(),
    question: text,
    created_at: text,
    /** Null when the revision was worked out with access the reader no longer holds (`hidden` says so). */
    spec: resultSchema.nullable(),
    hidden: z.string().optional(),
    publication_id: maybeText,
  })
  .passthrough()
  .superRefine((r, ctx) => {
    if (r.hidden && r.spec !== null) ctx.addIssue({ code: "custom", path: ["spec"], message: "A hidden revision must have no result." });
    if (!r.hidden && r.spec === null) ctx.addIssue({ code: "custom", path: ["spec"], message: "A revision without a result must say it is hidden." });
  });
export const revisionsSchema = z.object({
  revisions: z.array(
    z
      .object({
        id: text,
        revision: z.number(),
        question: text,
        created_at: text,
        title: maybeText,
      })
      .passthrough(),
  ),
});
export const reportSchema = z
  .object({
    id: text,
    title: text,
    turns: z
      .array(
        z
          .object({
            job_id: text,
            question: text,
            status: text,
            result: resultSchema.nullable(),
            error: z.unknown(),
            created_at: text,
          })
          .passthrough(),
      )
      .default([]),
    latest_revision: revisionSchema.nullable(),
    latest_job: z.object({ id: text, status: text, error: z.unknown() }).passthrough().nullable(),
  })
  .passthrough();
export const reportsSchema = z.object({
  reports: z.array(
    z.object({ id: text, title: text, created_at: text, revision: z.number().nullable() }).passthrough(),
  ),
});

// Dashboards built from a prompt
/** What a dashboard can start from: standard views, the finance template library, saved templates. */
export const libraryTemplateSchema = z
  .object({
    id: text,
    title: text,
    description: maybeText,
    category: text,
    category_label: text,
    audience: z.array(text).default([]),
    tags: z.array(text).default([]),
    source: z.enum(["standard", "library"]),
    tiles: z.number(),
    charts: z.number(),
  })
  .passthrough();
export type LibraryTemplate = z.infer<typeof libraryTemplateSchema>;
export const librarySchema = z.object({
  categories: z.array(z.object({ id: text, label: text, count: z.number() })),
  templates: z.array(libraryTemplateSchema),
  saved: z.array(
    z
      .object({
        id: text,
        title: text,
        instruction: maybeText,
        owner_name: maybeText,
        mine: z.boolean(),
        created_at: maybeText,
        updated_at: maybeText,
        tiles: z.number(),
        charts: z.number(),
      })
      .passthrough(),
  ),
});

export const dashboardListSchema = z.object({
  dashboards: z.array(
    z
      .object({
        id: text,
        title: text,
        template_id: maybeText,
        saved: z.boolean().default(false),
        is_template: z.boolean().default(false),
        revision: z.number().nullable().optional(),
        created_at: maybeText,
        updated_at: maybeText,
        owner_name: maybeText,
        mine: z.boolean().optional(),
      })
      .passthrough(),
  ),
});
export const dashboardRevisionSchema = z
  .object({
    id: text,
    revision: z.number(),
    instruction: maybeText,
    created_at: maybeText,
    notes: z.array(text).default([]),
  })
  .passthrough();
export const dashboardSchema = z
  .object({
    id: text,
    title: text,
    template_id: maybeText,
    saved: z.boolean().default(false),
    is_template: z.boolean().default(false),
    owner_name: maybeText,
    mine: z.boolean().optional(),
    turns: z
      .array(
        z
          .object({
            job_id: text,
            instruction: text,
            status: text,
            result: resultSchema.nullable().optional(),
            error: z.unknown().optional(),
            created_at: maybeText,
          })
          .passthrough(),
      )
      .default([]),
    latest_revision: dashboardRevisionSchema.nullable().optional(),
    latest_job: z.object({ id: text, status: text }).passthrough().nullable().optional(),
  })
  .passthrough();
export const dashboardRevisionsSchema = z.object({ revisions: z.array(dashboardRevisionSchema) });
export const dashboardRenderSchema = z
  .object({
    dashboard: renderedDashboardSchema,
    revision: dashboardRevisionSchema.partial({ created_at: true }).nullable().optional(),
  })
  .passthrough();

export const querySchema = z
  .object({
    id: maybeText,
    sql_query: maybeText,
    sql: maybeText,
    parameters: z.record(z.string(), z.unknown()).nullable().optional(),
    result: datasetSchema.nullable().optional(),
  })
  .passthrough();

export const exportsSchema = z.object({
  exports: z.array(
    z
      .object({
        id: text,
        title: text,
        kind: text,
        created_at: text,
        revision: z.number().nullable().optional(),
        format: maybeText,
      })
      .passthrough(),
  ),
});

// ---------------------------------------------------------------- data integration portal

export const connectorFieldSchema = z
  .object({
    name: text,
    label: text,
    kind: text,
    required: z.boolean(),
    secret: z.boolean(),
    placeholder: maybeText,
    help: maybeText,
    options: z.array(text).optional(),
    default: z.union([z.string(), z.number()]).nullable().optional(),
  })
  .passthrough();
export type ConnectorField = z.infer<typeof connectorFieldSchema>;
export const connectorSchema = z
  .object({
    id: text,
    name: text,
    vendor: text,
    group: text,
    transport: text,
    syncs: z.boolean(),
    statements: z.boolean().optional(),
    description: text,
    fields: z.array(connectorFieldSchema),
    suggested: z.record(z.string(), z.string()).default({}),
  })
  .passthrough();
export type Connector = z.infer<typeof connectorSchema>;
export const contractDatasetSchema = z.object({ name: text, label: text, table: text, columns: z.array(text) });
export type ContractDataset = z.infer<typeof contractDatasetSchema>;
export const connectorCatalogueSchema = z.object({
  connectors: z.array(connectorSchema),
  groups: z.array(text),
  contract: z.array(contractDatasetSchema),
  secrets_ready: z.boolean(),
});
export const connectionRunSchema = z
  .object({
    id: text,
    kind: text,
    trigger: text,
    status: text,
    summary: maybeText,
    detail: z.record(z.string(), z.unknown()).default({}),
    batch_ids: z.array(text).default([]),
    started_by: text,
    started_at: text,
    finished_at: maybeText,
  })
  .passthrough();
export type ConnectionRun = z.infer<typeof connectionRunSchema>;
export const mappingSchema = z.object({
  dataset: text,
  source: z.string().nullable().default(""),
  columns: z.record(z.string(), z.string()).default({}),
});
export type Mapping = z.infer<typeof mappingSchema>;
export const connectionSchema = z
  .object({
    id: text,
    name: text,
    connector: text,
    connector_name: maybeText,
    vendor: maybeText,
    group: maybeText,
    syncs: z.boolean(),
    settings: z.record(z.string(), z.unknown()).default({}),
    secret_fields: z.array(text).default([]),
    datasets: z.array(mappingSchema).default([]),
    schedule: text,
    schedule_time: text,
    enabled: z.boolean(),
    status: text,
    status_detail: maybeText,
    last_tested_at: maybeText,
    last_run_at: maybeText,
    next_run_at: maybeText,
    created_by: text,
    last_run: z
      .object({ kind: text, status: text, summary: maybeText, started_at: text })
      .passthrough()
      .nullable()
      .optional(),
    runs: z.array(connectionRunSchema).optional(),
  })
  .passthrough();
export type Connection = z.infer<typeof connectionSchema>;
export const connectionListSchema = z.object({
  connections: z.array(connectionSchema),
  summary: z.object({ total: z.number(), healthy: z.number(), attention: z.number(), untested: z.number(), next_run_at: maybeText }),
});
export const connectionTestSchema = z.object({
  status: text,
  summary: text,
  detail: z.record(z.string(), z.unknown()).default({}),
  run_id: text,
});
