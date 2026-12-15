# Treppan Finance on Syncra OS: solution design

Status: built as a prototype on branch `treppan-finance`, on a generated sample ledger. What is built and what is not is listed in the README; how it works is in `docs/ARCHITECTURE.md`.

Sources:

- the code on `main` at `60cfa15`;
- `transcript.txt`, the call with Taj on 17 November (cited by timestamp, for example [8:23]);
- `conversation.md`, the meeting with the Fabric and Power BI vendor and the internal discussion after it (cited by line, for example L47);
- `Treppan_Data_Intelligence_Proposal_v1.5.docx` and its five figures.

## 1. Summary

**Purpose.** A working prototype of a finance dashboard to put in front of Venkat and Yousuf. On the 17 November call the TRACON orders demonstration did not answer Taj's question: "what I want to see is the financial dashboard. Do we have any predefined financial dashboard in terms of cash flow, in terms of receivables?" [8:23]. The agreed next step was a prototype, and "if that prototype aligns with your expectations, then that'll be a start point" [11:06]. Taj expected to arrange the meeting within a day or two [14:13].

**What it shows**, in the order Taj asked for it:

1. **Predefined finance views**, cash flow and receivables first, then payables, profit and loss and the rest [8:23, 12:08].
2. **Drill-down**, layer by layer, to the transactions behind a figure [9:51], with the source of the figure on show (L338).
3. **Dashboards from a prompt**: start from a template, describe what you want, and get a working dashboard that can be changed by further instruction, saved, and refreshed from the data [9:51, 13:09]. You confirmed on 18 November that this is a crucial feature, so it is built straight after the standard views.
4. **Ask**: a question in plain words, answered with a number, a chart, its source and follow-up questions [2:05].
5. **My dashboard**: pin a tile or an answer to a page of your own [2:38]. A pinned figure can carry a threshold alert [9:51].
6. **Act and close**: a task raised from a figure that closes only when the figure moves (L425 to L435).
7. **Rooms**: several people on one KPI. This is the part we do not have anywhere yet [3:07].

**How.** The existing engine carries most of it: publication pinning, the guarded read-only query path, the versioned business context, durable jobs, the brief, reports and PDF export. Four things are new: a finance star schema with a sample ledger, a semantic model that generates the query for a defined KPI instead of letting the model write it, one dashboard specification that serves both the predefined templates and the dashboards built from a prompt, and the records for pins, tasks and rooms. The orders domain is deeply wired into the validator, the prompts and the screens, so it is replaced on this branch, not configured away.

**Decisions for you** are in section 14. The two that shape the first days are the cut for the meeting and the use of a sample ledger.

## 2. Syncra OS today

### 2.1 What it is

A local, single-user application built as a demonstration for TRACON, a textile manufacturer. It has five modules on one analytical store: an executive brief, a dashboard, conversational analytics (Ask Syncra), a report studio with PDF export, and AI insights on a KPI or chart. The stack is FastAPI, a worker process, PostgreSQL 17 with pgvector, and a React front end served through Nginx, all in Docker Compose. The model is an Azure OpenAI deployment called through the plain OpenAI SDK.

### 2.2 How it works

| Path | What happens | Code |
|---|---|---|
| Data | Two CSV extracts and a column dictionary are hashed, kept row for row in `raw`, validated, and turned into one record per order and one per procurement record. A load is a **batch**. | `app/ingestion.py`, `app/evidence.py` |
| Meaning | `context/registry.yaml` holds rules, view descriptions, column bindings, example questions and metric SQL. Publishing validates every approved metric, hashes the whole context into a **semantic version**, and makes (batch, semantic version) the active **publication**. Approved text is embedded into pgvector. | `app/semantics.py` |
| Query | SQL is parsed with sqlglot: one SELECT, three approved views, no joins, an allow-list of functions. A second pass infers the meaning, grain and unit of every output column and rejects what it cannot interpret. The query runs as a read-only role with a 10 second timeout and a 1,000 row cap. The views read the batch and the UI filters from transaction-local settings, so a query cannot see another load or escape a filter. Every executed query is saved with its SQL, parameters, rows and metadata. | `app/query.py`, `app/sql_semantics.py`, `app/db.py`, `migrations/schema.sql` |
| Ask | The request is saved with a job and returns 202. The worker pins the publication and runs a fixed LangGraph: route, retrieve context, plan up to four SELECTs, validate, execute, one repair, explain. Every cell the model sees has a reference token; the model writes tokens and the backend substitutes the values, and a narrative with any other digit in it is rejected. | `app/workflows.py`, `app/ai.py`, `app/jobs.py`, `app/worker.py` |
| Dashboard | Six registered metrics and eight registered charts, each a fixed SQL statement run through the same guard. No model call. | `app/analytics.py`, `app/api/core.py` |
| Reports, brief, insights | Report specifications saved as immutable revisions; a daily brief cached per day and publication; an explanation of one KPI or chart from re-fetched evidence. PDFs are rendered by headless Chromium with scripts and network disabled. | `app/reports.py`, `app/api/` |

Two properties matter for finance and are kept. A running answer is pinned to one publication, so a later load cannot change it. And the engine refuses rather than guesses: a draft definition cannot govern a calculation, and an unsupported question gets a refusal and a supported alternative.

### 2.3 What is generic and what belongs to the orders domain

| Reused as it is | Kept, with a constant turned into configuration | Replaced |
|---|---|---|
| Job queue: leases, heartbeats, fenced completion, retry, idempotency, events over SSE | Allowed views and their columns, now constants in `query.py` and `sql_semantics.py` | `sql_semantics.py` meaning rules: pieces, units, supplier keys, fulfilment and order-share formulas |
| LangGraph structure, single repair, clarification choices backed by database values | Filter keys, repeated in `db.py`, `contracts.py`, the SQL views, `analytics.py`, `Filters.tsx` and `workspace.tsx` | Every prompt: router, planner, explain, brief |
| Evidence tokens and the narrative check | Number and date format: Indian lakh grouping and Asia/Kolkata in `reports.py`, `format.ts`, `App.tsx`, `BriefPage.tsx` | `ingestion.py`, `evidence.py` comparisons, `daily_focus.py`, `delivery_dates.py`, `capabilities.py` |
| Structural SQL guard, read-only role, bounded execution, saved queries | Model endpoint: `AZURE_*` names, the Responses API flag, 3,072-dimension embeddings | `analytics.CHARTS`, the insight breakdowns, report template names |
| Context publication, versioning, retrieval | The fixed identity `local-demo` in `jobs.py` | `context/*.yaml`, `oracle.py`, the evaluation set, every test that asserts an order figure |
| Report revisions, PDF pipeline | Brand and customer strings: TRACON in six front-end files, the report template and the PDF footer | `BriefPage.tsx`, the attention panel, `DeliveryFocus`, the Data guide dialog, the per-chart captions |
| Front end: API layer, job tracking, result and chart contracts, data table, narrative view, Ask and report studio mechanics, insight drawer | `ChartCard.tsx`: kinds, click handling, palette | Nearly all Playwright specs, which run against live order figures |

Three findings change the size of the work:

- **The validator blocks ordinary finance arithmetic.** It rejects a difference of two sums, any multiplication except by 100, running totals, a CASE that returns text (ageing buckets), date subtraction and ABS. It also rejects any output column whose name contains `revenue`, `margin`, `payable`, `overdue` or `currency`. This file is rewritten, not adjusted.
- **The narrative check rejects any digit the model types.** "Q3", "2026" and "over 90 days" fail. Period and bucket labels must reach the model as tokens too, and the substitution has to format money.
- **Nothing exists for drill, user tasks, sharing or identity.** A chart click opens the insight drawer for the whole chart and ignores which point was clicked. "Tasks" in the code are background jobs.

### 2.4 What is missing for finance

| Gap | Today | Needed |
|---|---|---|
| Finance data | Orders and procurement quantities. `rules.limits` forbids revenue, margin and spend claims. No data files are present on this machine. | Ledger, receivables, payables, bank, projects, VAT |
| Money | Counts and quantities in PCS and other units | Amounts in AED, the entity's currency beside them, sign rules, balances as of a date against flows over a period |
| Time | One snapshot; trend and change claims are forbidden | Periods, comparison with a prior period and with plan, successive loads |
| How a KPI query is made | The model writes SQL for every question | The query for a defined KPI is generated from its definition |
| Drill | Evidence stops at source column names and file hashes | The rows behind any figure |
| A dashboard of one's own | One fixed dashboard | Pins, generated dashboards, alerts |
| People | One fixed identity | Several people with different access, for tasks and rooms |
| Action and collaboration | None; "do not invent owners or actions" is a rule | Tasks linked to a KPI; rooms |

## 3. Requirements

| # | Requirement | Where it comes from | Design response |
|---|---|---|---|
| R1 | Predefined finance dashboards: cash flow, receivables, payables, profit and loss. The CFO is the main customer | [8:23], [9:15], [12:08]; L318, L336 | Nine standard views. Section 7.2 |
| R2 | Drill down, layer after layer; by project, department and further | [9:51]; L122, L225 | Drill on every figure. Section 6.4 |
| R3 | Where a figure comes from, to the detail | L338 | Source panel. Section 6.4 |
| R4 | Ask a question, get a number, a chart, the source and follow-up questions | [2:05] | Ask with three labelled routes. Section 6.3 |
| R5 | Dashboards built from a prompt, starting from a template: pull from the data, change it by instruction, save it, drill into it | [9:51], [13:09]; confirmed as crucial on 18 November | Dashboard studio. Section 7.4 |
| R6 | Pin an answer to a page of one's own, reloaded from the data; KPIs and an alert system | [2:38], [9:51] | My dashboard: pins and thresholds checked at every load. Section 7.5 |
| R7 | Reports built by conversation, exported to Excel and PDF | [2:05] | Existing report studio; Excel added. Section 7.1 |
| R8 | The questions people ask: highest cash exposure by project (L47), which project to worry about (L57), where money is being lost this quarter (L263), this month's sales against the last ten (L231), VAT paid, clearing, variance and blocked (L267), unreconciled bank lines (L166), who drives cash in and out [12:08] | As cited | Each maps to a KPI. Section 6.5 |
| R9 | The full picture across five businesses, a sixth coming, at group level | L11 to L13, L28 | Entity is a dimension on every fact. Section 5 |
| R10 | Numbers that are right: "should not be off by even 0.001 percent" | L91, L270 | Reconciliation at every load. Section 6.6 |
| R11 | Questions do not run on the application databases; a semantic layer; existing logic written down; something that notices change | L342 to L387; proposal 3.1, 3.2 | Star schema, semantic model, Watch. Sections 5, 6 |
| R12 | Honesty about accuracy: "100 percent accuracy not possible" | L379 to L381, L404; proposal 3.3 | The certified route is deterministic; the rest is labelled. Section 6.3 |
| R13 | From a figure to an action, an owner, watchers and a board; not closed until the chart shows the difference | L412 to L435 | Act and close. Section 8 |
| R14 | Explore a KPI together; dig privately, bring back evidence; "none of the statement goes without showing numbers" | L442 to L445; [3:07] | Rooms. Section 9 |
| R15 | The right people see the right figures | L22; [5:16] | Access by business and project, enforced in the views. Section 10 |
| R16 | Figures stay on premises; the model is configurable | L65, L241; proposal 3.4 | Model endpoint setting. Section 11 |
| R17 | One system for the CEO | L290 | Tasks behind an interface the TAI task registry can implement. Section 8.4 |
| R18 | Mail has no place in a finance dashboard | L251 to L252 | Out of scope |

## 4. Scope

The proposal describes a two-month programme with ClickHouse, dbt, Entra sign-on and three live connections. This branch is the prototype that precedes it: the finance product working end to end on the engine that exists, on sample figures.

| In this build | Later, with the Stage 1 programme |
|---|---|
| Finance star schema in PostgreSQL | ClickHouse as the analytics store, dbt for modelling |
| A seeded sample ledger, loaded through a documented file contract | Scheduled read-only loads from the ERP and the finance system |
| Semantic model, KPI catalogue, three answer routes | The 150-question test set; finance sign-off of each KPI |
| Nine standard views with source panel and drill | The integration endpoint and its seven-step admin screen |
| Reconciliation and Watch on every load | Watch inside the database engine |
| Ask, reports, brief, insights, PDF and Excel on finance | Scheduled reports, voice |
| Dashboards from a prompt, built on templates, revised by conversation, saved | Templates supplied and signed off by the finance team; sharing rules from the TAI access service |
| My dashboard: pins and in-app threshold alerts | Alerts and briefs delivered to Teams and mail |
| Tasks tracked to a KPI, with a board | The TAI task registry as the store |
| Rooms, updated through the existing event stream | Yjs for simultaneous editing; mail and meetings from the Brain |
| Local personas with access by business and project | Entra single sign-on and the TAI access service |
| A model endpoint setting | The local model through the Brain's gateway |

## 5. Finance data model

### 5.1 Shape

A star schema in the `analytics` schema. Every fact row carries the batch, the entity, the amount in the entity's currency and the amount in AED.

| Table | Grain | Used for |
|---|---|---|
| `dim_entity` | One legal entity, with its business, country and currency | Every view |
| `dim_project` | One project, with entity, type, status, launch and handover dates | Project views, exposure |
| `dim_unit` | One sellable unit, with project, type, status and price | Sales, collections |
| `dim_customer`, `dim_vendor` | One party | Receivables, payables |
| `dim_account` | One ledger account, with class, statement line and cash flow category | Profit and loss, cash flow |
| `dim_bank_account` | One bank account, with entity, bank and type: operating, escrow or retention | Cash position |
| `dim_person` | One person, with department, role and the businesses and projects they cover | Owners, watchers, access |
| `fact_gl_entry` | One journal line: date, account, project, cost centre, debit, credit, document | Profit and loss, trial balance, VAT |
| `fact_sale_contract` | One unit sale: date, unit, customer, value | Sales |
| `fact_installment` | One payment-plan instalment: unit, due date, amount | Collections plan |
| `fact_ar_invoice`, `fact_ar_receipt` | One invoice; one receipt allocated to an invoice | Receivables, ageing, collections |
| `fact_ap_invoice`, `fact_ap_payment` | One vendor invoice; one payment | Payables, ageing, payments due |
| `fact_bank_txn` | One bank statement line, with its matched ledger document and reconciled date | Cash flow, cash position, bank reconciliation |
| `fact_project_budget` | Project by cost category: budget and committed | Cost against budget, cost to complete |
| `fact_vat_return` | Entity by tax period: output, input, net, filed date, status, reason if blocked | VAT |
| `fact_control_total` | One total from the source system's own report, per load | Reconciliation |

### 5.2 Rules the engine enforces

These replace the orders rules about pieces and units and are checked in the same place.

- **Flows and balances.** Receipts, payments, revenue and cost are flows and add up over a period. Cash, receivables and payables are balances as of a date and are never summed across periods; a period shows its closing balance.
- **As-of date.** Balances and ageing are computed as of the load's source date, not today's. A snapshot loaded on the 15th does not age by itself on the 20th. The as-of date is shown on every figure.
- **Sign.** Ledger amount is debit minus credit. Revenue is shown positive. In cash flow, receipts are positive and payments negative.
- **Currency.** Group figures are in AED. An entity's own currency is kept beside it and never added across currencies.
- **Restricted cash.** Escrow and retention balances are shown apart from operating cash and are not counted as free cash.
- **Access.** A view returns only the entities and projects the person may see.

### 5.3 Views

The model reader keeps SELECT on views only. Each view reads the batch, the as-of date, the allowed entities and the active filters from transaction-local settings, as `_orders_scoped` does today. The views are already joined to their dimensions, so the no-join rule in the guard stays.

`v_gl`, `v_cash_movements`, `v_bank_position`, `v_bank_unreconciled`, `v_ar_open_items`, `v_collections`, `v_ap_open_items`, `v_sales`, `v_project_cost`, `v_vat`, `v_controls`.

### 5.4 Loads

A load is a batch, as now. For this build each batch holds a full copy of the facts. That keeps a publication immutable and lets a task compare the value when it was raised with the value now. It does not scale to years of ledger at real volume; that is what ClickHouse and incremental loads are for.

At each publication the value of every catalogue KPI is saved by entity and by project in `analytics.kpi_observation`. Trends across loads, alerts and task verification read from there.

### 5.5 The sample ledger

There is no ERP access yet and no finance data on this machine. A seeded generator writes CSV files in the contract the real extracts will follow, and the normal import path loads them. Nothing in the application knows the data is generated except a label.

- About six businesses, ten projects, 1,600 units and 24 months of history, in AED with one GBP entity.
- Three successive loads, so figures move between them, an alert can fire and a task can be seen to close.
- Four planted cases, each with an expected result in the test oracle: a project whose milestone invoices went out late so that collections fell behind plan (the case in the proposal's Figure 1); a bank account left unreconciled for three weeks; a blocked VAT refund; a business that loses money in the current quarter.
- Business and project names are neutral placeholders until Fakhruddin's list is supplied. Every screen and every export carries the label "Sample data".

## 6. Business meaning

### 6.1 KPI catalogue

Each KPI has a definition, a formula, a unit, a kind (flow or balance), an owner, the source it reconciles to and a sign-off state. The catalogue extends `metrics` in `context/registry.yaml` and is published and versioned the same way.

Sign-off has three states: `draft`, `reconciled` (matches the control total on this load) and `certified` (reconciled, and a named person in finance has signed the definition). On the sample ledger nobody at Fakhruddin has signed anything, so the highest state shown is "Reconciled, awaiting finance sign-off".

### 6.2 Semantic model

The registry gains measures and dimensions. A measure names its view, its expression, its kind, the dimensions it may be cut by and the columns to show when it is drilled.

```yaml
measures:
- id: AR_OPEN
  label: Receivables outstanding
  kind: balance
  view: analytics.v_ar_open_items
  expression: SUM(open_amount_aed)
  unit: AED
  dimensions: [business, entity, project, unit, customer, ageing_bucket, due_month]
  drill_path: [business, project, unit]
  drill_columns: [invoice_no, customer, unit, invoice_date, due_date, days_overdue, open_amount_aed]
  owner: Finance, receivables
  reconciles_to: AR control account, trial balance
  signoff: reconciled
```

A compiler turns a structured request (measures, group-by dimensions, filters, period, as-of date) into SQL. It applies the rules in 5.2, so a balance cannot be summed over months and currencies cannot be mixed. Its output goes through the existing guard like any other query.

### 6.3 Three routes for a question

This is the proposal's Figure 3 and the answer to "what is the mechanism?" (L333).

| Route | What the model does | What generates the SQL | Label on the answer |
|---|---|---|---|
| Certified | Chooses a catalogue KPI and its filters | The compiler, from the KPI definition | The KPI's sign-off state |
| Composed | Chooses catalogue measures and standard dimensions in a cut nobody saved before | The compiler | Composed |
| Exploratory | Writes a SELECT on the approved views | The model, through the guard and the finance meaning rules | Exploratory, not certified, query shown |

The same question on the certified route gives the same figure every time, because the model's only output is a KPI id and filters. The existing text-to-SQL path becomes the exploratory route. If the model cannot map a question to the catalogue it falls to exploratory and says so; it does not stretch a KPI to fit.

Standard views, pins and generated dashboards do not call a model to produce a figure. Each tile is a compiler request.

### 6.4 Source and drill

Every figure, on a view, in an answer, a report, a pin or a room, opens the same panel:

- definition and formula;
- source system and tables;
- filters applied and the as-of date;
- time of the load;
- sign-off state and owner;
- the query that ran;
- the transactions behind it, paged, with document numbers, and a download.

Clicking a bar, a slice or a table cell narrows the view to that cell and steps down the measure's drill path, for example business, then project, then unit, then the invoices. The transaction list uses the measure's drill columns with the same filters. It runs through the same guard and the same access.

*Added 19 November 2026, on request: drill-down on the dashboard itself, time slicing, and filters suited to each dashboard.* A click on a chart point opens a short menu:
- drill down one level in place: business, then legal entity, then project, and quarter then month; the measure's drill path after that;
- break down by any other dimension the measure carries;
- show only that value on the page (a month or quarter becomes the page's period);
- see the transactions.

A breadcrumb above the chart steps back up. The period picker offers the presets, every year, quarter and month on the load, and a custom range, with "Compare with" the period before, the same period last year or the previous load. A trend switches between month and quarter. Each template lists the page filters that suit it; a dashboard built from a prompt gets them from its figures. A filter that narrows only some figures says so on the others, and one that narrows none (a project on VAT) is set aside and named.

### 6.5 Catalogue, first version

Formulas are proposals for the finance team to correct. On the call the expectation was that they will bring the template they want [13:09]; this list is the starting point for that conversation.

| View | KPI | Kind | Proposed definition |
|---|---|---|---|
| Cash flow | Receipts; payments; net cash movement | Flow | Bank lines in the period, by cash flow category |
| Cash flow | Largest sources of cash in and out | Flow | Receipts by customer and payments by vendor in the period |
| Cash flow | 13-week cash projection | Projection | Closing cash, plus instalments and open receivables by due week, less open payables by due week. Labelled a projection from open items; never certified |
| Cash and bank | Cash; free cash; escrow cash | Balance | Bank balance as of date; operating accounts only; escrow and retention accounts |
| Cash and bank | Unreconciled bank lines | Balance | Count and amount of bank lines with no matched ledger document as of date, with age |
| Receivables | Outstanding; overdue | Balance | Invoiced less receipts allocated as of date; the part past due |
| Receivables | Ageing | Balance | Outstanding by days past due: not due, 1 to 30, 31 to 60, 61 to 90, over 90 |
| Receivables | Collections against plan | Flow | Receipts in period over instalments due in period |
| Receivables | Days sales outstanding | Ratio | Outstanding over invoiced in the last 90 days, times 90 |
| Payables | Outstanding; overdue; due in 30 days | Balance | Vendor invoices less payments as of date |
| Payables | Days payables outstanding | Ratio | Outstanding over purchases in the last 90 days, times 90 |
| Profit and loss | Revenue; cost of sales; gross margin; operating cost; net result | Flow | Ledger lines by statement line in the period |
| Profit and loss | Sales value; units sold | Flow | Sale contracts signed in the period |
| Projects | Cost against budget; cost to complete | Flow; balance | Actual ledger cost to date over budget; budget less actual |
| Projects | Cash exposure | Balance | Cost to complete, less project escrow balance, less contracted instalments not yet collected. Positive is a funding gap. This definition most needs the CFO's agreement |
| VAT | Output VAT; recoverable input VAT; net VAT | Flow | VAT ledger lines in the tax period |
| VAT | Return status; variance | Status | Filed, paid, refund claimed, refund received, or blocked with its reason; ledger net against the return as filed |
| Close and controls | Reconciliation checks; period close | Status | Pass or fail of each control in 6.6; open or closed by entity and month |

How the questions in R8 land: "which project should I worry about on cash?" ranks projects by cash exposure. "Where am I losing money this quarter?" lists businesses and projects with a negative net result. "This month's sales against the last ten" is sales value by month. "VAT paid, clearing, variance, blocked" is the return status table. "Unreconciled transactions" is the bank reconciliation list.

### 6.6 Reconciliation

At every load the store is checked against totals from the source system's own reports, landed with the extracts:

- trial balance debits equal credits, and the total equals the ERP's trial balance;
- receivables open items equal the receivables control account;
- payables open items equal the payables control account;
- each bank account's ledger balance against its statement balance, the difference explained by unreconciled lines;
- VAT ledger net against the return as filed.

A failed check does not block the load. It marks the KPIs that depend on it as under review, on the view and in every answer, until it passes. The tolerance is zero. `scripts/verify_data.py` and `app/oracle.py` already recompute expected values from the landed files independently of SQL; the pattern is kept and re-pointed.

### 6.7 Watch

At load time the new batch is compared with the last published one: a column added or removed, an account code with no mapping, a status value not seen before, a currency with no rate. Each becomes an item for the data owner, and the KPIs that read the affected column are marked as under review. This is the "policeman" from the meeting (L383 to L387) in its simplest working form: it reads the landed files, not the database engine.

## 7. Screens

### 7.1 Navigation

| Destination | Content | Built on |
|---|---|---|
| Finance (landing) | The nine standard views as tabs; filters for business, project, period and load; "New dashboard from this view" | `DashboardPage` |
| Dashboards | Templates, saved dashboards and the studio where one is built from a prompt | `ReportsPage` mechanics, new renderer |
| My dashboard | Pinned tiles and answers; alerts | New |
| Ask | Conversation with labelled answers | `AskPage` |
| Reports | Report library and studio; PDF and Excel | `ReportsPage` |
| Tasks | Board of tasks tracked to KPIs | New |
| Rooms | List of rooms; a room | New |
| Brief | The finance brief: cash position, what moved since the last load, largest overdue items, alerts, tasks awaiting their figure | `BriefPage`, rebuilt |
| Data and meaning | KPI catalogue, loads, reconciliation checks, Watch items, model endpoint | New, read only |

The application opens on Finance, not on the brief. The first thing asked for was the financial dashboard, and that page needs no model call to load.

### 7.2 The nine standard views

| # | View | Headline figures | Main charts |
|---|---|---|---|
| 1 | Group overview | Cash, net cash movement, receivables overdue, payables due in 30 days, net result, cash exposure | Cash by business; result by business; the five largest exceptions |
| 2 | Cash flow | Receipts, payments, net movement, closing cash | Waterfall from opening to closing by category; monthly receipts and payments; largest sources in and out; 13-week projection |
| 3 | Receivables and collections | Outstanding, overdue, collections against plan, days sales outstanding | Ageing by project; collected against plan by month; largest overdue customers and units |
| 4 | Payables | Outstanding, overdue, due in 30 days, days payables outstanding | Ageing by vendor; payments due by week |
| 5 | Profit and loss | Revenue, gross margin, net result, sales value | Result by business; monthly revenue and margin; sales by month |
| 6 | Cash and bank | Cash, free cash, escrow cash, unreconciled lines | Balance by bank and account; unreconciled lines by age; accounts with last reconciled date |
| 7 | Projects | Cost against budget, cost to complete, cash exposure | Exposure ranked by project; budget and actual by cost category |
| 8 | VAT | Output, input, net, returns blocked | Net VAT by tax period; return status table with reasons |
| 9 | Close and controls | Checks passed, periods open, Watch items | Check list with differences; period close grid |

Views 1 to 5 are the ones named on the call and are built first.

### 7.3 A figure

Each tile shows the value, a comparison (prior period, or plan where one exists), the sign-off state and the load time. It has five actions: **Explain** (the existing insight), **Source** (6.4), **Pin**, **Raise task** and **Open room**. A chart has the same actions and takes a click on any point.

New chart forms beside the existing ones: waterfall, stacked bar for ageing, and bars with a plan line. Amounts are in AED, abbreviated on tiles and in full in tables and in the source panel.

### 7.4 Dashboards from a prompt

This is the feature Taj described: "there's a data set, you can pull the data and create the dashboard, save it, now you want to drill down" [9:51], and the one agreed on the call: the finance team supplies the templates, and "using these templates, they can give custom instructions to generate dashboards" [13:09].

**One specification for templates and generated dashboards.** A dashboard is a saved specification, not a picture and not code:

```yaml
id: receivables_collections
title: Receivables and collections
default_filters: {period: last_12_months}
sections:
- title: Position
  tiles:
  - {measure: AR_OPEN, compare: prior_load}
  - {measure: AR_OVERDUE, compare: prior_load}
  - {measure: COLLECTIONS_VS_PLAN, compare: plan}
- title: Ageing
  charts:
  - {kind: stacked_bar, measures: [AR_OPEN], group_by: [project], series: ageing_bucket, sort: desc, limit: 10}
- title: Largest overdue
  tables:
  - {measures: [AR_OVERDUE], group_by: [customer, unit], sort: desc, limit: 20}
```

Every tile, chart and table is a compiler request (6.2). The nine standard views are written in this format and published with the registry; they are the first templates. A template the finance team supplies later is one more file in the same format. A dashboard built from a prompt is the same format again, produced by the model. One renderer draws all three, so a generated dashboard has the same filters, drill, source panel, pin and task actions as a standard view, with no extra work.

**How a prompt becomes a dashboard.**

1. The person opens the studio from a template, or from "New dashboard from this view" on a standard view, or with no template and lets the model choose the nearest one.
2. They type an instruction: "Receivables for the Development business by project, show what is over 90 days, and add collections against plan by month."
3. The model receives the template's specification, the catalogue of measures and dimensions, the available filter values and the instruction. It returns a specification in a closed schema: measure and dimension ids come from the catalogue, chart forms from a fixed list. It cannot write SQL, HTML or script here.
4. The server checks each element with the compiler: the measure may be cut by that dimension, a balance is not summed over periods, the chart form suits the data (the existing `validate_charts` rules). An element that fails gets one repair; if it still fails it is left out and the reason is shown.
5. The queries run on the pinned publication and the dashboard is drawn.
6. The person keeps instructing: "make ageing a table", "split by unit type", "drop VAT", "only the last two quarters". Each instruction produces a new revision; earlier revisions stay, as report revisions do today.
7. Save. A saved dashboard reloads from the current publication each time it opens. It can be exported to PDF and saved as a template for others to start from.

**What the model may not do.** A generated dashboard uses catalogue measures only, so every figure on it is produced by the compiler and carries the KPI's sign-off state. If the instruction asks for something the catalogue does not hold, the dashboard is built without it, says which part was left out, and offers to take that part to Ask, where the exploratory route can answer it with its label. An exploratory answer can then be pinned to My dashboard (7.5), but it does not enter a generated dashboard unlabelled.

**What is reused.** The studio is the report studio with a different preview: conversation on the left, result on the right, revisions, job tracking, retry and PDF export are the existing mechanics in `ReportsPage` and `app/api/report_routes.py`. New are the specification schema, the generation and validation step, the renderer, and two tables for dashboards and their revisions.

**What it needs.** One model call per instruction, so it needs a model endpoint. The standard views and saved dashboards open without one.

### 7.5 My dashboard

- **Pin.** Any tile, chart or Ask answer. A pin stores the request behind the figure (measures, dimensions, filters), not the picture, so it reloads from the current publication every time the page opens [2:38].
- **Arrange.** Order and size of tiles; several named pages.
- **Alert.** A pinned figure can have a threshold: above, below, or changed by more than a percentage since the last load. It is checked at every publication against `kpi_observation` and shown in the attention panel and in the brief. Delivery to Teams or mail comes later.

An exploratory answer can be pinned too. It keeps its label and its SQL.

## 8. Act and close

### 8.1 Raising a task

From any figure, chart point, answer, pin or room. The form is pre-filled:

- **Linked KPI**: the measure, the filters and the clicked cell, for example collections against plan for one project in October.
- **Value when raised**: saved with its publication and as-of date.
- **Target**: a direction and a threshold, for example at least 90 percent.
- **Owner and watchers, suggested**: from the KPI's owning department in the catalogue and the people attached to the business and project in `dim_person`. The person raising the task confirms or changes them; nothing is assigned without that.
- Title, note and due date.

### 8.2 Closing

| State | Meaning |
|---|---|
| Open, In progress | Set by the owner |
| Done, awaiting figure | The owner says the work is done; the KPI has not reached its target |
| Closed, verified | The owner says done and the KPI has reached its target on a later load |
| Figure moved | The KPI reached its target but the owner has not marked the work done; shown to the watchers |
| Cancelled | With a reason |

At every publication each open task's KPI is read again and the state is updated. A task cannot be closed by hand while its figure has not moved; it can only be cancelled with a reason. This is the rule from the meeting: "if it's not showing the difference, the task is not closed" (L434).

### 8.3 Board and chart

One column per state. A card shows the value when raised, the value now and the distance to target, as in the bar at the foot of the proposal's Figure 1. The linked chart carries a marker at the load where the task was raised and another where it closed.

### 8.4 The TAI task registry

Tasks are read and written through one interface with two implementations: a local table now, and the TAI task registry through the Brain's API later. The KPI link, the saved value and the verification stay in Syncra; the task, its owner and its status would live in TAI, so the CEO sees one task list (L290).

## 9. Rooms

A room is opened on one figure or chart. It has three parts, as in the proposal's Figure 1.

- **Shared chart.** Everyone sees the same chart, pinned to the publication it was opened on, with a control to move to the latest load. Numbered pins sit on its points.
- **Thread.** Messages from the members. A message can carry evidence: a saved query result or a drill selection. Evidence shows as a numbered chip that matches a pin on the chart and opens the source panel. A decision is a marked message and can raise a task.
- **Private side panel.** An Ask conversation that starts from the room's KPI and filters and is visible only to its owner. Any answer in it has three actions: **Move to room**, **Pin** and **Create task**.

"No statement without a figure" is applied this way: a message with no evidence is allowed but is marked as a comment, and a decision cannot be recorded unless the thread holds at least one piece of evidence.

Room updates reach the other members through the event stream already used for job progress, with polling as the fallback. Two people do not edit the same text at once in this design, so Yjs is not needed yet.

## 10. People and access

A small set of local personas, chosen from the profile menu: CEO, CFO, finance manager, head of sales, collections lead, project finance lead. Each has a list of businesses and projects. The list is written into the transaction-local settings beside the batch and the filters and applied by the views, so access is enforced in the database for views, Ask, drill, reports, pins and rooms alike.

This is not authentication. It exists so that tasks have owners, rooms have members and the access rule can be shown and tested. Entra sign-on replaces the persona menu later and feeds the same settings. The guard in `app/config.py` that refuses any non-local mode stays.

## 11. Model endpoint

The proposal commits that finance questions never go to an outside model. The adapter already uses the plain OpenAI SDK with a base URL, key and model name from the environment, so pointing it at the Brain's gateway is configuration plus two changes:

- a setting to use chat completions instead of the Responses API, which not every local gateway serves;
- the embedding size, once fixed at 3,072 in the schema, the settings and the adapter. Migration 011 lets the column hold any size and `EMBEDDING_DIMENSIONS` sets it, so a local embedding model (mxbai-embed-large on Ollama, 1,024 dimensions) needs only `make context` to re-index. Without vectors, retrieval falls back to keyword search.

Development on the sample ledger can keep the Azure deployment, since no real figure is in it. Real data is loaded only where the endpoint is the local gateway, and the Data and meaning page shows which endpoint is in use.

## 12. Changes to the code

### 12.1 Backend

| File | Change |
|---|---|
| `migrations/versions/008_finance.py` | Finance tables, scoped views, reader grants; the reader loses the three orders views |
| `migrations/versions/009_workspace.py` | Pins, dashboards, alerts, tasks, task events, rooms, room messages, personas |
| `app/domain.py` (new) | One descriptor read from the registry: views, columns with role, unit and kind, filter keys, labels. Replaces the constants in `query.py`, `db.py`, `contracts.py`, `analytics.py`, `semantics.py` |
| `app/semantic_model.py` (new) | Measures, dimensions, the compiler, drill queries |
| `app/sql_semantics.py` | Rewritten on the descriptor. Allows differences and ratios of same-unit sums, text CASE, date differences, ABS, running totals by period. Rejects a balance summed across periods and mixed currencies. The forbidden-label list goes |
| `app/ingestion.py` | Replaced by the finance file-contract loader |
| `scripts/sample_ledger.py` (new) | The seeded generator |
| `app/reconcile.py`, `app/watch.py` (new) | Sections 6.6 and 6.7 |
| `context/dashboards/*.yaml` (new) | The nine standard views as dashboard specifications; these are the templates |
| `app/dashboards.py` (new) | The specification schema, its validation against the compiler, execution of a specification, generation from a template and an instruction, revisions |
| `app/analytics.py` | Reduced to running a dashboard specification; provenance comes from the measure |
| `app/workflows.py` | Finance prompts; the router chooses a route; the planner emits a compiler request before it may write SQL; the orders shortcuts go; insight breakdowns use the measure's first drill dimension; the brief is rebuilt; a dashboard-generation path is added |
| `app/ai.py` | Finance prompt; period and bucket labels tokenised; money formatted on substitution; the currency rule reads the unit from metadata; endpoint settings |
| `app/capabilities.py`, `app/choices.py` | Finance vocabulary; dimensions from the descriptor; the directory-scope logic goes |
| `app/daily_focus.py`, `app/delivery_dates.py`, comparisons in `app/evidence.py` | Removed |
| `app/reports.py`, `app/templates/report.html` | International grouping, AED, branding, the three new chart forms, Excel export |
| `app/api/` | `finance.py` (views, drill, catalogue, loads, controls, Watch), `dashboards.py` (templates, create from a prompt, revise, save, export), `pins.py`, `tasks.py`, `rooms.py`; the orders endpoints go |
| `app/worker.py` | Job kinds `dashboard` and `dashboard_revision`, handled like `report` and `report_revision` |
| `app/jobs.py` | The fixed user becomes the current persona |
| `app/oracle.py`, `scripts/verify_data.py`, `scripts/evaluate.py`, `context/*.yaml` | Finance |
| `tests/` | Engine tests kept; every test asserting an order figure rewritten on the sample ledger's oracle |

### 12.2 Front end

| File | Change |
|---|---|
| `App.tsx`, `index.html` | Brand and customer strings; navigation; landing page; attention panel shows alerts and tasks awaiting their figure |
| `lib/format.ts` | Money, international grouping, Asia/Dubai; labels come from the backend |
| `lib/workspace.tsx`, `components/Filters.tsx` | Filter fields from the backend descriptor; period range; load selector |
| `components/ChartCard.tsx` | Waterfall, stacked bar, bars with a line, vertical bars; a click passes the point clicked; palette from tokens; unit in tooltips |
| `components/DashboardView.tsx` (new) | The one renderer for a dashboard specification: sections, tiles, charts, tables, with drill, source, pin and task actions |
| `pages/DashboardPage.tsx` → `FinancePage.tsx` | The standard views drawn by the renderer; the chart-id whitelist goes |
| `pages/DashboardStudioPage.tsx` (new) | Templates, saved dashboards, and the studio: conversation, revisions and preview, on the mechanics of `ReportsPage.tsx` |
| `components/SourcePanel.tsx` (new) | Section 6.4, extending the insight drawer's target |
| `pages/MyDashboardPage.tsx`, `TasksPage.tsx`, `RoomsPage.tsx`, `DataPage.tsx` (new) | Sections 7.4, 8, 9, 7.1 |
| `pages/BriefPage.tsx` | Rebuilt on sections the backend declares; no KPI ids in the code |
| `lib/contracts.ts` | Drill, pin, alert, task, room and control schemas; the comparisons schema goes |
| `components/DeliveryFocus.tsx`, the Data guide dialog, per-chart captions | Removed |
| `e2e/`, unit tests | Rewritten on the sample ledger |

## 13. Build plan

Each increment leaves an application that opens and can be shown.

| # | Increment | Checked by |
|---|---|---|
| F0 | Engine seam: descriptor, money format, Asia/Dubai, branding; orders domain removed | Engine tests pass on the descriptor |
| F1 | Finance schema, file contract, sample ledger, import, control totals | The oracle recomputes every control total from the CSV files and matches SQL exactly |
| F2 | Semantic model, compiler, catalogue, KPI observations | A balance is never summed over periods; currencies never mix; every catalogue KPI equals the oracle |
| F3 | Dashboard specification and renderer; views 1 to 5 written as templates; new chart forms; filters | Each tile equals the oracle; browser test per view |
| F4 | Source panel and drill, download | The drilled rows sum to the figure, for every KPI |
| F5 | Dashboard studio: a dashboard from a template and a prompt, revisions, save, PDF | A set of 20 instructions: every figure on a generated dashboard equals the oracle; an instruction outside the catalogue is left out and reported, never invented; a saved dashboard shows new values after the next load |
| F6 | Ask with three routes; insights and reports on finance | A 40-question set: certified answers equal the oracle every time; route and KPI choice measured separately |
| F7 | My dashboard: pins and alerts | A pin shows the new value after the next load; the planted alert fires on load 2 |
| F8 | Views 6 to 9, reconciliation and Watch screens, brief | Planted bank and VAT cases appear; a broken control marks its KPIs |
| F9 | Personas and access | A persona never receives a row outside its businesses, on any endpoint |
| F10 | Tasks, board, verification at load | The planted collections case: raised on load 1, done on load 2, closes on load 3 |
| F11 | Rooms | Two personas in two windows: evidence moved from a side panel appears in the other with its pin |

F0 to F4 are the financial dashboard Taj asked to see. F5 is the dashboard built from a prompt. F6 and F7 complete what was described on the call. F10 and F11 are what the Fabric proposal does not have.

The studio comes before Ask for two reasons. It is the feature asked for by name, and it is the smaller piece of work: it needs one structured model call and the compiler, and none of the rewritten meaning rules that the exploratory route depends on.

To run the studio, Ask and the brief live, a model endpoint and key are needed in `.env`; this machine has none. Standard views, saved dashboards, drill, pins, alerts, tasks and rooms need no model.

## 14. Decisions for you

| # | Decision | Recommendation | Why |
|---|---|---|---|
| 1 | What must be ready for the meeting with Venkat and Yousuf | F0 to F5: standard views, drill, and a dashboard built from a prompt. Then Ask and pins if the date allows | These are what Taj asked to see and what you marked as crucial. Tasks and rooms are stronger as the second showing than as a half-built first one |
| 1a | Model endpoint for the prototype | An Azure key in `.env` on the machine that runs the demonstration | The studio cannot be shown without a model. Nothing else in F0 to F4 needs one |
| 1b | What a generated dashboard may contain | Catalogue measures only; anything else is left out, reported, and offered to Ask | Every figure on a dashboard stays compiler-generated and labelled. The alternative, model-written SQL inside a dashboard, is more flexible and is the thing that fails as questions get harder (L346 to L348) |
| 2 | Data | Sample ledger through the file contract, labelled as sample on every screen | There is no finance data and no ERP access. The contract is the handover point for the real extracts |
| 3 | The orders domain on this branch | Replace it; `main` keeps the TRACON demonstration | The validator, prompts and screens are orders-specific throughout. Keeping both doubles the rules and the tests |
| 4 | Analytics store | Stay on PostgreSQL for the prototype | The guard, the read-only role, the scoped views and pgvector depend on it. The proposal names ClickHouse and dbt; that move belongs with real volumes |
| 5 | Model for development | Azure on the sample ledger only; the local gateway before any real figure | Keeps the prototype moving without breaking the on-premises commitment |
| 6 | Landing page | Finance overview | It answers the first question asked and loads without a model |

Needed from Fakhruddin's finance team, none of it blocking the prototype: the list of businesses and legal entities; the fiscal year; whether escrow cash is reported apart from free cash; the definition of cash exposure; the dashboard template they want; an owner for each KPI; one period of the ERP's own trial balance and ageing reports to reconcile against.

## 15. Risks

- **The sample ledger is cleaner than the ERP.** Real charts of accounts, part-allocated receipts and manual journals will break assumptions made here. Expect F1 to be reopened when real extracts arrive.
- **A prototype on sample figures can be read as a claim about their data.** The label on every screen and export is there for that reason, and no KPI is shown as certified.
- **Definitions are proposals.** Cash exposure, free cash and collections against plan are finance decisions.
- **The certified route depends on the model choosing the right KPI.** A wrong choice is a correct figure for the wrong question. The answer therefore always names the KPI and filters it used, and the test set measures the choice separately from the arithmetic.
- **A dashboard from a prompt is only as wide as the catalogue.** With some twenty-five measures the first version will refuse instructions a finance user considers obvious. Each refusal is recorded with its instruction, so the list of what to add to the catalogue comes from use.
- **Rewriting the meaning rules loosens a guard that was deliberately strict.** The new rules need their own rejection tests before the exploratory route is switched on.
- **A full copy per load** is acceptable for a sample and not for years of ledger.
- **Personas are not security.** Nothing with real figures should be reachable until sign-on is in place.
