---
id: databoards
title: Databoards
wave: 3
model: opus
depends_on: [figures-access, finance-port]
owns:
  - engine/tests/access/routes/boards*.py
  - engine/app/modules/boards/**
  - engine/migrations/versions/*boards*
  - engine/tests/boards/**
  - web/src/features/data/http/boards.ts
  - web/src/data/boards/**
  - web/src/data/styles/boards.css
budget:
  tool_calls: 450
  tokens: 1000000
acceptance:
  - cd engine && PATH=/opt/homebrew/bin:$PATH uv run pytest -q -p no:cacheprovider tests/boards
  - cd web && PATH=/opt/homebrew/bin:$PATH npx vitest run src/data/boards src/features/data
---

# Brief

Databoards, core and extended, on the real API. Contract: `web/src/features/data/boards.repository.ts`, `types.ts`
(Board, Page, WidgetRef, Template, ShapeChange, RowDrill), routes in `http/boards.ts`; behaviour in
`mock/boards.ts` and its tests, and the Databoards section of
`/Users/palivelasrihari/FakhruddinAI/docs-claude/frontend/data-intelligence.md`. Features: section 1 of
`docs/data-intelligence-features.md` in the Brain repo. Read `harness/memory/kernel-api.md` and `figures-api.md`.

## Deliver
**Core:** boards, pages and tiles with full create, manage, delete and restore; blank, from a template, from a
sentence, by duplicating; follow and unfollow; transfer; arrange tiles; page tabs; slicers and the cross-filter; row
drill to transactions; focus and show as table; shape by prompt (preview, then apply or discard, each tile saying its
route); export of a page, cut to export access and watermarked. Who may: only the owner edits; a certified board only
its certifier deletes; an administrator transfers but does not edit.

**Extended:** publish a copy to a department, a company or the group, update it, unpublish it, set a default
(`publish` part, at that level; on publish say how many members will see no finance figures); certified boards (every
tile a certified KPI by the certified route; certification ends when one is not); department boards that can carry
Brain's work figures (through the Brain client; a work tile is live and read as the viewer); version history with
restore of an earlier layout; saved filter sets; subscribe: scheduled sending as a link and a summary in names and
directions, and the weekly brief, through the outbox; create a template from a board.

"From a sentence" and "shape" reuse the engine's dashboard designer (`app/api/dashboards_studio.py`, `app/workflows.py`)
as a job; without a model they answer `data_unavailable` and the screen says so. The nine finance views appear as
certified boards that open the finance screens.

## Acceptance, beyond the commands
- A board built from a template is exported; a board published to a department is seen only there.
- Every write is audited; a stale version answers 409 with the current board; delete then Undo restores it.
- The mock's own tests, pointed at the engine through a contract test, pass for every method of the repository.

## Carried over from wave 2
- A board export reuses `app/reports.py`. Keep its rules: closed figures read "Outside your export access", and the
  file names the businesses it covers (`covers_text`). Downloads carry the person's token; they are never plain links.
- Nobody has seen the studio's Edit tile form with live data. Look at it if you reuse it.
- Board jobs run in the worker, which is its own process: anything you register must be reached by `load_modules()`.
