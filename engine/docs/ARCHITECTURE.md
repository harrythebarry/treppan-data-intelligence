# Architecture

Treppan Finance is the finance edition of Syncra OS: a FastAPI service, a worker, PostgreSQL with pgvector and a React front end. This page describes how a figure gets from an extract to a screen and what stops a wrong one. The product design is in [TREPPAN_FINANCE_DESIGN.md](TREPPAN_FINANCE_DESIGN.md); the endpoints are in [API.md](API.md).

## Read the code in this order

1. `migrations/finance.sql`: the star schema and the scoped views. Everything else rests on these.
2. `scripts/sample_ledger.py` and `app/ingestion.py`: the sample data and the file contract it is loaded through.
3. `context/registry.yaml` and `context/dashboards/`: the business model in readable form: rules, views, dimensions, KPIs, the nine standard views.
4. `app/domain.py`, `app/semantic_model.py`: the published model and the compiler that turns a KPI request into SQL.
5. `app/query.py`, `app/sql_semantics.py`: the SQL guard and the meaning check.
6. `app/dashboards.py`, `app/analytics.py`: one dashboard specification and its executor.
7. `app/identity.py`, `app/db.py`: who is asking and how access reaches the database.
8. `app/api/`: `core.py` (finance views, drill, loads, controls), `workspace.py` (pins, tasks, rooms), then the model-backed routes.
9. `app/workflows.py`, `app/ai.py`, `app/jobs.py`, `app/worker.py`: Ask, dashboards from a prompt, brief and insights as durable jobs.

## From extract to figure

```
CSV extracts (one folder per load)
  -> app/ingestion.py        file contract, hashes, COPY into analytics.dim_* and fact_*
  -> app/reconcile.py        control totals against the source system's own reports
  -> app/watch.py            new columns, new values, unmapped accounts since the last load
  -> app/semantics.py        validate the registry on this load, publish (load, semantic version)
  -> analytics.v_* views     the only objects a query may read
  -> app/semantic_model.py   KPI request -> SQL
  -> app/query.py            guard, read-only execution, saved evidence
  -> app/dashboards.py       tiles and charts
```

**Load.** A load is one folder of CSV files with a `load.yaml` giving its as-of date. `CONTRACT` in `app/ingestion.py` lists each file, its table and its required columns. A missing file or column stops the load and leaves nothing behind. Each load is stored whole under its own `batch_id`, so a load never changes after it is published and any earlier load can be read again.

**Publication.** A publication is a load paired with a semantic version, which is a hash of the registry and the dashboard templates. Publishing compiles and runs every KPI and checks every template against the load. Only then can the publication become the active one. The normalised model is stored in `semantic.models`, so a query reads the model of the publication it is pinned to, not whatever the files on disk say now.

**Views.** The model reader role has `SELECT` on the `analytics.v_*` views and nothing else. Each view reads five transaction-local settings: the load, its as-of date, the caller's allowed businesses and projects, and the business, entity and project filters. `app/db.py::analytics_connection` sets them at the start of a read-only transaction. A query cannot widen its own scope: `set_config` and `current_setting` are not in the function allow-list, and the base tables are not granted.

Balances, overdue amounts and ageing are computed in the views as of the load's as-of date, not the current date. A load does not age while it sits in the database.

## KPI requests and the compiler

A KPI request names measures, dimensions, filters and a period:

```json
{"measures": ["AR_OPEN"], "group_by": ["project"], "filters": {"ageing_bucket": ["Over 90 days"]}}
```

`compile_request` builds one `SELECT` per group of measures that share a view. Measure and dimension ids are checked against the model; filter values are bound parameters. The compiler applies the finance rules:

- a flow takes the period; a balance is as of the load date, except that a balance with a month-end history (`month_end` in the registry: cash, free cash, escrow and retention cash) is read from that history when the period ends on a month end before the load date, so Q3 shows cash on 30 September. The dataset's `as_at` names that month end, and `as_of` is then that date;
- a period is a preset relative to the load, or a calendar year, quarter or month that ends on the as-of date once it has started;
- a month-end balance must be grouped by month;
- a dimension is offered only where the measure's view has its column;
- a page's dimension filter (`where.customer_segment`) becomes a bound condition on each view that carries the dimension, and is left out of the others; `not_filtered_by` on the dataset names what was left out. A project filter does not narrow a view held by legal entity.

Measures from different views are run separately and merged on the dimension values. The compiled SQL still passes the structural guard and runs as the reader role.

Standard views, pins, generated dashboards, tasks and rooms all produce their figures this way. No model call is involved in producing a figure.

## Three routes for a question

| Route | The model returns | SQL comes from |
|---|---|---|
| Certified | One catalogue KPI and its filters | The compiler |
| Composed | Catalogue measures and dimensions in a new cut | The compiler |
| Exploratory | A `SELECT` on the approved views | The model, through the guard and the meaning check |

The answer carries its route. On the exploratory route `app/sql_semantics.py` infers a unit and a meaning for every output column from the published model and refuses what it cannot interpret: an unknown column, AED added to days, two amounts multiplied, a month-end balance summed across months, entity-currency amounts added across currencies.

Narratives use evidence tokens. Every cell the model sees has a token; the model writes tokens and the backend substitutes the formatted values. A narrative containing a digit that did not come from a token is rejected.

## Checking a claim

A claim in Ask ("Collections fell in October because of Treppan Tower") takes a fourth path, in `app/claims.py`:

1. **Plan (model).** The claim is restated as up to five assertions in catalogue terms: a level against a number, a change between periods or loads, a monthly trend, a ranking, a comparison, a share, or a cause. The model does not judge anything.
2. **Test (code).** Each assertion runs through the compiler, as KPI requests, and code decides its verdict and the strength of the evidence. What the catalogue cannot express is marked "cannot be tested" with the compiler's reason. No SQL is written by the model on this path.
3. **Attribute causes (code), strongest method first.** An accounting identity splits a change exactly into its components (net result = revenue − cost of sales − operating cost; net cash = receipts − payments; cash = free + restricted; shortfall = due − collected); each identity is checked against the ledger on every use, and any gap shows as "Other items". A decomposition by a dimension says where in the ledger the change sits; for percentages such as collections against plan it splits the change in the ratio exactly, member by member, from the two sums behind it. When neither applies, month-on-month co-movement of the two figures is measured, and is labelled as consistent with a cause, never as proof of one.
4. **Explain (model).** The narrative receives the verdicts as evidence, under the digits rule, and may not change them. If it cannot be grounded, the code-written findings are shown instead.

Because steps 2 and 3 need no model, `POST /claims/recheck` runs the same plan on every load. On the sample ledger, "Treppan Tower collected at least 90% of its October instalments" is contradicted on the loads of 31 October and 10 November and supported on 17 November.

## Data lenses

A lens (`context/lenses/*.yaml`, `app/lenses.py`, docs/DATA_LENSES.md) is a standing objective checked on every activated load by a `lens_run` job. Code evaluates each check at every layer of the organisation, keeps each finding at the layer where someone can act on it, explains it with a breakdown or the claim decomposition, and carries it from load to load: opened, seen, escalated, resolved, dismissed, reopened. Figures are read with full access, as task verification does; access applies when findings are read. Lens runs are claimed after people's requests and run one at a time per lens, so findings move load by load. The model only narrates the findings each lens puts forward, and a run succeeds without it.

## Sign-off and review

Each KPI has a sign-off state: `reconciled` (matches its control totals on the sample ledger), `draft` (definition proposed, not agreed), `projection`, or `under_review`. A KPI is under review on a load when one of its controls failed there or an open Watch item names it. The state travels with every tile, chart and answer. Nothing is shown as certified, because nobody in the finance team has signed a definition yet.

## One dashboard specification

`DashboardSpec` in `app/dashboards.py` is sections of tiles and charts, each a KPI request plus a chart form. It holds no SQL, HTML or script. The nine standard views are specifications in `context/dashboards/`. A dashboard built from a prompt is a specification the model returns in a closed schema; `validate_spec` drops any element the compiler refuses and records why. `render` draws all of them the same way, so a generated dashboard has the same filters, drill, source panel and actions as a standard view.

**Filters and time.** `render` also returns the dashboard's controls.
- **Filters offered:** each template lists its page filters; a generated dashboard gets them from its figures. Each comes with the number of figures it narrows.
- **Time:** whether the period moves anything, and whether tiles compare.
- **Element periods:** a figure's own period holds until the reader chooses one; after that the page's period applies to every figure except forward-looking ones.
- **Filters set aside:** a filter that narrows none of the figures (a project on VAT) is set aside and named, not applied.

**Comparisons.** A flow tile compares with a calendar step back: October with September, the year to date with the same dates a year earlier. The page can instead ask for the same period last year or on the previous load.

## Source and drill

`drill` returns the figure, a breakdown by one dimension, and the transactions behind it from the measure's `drill_columns`, with the same conditions. Stepping down adds the clicked value to the filters and asks for the next dimension. For an additive measure the drilled rows sum to the figure; the tests check this for every KPI.

**Drill-down in place.** A chart drills down without leaving the page. `drill_spec` turns the clicked value into a filter and draws the chart by the next level:
- the organisation hierarchy (business, entity, project) or the calendar one (quarter, month), from `hierarchies` in the registry;
- else the measure's drill path.

The chart changes form where its form cannot show the new cut. Every level is an ordinary specification, so it renders, pins and exports like any other. A trend switches between month and quarter where both can be drawn.

## People and access

`app/identity.py` holds the current persona in a context variable, set by middleware from the `X-Syncra-Persona` header or the `syncra_persona` cookie. A persona has a list of businesses and projects. That list becomes the `allowed_businesses` and `allowed_projects` settings on every analytical connection. A worker job runs as the person who submitted it.

Personas are not authentication. `app/config.py` refuses any mode other than local. Sign-on replaces the persona choice and feeds the same settings.

## Tasks, pins and rooms

These live in the `app` schema and store requests, not results.

- A **pin** stores a tile or chart specification and is rendered on the current load each time it is read. An alert is a threshold evaluated at read time; "changed since the last load" reads the same request on the previous load.
- A **task** stores the KPI request with its period fixed to dates, the value when raised and a target. `refresh_tasks` reads the figure on the current load with full access, so verification does not depend on who is looking. A task whose work is done closes when the figure meets the target; it cannot be closed by hand.
- A **room** stores one tile or chart specification, its members and a thread. A message can carry evidence and an anchor on the chart. A decision is refused until the room holds evidence. Each member's side panel is a private Ask conversation with the room's filters.

## Jobs

Anything that calls a model is a durable job in PostgreSQL: submit with an idempotency key, claim with a lease, heartbeat, fenced completion, three attempts. Progress and streamed answer sections are job events served over SSE; polling is the recovery path. A job is pinned to the publication it was submitted on.

## What is deliberately not here

- No connection to an ERP. Loads are folders of files.
- No ClickHouse or dbt. The store is PostgreSQL; each load is a full copy.
- No sign-on, no row-level rules from an access service.
- No scheduled loads, scheduled reports, or alert delivery outside the application.
- No autonomous agent loop. Workflows are bounded graphs with one repair.
