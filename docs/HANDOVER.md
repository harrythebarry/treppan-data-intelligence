# Handover

Read this first. It says what exists, what was checked and how, what was not, and what must happen before real people
use it. Dates are December 2026.

## What you must do first

1. Run the product on your machine: `README.md`, section "Run it". Sign in as a seeded person and open Home.
2. Read section 4 below (decisions for Fakhruddin to confirm). Nobody has confirmed them yet.
3. Read section 5 (what production still needs). The product has never seen real data, a real Brain or a real model.

## 1. How to read the claims in this file

Every line says one of three things.

| Word | Meaning |
|---|---|
| **Checked on sample data** | Somebody ran it on the generated sample ledger, on a local stack or in a test, and the check is named. |
| **Built, not checked** | The code or file exists. Nothing in the repository's records shows it running. |
| **Not built** | It does not exist. |

All figures in this repository are generated sample data, labelled "Sample data" in the app. **No model has been called
for real in this build.** Every model-backed path (Ask answers written by a model, a board from a sentence made by a
model, claim checks, explanations, the brief's wording) was tested against stub transports only. The local model that
production will use has not been named, installed or measured.

## 2. What is built and checked

### The checks that were run

| Check | Where it is recorded | Result |
|---|---|---|
| Engine tests per module, at each earlier gate | `harness/runs/gate-wave1.json` to `gate-wave3.json` | Passed. The counts per module are in the records. |
| Full engine suite on the finished code, 16 December 2026 | `harness/runs/gate-wave4.json` | 1,711 passed, none failed or skipped (27 minutes) |
| Data oracle (`python -m scripts.verify_data`) and template check, run on a private copy of the sample data | Ran | 134 KPI checks per load, three loads, 0 differences; 48 templates, 0 problems |
| Brain-side tests (forwarder, integration API, devbrain) | `gate-wave1.json` | 65 passed. Run again for this document: 65 passed |
| Web tests, type check, lint, build | `gate-wave1.json` to `gate-wave3.json` | Passed. Run again for this document: type check clean, lint clean, 687 tests in 67 files passed, build succeeded |
| Kubernetes manifests render and validate | `gate-wave1.json`; run again for this document | `python3 deploy/scripts/validate_manifests.py`: both overlays render (17 documents each) |
| Compose file is valid | same | `docker compose -f deploy/compose.yaml config -q`: no error |
| The acceptance points, walked in a browser as the seeded people (Playwright, on a stack made from nothing) | `docs/acceptance/RESULTS.md` | 33 of 33 checks finished without a fault. Three points are not accepted and need real data or a model: M1.2, M4.5, M4.6 |
| Who may call each route: every route asked as eleven people, and searches for figures where none may be | `docs/acceptance/access-matrix.md`, `engine/tests/access_matrix/`, `engine/tests/leaks/` | The faults it found were fixed; its tests are part of the engine suite |
| Live runs on a local stack as nine people | `harness/runs/live-checks-wave2.md`, `live-checks-wave3.md` | Sections below |

### What the live runs showed (sample data, local stack, devbrain, no model keys)

- **Sign-in and the doors.** Through devbrain, a signed-in person gets data; no session is 401; the engine called
  directly with no token is 401; the development header is refused in `brain` mode; a person whose access is off cannot
  sign in. Controls open for the CFO and data administrator and are refused (403) for receivables and a team member.
- **Access.** 47 measures asked as nine people: CFO, CEO and finance manager 44 (the other 3 need a month and answer
  422); receivables at Development 11; department head, project lead, team member, sales and data administrator 0.
- **Export.** PDF and Excel of the overview download for the CFO and receivables. The CEO is refused (403). Receivables
  files hold Development only and say so. The CFO's files leave payables closed.
- **Sign-off, loads, delete and restore, two businesses.** A data administrator cannot sign off a KPI; the CFO can. A
  finance manager can switch to an earlier load and back; receivables cannot. A deleted board is listed for the data
  administrator and restored by them. Two businesses' revenue tiles differ for the CFO and are refused for receivables
  at Development.
- **One figure three ways.** Ask, the MCP and the evidence sheet gave the same value for two KPIs as the CFO and as
  receivables (Development only).
- **A room, start to finish.** An answer posted to a room is seen by members only. A room opens, two people agree,
  it closes with its decision; deleting it is refused; search finds it for members only.
- **A task from a figure.** The task is raised in Brain (devbrain) by the worker. A team member and a sales person get
  404. When the task is marked done in Brain a case opens by itself; the owner cannot judge it; an override needs a
  reason; a decided case stays decided.
- **Evidence packs.** A case, a decision and a figure each made a real PDF. They are closed to another person. The CEO
  may not export one.
- **The audit.** Read by the data administrator, it held none of the three amounts searched for. The access tests of
  wave 4 then found ways to put an amount in it, now closed: it keeps names and which fields changed, never the row, and
  amounts are taken out of what people type (`engine/tests/leaks/test_audit.py`).
- **A repeated request.** Sending the same change again answers what was stored, and is refused once the person's access has
  changed since (`engine/tests/leaks/test_narrowing.py`; tested, not run on the live stack).
- **A claim from a room message.** It opens only for its claimant and for members who may read the message, and goes
  when the message is deleted or the member is removed.
- **Screens.** CFO in light, receivables at 390 px in dark, team member in dark, and the finance screens for CFO,
  finance manager, data administrator, receivables and department head: no errors in the console. Not every screen in
  every mode.

### Checked while writing these documents

Run on 16 December 2026 on a private local stack (own database, own ports, no model keys, sample ledger). What was run:

- The restore recipe in `docs/RUNBOOK.md` ("Restore for real", step 3) worked on a copy of the local database: dump,
  `pg_restore --list`, create a database with `vector`, `pg_restore --no-owner --exit-on-error`, `vacuumdb
  --analyze-only`. 50 tables in the `di` schema came back.
- `python -m app.cli import-data` ran against the sample ledger and printed its summary (47 measures, 13 views, 9
  dashboards).
- `make devbrain` and `make web` started and answered (`/health`; `/data/` 200; `/brain/dev/people`).
- The key-pair command in `brain-side/WIRING.md` wrote a PEM pair.
- `sh -n` passed on the three deploy scripts.

## 3. What is built and not checked, and what is not built

### Built, not checked

| What | Why it is unchecked |
|---|---|
| Docker images and `make up` (the compose stack) | The records show the compose file validated, not started. The Docker daemon was not running on the machine used for these documents |
| The Kubernetes install, migration Job, CronJobs, network policy, monitoring alerts, Argo CD application | Rendered and validated only. Nothing was applied to a cluster |
| `deploy/scripts/backup.sh` and `restore_drill.sh` | Need the MinIO client `mc`, which was not installed. The steps they perform were run by hand (above), not the scripts |
| The CI workflow (`.github/workflows/ci.yml`) and the disabled `deploy.yml` | Never run on GitHub |
| The wiring into Brain (`brain-side/WIRING.md`) | Brain's repository was not touched. `devbrain` serves the same contract and the contract tests pass both ways, but the real Brain has never been connected |
| Anything a real model does | See section 1 |
| Finding the claims in what a meeting said | The statements are read, and finding a claim in them takes a model. Without one, none is taken as a claim |
| Boards "from a sentence" and "shape" with a model; accepting a mapping in the running app | Listed as not checked in the live records |
| A real microphone for the spoken line | Not checked |
| The studio's Edit tile form and the connector form | Not checked on the running app |
| The 40 and 150 question accuracy measurement | The harness exists (`engine/scripts/evaluate.py`); it was never run with a model |
| Behind the real web server: `/data` with no last slash, and response buffering for `/ask` | Not checked |

### Not built

- Extracts from Fakhruddin's ERP and finance systems, reconciliation to their ledgers, and KPI sign-off with the finance
  team. The load contract, the connector portal and the sign-off workflow exist; the data does not.
- Anything in the Brain repository. Brain's side is a package to copy in, with wiring steps.
- Cluster provisioning, secrets, DNS.
- The local model, its gateway entry and its measured accuracy.
- Acceptance with first users, training and sign-offs.
- Items marked later in the feature list.

### Known limits

The faults listed at the end of the build were fixed. What is left is known and was left as it is:

- A claim check in a room reads only the room's own place, and no other.
- Nobody is told a KPI's owner by name until Brain says who the owning teams are (section 5.2).
- The engine's older chat routes (`/api/v1/conversations*`) are still there and tested, and the app no longer calls them.
  Only `engine/scripts/smoke.py` does. They can be retired with it.
- The web build has chunks over 500 kB; Vite warns about it. The pages load, and splitting them further was not done.

## 4. Decisions for Fakhruddin to confirm

These are how the product behaves today. Each is a choice about who sees or does what. Until Fakhruddin confirms or
changes one, treat it as unconfirmed. "Role" below means the roles seeded in the product; they are edited in Admin, with
a reason, and every change is audited.

| # | How it behaves today | Why it matters | Confirm or change |
|---|---|---|---|
| 1 | **The CFO can view payables but not export them.** The seeded CFO role holds the view level on payables and the export level on the other finance domains. Files made for the CFO leave payables closed. | A person who may view a figure but not export it sees payables on screen and gets none in a file. | Is this intended, or should the CFO export payables? |
| 2 | **The CEO and the finance manager cannot export.** The CEO role holds view on every domain. The finance manager role holds view on every domain except close, where it holds export. The CEO is refused when exporting the overview (checked). | The CEO and finance manager cannot take figures out of the product, apart from the finance manager's close figures. | Should either role export, and which domains? |
| 3 | **A department head sees no finance figures.** The role holds no view or export on any finance domain. It holds the tracked level on receivables and projects (only a figure tied to a task they own, raised or watch) and view on work. | A department head's boards and rooms show no finance figure unless a task brings one. | Is "work" the only domain they should see? |
| 4 | **A task's watcher outside its area sees the task and no figure.** Being on the task is not enough: the person's rows must cover the place of the figure too. The task opens; the value when raised, now and the target read "Outside your data access". | A watcher learns a task exists, not the figure behind it. | Is that the right balance? |
| 5 | **A permission given in Brain keeps a part open even when the role has it off.** A part (publish, manage lenses, rooms, playbooks, Admin, certify, sources) is open when the role grants it or when the person holds the Brain permission beside it. Effective access in Admin says which of the two opened it. | Switching a part off in Data Admin does not remove it from someone given the permission in Brain. | Keep this, or make the role the only switch? |
| 6 | **A board published to Development is not seen by the CEO.** A position at the group does not belong to a department or company. A board published to a place is seen by the people at that place and by its owner. | The CEO must be given the board another way (publish to the group, or add the CEO). | Should group-level people see what is published below them? |
| 7 | **A figure in a room backed only by a document is read by every member of the room.** Nothing records which domain a document belongs to, so no level can be applied to it. | A member without finance access can read a figure a document backs. | Accept this, or require a person attaching a document to name its domain? |
| 8 | **The data administrator can change what a role opens, and nobody approves it.** The change takes a reason and is audited. The data administrator sees no figure themselves, and a preview of a role is capped at the viewer's own access. | One person can widen a role's access to figures. | Should a second person approve a change to a role? |

## 5. What production still needs

Nothing below is done. Each has an owner to be named by Fakhruddin and GYTWorkz.

### 5.1 Real data (the data workstream)

- ERP and finance-system extracts delivered in the load contract (`docs/CONFIGURING_A_SOURCE.md`), scheduled loads,
  reconciliation to the ledgers, and KPI sign-off by the finance team.
- Map Brain's companies and projects to the data's businesses and project codes (Admin, "Mappings"). Anything not
  mapped is visible only at the group.
- Until then the product shows the labelled sample ledger.

### 5.2 The real Brain connected (the Brain team)

Follow `brain-side/WIRING.md`: copy the two packages, add the settings, make the key pair, wire `main.py`, write
`person_claims`, implement `BrainDataServices`, register the eight permissions, run the tests there. Then these are
requests to Brain. Each is something the Data product asks of Brain and cannot do alone:

1. **KPI owners.** Owners are team names today ("Treasury"). Brain needs to say who they are.
2. **Members of a department or company.** Brain has no route that lists them, so a board's audience counts only known
   people.
3. **Task status.** Brain needs a route to change or reopen a task's status. "Reopen" only asks the owner today.
4. **Meetings.** Brain should call `PUT .../evidence-description` for tasks made from meetings and
   `POST /meetings/{id}/claims:check` once minutes are ready.
5. **Who heads an owner's department.** The project lead reviews until Brain says.
6. **The next date of a meeting series.** The owner types it today.
7. **Response buffering off for `/ask`** on Brain's own gateway. The local nginx and the data proxy already stream.
8. **Set `ASK_APPROVED_LOCAL_MODELS` at install** (see 5.3). Without it no model is used on real data.

### 5.3 The local model (the model measurement)

- Name the local model on Brain's gateway, put its gateway name in `ASK_APPROVED_LOCAL_MODELS` and in `MODEL_CHAT`
  (the manifest holds a placeholder). The engine refuses to start in production with `MODEL_CHAT` empty, but it does not check that the name is in
  `ASK_APPROVED_LOCAL_MODELS`. Left empty, the list means no model is used on real data, and the engine still starts.
- Measure it with `engine/scripts/evaluate.py` on the 40 and then the 150 questions from Fakhruddin's question set.
  The harness runs against any OpenAI-compatible endpoint. Nobody has run it with a model.
- Until it is measured and approved, run with `ASK_CERTIFIED_ONLY=true`: Ask answers by code only, and no model is
  used anywhere. Set `ASK_ASSISTANT_IS_LOCAL=true` only when every assistant let in through the MCP runs on an approved
  local model; without it the MCP gives no figure on real data.
- Then check live: a claim check from a room, a composed answer, a board from a sentence.

### 5.4 First-user testing (people)

- The acceptance scripts are in `docs/acceptance/` where present. Run them with Fakhruddin's people, not only the
  seeded ones, and record the sign-offs.
- Look at each screen with real data in light, dark and at 390 px. Passing tests did not catch blank buttons or
  same-coloured chart series before.

### 5.5 The cluster (Fakhruddin IT)

Everything in `docs/RUNBOOK.md` "Install", which has never been run against a cluster: the namespace names the network
policy assumes, the sealed secret, the database, the buckets, the Argo CD application, the first load, the backups and
the monthly restore drill, monitoring, and enabling the release workflow. Run the first install as a rehearsal.

## 6. Who owns what

| Open item | Owner |
|---|---|
| Real data, mappings, KPI sign-off | The data workstream: Fakhruddin finance with GYTWorkz |
| Wiring into Brain, the eight permissions, the requests in 5.2 | The Brain team, with GYTWorkz |
| The cluster, secrets, DNS, backups | Fakhruddin IT |
| The local model and its measurement | To be named: needs the Brain gateway and Fakhruddin's question set |
| First-user testing and sign-offs | Fakhruddin's business owners, with GYTWorkz |
| The decisions in section 4 | Fakhruddin |
| The known limits in section 3 | GYTWorkz's engineers |

## 7. Where things are

| You want | Go to |
|---|---|
| What the system is made of, and why | `docs/ARCHITECTURE.md` |
| Every route | `docs/API.md` (generated: see its first lines) |
| Install, release, back up, restore, alerts | `docs/RUNBOOK.md` |
| Add a further data source | `docs/CONFIGURING_A_SOURCE.md` |
| Wire it into Brain | `brain-side/WIRING.md`, `docs/contracts/` |
| The original build plan | `docs/PLAN.md` |
| Notes written during the build | `harness/memory/` (API notes per module), `harness/runs/` (check records) |
