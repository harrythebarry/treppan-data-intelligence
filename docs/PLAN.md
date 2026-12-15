# Treppan Data Intelligence: build plan

Status: v1, 15 December 2026. Written before any build agent ran.

This repo combines two things that exist separately today:

| Source | What it is | What we take |
|---|---|---|
| `Decision-Intelligence/` (Treppan Finance on Syncra OS) | A working finance engine: FastAPI, a worker, PostgreSQL with pgvector, about 525 tests. Finance store, KPI catalogue, compiler, nine finance views, drill to the transaction, Ask on three labelled routes, claim checks, lenses, rooms, tasks, reports, the brief, the connector portal | The whole backend, as `engine/`. Its screens for the finance views, Ask, the studio, reports, the brief, loads and connectors |
| Brain's Data Intelligence app (`frontend/src/data`, `frontend/src/features/data`) | The four-module application on sample data only: Home, Databoards, Data Lens, Datarooms, Evidence Intelligence, Admin. Typed repository contracts with a mock and an HTTP implementation | The whole app, as `web/`. Its typed contracts become the product API the engine serves |

The scope is the execution plan `TDI_Plan_v1.0.docx` (six sprints, 14 December 2026 to 5 March 2027) and the ask in
`TDI.pdf`. This plan covers the engineering in sprints 1 to 4. It does not replace that document: dates, milestones and
acceptance points are the execution plan's.

## 1. What "done" means here

The repo is ready to take to production for Fakhruddin when all of these hold. Each is checked by a test or a run, named
in section 7.

1. Every route refuses a call with no valid sign-in, and a route that is not on the route list does not exist.
2. Nobody gets a figure their access does not cover: in a screen, an answer, an export, a notification, a log or a URL.
3. Code computes every figure. A model chooses and explains, and never writes a number.
4. The four modules work end to end on the engine's data, core and extended scope, through the same typed contracts the
   app already has.
5. A task raised from a figure is created in Brain and verified by the figure, with no figure stored in the task.
6. Every write is audited, versioned, idempotent and reversible where the feature list says so.
7. It deploys: images, manifests, a migration job, scheduled loads, backups with a restore drill, monitoring, CI that
   runs the tests.

## 2. What is outside this repo

These are in the execution plan but are not code in this repo. Each is a dependency with an owner there.

| Item | Why it is outside | What this repo provides instead |
|---|---|---|
| ERP and finance-system extracts, reconciliation, KPI sign-off | Needs Fakhruddin's systems, data owners and the finance team | The load contract, the connector portal, reconciliation controls, the sign-off workflow, and the labelled sample ledger until real data lands |
| Wiring into the Brain repository | The Brain repo is a separate codebase with its own release | `brain-side/`: the forwarder and the integration API as a drop-in package with tests, and the exact wiring steps |
| Cluster provisioning, secrets, DNS | Fakhruddin IT and whoever runs the clusters | Manifests, a secrets template, a network policy, the runbook |
| The local model measurement on 40 and 150 questions | Needs the Brain gateway's local model and Fakhruddin's question set | The evaluation harness, runnable against any OpenAI-compatible endpoint; certified-only Ask as the fallback (decision 1 of the execution plan) |
| First-user testing, training, sign-offs | People | Test scripts per milestone in `docs/acceptance/` |

## 3. Architecture in one page

Full detail and the decisions are in `docs/ARCHITECTURE.md`.

```
Browser ── Brain tab ──opens──► Data Intelligence tab  (web/, served at /data/ on Brain's origin)
                                   │ Brain session (one sign-in)
                                   ▼
Brain backend
  data_proxy (brain-side/)   listed routes only · signs a 60 s person token · forwards
  integration API            people, org, tasks, notifications, context search   ◄── engine calls it (service credential)
                                   │
                                   ▼   no public route; network policy allows Brain only
Data engine (engine/)        API + worker, PostgreSQL with pgvector, object storage for exports
  platform kernel            actor, token check, permissions, route list, audit, outbox, idempotency, versions, soft delete
  finance core               loads, controls, catalogue, compiler, finance views, drill, evidence  (from Decision-Intelligence)
  product API  /api/data/v1  figures · boards · lenses and signals · rooms · cases and evidence · access · ask · home · search
  engine API   /api/v1       finance views, studio, reports, brief, loads, connectors            (from Decision-Intelligence)
  MCP (read only)            the same figures for assistants, under the asker's access
```

In development `devbrain` stands in for Brain: it signs people in from a seed file, signs the same token, forwards the
same listed routes and serves the same integration API. So the local stack exercises the production path. The engine
refuses to start in production with `devbrain` or local personas configured.

## 4. Repo layout

```
engine/          the data engine (Python 3.12, FastAPI, worker). app/ is the package
  app/platform/    kernel: actor, auth, permissions, route list, errors, audit, outbox, idempotency, lifecycle
  app/modules/<m>/ one folder per product module: router.py, service.py, schemas.py, settings.py
  app/brain/       the client for Brain's integration API
  app/mcp/         the read-only MCP server
  migrations/      alembic; one pre-allocated revision per module
  tests/           tests/<module>/ per module, plus the existing suite
web/             the Data Intelligence application (React 19, Vite, TypeScript)
brain-side/      what goes into Brain: data_proxy and the integration API, plus devbrain for local runs
deploy/          Dockerfiles, compose, Kubernetes manifests, CI, backup and restore
docs/            this plan, the architecture, contracts, acceptance scripts, the runbook
harness/         how the build agents are defined, run and costed (section 6)
```

## 5. Workstreams

Each workstream is one build agent with a definition in `harness/subagents/`. A workstream owns its paths; nobody else
writes there. "Maps to" names the execution plan's sprint.

### Wave 1: foundations (run in parallel)

| Id | Workstream | Delivers | Maps to | Model |
|---|---|---|---|---|
| `kernel` | Engine platform kernel and security | Fail-closed sign-in from Brain's signed token; one actor object replacing personas; scope grants in the database views (a company, or named projects of a company); permissions and the route list; problem+json errors; idempotency; versions and `If-Match`; soft delete and restore; append-only audit and request log; outbox; production start guards; the unprotected routes closed; the stored-results rule; the module loader and the pre-allocated migrations | Sprint 1 foundation, sprint 2 access | Opus |
| `brain-bridge` | Brain forwarder, integration API, devbrain | `brain-side/`: the forwarder (listed routes, token signing, per-person limits), the integration API contract and router, devbrain; `engine/app/brain/`: the client; contract tests both ways | Sprint 1 foundation, sprint 2 tasks in Brain | Opus |
| `web-shell` | The standalone web application | `web/` built from Brain's Data app: build, session from Brain (or devbrain), the fetch layer, real mode on the HTTP repositories, mocks kept for tests only, phone width, served under `/data/` | Sprint 1 frontend | Sonnet |
| `ops` | Deploy, CI and operations | Images, compose for the local stack, Kubernetes manifests (API, worker, migration job, scheduled load, backup), network policy, secrets template, CI that runs every suite, restore drill, monitoring, the runbook | P1 production ready | Sonnet |

### Wave 2: the shared core (after wave 1)

| Id | Workstream | Delivers | Maps to | Model |
|---|---|---|---|---|
| `figures-access` | Figures, access model and Home | The product API's shared part: KPIs, figures, widgets and their data, dimensions, export, evidence on a figure; roles against domains with four levels and part rights, effective access, who can see, preview as; Home (summary, followed, needs you, the daily bundle capped at five) | Sprints 1 to 3 | Opus |
| `finance-port` | Finance screens in the app | The nine finance views with filters and drill-down in place, the source panel, the studio, reports, the brief, loads, catalogue, controls, source changes and the connector portal, moved into the app's frame | Sprint 1 Databoards core | Sonnet |

### Wave 3: the four modules and Ask (run in parallel)

Started in two halves, three agents each. `data-lens`, `databoards` and `admin-sources` first, then `datarooms`,
`evidence` and `ask-mcp`: rooms and cases raise and read tasks, which `data-lens` builds. Each agent works on its own
copy of the database and its own ports (`harness/scripts/lane.py`). One gate covers the whole wave.

| Id | Workstream | Delivers | Maps to | Model |
|---|---|---|---|---|
| `databoards` | Databoards | Boards, pages, tiles; templates; from a sentence; shape by prompt; follow, duplicate, transfer; publish to a department, company or group; certified boards; version history; saved filter sets; exports; scheduled sending and the weekly brief | Sprint 1, sprint 2 | Opus |
| `data-lens` | Data Lens and tasks in Brain | Lenses in the app (create, edit, propose, approve, pause, snooze); signals and their history; alerts; watches; "tell me when"; the daily bundle; the Monday page; tasks raised in Brain and verified by the figure | Sprint 2 | Opus |
| `datarooms` | Datarooms | Rooms with a declared scope, invitations checked, the shared chart, the thread with evidence, decisions, close and file, live updates, rooms on a meeting series with pre-reads, claims in messages checked | Sprint 3 | Opus |
| `evidence` | Evidence Intelligence | The Evidence panel's context, evidence descriptions on tasks, cases and verdicts, the review list, playbooks, claims from meetings, evidence packs as PDF | Sprint 4 | Opus |
| `ask-mcp` | Ask, search, voice and the MCP | One answer card on three labelled routes, boards and tiles from a sentence, private Ask in rooms, the spoken line with names and directions only, search across objects, the read-only MCP | Sprint 3, sprint 4 (TAI card) | Opus |
| `admin-sources` | Data admin and sources | The admin pages on the real API: roles and access, people, who can see, recently deleted, audit; KPI sign-off; loads and schedule; mappings of Brain companies and projects to the data; the hardened connector portal (known hosts, pinned keys, one mounted folder) | Sprint 3 admin, sprint 4 connector | Sonnet |

### Wave 4: prove it (run in parallel)

| Id | Workstream | Delivers | Maps to | Model |
|---|---|---|---|---|
| `access-proof` | Access and leak tests | Every route for every role: allowed, refused or cut to scope. Scans of tasks, notifications, logs, URLs and the outbox for figures. The three-load task case with a repeated event | Sprint 5 final checks | Opus |
| `e2e` | End-to-end and acceptance | The local stack up from nothing; one browser run per milestone acceptance point (M1 to M4); defects found are fixed or logged | M1 to M4 | Opus |
| `handover` | Documentation and handover | API reference, the configuration guide for a further source, the runbook checked against the stack, the acceptance scripts, what is left and who owns it | Sprint 6 handover | Sonnet |

## 6. How the build is run

The agent harness is in `harness/`, laid out the way Google Research's Harness² names an agent's editable parts: system
prompt, guardrails, memory, tool guidance, subagents, skills, scripts and plugins. (Harness² does not publish its file
formats; ours are Markdown with a YAML header.)

- A subagent definition (`harness/subagents/<id>.md`) holds its model, wave, dependencies, the paths it owns, its token
  budget, its acceptance checks and its brief. The orchestrator launches an agent by pointing it at its definition.
- **Waves are gates.** A wave starts only when the wave before it has passed its checks and has been committed.
- **Cost** is managed in `harness/budget.yaml` and recorded in `harness/runs/ledger.json` after every agent. The map at
  `harness/map.html` shows the agents, their dependencies, and budget against actual. Rules:
  - Opus where a wrong design is expensive (security, the figure model, the four modules). Sonnet where the work is
    mostly moving and wiring known code (the web shell, the finance screens, operations, documentation).
  - Each agent has a token budget. One that reaches 80% reports where it is and stops at the next clean point.
  - Agents read the contracts in `docs/` and `harness/memory/`; they do not re-explore both source repos.
  - A wave that would take the total past the cap is not launched without asking.
- **Lessons** from each wave go into `harness/memory/lessons.md`, and later agents read them.

## 7. Verification

| Claim (section 1) | Check | Where |
|---|---|---|
| 1 | A test calls every route with no token and expects 401; a test fails for any route missing from the route list | `engine/tests/platform/` |
| 2 | Per-role access matrix through the forwarder; leak scans of task, notification, outbox, log and URL output | `engine/tests/access_matrix/`, wave 4 |
| 3 | The oracle recomputes every KPI from the load files; narratives are refused when they hold a digit that is not from evidence | existing suite, `make verify-data` |
| 4 | Contract tests: each HTTP repository against the running engine; one create, edit, delete and restore per module in a browser | `web/` tests, `e2e` |
| 5 | The three-load case: finding on load 1, task in Brain, done on load 2, verified on load 3, with a repeated event | `engine/tests/data_lens/`, `e2e` |
| 6 | Kernel tests for audit, versions, idempotency, soft delete and restore, reused by every module | `engine/tests/platform/` |
| 7 | The compose stack starts from nothing; manifests validate; the restore drill runs; CI is green | `deploy/`, `ops` |

The engine's existing suite (about 525 tests) must stay green through every wave. It was run in this repo before any
agent started; the result is in `harness/runs/baseline.md`.

## 8. Safety rules for the build

- No secret in git, in a log, in a report or in a prompt. `engine/.env` is local and ignored.
- No production database, cluster or Brain environment is touched. Local Postgres only, in databases named `tdi_*`.
- No real email, WhatsApp message or invitation. Notification delivery ends at the outbox and devbrain's log.
- No billable model call in tests. Model-backed paths are tested against stub transports.
- Real finance figures never go to a hosted model. Production pins the model endpoint to Brain's gateway and one local
  model, and refuses to start otherwise. The sample ledger is the only data a hosted model may see.

## 9. Risks

| Risk | Effect | Handling |
|---|---|---|
| The app's figure model is simpler than the engine's (one KPI and a slice, numbers; against measures, dimensions and datasets) | The mapping could lose precision or meaning | `figures-access` owns one adapter, with tests against the oracle; the app never does arithmetic on money beyond display |
| Six modules built in parallel on one tree | Conflicts in shared files | Ownership per path; the module loader and pre-allocated migrations remove the shared edit points; shared types are additive only |
| Brain's side cannot be run here | The forwarder could drift from Brain's real services | A written contract, contract tests on both sides, devbrain serving the same contract; the wiring steps are explicit |
| The engine's existing tests assume personas | A large refactor could break them quietly | Personas become a development sign-in behind the same actor; the suite must stay green at every gate |
| Agent cost | Spend beyond what the work is worth | Budgets, the ledger, model tiering and wave gates (section 6) |
