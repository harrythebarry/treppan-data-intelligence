# API contract

Base path `/api/v1`. JSON in and out. Decimals arrive as strings; never do arithmetic on them in the browser.

Errors: `{"error": {"code": "...", "message": "..."}, "request_id": "..."}`.

## Who is asking

Local personas stand in for sign-on. Send the persona id in the `X-Syncra-Persona` header, or in the `syncra_persona` cookie (the cookie also reaches `EventSource`). No header means `cfo`. An unknown id returns 400 `unknown_persona`. Access by business and project is enforced in the database views for every endpoint below.

| Endpoint | Returns |
|---|---|
| `GET /me` | `{person: {id, name, title, department, businesses, projects}, people: [...]}`. `businesses: null` means all |

## Page filters

Every finance endpoint takes the same page filters, as query parameters on GET and as a `filters` object on POST:

- `business` (name), `entity` (code), `project` (code).
- `period`: a preset relative to the load (`this_month`, `last_month`, `this_quarter`, `last_quarter`, `year_to_date`, `last_12_months`, `all`), or a calendar year, quarter or month: `2026`, `2026-Q3`, `2026-10`. A calendar period that has started ends on the load's as-of date ("November 2026 to date"). Or `date_from` and `date_to` instead of a period.
- `compare`: what a flow tile compares with. Left out, the period before: a calendar step back for a month, quarter or year (October against September, this quarter so far against the same weeks of the last one, the year to date against the same dates last year), else the equal number of days before. `previous_year`: the same dates a year earlier. `previous_load`: the same period on the previous load. A cash balance read at a month end (see `as_at`) compares with the balance at the end of the period before, or a year earlier with `previous_year`; other balances compare with the previous load.
- `where.<dimension>`: any other dimension, such as `where.customer_segment=Investor` or `where.ageing_bucket=Over 90 days`. It narrows every figure whose view carries the dimension; a figure's own filter on the same dimension wins. Time dimensions are refused (422): choose a period instead. Up to 20 values in a POST body.

A project filter does not narrow a view held by legal entity (VAT returns, period close): those figures show the whole entity and say "not filtered by project". Access to projects still applies.

`GET /filters` returns `{businesses: [name], entities: [{value, label, business}], projects: [{value, label, business, entity, status}], periods: [{value, label, group}], compare: [{value, label}], loads: [{publication_id, as_of, label, active}]}`. `periods` lists the presets (`group` "Relative to the load"), then every year, quarter and month from the first month with data to the load date, latest first (`group` "Years", "Quarters", "Months").

`GET /filters/values?dimension=<id>&dimension=<id>&business=&entity=&project=` returns `{dimensions: {<id>: {label, values: [text], truncated}}}`: the values each dimension filter offers, from every view that carries it, within the caller's access and the scope filters given. Declared orders (ageing buckets) are kept; otherwise alphabetical; at most 200.

## KPI request

The unit of everything drawn. The server compiles it to SQL.

```json
{"measures": ["AR_OPEN"], "group_by": ["project"], "filters": {"ageing_bucket": ["61-90 days", "Over 90 days"]},
 "period": "year_to_date", "sort": "value_desc", "limit": 10}
```

`filters` keys are dimension ids; values are display values (a project name, not its code). `period` overrides the page period. `GET /catalog` lists measures (with `definition`, `formula`, `kind`, `unit`, `good`, `owner`, `reconciles_to`, `dimensions` as `[{id, label}]`, `drill_path` as a list of dimension ids, `signoff`), dimensions and periods.

`signoff` is `{state, label, reasons, owner, reconciles_to}` with `state` one of `certified`, `reconciled`, `draft`, `projection`, `under_review`.

## Dataset

Returned wherever rows are returned:

```json
{"columns": ["project", "ar_open"], "rows": [{"project": "Lake Central", "ar_open": "7204551.10"}],
 "column_metadata": {"ar_open": {"label": "Receivables outstanding", "unit": "AED", "numeric": true,
   "quantity": true, "format": "money", "grain": "aggregate", "semantic_role": "measure",
   "measure_id": "AR_OPEN", "good": "down", "signoff": {...}, "source_columns": ["v_receivables.open_aed"]}},
 "query_id": "uuid", "query_ids": ["uuid"], "route": "composed", "row_count": 7, "truncated": false,
 "request": {...}, "period": {"preset": "year_to_date", "label": "Year to date", "date_from": "2026-01-01", "date_to": "2026-11-17"},
 "not_filtered_by": [], "as_of": "2026-11-17",
 "source_references": {"load": {"id", "as_of", "label", "loaded_at"}, "files": {...}, "views": [...], "columns": [...], "sample": true}}
```

`format` is `money`, `percent`, `number`, `date` or `text`. Measure columns are named by the lower-cased measure id. `not_filtered_by` lists the labels of page filters that do not narrow these measures (a customer segment on collections, a project on VAT).

Rows come in time order when a time dimension is grouped and no `sort` is given; dimensions with a declared order (ageing buckets, statement lines) keep it within the first dimension. `truncated` is true when the request's `limit` (500 when grouped and none is given) or the 1,000-row cap cut rows off. A month-end balance (`CASH_CLOSING`) must be grouped by `month` or filtered to one month; otherwise 422 `invalid_request`.

## Finance views

| Endpoint | Returns |
|---|---|
| `GET /dashboards/templates` | `{templates: [{id, title, description, order}]}`: the nine standard views |
| `GET /dashboards/standard/{template_id}?<page filters>` | A rendered dashboard: a standard view or a library template |
| `POST /elements/render` `{kind: "tile"\|"chart", element, filters}` | One rendered tile or chart. A period or dates in `filters` apply over the element's own period, as on a dashboard |
| `POST /charts/drill` `{chart, value, series_value?, to, filters}` | `{chart: Chart}`: the chart one level down |
| `POST /metrics/query` `{request, filters}` | A dataset |

**Rendered dashboard**

```json
{"id": "receivables", "title": "...", "description": "...", "panels": ["controls", "watch"],
 "filters": {...}, "period": {"preset": "year_to_date", "label": "Year to date", "date_from": "...", "date_to": "...", "chosen": false},
 "controls": {"filters": [{"id": "customer_segment", "key": "where.customer_segment", "label": "Customer segment",
                           "scope": false, "applies_to": 7, "of": 11}],
              "time": {"period": true, "compare": true, "default_period": "year_to_date",
                       "default_label": "Year to date", "fixed": []}},
 "ignored_filters": [{"key": "project", "label": "Project", "value": "TRT"}],
 "sections": [{"title": "...", "description": null, "tiles": [Tile], "charts": [Chart]}],
 "provenance": {"publication_id", "as_of", "load_label", "sample": true, "controls": {"passed", "total"}, ...},
 "spec": {...the dashboard specification...}}
```

- `filters` are the filters the dashboard was drawn with, its default period included. Pass them as the page filters of Source, pins and tasks from this page, so they show the same figures.
- `period.chosen` is true when the page chose the period or dates. Then the period applies to every figure. Otherwise a figure with its own period (a twelve-month trend) keeps it. A forward-looking period (`next_13_weeks`) always stays; `controls.time.fixed` lists those.
- `controls.filters` are the page filters this dashboard offers, in order. A standard view lists them in its template (`filters:`); a dashboard built from a prompt may name them, or they are chosen from its figures: business, entity and project where they apply, then up to four filterable dimensions that at least half the figures carry. `key` is the page filter key. `applies_to` of `of` counts the figures whose measures all carry the dimension. `controls.time.period` is false when every figure is a balance with no month-end history, so the period moves nothing. `controls.time.compare` is true when a tile is a flow or a cash balance.
- `ignored_filters` are page filters that narrow none of this dashboard's figures, such as a project on VAT. They are set aside and named, never applied. A filter that some figures carry applies to those figures, even if `controls.filters` does not list it, as after a drill.

**Tile**: `{id (measure id), label, value, unit, format, kind, good ("up"|"down"|"none"), definition, formula, owner, reconciles_to, view_label, grain, dimensions: [{id, label}], drill_path: [dimension id], signoff, query_id, period: {preset, label, date_from, date_to}, as_of, as_at, not_filtered_by: [label], request: {measures: [id], filters, period}, spec, compare}`. `compare` is null or `{kind: "prior_period"|"prior_year"|"prior_load", label, value, delta, delta_pct, favourable}`. `label` names the range compared with ("Sep 2026", "Q2 2026", "1 Jan – 17 Nov 2025", "load of 10 Nov"). `value` and `delta` are decimal strings; `delta_pct` is a number rounded to one decimal. `value` may be null (no rows). `request.period` and `spec.period` are the period the tile was drawn with: null once the page chose one. `trend` is null, or the twelve monthly points behind the figure for its sparkline, `[{month, value, complete}]`. A flow gives the flow by month up to the month its period ends in; a cash balance gives month-end cash. `as_at` is the month end a cash balance was read at when the period ends on one before the load date (Q3: `2026-09-30`, and `as_of` is the same date); otherwise null, and a balance is as of the load date. `complete` is false for a month the period ends inside, such as November to the 17th. Figures with no monthly history (receivables outstanding, for example) have none.

**Chart**: `{id, title, kind, x, y: [column], series, line: [column], unit, note, data: Dataset, period, not_filtered_by, measures: [{id, label, unit, signoff}], request, drill, time_grains, spec}`. `kind` is `bar` (horizontal ranking), `column` (vertical), `stacked_bar`, `line`, `area`, `donut`, `pie`, `treemap`, `waterfall`, `combo`, `table`, `heatmap`.

- `drill` is null for a chart with no dimension, else `{dimension, label, time, filter, series_filter, suggested, options: [{id, label, time}]}`.
  - `options` are the dimensions every measure of the chart can be broken down by, other than those it is drawn or filtered by.
  - `suggested` is one level down: the next level of the organisation hierarchy (business, entity, project) or the calendar one (quarter, month), else the next dimension of the measure's drill path.
  - `filter` says how a clicked value narrows the page: a scope key, `period` for a time dimension, or `where.<dimension>`. Entity and project charts show names; look the code up in `GET /filters`.
- `POST /charts/drill` takes a chart's `spec`, the clicked `value` (and `series_value` for a segment of a stacked bar, which becomes a filter too) and `to`, one of `drill.options`.
  - The value becomes a filter, and the chart is drawn by `to`.
  - Its form changes where the old one cannot show the new cut: a waterfall or heatmap becomes a bar or column, a line becomes a bar for a non-time dimension, and a bar becomes a column for a time one. Anything else that cannot be drawn becomes a table.
  - Pass the result's `spec` back to drill again; keep the earlier specifications to step back up. A dimension not in `drill.options`, or an empty value, is 422.
- `time_grains` is `[{id, label}]` for a chart drawn by `month` or `quarter` when it can be drawn by both. Draw the other grain by replacing the first `group_by` of `spec` and posting it to `/elements/render`. A month-end balance has none.
- `period` is `{preset, label, date_from, date_to}`, the period this chart was drawn over.

- `stacked_bar` with `series`: rows are long format (`x`, `series`, one measure); pivot by `series` for display. Without `series`: one stack segment per column in `y`.
- `combo`: columns in `line` are drawn as lines on a second axis, the rest as bars.
- `waterfall`: rows carry `bridge_role` of `opening`, `movement` or `closing`; draw openings and closings as totals and movements as steps. Every amount, opening and closing included, is a decimal string. In two cases there are no `opening` or `closing` rows, only movements, and `note` says why:
  - Under a project scope (a project filter, or a persona limited to projects). A project's cash moves through group accounts, so it has no balance of its own.
  - Under a filter that bank balances do not carry, such as `where.cash_flow_category`.
- `spec` is the chart specification; pass it back as `element` to pin it, open a room on it or re-render it.

## Source and drill

`POST /drill` `{measure, filters, page_filters, period, breakdown, limit, offset}` returns:

```json
{"measure": {...as in the catalogue, with signoff...}, "value": "30260990.92", "total": Dataset,
 "breakdown": Dataset | null, "breakdown_dimension": "project", "rows": Dataset, "row_total": 341,
 "limit": 50, "offset": 0, "filters": {...}, "dimensions": [{id, label}], "drill_path": ["business", "project", "customer"],
 "period": {...}, "as_of": "2026-11-17"}
```

To step down: add the clicked value to `filters` under the breakdown dimension and ask for the next dimension in `drill_path` (or any of `dimensions`). `rows` are the transactions, paged. `total.executed_queries` holds the SQL that produced the figure.

`POST /drill/export` with the same body returns the transactions as `text/csv`.

`GET /queries/{query_id}` returns `{sql_query, parameters, result: Dataset, publication_id}`: the saved SQL, its parameters and its result.

## Loads, controls, Watch

| Endpoint | Returns |
|---|---|
| `GET /loads` | `{loads: [{publication_id, as_of, label, loaded_at, active, sample, rows, controls_passed, controls_total, watch_items}]}` |
| `POST /loads/{publication_id}/activate` with body `{}` | Makes that load current and re-checks every task. Stands in for the next scheduled load. Like every POST, it needs a JSON body; without one it returns 411 |
| `GET /controls` | `{as_of, passed, total, controls: [{control_id, label, source_report, expected_aed, actual_aed, difference_aed, status, measures}]}`; amounts are decimal strings |
| `GET /watch` | `{as_of, open, items: [{id, kind, subject, detail, measures, status}]}` |
| `POST /watch/{id}/explain` | Marks an item explained; its KPIs leave review |
| `GET /data/status`, `GET /health/ready` | Publication, as-of date, `sample`, model endpoint and whether a model is configured (`chat_configured`); `/health/ready` also names the embedding endpoint (`embedding_endpoint`) |

## My dashboard

| Endpoint | Body | Returns |
|---|---|---|
| `GET /pins?page=` | | `{pages: [name], pins: [{id, title, kind, element, filters, page, position, alert, rendered: Tile\|Chart\|null, alert_state, error}]}` |
| `POST /pins` | `{title, kind, element, filters, page?, source?, alert?}` | `{id}` |
| `PATCH /pins/{id}` | `{title?, page?, position?, alert?, clear_alert?}` | `{id}` |
| `DELETE /pins/{id}` | | 204 |
| `GET /alerts` | | `{as_of, alerts: [{pin_id, title, page, triggered, op, threshold, value, message}], tasks: [Task]}` |

`alert` is `{op: "above"|"below"|"change_pct", threshold}` and applies to tile pins; `POST /pins` and `PATCH /pins/{id}` refuse an alert on a chart pin with 422 `invalid_request`. `change_pct` compares with the previous load.

## Tasks

| Endpoint | Body | Returns |
|---|---|---|
| `POST /tasks/suggest` | `{measure, filters, page_filters, period}` | `{measure, request, value, as_of, target_op, target_value, department, owner, watchers, people, reason}`. `owner` is null when nobody in the KPI's owning department covers the business and project; `reason` then asks for one to be chosen. `owner`, each of `watchers` and each of `people` are `{person_code, person_name, title, department, businesses, projects}`; use `person_code` as `owner_id` and in `watchers` |
| `POST /tasks` | `{title, note?, measure, filters, page_filters, period?, target_op: "gte"\|"lte", target_value, owner_id, watchers, due_date?, source?, room_id?}` | `{id}`; 404 when `room_id` is a room the caller is not a member of |
| `GET /tasks` | | `{as_of, states: {id: label}, tasks: [Task]}` |
| `GET /tasks/{id}` | | Task with `events` and `history: [{as_of, label, value}]` |
| `PATCH /tasks/{id}` | `{work_status?: "open"\|"in_progress"\|"done"\|"cancelled", owner_id?, watchers?, due_date?, note?, cancel_reason?}` | `{id}` |

**Task**: `{id, title, note, measure_id, measure_label, unit, good, request, baseline_value, baseline_as_of, target_op, target_value, current_value, current_as_of, target_met, progress (0..1), owner_id, owner_name, watchers, watcher_names, created_by, created_by_name, due_date, work_status, state, state_label, closed_at, cancel_reason, source, room_id, created_at}`. `baseline_value`, `target_value` and `current_value` are decimal strings. `request` is `{measure, filters, page_filters, date_from, date_to, scope}`: the period fixed to dates and `scope`, the access of the person who raised it, so every viewer and every later load reads the same figure.

`state` is `open`, `in_progress`, `awaiting_figure`, `figure_moved`, `closed` or `cancelled`. A task cannot be closed by hand: `done` with the target not met is `awaiting_figure`; it becomes `closed` when a load later than the one it was raised on meets the target. A target already met on that load does not count: the task is neither `figure_moved` nor closable until a later load meets it. Cancelling needs `cancel_reason`.

## Lenses and findings

Data lenses watch every load; see docs/DATA_LENSES.md. A finding is visible when its slice sits inside the person's businesses and projects (project codes in access lists match project names in slices); a group-level or entity-only finding needs access to everything. A hidden finding is a 404.

| Endpoint | Body | Returns |
|---|---|---|
| `GET /lenses` | | `{as_of, lenses: [{id, title, objective, polarity, owner, materiality_aed, budget, layers, checks: [{id, title, detector}], run: {status, historical, trust, stats, finished_at} \| null, pending, open: {high, watch, info}, acknowledged}]}`; `run` is the lens's run on the current load |
| `GET /lenses/{id}` | | `{lens, runs}`: the definition and the last 10 runs |
| `POST /lenses/{id}/run` | `{}` | 202 job of kind `lens_run`; 403 unless the person sees every business |
| `GET /findings?lens=&status=&polarity=&severity=&business=&project=&surfaced=&limit=` | | `{as_of, findings: [Finding], total}`, open first, then by score. `status` is `active` (open or acknowledged, the default), `open`, `acknowledged`, `dismissed`, `resolved` or `all`; `surfaced=true` keeps the findings the lenses put forward on the current load |
| `GET /findings/{id}` | | Finding with `evidence` (`figures`, `explanation` as a breakdown or decomposition, drill `rows`, `context.parent` or `context.spread`, `threshold`), `events`, `history: [{as_of, historical, value, impact_aed, fired, kept, severity, reason}]` and `tasks` |
| `POST /findings/{id}/acknowledge` | `{}` | Finding; 409 unless open |
| `POST /findings/{id}/dismiss` | `{reason: "expected"\|"seasonal"\|"known_event"\|"definition_issue"\|"not_material"\|"other", note?}` | Finding; it stays dismissed until its impact passes 1.5 times its impact at dismissal |
| `POST /findings/{id}/task` | `{owner_id, title?, note?, due_date?}` | 201 `{task_id, finding_id}`; 422 when the finding has no single figure to move (a derived figure, a change or a restatement) |

**Finding**: `{id, fingerprint, lens_id, lens_title, check_id, check_title, polarity: "risk"|"opportunity"|"trust", severity: "high"|"watch"|"info", status, escalated, slice, window_key, window_label, measures, impact_aed, value, previous, unit ("AED", "%", "x"), headline, narrative, trust, owner, score, seen_count, dismissed_reason, dismissed_note, surfaced_publication_id, first/last/resolved_publication_id, created_at, updated_at}`. `headline` is written by code; `narrative` is the model's write-up under the digits rule, or null.

## Rooms

| Endpoint | Body | Returns |
|---|---|---|
| `GET /rooms` | | `{rooms: [{id, title, created_by_name, created_at, messages, last_message_at, members, member_names}]}` |
| `POST /rooms` | `{title, kind, element, filters, members: [persona id]}` | `{id}` |
| `GET /rooms/{id}?load=opened\|latest` | | `{id, title, kind, element, filters, rendered, error, load: {publication_id, as_of, label, is_latest, latest_as_of}, members: [{id, name, title}], messages: [Message], tasks: [Task], side_conversation_id}` |
| `GET /rooms/{id}/messages?after=<id>` | | `{messages: [Message]}`; poll every few seconds |
| `POST /rooms/{id}/messages` | `{kind: "comment"\|"evidence"\|"decision", body, evidence?, anchor?, task_id?}` | `{id, pin_number, kind}` |
| `POST /rooms/{id}/members` | `{members}` | `{id}` |
| `POST /rooms/{id}/side-conversation` | | `{conversation_id, filters}`: this person's private Ask conversation for the room |

**Message**: `{id, author_id, author_name, kind, body, evidence, anchor, pin_number, task_id, created_at}`. `evidence` is `{title, summary, query_id?, value?, unit?, drill?, message_id?}`. A message with evidence gets the next `pin_number`; `anchor` (`{x, series?}`) places that pin on the shared chart. A decision is refused with 422 `evidence_required` until the room holds evidence.

## Jobs

Anything that calls a model returns **202** `{job_id, kind, status, status_url, events_url, resources}`. `resources` carries whichever of `conversation_id`, `message_id`, `report_id`, `dashboard_id`, `export_id` the job created or uses. Poll `GET /jobs/{id}` until `succeeded`, `needs_clarification` or `failed`; `GET /jobs/{id}/events` is the SSE stream (`progress`, `answer`, `done`). `POST /jobs/{id}/retry` retries a failed job; it is refused with 409 `later_turn_exists` when a later turn of the same conversation, report or dashboard exists. Send `Idempotency-Key` to make a submission safe to repeat. Without a model configured these endpoints return 503 `model_unavailable`. A job belongs to the person who submitted it and runs with their access.

Job kinds: `chat`, `report`, `report_revision`, `dashboard`, `dashboard_revision`, `brief`, `insight`, `export`. Progress stages include `routing`, `retrieving_context`, `planning_query`, `executing_query`, `repairing_query`, `explaining_results`, `reading_template`, `drafting_dashboard`, `repairing_dashboard`, `rendering_dashboard`, `collecting_figures`, `writing_brief`, `collecting_evidence`, `rendering_pdf`, `rendering_xlsx`.

## Ask

`POST /conversations` `{assistant_type: "analytics"|"reports"|"dashboards", title}`; `POST /conversations/{id}/messages` `{question, filters}` returns a job. `GET /conversations` (room side panels are not listed), `GET /conversations/{id}`, `DELETE /conversations/{id}`. A message in a room's side conversation uses the room's filters, with the request's filters laid over them.

**Result** of an answer, a report revision, a brief or an insight:

```json
{"status": "succeeded", "type": "analysis", "title": "...",
 "route": "certified" | "composed" | "exploratory" | null,
 "route_label": "Certified KPI" | "Composed from catalogue measures" | "Exploratory, not certified",
 "signoff": {...the least settled sign-off among the measures used...} | null,
 "narrative": {"headline", "paragraphs", "observations", "suggested_questions", "caveats"},
 "cards": [Tile], "charts": [Chart], "datasets": [Dataset], "requests": [KPI request],
 "provenance": {...}, "clarification": null, "options": [], "choices": []}
```

`type` is `analysis`, `report`, `glossary`, `conversation`, `unsupported`, `daily_brief` or `insight`; `route`, `route_label` and `signoff` are null except on analyses and reports. The route is decided by what ran, not by what the model claimed: `certified` is exactly one KPI request with one measure and no `group_by`; `composed` is KPI requests only; `exploratory` is any SQL. A KPI request without `group_by` is shown as tiles in `cards` (one per measure); a request with `group_by` is a chart. `requests` lists the KPI requests as they ran (a chart's series is the last `group_by` entry). An answer also carries `presentation_note` (set when proposed charts were replaced by tables), `report_plan` (the plan, used by report revisions) and `context`.

On the certified and composed routes every chart carries `request` and `spec`, so it can be pinned, drilled, turned into a task or opened as a room. On the exploratory route charts carry `data.query_id` and `data.executed_query`; they have `spec: null` and `request: null`.

`needs_clarification` results carry `clarification`, `options` (complete replies) and `choices: [{label, reply, filters}]` built from `GET /filters` values for business, entity, project or period. Sending a choice's `reply` resumes the original question with its `filters`. Forecasts beyond the projection from open items, valuations, tax advice and anything about mail return `type: "unsupported"` with `options` drawn from the catalogue's example questions.

Narratives quote figures through evidence references; the server writes in the formatted value (`AED 1,234,567`, `91.7%`, `15 Oct 2026`, `Oct 2026`) and refuses a narrative with any other figure in it.

### Check a claim

`POST /conversations/{id}/messages` `{question, filters, mode: "claim"}` checks a statement against the ledger instead of answering a question (`mode` defaults to `"ask"`). Without the mode, the router still sends claims, "is it true that…" and "why did X move?" questions here. The result has `type: "claim"`, `route: "composed"`, `route_label: "Claim checked against the ledger"`, the usual `narrative`, `charts`, `datasets` and `requests`, and:

```json
{"claim": {"statement", "verdict", "verdict_label", "testable", "reason", "as_of", "publication_id",
           "counts": {"supported": 1, ...}, "signoff", "caveats": [...],
           "assertions": [{"id": "A1", "text", "kind", "verdict", "verdict_label", "strength",
                           "test", "finding", "figures": [{"label", "value", "unit", "role"}],
                           "drivers": [{"dimension", "dimension_label", "method": "difference"|"ratio",
                                        "unit", "total_change", "compared_with",
                                        "rows": [{"member", "current", "previous", "contribution", "share", "claimed"?}]}],
                           "identity": {"method": "sum"|"ratio", "unit", "total_change", "terms": [...]} | null,
                           "comovement": {"driver_label", "outcome_label", "months", "correlation",
                                          "lagged_correlation", "strength", "series"} | null,
                           "caveats", "signoff", "error"}]},
 "claim_plan": {"claim", "testable", "reason", "assertions": [ClaimAssertion]}}
```

`verdict` is `supported`, `partly_supported`, `contradicted`, `inconclusive`, `not_testable` or `explained` (a "why" question with no proposed cause). Assertion `kind` is `level`, `change`, `trend`, `rank`, `compare`, `share` or `cause`; `strength` is `strong`, `moderate`, `weak` or null. Code decides every verdict from compiler figures; the model only writes `claim_plan` and the narrative. Contributions in `drivers` and `identity` add up to `total_change`; a `share` is the contribution divided by the change, so it is negative for a member that moved the other way and above 1 when others offset it. Units: `AED`, `%`, `pp` (percentage points, for a change in a percentage), `days`.

`POST /claims/recheck` `{plan: claim_plan, filters}` → `{loads: [{publication_id, as_of, label, verdict, verdict_label, assertions: [{id, text, verdict, verdict_label, finding}]}]}`, oldest load first. It runs the same assertions on every load the person can see, without a model.

## Dashboards from a prompt

| Endpoint | Body | Returns |
|---|---|---|
| `POST /dashboards` | `{instruction, template_id?, filters}` | 202 job; `resources.dashboard_id` |
| `POST /dashboards/{id}/revisions` | `{instruction, filters?}` | 202 job |
| `GET /dashboards/library` | | `{categories: [{id, label, count}], templates: [{id, title, description, category, category_label, audience, tags, source: "standard"\|"library", tiles, charts}], saved: [{id, title, instruction, owner_name, mine, created_at, updated_at, tiles, charts}]}`: what a dashboard can start from; `saved` are dashboards saved as templates from prompts |
| `POST /dashboards/from-template` | `{template_id, title?, filters?}` | 201 `{dashboard_id, revision_id}`. A standard view, library template or saved template (its UUID) drawn as revision 1, with no model call. 404 for an unknown id |
| `POST /dashboards/{id}/edits` | `{revision_id, element: {section, kind: "tile"\|"chart", index}, action: "update"\|"remove"\|"move_earlier"\|"move_later", tile?, chart?}` | 201 `{revision_id, revision, instruction}`: one tile or chart changed directly, no model call, kept as a new revision. Owner only; 409 `revision_conflict` when `revision_id` is not the latest, `dashboard_busy` while a job runs; 422 `invalid_element` with the reason when the changed element cannot be drawn |
| `GET /dashboards` | | `{dashboards: [{id, title, template_id, saved, is_template, revision, created_at, updated_at, owner_name, mine}]}`: this person's, plus templates saved by anyone |
| `GET /dashboards/{id}` | | `{id, title, template_id, saved, is_template, owner_name, mine, created_at, updated_at, turns: [{job_id, instruction, status, result, error, created_at}], latest_revision: Revision\|null, latest_job: {id, kind, status, error}\|null}` |
| `GET /dashboards/{id}/revisions` | | `{revisions: [{id, revision, instruction, publication_id, created_at, notes}]}` |
| `GET /dashboards/{id}/render?revision_id=&<page filters>` | | `{dashboard: rendered dashboard + dashboard_id, revision: {id, revision, instruction, notes, filters, created_at}}`, on the current load. Page filters, when any is given, replace the filters the revision was built with |
| `PATCH /dashboards/{id}` | `{title?, saved?, is_template?}` | `{id}`. Owner only (403 `forbidden`). `is_template: true` also saves it and lists it for everyone |
| `DELETE /dashboards/{id}` | | 204. Owner only; 409 `dashboard_busy` while a revision is running |
| `POST /dashboards/{id}/exports` | `{format: "pdf"\|"xlsx", revision_id?, filters?}` | 202 export job. Drawn on the current load at submission |
| `POST /dashboards/standard/{template_id}/exports` | `{format: "pdf"\|"xlsx", filters}` | 202 export job. Replaces `/dashboards/default/exports` |

**Revision**: `{id, dashboard_id, revision, publication_id, instruction, spec, notes, filters, created_at}`.

`template_id` is a standard view id or the UUID of a dashboard this person may see (their own, or one saved as a template). Revisions are owner only (403) and one at a time (409 `dashboard_busy`). A revision keeps the previous revision's filters unless `filters` is sent.

**Job result**: `{status: "succeeded", type: "dashboard", title, instruction, filters, dashboard_id, dashboard_revision_id, revision, spec, notes: [text], rendered: rendered dashboard, narrative: {headline, paragraphs, observations: [], suggested_questions: [], caveats: []}, provenance}`. `notes` lists what was left out and why: elements the compiler refused, and parts of the instruction the catalogue does not hold (each ending "Ask can answer this on the exploratory route."). `narrative` is built from the rendered figures without a model call. An instruction nothing in the catalogue can serve, after one repair, returns `needs_clarification` with `clarification`, two to four instruction `options` and `notes` giving the reasons.

A dashboard built from a prompt uses catalogue measures only. The model returns a specification in a closed schema; it writes no SQL.

## Brief, insights, reports, exports

| Endpoint | Body | Returns |
|---|---|---|
| `GET /briefs/today` | | The saved brief, or 404 |
| `POST /briefs/daily` | `{regenerate}` | 200 with the cached brief (per person, day and load), or 202 job. Result adds `attention: {alerts, tasks}`, `controls` (failed controls) and `watch` (open Watch items); `cards` are the overview tiles and `charts` the overview's collections trend, result by business, largest overdue, unreconciled accounts and exposure by project |
| `POST /insights` | `{target_type: "metric"\|"chart", target_id?, element?, filters, question?, publication_id?}` | 202 job. `target_id` is a measure id or a standard chart id (`overdue_customers` or `overview.overdue_customers`); `element` is a tile or chart specification. Unknown targets: 404 `unknown_metric` or `unknown_chart`; an element that cannot be drawn: 422. Result: `{type: "insight", title, cards, charts, datasets, evidence: {metric, related_chart} \| {chart}, narrative, provenance}`; a metric's `related_chart` is its breakdown by the first unused dimension of its drill path |
| `GET /report-templates` | | `{templates: [{id, name, description}], composable_new_reports, maximum_queries, maximum_charts}`: `monthly_finance_pack`, `collections_review`, `project_cash_exposure` |
| `POST /reports`, `POST /reports/{id}/revisions`, `GET /reports`, `GET /reports/{id}`, revisions | `{question, filters, template_id?}` | Report studio. A report revision result is an Ask result with `type: "report"`, `report_id`, `report_revision_id`, `revision` |
| `POST /reports/{id}/exports`, `POST /briefs/{id}/exports` | `{format: "pdf"\|"xlsx", revision_id?}` | 202 export job; result has `download_url` and `format` |
| `GET /exports` | | `{exports: [{id, created_at, title, kind: "report"\|"brief"\|"dashboard", format: "pdf"\|"xlsx", report_id, revision}]}` |
| `GET /exports/{id}/download` | | The file: `application/pdf` or `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`, named `TreppanFinance_<Report_Revision_n\|Brief\|Dashboard>_<date>.<pdf\|xlsx>`. Only the person who exported it can download it |
| `GET /profile` | | `{name, organization: "Fakhruddin Properties", workspace: "Treppan Finance", access_mode: "local_personas", persona: {id, name, title, department, businesses, projects}}` |

An Excel export has an "About" sheet first (title, as-of date, load, filters, answer route and sign-off where there is one, and "Sample data" when the load is sample), then a "Figures" sheet when there are tiles, then one sheet per chart (or per dataset when there are no charts): a title row, a header row of column labels, and numbers as numeric cells. A PDF carries the "TREPPAN FINANCE on Syncra OS" brand, a "Sample data" label on sample loads, and a footer with the as-of date and the load.

## Data integration

Data Administrator only (persona `data_admin`); anyone else gets 403 `forbidden`. Secrets are sent once, stored encrypted with `INTEGRATION_SECRET_KEY`, and never returned: a connection lists `secret_fields`.

| Endpoint | Body | Returns |
|---|---|---|
| `GET /integrations/connectors` | | `{connectors: [{id, name, vendor, group, transport, syncs, description, fields: [{name, label, kind, required, secret, placeholder, help, options, default}], suggested: {dataset: source}}], groups, contract: [{name, label, table, columns}], secrets_ready}` |
| `GET /integrations/connections` | | `{connections: [Connection + last_run], summary: {total, healthy, attention, untested, next_run_at}}` |
| `POST /integrations/connections` | `{name, connector, settings, secrets, datasets: [{dataset, source, columns: {contract column: source column}}], schedule: "manual"\|"hourly"\|"daily"\|"weekly", schedule_time: "HH:MM", enabled}` | 201 Connection. 422 `invalid_settings` / `invalid_mapping` naming the field; 409 `duplicate_name`, `integration_key_missing` |
| `GET /integrations/connections/{id}` | | Connection with `runs: [{id, kind: "test"\|"sync", trigger, status, summary, detail, batch_ids, started_by, started_at, finished_at}]` |
| `PATCH /integrations/connections/{id}` | Any of the create fields, plus `clear_secrets: [field]`. Secrets left out are kept | Connection |
| `DELETE /integrations/connections/{id}` | | 204. Loads it imported stay |
| `POST /integrations/connections/{id}/test` | `{}` | `{status: "ok"\|"attention"\|"failed"\|"unreachable", summary, detail, run_id}`: reaches the system and signs in where the protocol allows; recorded as a run |
| `POST /integrations/connections/{id}/sync` | `{}` | 202 job (kind `connection_sync`): imports new load folders, or collects bank statements. 409 `sync_unavailable` for connectors that do not sync yet, `sync_running` while one runs |

The worker queues scheduled syncs of enabled file connectors when `next_run_at` passes (Asia/Dubai; weekly runs on Mondays).
