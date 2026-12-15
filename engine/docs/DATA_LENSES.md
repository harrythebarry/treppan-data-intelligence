# Data lenses — first version

Status: built (first version) · Owner: Treppan Finance · Date: 21 Nov 2026

## 1. What this is

A **data lens** is a standing objective that watches the ledger on every load and reports what it
finds about one kind of risk or opportunity. Each lens checks every layer of the organisation
(group, business, entity, project) because a problem can stay hidden at group level. It
reports the problem at the layer where someone can act on it, and it remembers its findings
from one load to the next.

Lenses follow the same rule as claim checking (`app/claims.py`): **code detects, measures and
decides; the model only explains.** A lens never produces a figure, a severity or a verdict
from a model call. If no model is available, a lens run still completes and its findings use
headlines written by code.

The first version ships four lenses, chosen so that each core mechanism is used at least once:

| Lens | Polarity | What it proves out |
|---|---|---|
| `liquidity_runway` | risk | Figures derived from measures, threshold bands, trust passed down from payables controls |
| `cash_opportunities` | opportunity | Opportunity polarity, evidence taken from drill rows |
| `collections_watch` | risk | Finding where a problem sits in the hierarchy, findings opening and resolving across loads |
| `restatements` | trust | Comparing one load with another, which only a system holding full dated copies can do |

## 2. Goals and non-goals

**Goals**

1. Every load that is activated runs every lens once. Activating the same load again does not
   create duplicate runs.
2. Findings are deduplicated across loads. They open, persist, escalate, resolve themselves and
   can be dismissed, and every change is recorded as an event.
3. Every finding carries its evidence: the requests run, the datasets, the breakdown that
   locates it, and the trust state of the measures it uses.
4. The daily brief and a new Lenses page show findings, limited by each person's access and
   by each lens's attention budget.
5. A finding can be turned into a task. The existing task mechanics then tell us whether the
   action worked.

**Not in this version**

- Lens authoring in the UI or from Ask ("watch this"). Lenses are YAML files in the repo.
- Investigations chosen by the model (the model deciding which dimension to explore next).
  In v1 the investigation is fixed: the lens's layers, then the measure's `drill_path`.
- A drift detector (slow trends). There are only three sample loads, so it would have
  nothing to work on. It comes in v2 with a monthly series inside each load.
- Early-payment discount opportunities. The payables data carries no discount terms.
- Restatement findings putting measures under review in `measure_states`. That feedback
  comes in v2, once false-positive rates are known.
- Lenses for other departments. The format is neutral by design (§11), but v1 is finance only.
- Notifications outside the app (email, Teams).

## 3. Concepts

| Term | Meaning |
|---|---|
| Lens | A YAML file: objective, polarity, owner, layers, figures, checks, materiality, budget |
| Check | One detector applied to one figure inside a lens |
| Run | One lens evaluated on one publication (`ops.lens_runs`) |
| Signal | What one check produced for one slice in one run, whether or not it fired (`ops.lens_signals`) |
| Finding | A signal that fired, persisted across runs under a fingerprint (`app.findings`) |
| Slice | The dimension members a signal is about, e.g. `{business: Development, project: Treppan Tower}` |
| Fingerprint | `lens_id : check_id : slice : window_key`, which identifies a finding across loads |
| Impact | The size of a signal in AED. It is used for materiality and ranking, never a z-score |

## 4. Lens definition

### 4.1 Location and loading

- Lens files go in `context/lenses/*.yaml`, one lens per file.
- `app/domain.py` loads them like the library templates (`library_templates()`) and exposes
  them as `Model.lenses`, keyed by id.
- At publish time `app/semantics.py` validates every lens against the model, the same way it
  checks templates (§4.4). An invalid lens fails the publish.
- `scripts/check_templates.py` is extended (or a sibling `scripts/check_lenses.py` is added)
  so CI checks lenses too.
- Each run records `lens_version`, the sha256 of the lens file, so a finding can be traced
  to the exact definition that produced it.

### 4.2 Schema

```yaml
id: collections_watch                 # unique, snake_case
title: Collections against plan
objective: Every project collects at least 90% of the instalments due in each month.
polarity: risk                        # risk | opportunity | trust
owner: Receivables                    # shown on findings; matches registry owner names
materiality_aed: 1_000_000            # signals below this impact never become findings
budget: 3                             # at most this many findings shown in the brief per load
layers: [business, project]           # filter dimensions on the organisation hierarchy, top first
use_figures: null                     # or another lens id whose `figures` are reused
trust_from: []                        # extra measures whose review state this lens inherits

figures:                              # optional named figures; see 4.3
  name: {measure: MEASURE_ID, window: <window>, filters: {}}
  derived_name: "a - b"               # arithmetic over other figures: + - * / and parentheses

checks:
- id: monthly_collections_below_plan
  detector: threshold                 # threshold | change | mix | restatement
  figure: <figure name> | measure: <MEASURE_ID>
  window: <window>                    # when `measure` is used directly
  bands:                              # threshold only; the first band that matches wins
  - {lt: 90, severity: watch}
  impact: <figure name or measure>    # how big the signal is, in AED
  headline: "{slice} collected {value} of {window} plan; {impact} short"
```

### 4.3 Windows and figures

A window resolves to `date_from`/`date_to` against the load's `as_of`, then goes to
`MetricRequest` unchanged. Every window that resolves to an open-ended range is already
supported by `semantic_model.dates_for`.

| Window | Resolves to | Use |
|---|---|---|
| `as_of` | no dates (balance as of the load) | balances |
| `{due_through_days: N}` | `date_to = as_of + N`, no `date_from` | projections that include overdue items |
| `{due_between_days: [a, b]}` | `as_of + a` … `as_of + b` | projections that exclude arrears |
| `{complete_months: N}` | each of the last N calendar months that ended on or before `as_of`, one signal each | monthly flows and ratios |
| `{period: <preset>}` | `resolve_period(preset, as_of)` | any preset the compiler knows |

Rules for figures:

- A derived figure is parsed with a small arithmetic parser: `ast` with numbers, names and
  `+ - * /` allowed, nothing else. Never `eval`.
- Division by zero or by a negative denominator makes the figure `null`, and a check on a
  null figure does not fire.
- A derived figure is a projection if any of its inputs is one. Its trust state is the
  weakest state among its inputs (§6.2).

### 4.4 Validation (at publish)

Publishing fails with a message naming the lens if any of these hold:

- An unknown measure, figure or detector, or a figure that refers to itself.
- A layer that is not a `filter: true` dimension available on the view of every measure the
  lens uses (`Model.measure_dimensions`).
- A `window` that does not fit the measure kind: a balance with a date range, or a flow
  without one.
- `bands` on a detector other than `threshold`, or an `impact` that is not in AED.
- A headline placeholder that is not one of `{slice} {value} {threshold} {window} {impact}
  {previous} {delta}`.

## 5. The four lenses

### 5.1 `liquidity_runway` (risk, Treasury)

> Free cash covers the next 13 weeks of committed outflows.

```yaml
layers: [business]
materiality_aed: 2_000_000
budget: 2
trust_from: [AP_OPEN, CASH_BALANCE]   # SCHEDULED_* carry no controls of their own
figures:
  free_cash:    {measure: FREE_CASH, window: as_of}
  payments_13w: {measure: SCHEDULED_PAYMENTS, window: {due_through_days: 91}}   # includes overdue
  receipts_13w: {measure: SCHEDULED_RECEIPTS, window: {due_between_days: [1, 91]}}  # excludes arrears
  net_need:     "payments_13w - receipts_13w"
  coverage:     "free_cash / net_need"
checks:
- id: runway
  detector: threshold
  figure: coverage
  bands:
  - {lt: 1.0,  severity: high,  impact: "net_need - free_cash"}
  - {lt: 1.25, severity: watch, impact: "1.25 * net_need - free_cash"}
  headline: "{slice}: free cash covers {value}× the next 13 weeks' net outflows"
- id: runway_shrinking
  detector: change
  figure: coverage
  compare: previous_load
  fires_when: {falls_by: 0.2}
  only_when: {lt: 2.0}                # a fall from 24× to 10× cover is not a risk
  impact: "(previous - value) * net_need"
```

Design decisions:

- Overdue payables count toward the need. Overdue receipts do not count toward cover. This is
  deliberately prudent; arrears are uncertain.
- `net_need ≤ 0` means receipts exceed payments. Coverage is then `null` and the check does
  not fire. The cash is picked up by `cash_opportunities` instead.
- Coverage by business assumes each business funds itself. See open question Q1.

### 5.2 `cash_opportunities` (opportunity, Treasury)

> Find cash the group can put to work or release.

```yaml
use_figures: liquidity_runway
layers: []                         # surplus cash is a group treasury decision
materiality_aed: 5_000_000
budget: 2
checks:
- id: idle_free_cash
  detector: threshold
  figure: surplus
  bands: [{gt: 0, severity: info}]
  impact: surplus
  headline: "Free cash is {impact} above 13 weeks' net outflows plus a 25% buffer"
- id: blocked_vat_refunds
  detector: threshold
  measure: VAT_BLOCKED
  window: as_of
  layers: [business]               # a check may narrow the lens's layers
  bands: [{gt: 0, severity: watch}]
  impact: VAT_BLOCKED
  evidence: drill                  # attach drill rows (return, blocked_reason) to the finding
  headline: "{impact} of VAT refunds is blocked in {slice}; clearing the reason releases it"
```

`surplus` is defined in this lens as `"free_cash - 1.25 * net_need"`. A lens may add figures
on top of the ones it reuses through `use_figures`.

### 5.3 `collections_watch` (risk, Receivables)

> Every project collects at least 90% of the instalments due in each month.

```yaml
layers: [business, project]
materiality_aed: 1_000_000
budget: 3
checks:
- id: monthly_collections_below_plan
  detector: threshold
  measure: COLLECTIONS_VS_PLAN
  window: {complete_months: 3}
  bands:
  - {lt: 75, severity: high}
  - {lt: 90, severity: watch}
  impact: COLLECTIONS_SHORTFALL
  explain_with: breakdown          # where the shortfall sits: by the next layer, then milestone
  headline: "{slice} collected {value} of {window} plan; {impact} short"
- id: severe_arrears_rising
  detector: mix
  measure: AR_OVERDUE_90
  of: AR_OVERDUE
  compare: previous_load
  fires_when: {rises_by_pp: 5}
  impact: AR_OVERDUE_90            # impact = AED change in the over-90 bucket
  headline: "{slice}: over-90-day arrears rose to {value} of overdue, from {previous}"
```

Under the business rule *Collections against plan*, collections for a month can rise in a
later load as late receipts arrive. The lens relies on this: a month's finding resolves itself
when its ratio recovers. This is the main lifecycle acceptance case (§10).

### 5.4 `restatements` (trust, Financial control)

> A closed month's figures do not change between loads.

```yaml
layers: [business, entity]
materiality_aed: 250_000
budget: 2
checks:
- id: closed_month_changed
  detector: restatement
  measures: [REVENUE, COST_OF_SALES, OPERATING_COST, CASH_RECEIPTS, CASH_PAYMENTS]
  months: closed_on_previous_load
  tolerance_pct: 0.5
  severity: high
  explain_with: decompose          # what changed between the loads
  explain_by: [account_name, cash_flow_category]
  headline: "{slice} {measure} for {window} changed by {delta} since the load of {previous}"
```

- **Closed months** are the entity-months with `close_status = 'Closed'` in `v_period_close`
  on the *previous* load. Months that have ended but are still open are not checked, because
  late postings to them are normal.
- `COLLECTIONS_*` measures are excluded on purpose: they move between loads by design.
- The sample ledger has no planted restatement. A test fixture adds one (§10).

## 6. How a run works

### 6.1 Triggers and identity

- **On activation.** `activate_load` (`app/api/core.py`) and the activate branch of publish
  (`app/semantics.py`) both call `lenses.schedule_runs(pub)` after their transaction commits.
  It submits one job per lens: kind `lens_run`, payload `{lens_id}`, pinned to `pub`,
  idempotency key `lens:{lens_id}:{publication_id}`.
- **On demand.** `POST /lenses/{id}/run` submits the same job. It needs a full-access persona.
- **No time-based schedule.** Balances and ageing are computed as of the load's as-of date
  (business rule *As-of date*), so nothing changes between loads.
- **Identity and access.** A lens job belongs to whoever activated the load or started
  the run. Every figure is read with the organisation's full access (the scope task
  verification uses), passed explicitly to `run_request` and `drill`, so who triggered a
  run never changes what it finds. Access is enforced when findings are read (§7.2).
  *Changed from the proposal:* no `lens_monitor` persona was needed.
- **Ordering.** `jobs.claim` takes people's requests before lens runs, and runs the jobs of
  one lens one at a time, oldest first, so findings move load by load.

### 6.2 Pipeline

`app/lenses.py` builds on `claims.Evaluator`, which already caches requests and implements
`grouped` and `decompose`. v1 does no refactor.

1. **Resolve.** Load the lens, resolve windows against `pub.as_of`, and compute
   `lens_version`.
2. **Read trust.** Call `measure_states(pub)` for every measure the lens uses plus
   `trust_from`. The run's trust state is the weakest state found, ordered
   `under_review < projection < draft < reconciled`. The reasons (failed control, Watch item)
   are copied onto every signal.
3. **Evaluate each layer.** For each check and for each layer prefix (group;
   `[business]`; `[business, project]` …), run one grouped `MetricRequest` per input measure
   with `group_by` set to that prefix. The ancestors come back in the same row, so each child
   knows its parent. Ratios are computed from grouped numerator and denominator so the
   arithmetic matches `claims.RATIOS`. Every evaluated slice is written as a signal, fired or
   not. That history is what the finding page charts.
4. **Detect.** Apply the detector (§6.3). A signal fires when the detector matches and
   `impact_aed ≥ materiality_aed`.
5. **Locate (top down).** For a fired signal, if its fired children together carry at
   least 60% of its impact, the children replace it, each naming it as context, and each
   child is settled the same way. Otherwise the signal stays, with its largest children
   attached as "spread across N", and every fired signal below it folds into it. A signal
   that fires under a quiet parent starts its own settling: these are the cases the group
   total hides. *Changed from the proposal*, which compared one child at a time: on the
   sample, three Development projects each fell short in October, with Treppan Tower carrying
   56% of the business's shortfall, and the one-child rule would have hidden all three in
   one business finding.
6. **Explain (code).** `explain_with: breakdown` groups the impact measure by the next
   dimension: where a level sits. `explain_with: decompose` calls the claim evaluator's
   `decompose` against the previous load: what changed. The next dimension is the first of
   `explain_by` the measure has, else the next lens layer, else the measure's first
   non-time `drill_path` dimension. `evidence: drill` attaches the first 20 drill rows.
7. **Reconcile findings** (§6.4).
8. **Rank.** Score each finding as `impact_aed × trust_weight × novelty`:
   - `trust_weight`: reconciled 1.0, draft 0.8, projection 0.8, under review 0.5.
   - `novelty`: new 1.0, escalated 1.2, persisting 0.7.

   The top `budget` open findings per lens are marked `surfaced` for this publication.
9. **Narrate (model, optional).** Call `ai.explain(model, objective, evidence_datasets,
   context, task="lens_finding")` for each surfaced finding only, with the narrative rules
   that govern every answer. Phrases with digits from the lens's own words ("13 weeks",
   "25% buffer") and the finding's period label are passed as allowed text; ledger figures
   must still be tokens. Any model error is caught, and the finding keeps its code
   headline with `narrative = null`. The model's output never changes the figures, severity
   or status.

Target: under 30 seconds per lens on the test sample, and under 60 query round trips.

### 6.3 Detectors (pure functions in `app/lens_detectors.py`)

Each detector takes numbers and returns `(fired, severity, impact_aed, values)`. None of them
read the database, so each can be unit tested in isolation.

| Detector | Inputs | Fires when | Impact |
|---|---|---|---|
| `threshold` | value, bands | first band whose `lt/le/gt/ge` holds | the band's `impact` expression, or the check's `impact` |
| `change` | value now, value on comparison load or period | `falls_by` / `rises_by` (absolute) or `falls_by_pct` / `rises_by_pct` holds | the `impact` expression; a signal with impact ≤ 0 does not fire |
| `mix` | part, whole, now and before | share moves by at least `rises_by_pp` / `falls_by_pp` | AED change in the part |
| `restatement` | measure by `(entity, month)` on both loads | `|now − before| > max(tolerance_pct × |before|, 1 AED)` | `|now − before|` |

For `compare: previous_load`, the comparison load is `db.previous_publication(pub)`. If there
is none, the check records signals with `fired = false` and `reason = "no earlier load"`.

### 6.4 Finding lifecycle

Within a run, a finding is keyed by fingerprint.

| Before this run | Signal fired | Result | Event |
|---|---|---|---|
| none | yes | create, `status = open` | `opened` |
| open / acknowledged | yes | `seen_count += 1`, refresh values | `seen` |
| open, seen in 2 consecutive loads, or severity rose | yes | `escalated = true` | `escalated` |
| open / acknowledged | no | `status = resolved`, `resolved_publication_id = pub` | `resolved` |
| dismissed | yes, impact ≤ 1.5 × impact at dismissal | no change | `seen` |
| dismissed | yes, impact > 1.5 × impact at dismissal | `status = open` | `reopened` (detail: "worse since dismissed") |
| resolved | yes | `status = open` on the same row | `reopened` |

A lens's lifecycle only moves forward in `as_of` order:

- A run whose `as_of` is earlier than the latest `as_of` the lens has already reconciled still
  records its signals. It does not change any finding. These are "historical runs" (the demo
  re-activates old loads).
- A second run on the same publication replaces that run's signals and is idempotent with
  respect to findings.

## 7. Data and API

### 7.1 Migration `013_lenses`

```sql
CREATE TABLE ops.lens_runs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  lens_id text NOT NULL, lens_version text NOT NULL,
  publication_id uuid NOT NULL REFERENCES ops.publications,
  job_id uuid, status text NOT NULL CHECK(status IN ('running','succeeded','failed')),
  historical boolean NOT NULL DEFAULT false,
  trust jsonb NOT NULL DEFAULT '{}', stats jsonb NOT NULL DEFAULT '{}', error text,
  started_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz,
  UNIQUE(lens_id, publication_id)
);
CREATE TABLE ops.lens_signals (
  id bigserial PRIMARY KEY,
  run_id uuid NOT NULL REFERENCES ops.lens_runs ON DELETE CASCADE,
  fingerprint text NOT NULL, check_id text NOT NULL, slice jsonb NOT NULL,
  window_key text, fired boolean NOT NULL, severity text, impact_aed numeric,
  values jsonb NOT NULL, reason text
);
CREATE INDEX ON ops.lens_signals(fingerprint, run_id);
CREATE TABLE app.findings (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  fingerprint text NOT NULL UNIQUE,
  lens_id text NOT NULL, check_id text NOT NULL,
  polarity text NOT NULL CHECK(polarity IN ('risk','opportunity','trust')),
  severity text NOT NULL CHECK(severity IN ('high','watch','info')),
  status text NOT NULL CHECK(status IN ('open','acknowledged','dismissed','resolved')),
  escalated boolean NOT NULL DEFAULT false,
  slice jsonb NOT NULL, window_key text, measures text[] NOT NULL,
  impact_aed numeric NOT NULL, headline text NOT NULL, narrative text,
  evidence jsonb NOT NULL, trust jsonb NOT NULL, owner text NOT NULL,
  surfaced_publication_id uuid REFERENCES ops.publications,
  first_publication_id uuid NOT NULL REFERENCES ops.publications,
  last_publication_id uuid NOT NULL REFERENCES ops.publications,
  resolved_publication_id uuid REFERENCES ops.publications,
  seen_count integer NOT NULL DEFAULT 1,
  dismissed_reason text CHECK(dismissed_reason IN
    ('expected','seasonal','known_event','definition_issue','not_material','other')),
  dismissed_impact_aed numeric, dismissed_note text,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON app.findings(status, lens_id);
CREATE TABLE app.finding_events (
  id bigserial PRIMARY KEY,
  finding_id uuid NOT NULL REFERENCES app.findings ON DELETE CASCADE,
  publication_id uuid REFERENCES ops.publications,
  kind text NOT NULL CHECK(kind IN ('opened','seen','escalated','resolved','reopened',
    'acknowledged','dismissed','task_created')),
  actor text NOT NULL, detail jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE app.tasks ADD COLUMN finding_id uuid REFERENCES app.findings;
-- grants to syncra_app as in 012; downgrade raises, as in every migration
```

The built migration (`migrations/versions/013_lenses.py`) also stores `as_of` on runs,
`value`, `previous`, `kept` and `trust` on signals, and `window_label`, `value`, `previous`,
`unit` and `score` on findings; `narrative` is jsonb. `jobs.kind` has no CHECK constraint, so `lens_run` needs no change there. The worker adds a
`lens_run` branch to `handle()`.

### 7.2 Access

The rule is enforced in SQL in `app/api/lenses.py`, never in the frontend. A person sees a
finding only if:

- they see everything (`sees_everything()`); or
- the finding's slice has a `business` in their allowed businesses, and its `project`, if
  present, is in their allowed projects.

Access lists hold project codes and slices hold project names; the check accepts both.
Group-level findings (empty slice) and findings sliced only by entity are therefore visible
to full-access personas only. Otherwise group totals would leak to restricted personas.

### 7.3 Endpoints (`/api/v1`, router `app/api/lenses.py`)

| Method | Path | Returns |
|---|---|---|
| GET | `/lenses` | Each lens: title, objective, polarity, owner, last run on the active load (status, trust), open counts by severity |
| GET | `/lenses/{id}` | Definition and the last 10 runs |
| POST | `/lenses/{id}/run` | 202 and a job (full-access personas only) |
| GET | `/findings?lens=&status=&polarity=&severity=&business=&project=` | Findings visible to the person, ranked by score; `open` by default |
| GET | `/findings/{id}` | Finding, evidence, events, and a signal history for its fingerprint across loads |
| POST | `/findings/{id}/acknowledge` | Finding (`status = acknowledged`) |
| POST | `/findings/{id}/dismiss` | Body `{reason, note?}`; stores `dismissed_impact_aed` |
| POST | `/findings/{id}/task` | Creates an `app.tasks` row through the existing task service on the check's own measure (threshold: the band limit as target; mix: the earlier AED value), and links `finding_id`. A finding on a derived figure, a change or a restatement has no single figure to move: 422 |

Pydantic contracts go in `app/contracts.py` and their mirror in `frontend/src/lib/contracts.ts`.
`docs/API.md` and `docs/ARCHITECTURE.md` are updated in the same change.

### 7.4 Brief

`run_brief` (`app/workflows.py`) adds a table "What the lenses found": the person's visible
findings surfaced on this publication, with polarity, severity, headline, impact and trust.
`BRIEF_QUESTION` gains "and what the data lenses found, risks and opportunities separately".
If any lens run for the publication has not finished, the brief records the pending lenses
in `provenance.lenses_pending` and does not wait for them.

## 8. Frontend

- **Lenses page** (`frontend/src/pages/LensesPage.tsx`, linked from the sidebar): one card per
  lens showing its objective, last run, trust badge and open counts. Below the cards is a
  findings feed with chips for risk / opportunity / trust and severity.
- **Finding card** (`components/FindingCard.tsx`) shows, top to bottom:
  - the headline and the impact in AED;
  - a slice breadcrumb (Group › Development › Treppan Tower);
  - the trust badge and its reasons, using the existing sign-off styling;
  - the decomposition chart, reusing the `ClaimView` rendering;
  - the signal history across loads as a small line chart;
  - the event timeline;
  - actions: Acknowledge, Dismiss (with a reason select), Create task, and Check a claim
    about this, which opens Ask with the headline as a claim.
- **Brief:** a "What the lenses found" section that links each item to its finding.
- Layout follows the bento workspace already in `styles.css`.

## 9. Delivery plan

| Step | Scope | Done when |
|---|---|---|
| 1 | Lens schema, loader, validation, `check_lenses`; detectors with unit tests | Four lens files validate; detector tests pass |
| 2 | Migration 013, `app/lenses.py` pipeline, worker branch, activation trigger | Integration tests in §10 pass for collections and restatements |
| 3 | Liquidity and opportunities lenses, trust inheritance, ranking, narration | All §10 tests pass, including with the model unavailable |
| 4 | API, access rules, brief integration, docs | API and access tests pass; brief shows findings |
| 5 | Lenses page, finding card, brief section | Vitest tests pass; demo walk-through across three loads |

## 10. Acceptance tests

All tests run against the three test loads (2026-10-31, 2026-11-10, 2026-11-17) with
`tests/fakes.py` standing in for the model.

**Unit tests** (`tests/test_lens_detectors.py`)

1. Each detector: boundaries of each band, the `null` figure, impact ≤ 0, and the restatement
   tolerance at exactly 0.5%.
2. Derived figures: arithmetic, division by zero, and rejection of any name or operator
   outside the whitelist.

**Integration tests** (`tests/test_lenses.py`)

3. **Runs.** Activating each load submits exactly one `lens_run` per lens. Activating the same
   load again submits none. The run that follows is idempotent.
4. **Collections lifecycle.** The Treppan Tower October collections finding
   (`monthly_collections_below_plan`, slice project = Treppan Tower, window 2026-10) is:
   - `opened` on load 1;
   - `escalated` on load 2;
   - `resolved` on load 3, matching the planted fact that the ratio crosses 90% on the third
     load.

   The finding sits at project level, not business level, and carries a breakdown by
   milestone. The test sample is about an eighth of the full ledger, so the tests lower the
   floors; the defaults are set for the full ledger.
5. **Trust inheritance.** On load 2 (payables control fails), every `liquidity_runway` signal
   has trust `under_review`, with the reason "Control failed: Payables open items equal the
   control account". On loads 1 and 3 it does not.
6. **Opportunity with evidence.** On load 3, `blocked_vat_refunds` fires. Its impact equals
   `VAT_BLOCKED` from `FinanceOracle`, and every evidence row has a `blocked_reason`.
7. **Figures match the oracle.** Free cash, the 13-week payments and receipts, and coverage
   for the group and each business equal values computed independently with
   `FinanceOracle`.
8. **Restatement.**
   - The unaltered sample gives zero `restatements` findings.
   - Load 3 with one operating-cost line in a closed September month raised by
     AED 400,000 (changed in the test, then restored) gives one finding:
     - localised to that line's entity;
     - impact equal to AED 400,000;
     - severity high;
     - with a decomposition by account whose top row carries the AED 400,000.
9. **Access.** A persona restricted to one business sees only findings in that business. It
   never sees a group-level or entity-only finding, and `GET /findings/{id}` on a hidden
   finding returns 404.
10. **Dismissal.** A dismissed finding stays dismissed when it fires again at 1.4× its impact
    at dismissal, and reopens at 1.6× with a `reopened` event.
11. **Historical runs.** Re-activating load 1 after load 3 records a historical run and
    changes no finding.
12. **No model.** With the model raising on every call, all runs succeed, findings have code
    headlines, and `narrative` is null.
13. **The model cannot change figures.** The narration for a finding passes the existing
    narrative evidence check (`ai.narrative_evidence`). A fake narrative that contains a
    figure not in the evidence is rejected, and the finding keeps its headline.
14. **Validation.** A lens with an unknown measure, a layer the measure's view lacks, or a
    disallowed expression fails publish with a message naming the lens.

## 11. Extending to other departments

Nothing in the lens format names a finance concept. A lens binds to the semantic model's
measures, dimensions, `good` polarity, hierarchies and identities. Any department that
publishes a model with those parts can have lenses: sales (absorption against plan, broker
win rate), facilities (work-order backlog, SLA breaches), HR (overtime cost, hiring against
schedule), procurement (vendor concentration, unit-price drift).

Two v1 choices keep that door open:

- `impact` is defined in AED. Generalising means a per-model `impact_unit`.
- `layers` must come from a declared hierarchy.

Lenses that span departments are left for after v2. One example: findings from different
lenses that share a slice in the same load, grouped as a "situation".

## 12. Open questions

| # | Question | Default in v1 until answered | Who decides |
|---|---|---|---|
| Q1 | Is cash pooled across businesses? If it is, runway by business is misleading | Compute both levels; label business-level findings "assumes the business funds itself" | CFO / Treasury |
| Q2 | Materiality floors per lens | Values in §5 | CFO |
| Q3 | Should a restatement in a closed month put the measure under review (as Watch does)? | No (v2) | Financial control |
| Q4 | Plant a restatement in the sample generator for the demo, or keep it to a test fixture? | Test fixture only, so that existing planted facts and oracle tests stay unchanged | Product |
| Q5 | Who may edit lens files and thresholds? | Code review on `context/lenses/` | Finance systems |
| Q6 | Cash exposure is a proposed definition. Should a lens use it before sign-off? | Not used in v1 | CFO |
