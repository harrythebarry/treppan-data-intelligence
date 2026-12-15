---
id: finance-port
title: Finance screens in the app
wave: 2
model: sonnet
depends_on: [kernel, web-shell]
owns:
  - web/src/finance/**
  - web/package.json
  - web/package-lock.json
  - web/vite.config.ts
  - web/vitest.workspace.ts
  - web/vitest.config.ts
  - web/src/data/DataApp.test.tsx
  - web/src/app/**
  - web/src/data/layout/**
  - web/src/data/DataApp.tsx
  - web/src/data/paths.ts
budget:
  tool_calls: 350
  tokens: 800000
acceptance:
  - cd web && PATH=/opt/homebrew/bin:$PATH npx tsc --noEmit -p .
  - cd web && PATH=/opt/homebrew/bin:$PATH npx vitest run src/finance
  - cd web && PATH=/opt/homebrew/bin:$PATH npm run build
---

# Brief

Bring the engine's own screens into the app's frame, so the app has everything both source applications had. Source:
`/Users/palivelasrihari/FakhruddinAI/Decision-Intelligence/frontend/src` (about 15,000 lines; read
`engine/docs/FRONTEND.md` first, it maps every file). They talk to the engine API, `/api/v1`, reached in the browser as
`/brain/data/engine/v1` (`docs/ARCHITECTURE.md` D5). Its contract is `engine/docs/API.md`.

## Deliver, in this order (core first)

1. **The nine finance views** under `/data/finance/:view`: the page filters and period picker, tiles, charts, drill-down
   in place, the point menu, the source panel down to the transactions, PDF and Excel export. Sidebar entry "Finance
   views" inside the Databoards group. This is the execution plan's M1.
2. **The studio** (`/data/finance/studio`): dashboards from a template or a sentence, revisions, direct edits.
3. **Ask, reports and the brief** (`/data/ask`, `/data/reports`, `/data/brief`): the answer with its route label, the
   claim view, report revisions, exports. Job progress over a fetch stream through `authorizedFetch` (not `EventSource`).
4. **Data and meaning** (`/data/admin/sources`): loads, catalogue, controls, source changes, the model endpoint; and
   **Integrations** (`/data/admin/integrations`): the connector portal.

## How
- Keep the source's structure in `web/src/finance/` (`pages`, `components`, `lib`); change imports, the API base, the
  session (the shell's `authorizedFetch` replaces the persona header) and routing (the app's router, base `/data/`).
- Bring its dependencies (ECharts, TanStack Query, Zod, its Radix pieces, Tailwind 4) into `web/package.json`. Scope its
  styles so they do not change the Data app's look and the Data app's do not change it. Its tokens are the ones the
  Data app's `data.css` already uses.
- Do not port its Rooms, Lenses, Tasks and My dashboard pages: the four modules replace them.
- Bring its unit tests for what you port. Its Zod contracts stay: a contract error must show, not a wrong screen.
- Drop its persona switcher and theme switch; the frame has both.

## Constraints
- `web-shell` built the frame; you now own `package.json`, the Vite config, `src/app` and the frame's navigation for
  this wave. Do not touch `src/features/data` or the module folders.
- Check each view in a browser against the engine through devbrain if both are up; otherwise say "not run in a browser".

## Carried over from wave 1
- The frame is in `web/` (React 19, TypeScript 5.9, Vite 5, React Router, base `/data/`). Session and fetch:
  `web/src/shared/api` (`authorizedFetch`, `streamLines`), `web/src/shared/session`. The engine API base for your
  screens is `ENGINE_BASE` from `web/src/features/data/http`.
- The engine API now checks permissions per route (`GET /internal/v1/routes` lists them). In dev sign-in, `rania` (CFO)
  sees everything and `nadia` (data administrator) holds `sources`; screens must show a refusal, not break, for others.
- Send `Accept: application/x-ndjson` on streamed requests so the forwarder gives them the long timeout.
