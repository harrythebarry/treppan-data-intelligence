---
id: kernel
title: Engine platform kernel and security
wave: 1
model: opus
depends_on: []
owns:
  - engine/app/platform/**
  - engine/app/modules/__init__.py
  - engine/app/main.py
  - engine/app/config.py
  - engine/app/identity.py
  - engine/app/cli.py
  - engine/app/worker.py
  - engine/app/db.py
  - engine/app/errors.py
  - engine/app/api/**
  - engine/migrations/**
  - engine/tests/conftest.py
  - engine/tests/platform/**
  - engine/tests/test_*.py
  - engine/pyproject.toml
  - engine/uv.lock
  - harness/memory/kernel-api.md
  - harness/skills/add-a-module.md
  - harness/skills/add-a-route.md
budget:
  tool_calls: 400
  tokens: 900000
acceptance:
  - cd engine && PATH=/opt/homebrew/bin:$PATH uv run pytest -q -p no:cacheprovider
  - cd engine && PATH=/opt/homebrew/bin:$PATH uv run pytest -q -p no:cacheprovider tests/platform
  - cd engine && PATH=/opt/homebrew/bin:$PATH uv run ruff check app/platform tests/platform
---

# Brief

Turn the engine from a local demo that trusts a persona header into a service that fails closed, and give every later
module one small kernel to build on. Read `docs/ARCHITECTURE.md` sections 2 to 6 and 10 first; they are the spec.
Read `engine/docs/ARCHITECTURE.md` for how the engine works today.

## Starting point (verified)
- `app/identity.py` holds a persona in a context variable; a missing persona defaults to `cfo`, with full access.
- `app/main.py` sets it from `X-Syncra-Persona`, and hard-codes trusted hosts.
- `app/config.py` refuses any mode but `local_demo`.
- `app/db.py::analytics_connection` passes two flat lists (`syncra.allowed_businesses`, `syncra.allowed_projects`) to
  the views in `migrations/finance.sql`.
- Some routes in `app/api/core.py` have no access check (activating a load, explaining a source change, controls).
- About 88 call sites read the persona; about 124 test references use personas. The suite passes today.

## Deliver, in this order

1. **Actor and sign-in** (`app/platform/actor.py`, `auth.py`): the `Actor` of section 3.2; verification of the person
   token of section 3.1 (Ed25519, audience, expiry at most 60 s, `jti` replay cache, method and path binding); the two
   sign-in modes of 3.3; system actors; the internal service token of 3.4. Default identity is nobody. In `dev` mode the
   development header names a seeded person (the existing personas, turned into actors) so the existing tests and local
   runs keep working. `app/identity.py` becomes a thin reader of the current actor so existing call sites compile; it
   must raise or return no access when there is no actor, never a default person.
2. **Scope grants in the views:** replace the two flat lists with `syncra.grants` (section 4): all of a business, or
   named projects of a business, any number of them. A new migration recreates the views; do not edit SQL that an
   earlier migration re-reads in a way that changes what an earlier revision meant. Prove with a Postgres test that
   "all of business A and one project of business B" returns exactly those rows, and that no grants returns none.
3. **Permissions and the route list** (`app/platform/access.py`, `routes.py`): a way for every route to declare what it
   needs (a part, a level on a domain, ownership, any signed-in person, or internal service). Apply it to every existing
   `/api/v1` route, closing the unprotected ones. Two tests: every route called with no credentials answers 401; any
   route with no declaration fails the test.
4. **Write helpers for the product API** (`app/platform/http.py`, `lifecycle.py`, `errors.py`): problem+json errors
   with the app's codes; `Idempotency-Key` storage and replay; `If-Match` versions with the 409 body; soft delete,
   restore and the 30-day purge; cursor pagination; the lifecycle columns as a reusable table fragment.
5. **Audit, request log and outbox** (`app/platform/audit.py`, `outbox.py`): append-only audit written in the caller's
   transaction; a request log (actor, route, scope hash, load); the outbox of section 8 with claim and acknowledge
   routes under `/internal/v1`, and the guard that refuses text holding a figure. Port the app's rule
   (`hasFigure` / `withoutFigures` in `/Users/palivelasrihari/FakhruddinAI/frontend/src/features/data/access.ts`) so
   both sides agree.
6. **The stored-results rule:** answers, query results, briefs and exports record the scope they were computed under
   and are served only to a reader whose scope covers it.
7. **Settings and production guards** (section 10): hosts and origins from settings; `APP_ENV` of `local`, `test`,
   `production`; the start-up refusals. Jobs store the person and re-derive scope when they run (through a small
   interface the Brain client will implement; until it exists, the dev seed answers).
8. **The module loader and migrations:** `app/modules/__init__.py` mounts every `app/modules/<name>/router.py` under
   `/api/data/v1`. Create the `di` schema and one empty revision per module, in this chain after the platform revision:
   `figures_access`, `boards`, `lens`, `rooms`, `evidence`, `ask`, `admin_sources`, `brain`. Make the test
   database cleanup find tables by schema instead of a fixed list, so modules need not edit `conftest.py`.
9. **Write it down for module authors:** `harness/memory/kernel-api.md` (every public function and dependency a module
   uses, with a ten-line example each) and `harness/skills/add-a-module.md` and `add-a-route.md` (the exact steps,
   including how a test signs in as a given actor).

## Constraints
- The existing suite stays green. Change a test only where it asserted the old insecurity (a default person with
  access); say which in your report.
- Do not build figures, boards or any module. Do not touch `app/brain/` or `web/`.
- You may add dependencies (`pyjwt[crypto]` is expected). Keep the lockfile in step.
- Test keys are generated in the tests. No key file is committed.
