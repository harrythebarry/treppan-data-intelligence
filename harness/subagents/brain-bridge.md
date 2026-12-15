---
id: brain-bridge
title: Brain forwarder, integration API and devbrain
wave: 1
model: opus
depends_on: []
owns:
  - brain-side/**
  - engine/app/brain/**
  - engine/tests/brain/**
  - docs/contracts/brain-integration.md
  - docs/contracts/forwarded-routes.md
budget:
  tool_calls: 300
  tokens: 700000
acceptance:
  - cd brain-side && PATH=/opt/homebrew/bin:$PATH uv run pytest -q
  - cd engine && PATH=/opt/homebrew/bin:$PATH uv run pytest -q -p no:cacheprovider tests/brain
---

# Brief

Build both directions of the boundary with Brain, and a local stand-in for Brain that serves the same contracts.
Spec: `docs/ARCHITECTURE.md` sections 1, 3, 7, 8 and 9. Brain's conventions: `/Users/palivelasrihari/FakhruddinAI/CLAUDE.md`
("Backend conventions", "Testing conventions"), `docs-api/API.md`, `docs-claude/backend/identity-and-paca-api.md`,
`docs-claude/backend/merged-stack.md`. Read those parts; do not explore Brain's code further than you need.

## Deliver

1. **The contract** (`docs/contracts/brain-integration.md`): every route of section 7 with request and response shapes,
   errors, idempotency and what "as the person" means. Add anything the four modules will need that section 7 misses,
   and say why. Also `docs/contracts/forwarded-routes.md`: how a browser path maps to an engine path
   (`/brain/data/v1/*` to `/api/data/v1/*`; `/brain/data/engine/v1/*` to `/api/v1/*`), and that only listed routes are
   forwarded (the list is read from the engine's route list, served at an internal route, so it cannot drift).
2. **`brain-side/data_proxy/`**: a FastAPI router factory that Brain mounts. It takes Brain's own pieces as arguments
   (the current-user dependency, a function giving a person's positions and permissions, settings, an httpx client), so
   it imports nothing from Brain and can be tested alone. It: refuses routes not on the list; signs the person token of
   section 3.1 with the private key; forwards method, query, body, `Idempotency-Key`, `If-Match` and
   `X-Data-Preview-As`; streams responses through (answers are streamed); limits requests and running jobs per person;
   times out quickly and answers `data_unavailable` as problem+json when the engine is down; never retries a write that
   has no idempotency key. Follow Brain's conventions: httpx only, one long-lived client, hand-written stubs in tests,
   no mocking library.
3. **`brain-side/integration_api/`**: the router for section 7, taking Brain's services as a small protocol
   (people, org, tasks, notifications, context search, meetings). The protocol is the wiring surface.
4. **`brain-side/devbrain/`**: a small app for local runs and CI. A seed file of people, roles and the organisation
   that fits the sample ledger (businesses: Development, Construction, Property Management, Hospitality, Facilities
   Management, Trading; projects as in `engine/context/sample_reference.yaml`). Include at least: a CFO and a CEO at the
   group, a finance manager, a head of department at one company, a project lead on one project, a team member with no
   finance access, a data administrator. Sign-in by choosing a seeded person (development only, clearly labelled).
   It mounts the forwarder and implements the protocol with local storage (tasks, a notification log), and runs the
   outbox poller against the engine's `/internal/v1/outbox`. Port 8021.
5. **`engine/app/brain/`**: the engine's client for the integration API (httpx, one client, retries only where
   idempotent, typed results), with its own settings class, and a hand-written stub for other modules' tests.
6. **`brain-side/WIRING.md`**: the exact steps to mount this in the Brain repository: files to copy, the lines in
   `main.py`, settings to add, the key pair, the four permissions to register and where (see the integration plan,
   section 6.1, in the Brain repo's `docs/data-intelligence-integration-plan.md`), and how to test it there.

## Constraints
- `kernel` is building the engine's side of the token at the same time. Both of you build to section 3.1 exactly. Do not
  edit `engine/app/platform/`. If the spec is ambiguous, choose, and record the choice under DECISIONS in your report.
- `brain-side/` is its own Python project (its own `pyproject.toml`, Python 3.12 or later, runs under 3.14 too).
- No real Brain, no real sends. devbrain's notification "delivery" is a log table.
- Keys for devbrain are generated on first start into a local, ignored folder. None is committed.
