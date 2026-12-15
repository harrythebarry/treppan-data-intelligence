# Wiring Data Intelligence into Brain

What to copy into the Brain repository, the lines to add, the settings, the key pair, the permissions, and how to
test it there. The contracts are `docs/contracts/brain-integration.md` and `docs/contracts/forwarded-routes.md`.
Nothing here imports Brain: the two packages take Brain's pieces as arguments, so their tests run alone.

## 1. Copy

| From `brain-side/` | To `backend/` | |
|---|---|---|
| `data_proxy/` | `services/data_proxy/` | The forwarder, token signing, route list, limits, outbox poller |
| `integration_api/` | `services/data_integration/` | The integration API router, its schemas and the `BrainServices` protocol |
| `tests/test_data_proxy_*.py`, `tests/test_outbox.py`, `tests/test_integration_api.py` | `tests/` as `test_data_proxy_*.py`, `test_data_outbox.py`, `test_data_integration_router.py` | Change `from data_proxy` / `from integration_api` to the new module paths. `test_integration_api.py` uses devbrain's services as its fake: copy `devbrain/seed.py`, `seed.yaml`, `services.py`, `store.py` into `tests/data_fakes/` or write a smaller fake to the same protocol |

Inside the copied packages, change the relative imports' package names only. No new dependency: they need
`fastapi`, `httpx`, `pydantic` and `cryptography` (installed through `python-jose[cryptography]`). The tests need
`pyjwt[crypto]` in `requirements-dev.txt` (only to verify the tokens; python-jose cannot verify EdDSA). devbrain
(`pyyaml`, `uvicorn`) is not copied.

## 2. Settings (`services/shared/config.py`, `IngestionSettings`)

```python
    # Data Intelligence (brain-side WIRING.md). Off unless switched on.
    data_engine_enabled: bool = False
    data_engine_url: str = ""                          # http://data-engine.apps.svc:8020
    data_engine_signing_key_file: str = ""             # Ed25519 private key (PEM), from a sealed secret
    data_engine_service_token: SecretStr = SecretStr("")   # the engine's credential for /internal/data/v1
    data_outbox_poller_enabled: bool = False           # one backend per engine database, like the other pollers
    data_proxy_requests_per_minute: int = 120
    data_proxy_max_in_flight: int = 8
    data_proxy_max_jobs: int = 2
```

The engine side holds the same service token as `BRAIN_SERVICE_TOKEN` and the public key as
`BRAIN_TOKEN_PUBLIC_KEY_FILE` (or `BRAIN_TOKEN_PUBLIC_KEY`), and points `BRAIN_INTEGRATION_URL` at
`http://<brain backend>/internal/data/v1`.

## 3. The key pair

Brain signs; the engine holds only the public half. Make it once per environment, outside both repositories:

```bash
python -c "from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey as K; \
from cryptography.hazmat.primitives import serialization as s; k=K.generate(); \
open('data-engine-signing.pem','wb').write(k.private_bytes(s.Encoding.PEM,s.PrivateFormat.PKCS8,s.NoEncryption())); \
open('data-engine-signing.pub.pem','wb').write(k.public_key().public_bytes(s.Encoding.PEM,s.PublicFormat.SubjectPublicKeyInfo))"
```

Seal the private key into Brain's secrets (`deploy/`, mounted read-only, path in `DATA_ENGINE_SIGNING_KEY_FILE`) and
the public key into the engine's. Delete both local files. To rotate: give the engine both public keys, switch
Brain's private key, then remove the old public key (the token's `kid` names which key signed it). Generate a
separate service token (`python -c "import secrets; print(secrets.token_urlsafe(48))"`) for both sides.

## 4. `main.py`

In the lifespan, where the other long-lived clients are built (only when `data_engine_enabled`):

```python
from services.data_proxy import DataProxySettings, OutboxPoller, TokenSigner

    if settings.data_engine_enabled:
        app.state.data_signer = TokenSigner.from_file(settings.data_engine_signing_key_file)
        app.state.data_proxy_settings = DataProxySettings(
            engine_url=settings.data_engine_url,
            requests_per_minute=settings.data_proxy_requests_per_minute,
            max_in_flight=settings.data_proxy_max_in_flight,
            max_jobs=settings.data_proxy_max_jobs,
        )
        app.state.data_http = httpx.AsyncClient()          # timeouts are set per call by the forwarder
        app.state.data_services = BrainDataServices(SessionLocal, app)   # section 6
        if settings.data_outbox_poller_enabled:
            stop = asyncio.Event()
            poller = OutboxPoller(deliver=app.state.data_services.deliver_event, signer=app.state.data_signer,
                                  settings=app.state.data_proxy_settings, client=app.state.data_http)
            data_outbox_task = asyncio.create_task(poller.run(stop))
    ...
    # on shutdown: stop.set(); await data_outbox_task; await app.state.data_http.aclose()
```

With the other routers, **before** the `/paca` mount (as `task_storage_router` is):

```python
from services.data_proxy import build_data_proxy_router
from services.data_integration import build_integration_router
from services.data_proxy_wiring import person_claims   # section 5

if settings.data_engine_enabled:
    app.include_router(build_data_proxy_router(
        current_user=get_current_user,
        claims_for=person_claims,
        signer=lambda request: request.app.state.data_signer,
        settings=lambda request: request.app.state.data_proxy_settings,
        client=lambda request: request.app.state.data_http,
        prefix="/brain/data",
    ))
    app.include_router(build_integration_router(
        services=lambda request: request.app.state.data_services,
        service_token=lambda request: get_ingestion_settings(request).data_engine_service_token.get_secret_value(),
    ))
```

The integration API must not be reachable from outside the cluster: add `/internal/data/` to the ingress's
blocked paths (as `/internal/` is for other services) and allow it only from the engine's namespace in the network
policy.

## 5. Who the person is: `person_claims(user)`

A new `services/data_proxy_wiring.py`, async, returning `PersonClaims` or `None`:

- `id`: `user.account_id` (the task-engine account id; the id tasks use). `None` when the user has none or no access.
- `name`, `title`: `persons.full_name`, `persons.job_title`.
- `positions`: one per role the person holds, from what `services/authz` already reads:
  company-wide roles (engine `role_attachments`) as `Position(role, "group")`; department roles
  (`brain_role_assignments.scope_department_id`) as `Position(role, "department", dept_id)`; a role at one of the
  group's companies as `Position(role, "company", company_id)`; a project role (the project's Team tab) as
  `Position(role, "project", project_id)`. The role id is the role's stable name (Brain's `roles.name`).
- `perms`: the permission codes the person holds where they hold them (`authz.scope` / `can`), restricted to the
  Data ones (section 7).

Put the DB work in one `run_in_threadpool(...)`; this runs on every forwarded call, so cache per request only.
Test it with a throwaway app and `dependency_overrides`, as the other routers are tested.

## 6. Brain's services: `BrainDataServices`

Implement `services/data_integration/protocol.py::BrainServices` in `services/data_integration/service.py`. Each
method is async; put sync DB work in `run_in_threadpool`. Raise `NotFound`, `Forbidden`, `Conflict`, `Invalid` from
`services/data_integration/errors.py`.

| Method | Over |
|---|---|
| `people`, `search_people` | `persons` (respect Hide people: never return a hidden person) |
| `org` | companies, departments, `brain_projects` and the project's fixed work areas |
| `positions` | the same reading as section 5, by account id |
| `project_members` | the project's members, read with `acting_as(acting)`; open tasks per owner from the dashboard's reads |
| `create_task` | `with acting_as(acting):` the engine's task create, under the work area's parent task, storing `link_id`; a `brain_data_task_keys` table (key, request hash, task id) for idempotency, in the same transaction as nothing else - write the key first, then the task, then confirm |
| `tasks` | the engine's task reads by id, and the key table by link id; deleted tasks as `deleted: true` |
| `add_fact` | a `brain_data_task_facts` table (fact id unique) and the state of `docs/contracts/brain-integration.md` 4.4, drawn by the board overlay |
| `add_watcher` | Brain's watching tasks, as the person |
| `deliver` / `deliver_event` | Brain's notification service, one row per event id (unique), inside the daily bundle when `bundle` |
| `context_search` | TAI's retrieval, filtered by `chat.router._source_or_403`'s rule; count the rest |
| `meeting_series`, `meeting_statements` | `project_series_map`, meetings and transcripts, by See meetings |

New tables go in `alembic_brain` with the `brain_` prefix.

## 7. Permissions to register

The integration plan (section 6.1) names four; the architecture's parts table (section 4) needs four more. Register
all eight, each in every place 6.1 lists (the engine's action list, platform roots and four policy files; the reach
lists; company-level extras in `levels.py`; Brain's catalogue with a new "Data" group; the migration writing the
shipped policies; the registry tests; `docs-api/API.md`):

| Code | Label | Held at | Opens in the engine |
|---|---|---|---|
| `data.finance:read` | View finance data | Group; a company from phase 2 | (scope comes from positions and mappings) |
| `data.connections:manage` | Manage finance connections | Group | `sources` |
| `data.kpis:certify` | Sign off KPIs | Group | `certify` |
| `databoards:publish` | Publish Databoards | Group, company or department | `publish` |
| `datalens:manage` | Manage lenses | Group or company | `lensManage` |
| `datarooms:open` | Open Datarooms | Group, company or department | `rooms` |
| `evidence:playbooks` | Manage playbooks | Group or company | `playbooks` |
| `data.access:manage` | Manage data access | Group | `admin` |

## 8. Test it there

```bash
cd backend && ../.venv/bin/python -m pytest tests/test_data_proxy_*.py tests/test_data_outbox.py \
    tests/test_data_integration_router.py -q
```

Then against a running engine on the local merged stack, with `data_engine_enabled=true` and the poller off:
sign in as the CFO, `GET /backend/brain/data/v1/me` answers the engine's actor; as an employee with no data
permission, a finance route is refused by the engine (403), not by Brain. From the engine's side,
`engine/tests/brain` holds the client's contract tests; point `BRAIN_INTEGRATION_URL` at the local backend to read
`/meta`.

## 9. devbrain (local and CI only)

devbrain serves all of the above from `seed.yaml` and SQLite, so the engine and the web app run without Brain.

```bash
cd brain-side && uv run python -m devbrain            # 127.0.0.1:8021; or: uvicorn devbrain.main:app --port 8021
pip install ./brain-side                             # the image; app devbrain.main:app, GET /health
```

| Variable | Default | |
|---|---|---|
| `DEVBRAIN_ENGINE_URL` | `http://127.0.0.1:8020` | The engine |
| `DEVBRAIN_KEY_DIR` | `/var/lib/devbrain` if writable, else `brain-side/devbrain/.local` (git-ignored) | `private.pem` (0600) and `public.pem` are made here on first start; the engine reads `public.pem` (`BRAIN_TOKEN_PUBLIC_KEY_FILE`) |
| `DEVBRAIN_DB` | `<key dir>/devbrain.sqlite3` | Sessions, tasks, facts, the notification log |
| `BRAIN_SERVICE_TOKEN` | none | The engine's credential; without it the integration API refuses every call |
| `DEVBRAIN_POLL_OUTBOX` | `true` | Poll the engine's outbox every `DEVBRAIN_POLL_SECONDS` (5) |
| `DEVBRAIN_SEED` | `devbrain/seed.yaml` | Another seed file |
| `DEVBRAIN_SECURE_COOKIE` | `false` | `Secure` on the refresh cookie (behind HTTPS) |

`python -m devbrain.keys [folder]` makes the key pair ahead of a start. devbrain refuses `APP_ENV=production`.
`GET /brain/dev/mappings` gives the seed's Brain ids against data businesses and project codes, to load into the
engine's `di.mappings`. The seeded people (invented; the Data app's mock people): `rania` CFO and `yusuf` CEO at
the group, `omar` finance manager at the group, `hana` receivables at the Development company, `karim` head of
department (Development & Delivery), `layla` project lead (Tréppan Tower), `yousef` team member with no finance
access, `daniel` sales, `nadia` data administrator, and `sami`, whose access is switched off.
