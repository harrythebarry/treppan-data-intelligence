# Contract: Brain and the data engine

Both directions of the boundary between Fakhruddin Brain and the data engine, and the browser's session routes. The
architecture is `docs/ARCHITECTURE.md` (sections 3, 7, 8); this page is the wire contract. Code that serves it:
`brain-side/integration_api/` (Brain's side), `engine/app/brain/` (the engine's client), `brain-side/data_proxy/`
(the forwarder and the outbox poller), `brain-side/devbrain/` (the local stand-in, which serves all of it).

Contract version: **1**. Changes are additive (new fields, new routes); anything else is version 2. The engine
tolerates Brain one version either way (`GET /meta`).

Recorded examples of every route, generated from the real router over devbrain, are in
`brain-side/contract/integration-examples.json`. brain-side's tests fail when the router stops answering them;
`engine/tests/brain/test_contract.py` replays each through the engine's client. Change the router, regenerate
(`python -m devbrain.contract_examples` in `brain-side/`), and both suites tell you what else must move.

## 1. Credentials

| Direction | Header | What it is |
|---|---|---|
| Browser to Brain | `Authorization: Bearer <access token>` | Brain's own session (section 5). Brain's `get_current_user` |
| Brain to engine, person APIs (`/api/data/v1`, `/api/v1`) | `Authorization: Bearer <person token>` | A 60-second Ed25519 JWT per call (section 2) |
| Brain to engine, `/internal/v1/*` | `Authorization: Bearer <service token>` | The same kind of JWT with `aud: data-engine-internal` (section 2.2) |
| Engine to Brain, `/internal/data/v1/*` | `Authorization: Bearer <BRAIN_SERVICE_TOKEN>` | A shared secret, compared in constant time. Empty on Brain's side refuses everything |

## 2. Tokens Brain signs

### 2.1 The person token

JWT, header `{"alg": "EdDSA", "typ": "JWT", "kid": "<key id>"}`, signed with Brain's Ed25519 private key. The
engine holds only the public key (`BRAIN_TOKEN_PUBLIC_KEY_FILE` or `BRAIN_TOKEN_PUBLIC_KEY`). `kid` is the first 16
characters of the base64url raw public key; it lets two keys be trusted during a rotation and may be ignored.

| Claim | Value |
|---|---|
| `iss` | `brain` |
| `aud` | `data-engine` |
| `sub` | The person's task-engine account id (the id tasks use) |
| `iat`, `exp` | Seconds since the epoch; `exp - iat` is 60 |
| `jti` | 32 hex characters, new for every call (a retry signs a new token) |
| `mth` | The HTTP method, upper case |
| `pth` | The engine path the call is for, **percent-decoded, without the query string**: what Starlette gives as `request.url.path` (no `root_path` in the engine) |
| `name`, `title` | For display and audit |
| `pos` | `[{"role": "<role id>", "at": "group" \| "company" \| "department" \| "project", "ref": "<Brain id>" \| null}]`; `ref` is null exactly at the group |
| `perms` | The Brain permission strings the person holds, sorted |

The engine answers 401 for a missing, expired, replayed or wrongly addressed token before any route runs.
Brain's forwarder turns an engine 401 into **502 `data_unavailable`**: a refused Brain token is a server key or
clock problem, and passing a 401 on would send the browser round its own session renewal.

### 2.2 The service token

Same signing, `aud: data-engine-internal`, `sub: service:brain`, `iat`/`exp` 60 s apart, a fresh `jti`, and `mth`
and `pth` for the internal route. No `name`, `title`, `pos` or `perms`. Used for `GET /internal/v1/routes`,
`POST /internal/v1/outbox:claim`, `POST /internal/v1/outbox:ack`, `GET /internal/v1/health`.

## 3. The engine's internal routes Brain calls

| Route | Body | Answer |
|---|---|---|
| `GET /internal/v1/routes` | | `{"items": [{"method", "path", "access", "stream"?, "job"?}]}`: the person routes Brain may forward (`docs/contracts/forwarded-routes.md`) |
| `POST /internal/v1/outbox:claim` | `{"limit"?: 50, "leaseSeconds"?: 60}` | `{"items": [event, ...]}`, claimed for the lease |
| `POST /internal/v1/outbox:ack` | `{"ids": ["evt_…", ...]}` | `{"acknowledged": n}` |
| `GET /internal/v1/health` | | `{"status": "ok"}` |

**The outbox poller** (`data_proxy.OutboxPoller`) claims a batch, hands each event to Brain's delivery, and
acknowledges only those delivered. An event that fails (malformed, a figure in its text, delivery down) is not
acknowledged; the engine offers it again when the lease lapses. Delivery must ignore a repeated event id, since an
acknowledgement can be lost. Run it on one Brain backend per engine database. The event is section 8 of the
architecture: `{"id", "type", "at", "to", "object": {"type", "id"}, "text", "link", "channels", "bundle"}`.

## 4. Brain's integration API (`/internal/data/v1`)

Every route needs the service credential (401 `unauthenticated` otherwise). JSON is snake_case. Ids are Brain's.
No contact detail (email, phone) is ever sent: people are id, name, title, initials, active.

**As the person.** Routes marked so need `X-Acting-Person: <account id>`. Brain checks the person is known and
may sign in (else 403 `forbidden`; a missing header is 422), then does the work **with that person's own rights**,
as if they had clicked in Brain: the task engine call is made as them (`acting_person`), the search applies the
rule that decides whether they may open each item, a project they cannot see is 403. The engine never asks Brain to
act on its own authority.

**Errors** are Brain's HTTPException shape: `{"detail": {"code": "...", "message": "..."}}`.

| Status | Codes |
|---|---|
| 401 | `unauthenticated` |
| 403 | `forbidden` |
| 404 | `not_found` |
| 409 | `idempotency_mismatch`, `conflict` |
| 422 | `invalid`, `figure_in_title` (FastAPI's own validation errors keep FastAPI's list shape) |

**Idempotency and retries.** Every call the engine makes is safe to repeat, and the client retries transport
errors and 502/503/504 (two retries, backoff from 0.2 s); a 4xx is never retried. Reads are safe by nature. `POST
/tasks` needs `Idempotency-Key` (the engine uses the link id). Facts and notifications carry stable ids
(`fact_id`, event `id`) which Brain de-duplicates; the client also sends them as `Idempotency-Key`. A watcher added
twice changes nothing.

**No figure.** Brain refuses a task title, task description or notification text holding a figure (422
`figure_in_title`), whatever the engine checked. The rule is the app's `hasFigure`: any digit. The engine's client
refuses the same text before sending.

### 4.1 Routes

| Route | As the person | Request | Answer |
|---|---|---|---|
| `GET /meta` | | | `{"contract": "1", "service": "brain" \| "devbrain"}` |
| `GET /people?ids=a,b` | | `ids` comma-separated or repeated, at most 200 | `{"items": [Person]}`; unknown ids left out |
| `GET /people/search?q=&limit=20` | | `q` 1-100 chars, `limit` 1-50 | `{"items": [Person]}`, best first; hidden people never |
| `GET /people/{id}/positions` | | | `Positions`; 404 for nobody Brain knows |
| `GET /org` | | | `{"companies": [...], "departments": [...], "projects": [Project]}` |
| `GET /projects/{id}/members` | yes | | `{"items": [Member]}` |
| `POST /tasks` | yes | `TaskCreate`, `Idempotency-Key` required | 201 `Task`; 200 `Task` on a replay; 409 `idempotency_mismatch` for the key with another body |
| `GET /tasks?ids=&link_ids=&cursor=&limit=100` | | `ids` and/or `link_ids` (each at most 200), `limit` 1-200 | `{"items": [Task], "next": cursor \| null}`; deleted tasks included |
| `POST /tasks/{id}/facts` | | `Fact` | `{"task_id", "fact_id", "data_state", "applied"}`; `applied: false` for a repeated `fact_id` |
| `POST /tasks/{id}/watchers` | yes | `{"person_id"}` | `Task` |
| `POST /notifications` | | the outbox event | 202 `{"id", "accepted": true, "duplicate": bool}` |
| `POST /context/search` | yes | `ContextSearch` | `{"items": [ContextItem], "hidden_count": n}` |
| `GET /meetings/series?project_id=` | yes | | `{"items": [{"id", "name", "project_id"}]}` |
| `GET /meetings/{id}/statements` | yes | | `{"meeting": {"id", "title", "at", "series_id"}, "items": [Statement]}` |

### 4.2 Shapes

```text
Person      {id, name, title, initials, active}
Positions   {person_id, active, positions: [{role, at, ref}], perms: [string]}
Company     {id, name}
Department  {id, name, company_id}
Project     {id, name, company_id?, department_id?, lead_id?, archived, work_areas: [{id, name}]}
Member      {person_id, name, title, project_role: lead|member|viewer, open_tasks}
TaskCreate  {link_id, project_id, work_area_id?, parent_task_id?, owner_id, due_date: YYYY-MM-DD,
             title (1-200, no figure), description? (<= 4000, no figure), watchers: [id] (<= 20),
             add_owner_to_project: true}
Task        {id, link_id?, project_id, work_area_id?, parent_task_id?, title, owner_id?, raiser_id?, watchers,
             due_date?, status: open|in_progress|done|cancelled,
             data_state: awaiting_figure|verified|figure_moved|under_review|null,
             deleted, url, created_at, updated_at}
Fact        {fact_id, kind: target_met|not_met|under_review, load_id, at}
ContextSearch {project_ids: [id] (<= 20), counterparty?, period?: {from, to}, terms: [string] (<= 10),
               kinds: [meeting|mail|whatsapp|task|document] (default all), limit: 1-50 (20)}
ContextItem {kind, id, title, at?, link, project_id?}
Statement   {id, speaker_id?, speaker_name, text, at_seconds?}
```

### 4.3 What each route is for, and what was added to section 7

| Need (section 7) | Route | Notes |
|---|---|---|
| People by id; search | `GET /people`, `GET /people/search` | Names on boards, rooms, signals; owner pickers |
| The organisation | `GET /org` | Mappings in Admin (company to businesses, project to codes); where a task goes |
| A person's positions | `GET /people/{id}/positions` | Jobs store the person; the worker rebuilds the actor from this when it runs. `active: false` or 404 means no access |
| Raise a task as a person | `POST /tasks` | Write order of integration plan 9.2: the engine writes its link (id = key) first, then calls this, then confirms |
| Read task state; tell Brain a fact | `GET /tasks`, `POST /tasks/{id}/facts` | Brain derives the state (below); the nightly check reads deleted tasks to retire links |
| Deliver a notification | `POST /notifications` | Same handler and de-duplication as the outbox poller; the outbox is the usual path |
| Context around a figure | `POST /context/search` | Evidence's Context tab. Only counts of what the person may not open |
| Meeting series and statements | `GET /meetings/series`, `GET /meetings/{id}/statements` | Rooms on a series; claims from meetings |

**Added**, because the four modules need them and section 7 does not name them:

- `GET /meta` - the contract version, for the "one version either way" rule (integration plan 5.7).
- `GET /projects/{id}/members` - Raise task step 3 suggests an owner from the people on the project ranked by their
  open work (integration plan 9.2). Read as the person, so nobody learns of a project they cannot see.
- `POST /tasks/{id}/watchers` - Raise task step 1 offers **Watch** on an open task on the same measure, and the
  tracked-figure exception (decision 8) covers watchers, so the engine must be able to add one and read them back.
- `parent_task_id` and `work_area_id` on `POST /tasks` - **Add as subtask** (step 1) and filing under a work area of
  the Finance operations project (9.2).
- `add_owner_to_project` - "Confirming adds the owner to the project" (9.2).
- `watchers`, `raiser_id` and `deleted` on `Task` - the engine decides who may see a tracked figure from owner,
  raiser and watchers, and retires links whose task was deleted.
- `perms` and `active` on positions - the actor needs both to be rebuilt the way a token would build it.

### 4.4 The state Brain derives from facts (integration plan 9.3)

| Fact | Task not done | Task done |
|---|---|---|
| `target_met` | `figure_moved` (the owner gets Mark done) | `verified` |
| `not_met` | unchanged | `awaiting_figure` |
| `under_review` | `under_review` (no verdict) | `under_review` |

When the owner marks a `figure_moved` task done, Brain shows `verified`. The engine sends a fact only after two
loads agree; Brain does not second-guess it.

## 5. The browser's session (Brain's routes; devbrain serves the same)

The web app is served at `/data/` on Brain's origin and holds its access token in memory.

| Route | Request | Answer |
|---|---|---|
| `POST /api/v1/auth/refresh` | the `brain_refresh` httpOnly cookie, body `{}` (or `{"refresh_token"}`) | `{"access_token", "refresh_token", "token_type": "bearer", "expires_in"}` and the cookie anew; **401** `{"detail": "Could not validate credentials"}` with no valid session |
| `DELETE /api/v1/auth/session` | | 204, the cookie expired. No sign-in needed |
| `GET /api/v1/auth/me` | Bearer | Brain's `UserPublic` (`id`, `full_name`, `role`, ...). devbrain adds `title`, `positions`, `perms` |
| `ANY /brain/data/v1/...` | Bearer | the engine's `/api/data/v1/...` through the forwarder |
| `ANY /brain/data/engine/v1/...` | Bearer | the engine's `/api/v1/...` through the forwarder |

**Development only** (devbrain; no Brain has these; both answer the header `X-Devbrain-Development`):

| Route | Request | Answer |
|---|---|---|
| `GET /brain/dev/people` | | `[{"id", "name", "title", "initials", "active", "positions", "perms"}]` |
| `POST /brain/dev/sign-in` | `{"person": "<id>"}` (`{"person_id"}` also read) | as refresh, and sets `brain_refresh`; 404 unknown, 403 access switched off |
| `GET /brain/dev/tasks` | Bearer | tasks I own, raised or watch |
| `POST /brain/dev/tasks/{id}/status` | Bearer, `{"status"}` | the owner marks a task done (the three-load case) |
| `GET /brain/dev/notifications` | Bearer | my notification log (delivery ends here) |
| `GET /brain/dev/mappings` | | `{"companies": {brain id: business}, "projects": {brain id: [codes]}}` for seeding `di.mappings` |

Streams (Ask answers, job progress; NDJSON or `data:` lines) pass through the forwarder chunk by chunk, unbuffered.
