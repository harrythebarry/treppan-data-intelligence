---
id: figures-access
title: Figures, access model and Home
wave: 2
model: opus
depends_on: [kernel, brain-bridge, web-shell]
owns:
  - engine/app/modules/figures/**
  - engine/app/modules/access/**
  - engine/app/modules/home/**
  - engine/migrations/versions/*figures_access*
  - engine/context/registry.yaml
  - engine/context/domains.yaml
  - engine/tests/figures/**
  - engine/tests/access/**
  - engine/tests/home/**
  - web/src/features/data/http/figures.ts
  - web/src/features/data/http/access.ts
  - web/src/features/data/http/home.ts
  - web/src/data/home/**
  - web/src/data/widgets/**
  - web/src/data/persona/**
  - harness/memory/figures-api.md
  - engine/app/semantic_model.py
  - engine/app/query.py
  - engine/app/dashboards.py
  - engine/app/api/**
  - engine/app/db.py
  - engine/app/worker.py
  - engine/app/lenses.py
  - engine/app/tasks_service.py
  - engine/app/semantics.py
  - engine/app/analytics.py
  - engine/app/workflows.py
  - engine/app/claims.py
  - engine/app/briefs.py
  - engine/tests/**
  - engine/app/platform/actor.py
  - engine/app/platform/people.py
  - engine/app/platform/results.py
  - engine/app/platform/access.py
  - engine/tests/platform/**
  - web/src/features/data/**
  - web/src/data/**
budget:
  tool_calls: 450
  tokens: 1000000
acceptance:
  - cd engine && PATH=/opt/homebrew/bin:$PATH uv run pytest -q -p no:cacheprovider tests/figures tests/access tests/home
  - cd engine && PATH=/opt/homebrew/bin:$PATH uv run pytest -q -p no:cacheprovider
  - cd web && PATH=/opt/homebrew/bin:$PATH npx vitest run src/features/data src/data/home src/data/widgets
---

# Brief

Build the part of the product API every module stands on: figures, who may see them, and Home. Spec:
`docs/ARCHITECTURE.md` sections 4, 5 and 6, decisions D5 and D6. Read `harness/memory/kernel-api.md` and
`harness/skills/add-a-module.md` first. The contract is the app's TypeScript: `web/src/features/data/types.ts`
(access vocabulary, `Kpi`, `Figure`, `Widget`, `WidgetData`, `Dimensions`, `FigureEvidence`, `HomeSummary`),
`figures.repository.ts`, `access.repository.ts`, `home.repository.ts`, and the routes in `http/figures.ts`,
`http/access.ts`, `http/home.ts`. The mock implementations in `web/src/features/data/mock/` show the intended behaviour.

## Deliver

1. **Domains:** every catalogue measure belongs to one of the nine domains. Record it in the catalogue
   (`context/registry.yaml` or `context/domains.yaml`) with a test that no measure is without one.
2. **The figures service** (`app/modules/figures/service.py`), the only way any module reads a figure:
   `figure(actor, kpi, slice, load=None)`, widget data for a stored widget and page filters, dimensions the actor may
   choose from, the transactions behind a figure, and export. It reads through the engine's compiler as the actor, with
   the actor's scope, and applies levels (`none`, `tracked`, `view`, `export`) and the tracked-task exception. A slice is
   `Group`, a company or a project (D6). Write `harness/memory/figures-api.md` for the module agents.
3. **The adapter** from the engine's datasets to the app's shapes (`kpi`, `bar`, `line`, `columns`, `table`, `list`,
   `checklist`). Values are exact: test each shape against the oracle. Where the app needs a derived number (a change,
   a share), the engine sends it; the browser does no arithmetic on money. Additive fields are fine.
4. **Widgets:** a stored library (`di.figures_widgets`) seeded from the nine standard views and the template library,
   each with its KPI request, route and domain. Routes: `GET /kpis`, `/kpis/{id}`, `/figures`, `/widgets`,
   `/widgets/{id}`, `/widgets/{id}/data`, `/dimensions`, `/evidence/figure`, `POST /widgets/{id}:export` (watermarked,
   cut to scope, needs `export`).
5. **Access model** (`app/modules/access/`): roles against domains with four levels and part rights (`di.role_grants`),
   presets, add a role from a preset, change grants with a required reason, effective access for a person, who can see
   a domain, preview as a role, and `GET /access/me`, `/access/personas`, `/access/people`. This is what turns the
   token's positions into the actor's `levels` and `parts`: plug it into the kernel's hook. Mappings of Brain companies
   and projects to data businesses and project codes (`di.mappings`) with a seed that fits devbrain's organisation.
6. **Evidence on a figure:** definition, formula, load, sign-off, transactions as far as access allows, and
   `hiddenCount`. The `around` list (rooms, cases, tasks, meetings) is filled by later modules; expose a small registry
   they add to.
7. **Home:** `summary`, `followed`, `needs-you`, `daily` (at most five, ranked by severity and by whether the person can
   act). Later modules contribute items through a registry; ship it working with what exists now.
8. **The app in real mode:** make Home, the widget, its menu and Preview as work against the engine through devbrain.
   Fix the HTTP repositories you own where the route or shape differs.

## Acceptance, beyond the commands
- A role held at one company sees only that company's rows; a role with `tracked` sees only its tracked figures; a
  role with `view` cannot export.
- Preview as a role shows exactly what that role sees, and refuses writes.
- No measure without a domain. Every widget shape equals the oracle's value.

## Carried over from wave 1
- The kernel left three hooks for you in `app/platform/people.py`: `set_actor_builder` (token positions to the actor's
  `levels` and `parts`), `set_preview_builder` (Preview as a role) and the level checks on figure reads. Until you
  plug them, a group position sees everything and every level is `none`. The engine's `/api/v1` figure routes check
  scope but not levels: enforce levels there too, through your service.
- Seed `di.role_grants` for devbrain's role ids (`cfo`, `ceo`, `fc`, `recv`, `hod`, `lead`, `emp`, `data_admin`) and
  `di.mappings` from devbrain's `GET /brain/dev/mappings` (a fixed seed file in the repo, not a call at start-up).
- Your migration is the pre-allocated empty revision for `figures_access` (see `harness/memory/kernel-api.md`).
- Run the stack live at least once: engine on 8020 with `AUTH_MODE=brain`, devbrain with `DEVBRAIN_PORT=8031`, the web
  app on 5195 with `VITE_PROXY_TARGET=http://127.0.0.1:8031`. Stop what you start.
