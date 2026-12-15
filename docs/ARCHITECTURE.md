# Architecture

What the system is made of, the decisions behind it, and the contracts every part builds to. The build plan is
`docs/PLAN.md`. The engine's own internals (loads, compiler, views, jobs) are in `engine/docs/ARCHITECTURE.md` and are
unchanged unless this page says so.

## 1. Parts

| Part | Folder | Runs as | Owns |
|---|---|---|---|
| Data engine API | `engine/` | Deployment, no public route | Figures and everything made of them: loads, KPIs, boards, lenses, signals, rooms, cases, evidence descriptions, playbooks, alerts, watches, access grants, audit |
| Data engine worker | `engine/` (same image) | Deployment | Model-backed jobs, lens runs, task verification, scheduled loads and sending, exports |
| Web application | `web/` | Static files at `/data/` on Brain's origin | The Data Intelligence screens |
| Brain's side | `brain-side/` | Inside Brain's backend | The forwarder and the integration API |
| devbrain | `brain-side/devbrain/` | Local and CI only | Stands in for Brain: sign-in, forwarder, integration API |
| Store | PostgreSQL 17 with pgvector, database `brain_data` | Own pod | All engine state |
| Object storage | S3-compatible (MinIO in the cluster) | Existing | Exports, landed load folders, evidence packs, backups |

Brain owns people, sign-in, the organisation (companies, departments, projects), the task engine, notification
delivery, and its records (meetings, mail, WhatsApp, documents). The engine never stores a copy of those beyond ids and
names it needs to display.

## 2. Decisions

| # | Decision | Why |
|---|---|---|
| D1 | The engine is its own service behind Brain. Only Brain reaches it | Own deploys and failures; keeps its tests; a network policy can enforce it |
| D2 | **The engine owns every Data Intelligence object**, including roles against domains, alerts, watches, evidence descriptions and playbooks. The earlier architecture note put those in Brain | One store and one transaction for an object and its audit; Brain's forwarder stays thin; this repo is shippable without new Brain tables. Brain still owns who people are and which roles they hold |
| D3 | Brain signs a short person token for every forwarded call. The engine holds only the public key | The engine can prove who is asking without calling back |
| D4 | The token carries who the person is and where they hold roles. **The engine derives access from it**: scope from mappings, levels from its own role grants | Access rules sit beside the data they protect and are tested with it |
| D5 | Two APIs in the engine. `/api/data/v1` is the product API: the web app's typed contracts. `/api/v1` is the engine API kept from Decision-Intelligence: finance views, studio, reports, brief, loads, connectors | The engine API has 525 tests and working screens; the product API is what the four modules need. Routes the modules replace (pins, rooms, tasks, lens pages) are removed from the route list as each module lands |
| D6 | KPI ids in the product API are the catalogue's measure ids (`AR_OPEN`). A slice is `Group`, a company name or a project name | One catalogue; no second id scheme to keep in step |
| D7 | Tasks live in Brain. The engine keeps a link (task id, KPI request, value when raised, target) and reports facts; Brain derives the state | "No figure in the task engine" stays true by construction |
| D8 | Nothing is sent to people by the engine. It writes an outbox event with ids and words; Brain delivers | One notification service, one daily cap |
| D9 | PostgreSQL, not ClickHouse or dbt, for this release | It is what the engine and its tests are built on |
| D10 | devbrain serves the same contracts as Brain. There is no second code path in the engine for local runs | Local and CI exercise the production path |

D2 and D4 differ from `docs/data-intelligence-app-architecture.md` in the Brain repo (section 2, "Where each object
lives"). Everything else follows it.

## 3. Who is asking

### 3.1 The person token (Brain to engine)

A JWT signed with Ed25519 (`alg: EdDSA`). Sent as `Authorization: Bearer <token>` on every forwarded call.

| Claim | Meaning |
|---|---|
| `iss` | `brain` |
| `aud` | `data-engine` |
| `sub` | The person's id in Brain's task engine (the id tasks use) |
| `iat`, `exp` | Issued at; expiry, at most 60 seconds later |
| `jti` | Unique; the engine refuses a repeat inside the token's life |
| `mth`, `pth` | The method and path this token is for. The engine refuses any other |
| `name`, `title` | For display and audit |
| `pos` | Where the person holds roles: `[{"role": "<role id>", "at": "group"|"company"|"department"|"project", "ref": "<Brain id or null>"}]` |
| `perms` | Brain permission strings the person holds (for example `data.finance:read`, `data.access:manage`) |

A missing, expired, replayed or wrongly addressed token is 401 before any route runs. An unknown person has no access.

### 3.2 The actor

One object for every check in the engine. Personas are gone from the logic; `app.identity` remains as a thin reader of
the actor so existing call sites keep working.

```python
@dataclass(frozen=True)
class ScopeGrant:
    business: str                    # a data business (the catalogue's name)
    projects: tuple[str, ...] | None # None = every project of the business

@dataclass(frozen=True)
class Actor:
    id: str
    name: str
    title: str
    kind: Literal["person", "system", "service"]
    positions: tuple[Position, ...]
    scope: tuple[ScopeGrant, ...] | Literal["*"]   # "*" only for group-level holders and system actors
    levels: Mapping[str, str]                      # domain -> none | tracked | view | export
    parts: frozenset[str]                          # boards, publish, lens, lensManage, rooms, evidence, playbooks, admin, certify, sources
    previewing: str | None                         # set when an administrator previews a role
```

- System actors are reserved names: `system:lens`, `system:verify`, `system:schedule`. They read with full scope and
  never serve a request.
- A job stores the person, not their scope. The worker asks Brain for the person's positions when it runs.
- `X-Data-Preview-As: <role id>` is honoured only for an actor holding `admin`. The actor is then rebuilt as that role
  would be, and writes are refused while previewing. A preview never opens more than its viewer may open themselves: each
  domain is at the lower of the two levels, on the rows both hold. It has an id of its own (`preview:<role>`), so none of the viewer's boards, rooms, tasks, follows
  or questions are in it; the audit and the request log name the viewer.

### 3.3 Sign-in modes

| `AUTH_MODE` | Accepts | Allowed when |
|---|---|---|
| `brain` | Person tokens only | Always. Required when `APP_ENV=production` |
| `dev` | Person tokens, and the development header that names a seeded person | `APP_ENV` is `local` or `test` only. The engine refuses to start otherwise |

### 3.4 Other credentials

- Engine to Brain: `Authorization: Bearer <BRAIN_SERVICE_TOKEN>`, a secret held by both, used only for the integration API.
- Brain to the engine's internal routes (`/internal/v1/...`: outbox, health): a service token with `aud: data-engine-internal`.

## 4. Access

Two separate questions, both answered from the actor.

**Which rows (scope).** The token's positions are mapped to data: a Brain company to its data businesses, a Brain
project to data project codes (`di.mappings`, edited in Admin, audited). The result is a list of grants. The database
views show a row when any grant covers it. The setting passed to the views is `syncra.grants`: `*` or a JSON list of
`{"business", "projects"}`. Anything unmapped is visible only at the group.

**Which figures (levels).** Every catalogue measure belongs to one of nine domains: `cash`, `receivables`, `payables`,
`vat`, `close`, `projects`, `sales`, `profit`, `work`. A role holds one level per domain:

| Level | The person may |
|---|---|
| `none` | Nothing |
| `tracked` | See only a figure tied to a task they own, raised or watch: its value when raised, now, and the target. The task never opens a figure outside the rows their role covers |
| `view` | See the domain's figures within their scope |
| `export` | View, and export or download transactions |

**Levels and rows go together.** A level from one role applies only where that role is held. A finance manager at
Development who is also project lead on a Hospitality project sees cash at Development and not at Hospitality. So for
each domain and level the actor has a scope: the union of the grants from the positions whose role opens that domain
at that level. A figure is read with the scope of its own domain; a request over several domains is read with the rows
every one of them covers. The "highest level" of a domain is only what the app shows in a summary.

Both questions are checked wherever a figure is computed, in the compiler and at the SQL boundary, so the product API,
the engine API, jobs, exports and the MCP are all covered. Exports and transaction downloads need `export`.

Role grants are in `di.role_grants`; every change needs a reason and is audited.

**Parts and permissions.**

| Part | Permission | Lets a person |
|---|---|---|
| `boards` | | View and create boards |
| `publish` | `databoards:publish` | Publish a board to a department, company or the group |
| `lens` | | Receive signals |
| `lensManage` | `datalens:manage` | Create, edit and delete lenses |
| `rooms` | `datarooms:open` | Join and open rooms |
| `evidence` | | Review cases, see tracked tasks |
| `playbooks` | `evidence:playbooks` | Create, edit and retire playbooks |
| `admin` | `data.access:manage` | The Data admin page |
| `certify` | `data.kpis:certify` | Sign off KPIs, explain source changes |
| `sources` | `data.connections:manage` | Loads, activation, controls, connectors |

A part is open when a role the person holds grants it, or when they hold the Brain permission beside it. Switching a
part off for a role therefore does not remove it from someone given the permission in Brain; effective access in Admin
says which of the two opened it.

Ownership is not a permission: deleting your own board, alert or message, or reviewing a case you are the reviewer of.

**Claims from private places.** A case made from a room message, a meeting statement, mail or WhatsApp opens only for
the person who made the claim and for people who may open that source now. Seeing the figure is not enough: the claim says
what somebody said in private. For everyone else the case does not exist.

**Stored results.** An answer, query result, brief or export records the domains it read and the scope it was computed
under. It is shown only to a reader whose current levels and scope cover both; otherwise it is redrawn or hidden.

## 5. The product API (`/api/data/v1`)

The contract is the web app's TypeScript: `web/src/features/data/types.ts` and the `*.repository.ts` files. Routes are
those in `web/src/features/data/http/`. The engine implements them; the app does not change shape to suit the engine
unless the change is additive.

Every route follows these rules. The kernel provides helpers for each.

- **Sign-in:** every route needs a valid actor. Every route is declared with what it needs (a part, a level on a domain,
  ownership, or "any signed-in person"). A test fails for a route with no declaration.
- **Reads:** lists are cursor-paginated: `?cursor=&limit=` answering `{"items": [...], "next": "<cursor>" | null}`.
  Every figure is cut to the caller's scope and levels. A field outside them is left out and `hiddenCount` says how many.
- **Writes:** `Idempotency-Key` is required. Updates and deletes need `If-Match: <version>`; a stale version answers 409
  with the current object in `current`.
- **Errors:** `application/problem+json` with `code`, `title`, `detail`, and `current` on a conflict. Codes are the
  app's `DataErrorCode` list (`web/src/features/data/errors.ts`): `out_of_scope`, `needs_reason`, `has_decision`,
  `last_page`, `is_record`, `version_conflict`, `not_owner`, `figure_in_title`, `needs_target`, `needs_evidence`,
  `not_found`, `forbidden`, `unauthenticated`, `data_unavailable`, `invalid`.
- **Delete:** `DELETE` soft-deletes and answers the `SoftDeleted` shape with `restoreUntil` (30 days).
  `POST .../{id}:restore` restores. Records (a closed room, a recorded decision, a decided case, an audit entry) answer
  409 `is_record`.
- **Audit:** every write adds an audit event in the same transaction: actor, action, object, before, after, reason,
  scope, load.
- **No figure in words that leave the engine.** Titles, task text, notification text and URLs carry names and
  directions only. The kernel's guard refuses text that holds a figure (`figure_in_title`).

The engine API (`/api/v1`) keeps its own error shape and conventions (`engine/docs/API.md`). It gains the same sign-in,
route declarations and audit.

## 6. Engine layout rules

- **A module is a folder:** `engine/app/modules/<name>/` with `router.py` (HTTP only), `service.py` (logic),
  `schemas.py` (Pydantic), `settings.py` (its own settings class). The loader mounts every module's `router` under
  `/api/data/v1`. Nobody edits `app/main.py` or `app/config.py` to add a module.
- **Tables** are in the `di` schema, prefixed by module (`di.boards_*`, `di.lens_*`). Every object a person can change
  has `created_by`, `created_at`, `updated_at`, `deleted_at`, `deleted_by`, `version`.
- **Migrations:** the kernel creates one empty revision per module in a fixed chain. A module fills its own revision
  and no other. Development and test databases are disposable; a filled revision is frozen once a production database
  exists.
- **Tests** are in `engine/tests/<module>/`. Each test session builds its own database, `tdi_test_<pid>`, so agents and
  CI can run at the same time.
- **Figures** come only through the figures service (`app/modules/figures/service.py`), which reads as the actor. No
  module compiles SQL or reads the views itself.
- **Brain** is reached only through `app/brain/client.py`.
- **Models** are reached only through `app/ai.py`. A model call is a durable job. Tests use stub transports.

## 7. Brain's integration API (engine to Brain)

Base `/internal/data/v1` on Brain; the contract is `docs/contracts/brain-integration.md`, written by `brain-bridge`.
The engine needs:

| Need | Route | Notes |
|---|---|---|
| People by id; search | `GET /people`, `GET /people/search` | Names, titles, initials |
| The organisation | `GET /org` | Companies, departments, projects, with ids |
| A person's positions | `GET /people/{id}/positions` | For jobs that run later as that person |
| Raise a task as a person | `POST /tasks` | Project or work area, owner, due date, title with no figure, the link id. Idempotent |
| Read task state; tell Brain a fact | `GET /tasks`, `POST /tasks/{id}/facts` | Facts: target met on a load, not met, under review |
| Deliver a notification | `POST /notifications` | People, kind, words with no figure, a link, channels (app, email, WhatsApp) |
| Context around a figure | `POST /context/search` | Run as the person; meetings, mail, WhatsApp, tasks and documents they may open, and a count of what they may not |
| Meeting series and statements | `GET /meetings/series`, `GET /meetings/{id}/statements` | For rooms on a series and claims from meetings |

Brain reaches the engine for: every forwarded person call, and `/internal/v1/outbox:claim` and `:ack`.

## 8. Events

The engine writes an event to `di.outbox` in the same transaction as the change. Brain claims and acknowledges them.
Each has a stable id, so a repeat is ignored.

```json
{"id": "evt_…", "type": "signal.escalated", "at": "2026-12-15T06:10:00Z",
 "to": ["<person id>"], "object": {"type": "signal", "id": "…"},
 "text": "Tréppan Tower collections below plan, third load", "link": "/data/lens/…",
 "channels": ["app"], "bundle": true}
```

- `text` holds names and directions only. The guard refuses a figure.
- `bundle: true` means it goes into the person's daily bundle, at most five items a day, ranked by severity and by
  whether the person can act. `bundle: false` is for escalations and for what a person chose "as it happens".
- A change is told only after two loads agree.

## 9. Local stack

| Process | Port | Start |
|---|---|---|
| Engine API | 8020 | `make api` in `engine/` |
| Engine worker | | `make worker` |
| devbrain | 8021 | `make devbrain` |
| Web | 5195 | `npm run dev` in `web/` (proxies `/brain` to devbrain) |
| PostgreSQL | 5432 | Local, database `tdi_dev` (`./scripts/dev_reset.sh` rebuilds it) |

Ports 8010, 5180 and 5191 belong to the two source applications and are left alone.

## 10. Production guards

The engine refuses to start with `APP_ENV=production` unless: `AUTH_MODE=brain`; a public key is configured; the model
endpoint is the configured gateway and a named local model; the Brain integration URL is not devbrain; allowed hosts
are set; the connector portal is limited to known hosts with pinned keys and one mounted folder.
