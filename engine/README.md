# Data engine

The API and worker behind Treppan Data Intelligence. Python 3.12, FastAPI, PostgreSQL 17 with pgvector. It owns every
figure and every Data Intelligence object. It has no public route: only Brain reaches it, with a 60-second signed
person token. Read `docs/HANDOVER.md` first, then `docs/ARCHITECTURE.md`.

## What is here

| Path | What |
|---|---|
| `app/platform/` | The kernel: sign-in, the actor, permissions, the route list, errors, audit, outbox, idempotency, jobs, metrics |
| `app/modules/<name>/` | One folder per module: `router.py` (HTTP only), `service.py`, `schemas.py`, `settings.py`. Modules: access, admin, ask, boards, evidence, figures, home, lens, rooms, search, tasks |
| `app/api/` | The engine API (`/api/v1`): finance views, studio, reports, the brief, loads, connectors |
| `app/brain/` | The only client of Brain's integration API |
| `app/mcp/` | The read-only MCP server (`docs/contracts/mcp.md`) |
| `app/ai.py` | The only place a model is called, and `app/modules/ask/egress.py` decides what it may see |
| `context/` | The catalogue: `registry.yaml` (measures), `domains.yaml` (one of nine domains per measure), templates, lenses |
| `migrations/` | Alembic. The database schema is `di`. A filled revision is frozen once production exists: fix forward |
| `scripts/` | `verify_data` (the oracle), `check_templates`, `evaluate` (the model measurement), `write_api_doc`, `dev_reset.sh`, `smoke.py` |
| `tests/` | One folder per module, plus the older suite |
| `docs/` | The finance engine's own notes (loads, compiler, views). `docs/API.md` there is the older engine API note; the current reference is `../docs/API.md` |

## Run it

Put Homebrew on the path first (`export PATH=/opt/homebrew/bin:$PATH`). From the repository root the `Makefile` runs the
whole local stack. From `engine/`:

```bash
make setup      # engine/.env with generated local credentials; never commit it
make sample     # write the sample ledger (three loads) to data/input; every figure is generated
make reset-dev  # rebuild tdi_dev from nothing; calls the embedding endpoint if one is set (a paid call)
make api        # port 8020
make worker     # model-backed jobs, lens runs, task checks, scheduled sending, exports
```

The API needs devbrain or Brain for sign-in: `make devbrain` at the root. The worker is its own process and loads the
modules itself; a background job proves nothing unless a real worker ran it.

Settings are in `.env.example` (names only). Local `APP_ENV` is `local`; production refuses to start unless every guard
in `docs/ARCHITECTURE.md` section 10 holds. Ask runs by code alone when `ASK_CERTIFIED_ONLY=true` and no model is set.

## Test it

```bash
uv run pytest -q -p no:cacheprovider          # about ten minutes; each run makes tdi_test_<pid>
uv run pytest -q -p no:cacheprovider tests/boards
uv run ruff check app tests
uv run python -m scripts.verify_data          # every KPI against the oracle
```

If you kill a test run, drop its `tdi_test_<pid>` database yourself. A running API does not pick up a new module: restart
it before you chase a 403 or a 404. Tests use stub transports for models and a stub for Brain (`with use_brain(...)`).
No test calls a real model. `make evaluate-ai` calls a hosted model and costs money: do not run it on real data.

## Add things

- A route: declare what it needs (`app/platform/routes.py declare`); a route with no declaration fails a test. Then run
  `uv run python -m scripts.write_api_doc`.
- A measure: add it to `context/registry.yaml`, give it a domain in `context/domains.yaml`, and a row of words in
  `app/modules/ask/words.yaml`, or a test fails.
- A data source: `../docs/CONFIGURING_A_SOURCE.md`.
