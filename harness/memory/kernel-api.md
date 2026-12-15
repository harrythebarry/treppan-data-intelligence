# Kernel API (engine platform)

What a module uses from `engine/app/platform/` and `engine/app/modules/`. Written by `kernel`. The spec is
`docs/ARCHITECTURE.md` sections 3 to 6, 8 and 10; the code is the source of truth. Step-by-step guides:
`harness/skills/add-a-module.md`, `harness/skills/add-a-route.md`.

## Sign-in (app/platform/auth.py) — done for you by `app/main.py`

Every request passes one boundary before any route runs. `/internal/v1/*` takes Brain's service token;
`/api/v1/*` and `/api/data/v1/*` take Brain's person token, and in `AUTH_MODE=dev` (only with `APP_ENV` local or test)
also the development header `X-Syncra-Persona: <persona id>` (or the `syncra_persona` cookie). No credentials: 401.

Person token: JWT, `alg: EdDSA` (Ed25519), `Authorization: Bearer <token>`. Required claims `iss=brain`,
`aud=data-engine`, `sub`, `iat`, `exp` (`exp - iat <= 60`), `jti` (refused if seen again in its life), `mth` (upper
case) and `pth` (the **engine** path, e.g. `/api/data/v1/kpis`, no query string). Optional `name`, `title`,
`pos` (`[{"role","at","ref"}]`, `at` in group|company|department|project), `perms` (list of strings). `sub` may not
start with `system:` or `service:`. Service token: same, `aud=data-engine-internal`; `mth`/`pth`/`jti` checked when
present. Keys: `BRAIN_TOKEN_PUBLIC_KEY` (PEM; `\n` escapes accepted) or `BRAIN_TOKEN_PUBLIC_KEY_FILE`; the service
token uses `INTERNAL_TOKEN_PUBLIC_KEY[_FILE]`, falling back to the person key. The replay cache is in-process: one API
replica per cache until it moves to the database.

`X-Data-Preview-As: <role id>`: only for an actor holding `admin`; the actor is rebuilt by the preview hook; every
write (POST/PUT/PATCH/DELETE) is refused 403 while previewing. Without a preview hook: 404.

## The actor (app/platform/actor.py)

```python
from app.platform.actor import Actor, ScopeGrant, current_actor, acting_as, system_actor

actor = current_actor()            # raises DataError("unauthenticated") when nobody is signed in
actor.id, actor.name, actor.kind   # kind: person | system | service
actor.scope                        # "*" or tuple[ScopeGrant(business, projects | None)]
actor.level("receivables")         # none | tracked | view | export
actor.at_least("cash", "export")   # bool
actor.has("publish")               # parts: boards publish lens lensManage rooms evidence playbooks admin certify sources
actor.previewing                   # role id or None
actor.grants_setting, actor.scope_hash
with acting_as(system_actor("system:lens")):   # system:lens | system:verify | system:schedule; full scope
    ...
```
Constants: `DOMAINS`, `LEVELS`, `PARTS`, `PERMISSION_PARTS` (Brain permission -> part). Scope helpers:
`covers(reader_scope, stored_scope)`, `grants_setting(scope)`, `scope_from_setting(text)`, `normalise_grants(...)`.
`app.identity` (`current_user()`, `person()`, `access()`, `personas()`, `set_user(id)`) is a thin reader kept for the
engine's old call sites; new code uses `current_actor()`.

## Hooks (app/platform/people.py) — set once, at import of the module that owns the answer

```python
from app.platform.people import set_actor_builder, set_preview_builder, set_people_source, default_actor, Identity

def build(identity: Identity) -> Actor:      # identity: id, name, title, positions, perms, source ("token"|"dev"|"job")
    if identity.source == "dev":
        return default_actor(identity)       # keep dev personas as the kernel seeds them, or map them yourself
    ...mappings + di.role_grants...
    return Actor(id=identity.id, name=identity.name, title=identity.title, kind="person",
                 positions=identity.positions, scope=grants, levels=levels, parts=parts, perms=identity.perms)
set_actor_builder(build)                     # figures-access
set_preview_builder(lambda admin, role_id: actor_as_role(role_id))   # figures-access; None = unknown role
set_people_source(lambda person_id: brain.person_with_positions(person_id))  # brain-bridge: Identity, a mapping
                                             # like the token claims ({id|sub, name, title, positions|pos, perms}), or None
```
Default builder (until figures-access plugs in): a token person gets scope `"*"` only for a `group` position, else
no rows; every level `none`; parts only from `perms`. A dev persona gets its seeded businesses/projects as grants,
every domain at `export`, parts `boards lens evidence` plus those its seeded permissions open (`DEV_PERMISSIONS`:
data_admin holds `sources` and `admin`; ceo/cfo/finance_manager hold `certify`, `publish`, `lensManage`,
`playbooks`; everyone holds `rooms`). Jobs: `actor_for_person(person_id)` re-derives access when the job runs.

## Declaring access (app/platform/access.py, routes.py)

```python
from fastapi import APIRouter, Depends
from app.platform.access import needs, signed_in, part, level, owner, public, internal, ensure_owner

router = APIRouter(prefix="/boards", tags=["boards"])

@router.get("")
def boards(actor: Actor = Depends(needs(part("boards")))):      # any of the named parts
    ...
@router.get("/{board_id}/figures")
def figures(board_id: str, actor=Depends(needs(level("receivables", "view")))):
    ...
@router.delete("/{board_id}")
def delete(board_id: str, actor=Depends(needs(owner("board")))):  # signed in; you check ownership:
    ensure_owner(actor, row["created_by"])                         # -> 403 not_owner
```
`signed_in()`: any person (scope still cuts every figure). `public()`: health only. `internal()`: Brain's service.
A route with no declaration is refused (403) and fails `tests/platform/test_route_list.py`. For a router written
without `Depends(needs(...))`, `declare(router, {("GET", "/path"): signed_in(), ...})` after the routes (every route
must be in the table). `route_list(app)`, `undeclared(app)` list them; Brain reads `GET /internal/v1/routes`.

## Errors (app/platform/errors.py)

```python
from app.platform.errors import DataError
raise DataError("out_of_scope")                      # status from the code; title from the code
raise DataError("needs_reason", "Say why the grant changes.")
raise DataError("version_conflict", current=present(row))
```
Codes: out_of_scope 403, needs_reason 422, has_decision 409, last_page 409, is_record 409, version_conflict 409,
not_owner 403, figure_in_title 422, needs_target 422, needs_evidence 422, not_found 404, forbidden 403,
unauthenticated 401, data_unavailable 503, invalid 422. Under `/api/data/v1` and `/internal/v1` every error (also
validation errors, which become `invalid`) is `application/problem+json`:
`{"type":"about:blank","code","title","status","detail","current"?,"requestId"?}`. `DataError` is a `ServiceError`, so
under `/api/v1` it keeps that API's `{"error":{"code","message"}}` shape.

## Writes (app/platform/http.py, lifecycle.py, audit.py)

```python
from fastapi import Request
from app.platform.http import write, if_match, PageParams, paged
from app.platform import audit, lifecycle, outbox

@router.post("", status_code=201)
def create(body: BoardIn, request: Request, actor=Depends(needs(part("boards")))):
    outbox.guard_words(body.title)                   # 422 figure_in_title
    def work(conn):                                  # one transaction: key, row, audit, outbox
        row = conn.execute(text("INSERT INTO di.boards_boards(title,created_by) VALUES(:t,:by) RETURNING *"),
                           {"t": body.title, "by": actor.id}).mappings().one()
        audit.record(conn, "board.created", "board", row["id"], after=dict(row))
        return present(row)
    return write(request, work, status=201)          # Idempotency-Key required; a repeat answers the stored body
                                                     # (header Idempotent-Replayed: true); same key + other body: 422
@router.patch("/{board_id}")
def rename(board_id: UUID, body: BoardIn, request: Request, actor=Depends(needs(owner("board")))):
    version = if_match(request)                      # If-Match: 7 ("7" and W/"7" accepted); missing: 428 invalid
    return write(request, lambda conn: present(lifecycle.update(conn, "board", board_id, version,
                                                                {"title": body.title}, present)))
```
- `lifecycle.register("board", "di.boards_boards", is_record=None, name_column="title")` once at import.
  `LIFECYCLE_COLUMNS` is the column fragment for `CREATE TABLE`. `fetch`, `update` (stale version: 409 with
  `current`), `soft_delete` (answers the app's `SoftDeleted` `{type, id, restoreUntil}`; a record: 409 `is_record`),
  `restore` (within 30 days, else 404), `purge(conn)`, `lifecycle_of(row)` (the app's Lifecycle fields). The worker
  runs `housekeeping()` every minute: the purge, and idempotency keys older than a day.
- `audit.record(conn, action, object_type, object_id, before=, after=, reason=)` in the caller's transaction: actor,
  preview role, scope, scope hash, load, request id. `di.audit` refuses UPDATE/DELETE/TRUNCATE (trigger, and the app
  role has no UPDATE/DELETE on it). `audit.events(conn, object_type, object_id, actor, limit)` reads it.
- Pages: `page: PageParams = Depends()` gives `page.limit` (1..200, default 50) and `page.after` (the decoded cursor
  list). Fetch `LIMIT page.limit + 1` after the cursor in key order and answer
  `paged(rows, page.limit, key=lambda r: (r["created_at"], r["id"]), present=present)` ->
  `{"items": [...], "next": "<cursor>" | None}`.

## Outbox and the figure guard (app/platform/outbox.py)

```python
outbox.emit(conn, "signal.escalated", [person_id], "signal", signal_id,
            "Tréppan Tower collections below plan, third load", link=f"/data/lens/signals/{signal_id}",
            channels=["app"], bundle=True, id_=f"evt_signal_{signal_id}_{load}")   # stable id: a repeat is kept once
outbox.has_figure(text) / outbox.without_figures(text) / outbox.guard_words(*texts, field="title")
```
Text with any digit is refused (422 `figure_in_title`), as the app's `hasFigure`; links are app paths under `/data/`
with ids only and no query. Brain claims with `POST /internal/v1/outbox:claim {"limit","leaseSeconds"}` ->
`{"items": [event]}` (event: `id, type, at (UTC, Z), to, object{type,id}, text, link, channels, bundle`) and acks with
`POST /internal/v1/outbox:ack {"ids": [...]}` -> `{"acknowledged": n}`. An unacked event is offered again after its
lease. The two-loads rule and the daily cap of five are the emitting module's and Brain's.

## Figures and scope in SQL

The views read `syncra.grants` (`'*'` or a JSON list of `{"business","projects"}`). Modules never open the reader
connection themselves: figures come through `app/modules/figures/service.py` (figures-access), which uses
`app.db.analytics_connection(pub, filters, scope=None)` — `scope=None` means the current actor's; it also accepts a
grants tuple, `"*"`, or the old `{allowed_businesses, allowed_projects}` dict. No actor: refused.

## Stored results (app/platform/results.py)

Every state transaction carries `syncra.actor` and `syncra.actor_scope`; the trigger `di.stamp_scope()` writes
`computed_scope` on insert (already on ops.queries, app.messages, app.briefs, app.insights, app.exports,
app.report_revisions). For a module table: add `computed_scope text` and
`CREATE TRIGGER <name> BEFORE INSERT ON di.<table> FOR EACH ROW EXECUTE FUNCTION di.stamp_scope();`. Serve with
`results.require_visible(row)` (404 / 403 `out_of_scope`) or `results.visible(scope)` to hide or redraw;
`results.drop_scope(row)` before answering. No recorded scope counts as group-wide.

## Modules and migrations

`app/modules/<name>/router.py` defining `router` (an `APIRouter`, with its own `prefix`) is mounted under
`/api/data/v1` by `app/modules/__init__.py`; a module never edits `app/main.py` or `app/config.py`. Revisions, in
order after `014_platform`: `015_figures_access`, `016_boards`, `017_lens`, `018_rooms`, `019_evidence`, `020_ask`,
`021_admin_sources`, `022_brain`, `023_playbook_words`. Fill only your own. Tables in schema `di`, prefixed by module; the app role gets
SELECT/INSERT/UPDATE/DELETE on them automatically (default privileges). Tests empty every `di` table between tests.

## Settings (app/config.py) the kernel reads

`APP_ENV` local|test|production; `AUTH_MODE` brain|dev (`local_demo` = dev; default brain); `ALLOWED_HOSTS`,
`CORS_ORIGINS` (JSON lists); `BRAIN_TOKEN_PUBLIC_KEY[_FILE]`, `INTERNAL_TOKEN_PUBLIC_KEY[_FILE]`;
`TOKEN_LEEWAY_SECONDS` (5); `BRAIN_INTEGRATION_URL` (guard only); `MODEL_GATEWAY_URL`; `CONNECTOR_ALLOWED_HOSTS`,
`CONNECTOR_HOST_KEYS` (JSON host->pinned key), `CONNECTOR_ROOT`; `LOG_LEVEL`. Production refuses to start unless:
AUTH_MODE=brain, a public key is readable, the model provider is the gateway (`MODEL_BASE_URL` and any embedding URL
on `MODEL_GATEWAY_URL`) with `MODEL_CHAT` named, `BRAIN_INTEGRATION_URL` set and not devbrain, `ALLOWED_HOSTS` set
without `*`, `CONNECTOR_ROOT` set and every connector host pinned (`app.config.start_refusals`). Docs routes are off
in production. A module's own settings live in its `settings.py`.

## Work outside a request: jobs, the clock, tiles, the route list (added in wave 3)

- **A background job of your own:** `app.platform.job_kinds.register_job(kind, run, persist=None)`, queued with
  `app.jobs.submit(kind, payload, idempotency_key)`. It runs as the person who queued it, with their access as it is now.
- **Work on the clock:** `app.platform.schedule.register(name, fn, every=60)`. Runs as `system:schedule`, one worker at a
  time. Decide what is due from the database. "After the last lens run of a load" is such a check.
- **Tiles that are not in the library:** `figures.register_widgets("xx-", source)`; `/widgets/{id}`, its data and its
  export then work for them, read with the reader's access. `source` answers None when the person may not open what holds it.
- **The route list:** put your routes in `engine/tests/access/routes/<module>.py` (see that folder's `__init__.py`). Do
  not edit `test_every_route.py`. Give `store` so your objects are tested holding a planted figure.

Register all of these when your service is imported: the API and the worker both import every module's router.

## Private rows (`lifecycle.register(..., is_private="<SQL condition>")`)
For a row that exists only for its own people, such as a claim made in a room. The audit of `update`, `soft_delete` and
`restore` keeps only that it happened; Recently deleted shows it only to the person who deleted it; and nobody else can
restore it, the data administrator included. A condition that answers NULL counts as private.
