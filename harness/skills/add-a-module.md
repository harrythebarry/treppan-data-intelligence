# Add a module to the engine

For `figures-access`, `databoards`, `data-lens`, `datarooms`, `evidence`, `ask-mcp`, `admin-sources`. The kernel's API
is in `harness/memory/kernel-api.md`; read it first. Paths are relative to `engine/`.

## 1. The folder

```
app/modules/<name>/__init__.py      empty
app/modules/<name>/router.py        HTTP only; defines `router = APIRouter(prefix="/<area>", tags=["<name>"])`
app/modules/<name>/service.py       logic; raises DataError; no FastAPI imports
app/modules/<name>/schemas.py       Pydantic models, camelCase aliases to match web/src/features/data/types.ts
app/modules/<name>/settings.py      class <Name>Settings(BaseSettings), env prefix of your own; lru_cache accessor
tests/<name>/__init__.py, tests/<name>/test_*.py
```
`app/modules/__init__.py` mounts `router` under `/api/data/v1` (so `prefix="/boards"` serves `/api/data/v1/boards`).
Do not edit `app/main.py`, `app/config.py` or `tests/conftest.py`. A module that fails to import stops the engine
from starting: keep `router.py` importable at every step.

## 2. Tables

Fill only your own revision in `migrations/versions/` (`015_figures_access.py`, `016_boards.py`, `017_lens.py`,
`018_rooms.py`, `019_evidence.py`, `020_ask.py`, `021_admin_sources.py`, `022_brain.py`). Tables go in the `di`
schema, prefixed by the module (`di.boards_boards`, `di.lens_signals`). Every table a person can change carries the
lifecycle columns:

```python
from alembic import op
from app.platform.lifecycle import LIFECYCLE_COLUMNS

def upgrade():
    op.execute(f"""
        CREATE TABLE di.boards_boards (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            title text NOT NULL,
            {LIFECYCLE_COLUMNS}
        );
        CREATE INDEX ON di.boards_boards(created_by) WHERE deleted_at IS NULL;
    """)
```
Grants to the app role are automatic in `di`. A table holding a stored result (an answer, a query result, a brief,
an export) adds `computed_scope text` and the trigger `di.stamp_scope()` (see kernel-api.md, "Stored results").
Downgrades raise, like the rest of the chain. Then `uv run alembic upgrade head` against `tdi_dev` only if you need
the development database; the tests build their own.

## 3. Register what can be deleted

In `service.py`, at import: `lifecycle.register("board", "di.boards_boards", name_column="title")`, with
`is_record="<SQL condition>"` when some rows are records (a closed room, a decided case: never deleted, never purged).
The `type` is the app's `DeletableType`.

## 4. Routes

Follow `harness/skills/add-a-route.md` for each. Every route declares what it needs; the route-list test fails
otherwise (`tests/platform/test_route_list.py` checks the whole app, including your module).

## 5. Tests

`tests/<name>/test_*.py`. The `client` fixture gives a `TestClient` on the real app with the database prepared and
emptied (every `di` table is emptied between tests), signed in as the CFO persona by the development header. Ways to
be someone else:

```python
from tests.conftest import as_persona, person_headers, SOURCES

client.get("/api/data/v1/boards", headers=as_persona("hospitality_head"))     # a seeded persona (dev sign-in)
path = "/api/data/v1/boards"
client.get(path, headers=person_headers("p-42", "GET", path,                   # a Brain person token, signed
           pos=[{"role": "cfo", "at": "group", "ref": None}],                  # with the session's test key;
           perms=["databoards:publish"]))                                      # one token per call (jti)
anonymous.get(path)                                                            # the `anonymous` fixture: nobody
```
A token person goes through the actor builder (figures-access's once it lands; before that, a group position sees
everything at level `none`, others see nothing). To test with a given actor shape in-process:
`with acting_as(Actor(...)):`. Tests that call your service directly run as the CFO persona (the autouse
`signed_in_test` fixture); mark `@pytest.mark.no_actor` to run with nobody. Brain is reached only through
`app/brain/client.py`; use the stub `brain-bridge` provides. Models only through `app/ai.py` with stub transports.

## 6. Checks before you report

```bash
cd engine && PATH=/opt/homebrew/bin:$PATH uv run pytest -q -p no:cacheprovider tests/<name> tests/platform
cd engine && PATH=/opt/homebrew/bin:$PATH uv run pytest -q -p no:cacheprovider        # everything
cd engine && PATH=/opt/homebrew/bin:$PATH uv run ruff check app/modules/<name> tests/<name>
```
