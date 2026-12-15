---
id: ask-mcp
title: Ask, search, voice and the MCP
wave: 3
model: opus
depends_on: [figures-access, finance-port]
owns:
  - engine/tests/access/routes/ask*.py
  - engine/tests/access/routes/mcp*.py
  - engine/app/modules/ask/**
  - engine/app/modules/search/**
  - engine/app/mcp/**
  - engine/migrations/versions/*ask*
  - engine/tests/ask/**
  - engine/tests/search/**
  - engine/tests/mcp/**
  - web/src/features/data/http/ask.ts
  - engine/app/ai.py
  - engine/scripts/evaluate.py
  - web/src/data/sheets/AskSheet.tsx
  - web/src/features/data/mock/ask.ts
  - web/src/features/data/http/index.ts
  - web/src/data/layout/TopBar.tsx
  - web/src/features/data/http/home.ts
  - web/src/data/ask/**
  - web/src/data/styles/ask.css
  - docs/contracts/mcp.md
  - docs/contracts/tai-answer-card.md
budget:
  tool_calls: 400
  tokens: 900000
acceptance:
  - cd engine && PATH=/opt/homebrew/bin:$PATH uv run pytest -q -p no:cacheprovider tests/ask tests/search tests/mcp
  - cd web && PATH=/opt/homebrew/bin:$PATH npx vitest run src/data/ask src/features/data
---

# Brief

One way to ask the data, everywhere. Contract: `ask.repository.ts`, `types.ts` (AnswerCard, AskAnswer, AskContext);
the engine's Ask is `app/workflows.py`, `app/ai.py`, `app/sql_semantics.py`, `app/claims.py`, with three labelled
routes (certified, composed, exploratory) and the rule that a narrative holding a digit not taken from evidence is
refused. Reuse it. (The Ask repository's HTTP half is in `web/src/features/data/http/home.ts` today: move it to
`http/ask.ts` and re-export.)

## Deliver
1. **`POST /ask`** on the product API: asked with the page's context (board, widget, room, filters); answers one card
   labelled by route, with its sign-off, its figures computed by code, its source, and what can be done with it (add to
   a board, alert, post to a room). Streamed over fetch; the repository reads the finished card. `GET /ask/suggestions`.
2. **The fallback the execution plan names:** a setting for "certified answers only", where code matches the question
   to a catalogue KPI and no model plans anything. It is the default when no model is configured or the configured
   model is not the approved local one.
3. **Model egress rule:** with real data, questions and figures go only to the configured gateway's local model. A
   hosted model may be used only while the active load is the sample ledger. Enforce it in one place, with a test.
4. **The spoken line:** every answer carries `spoken`, names and directions with no figure, for voice and WhatsApp.
   In the app: speak a question (the browser's speech recognition, where present) and hear the spoken line; the figures
   stay on the card. Nothing is sent to an outside speech service.
5. **Boards and tiles from a sentence**, and the private Ask in rooms, as calls other modules make to your service.
6. **Search** (`GET /search?q=`): boards, lenses, signals, rooms, cases and KPIs, cut to the person's access.
7. **The read-only MCP** (`app/mcp/`): tools to list KPIs, read a figure, query a KPI request, read evidence and ask,
   under the asker's token and access, every call audited. `docs/contracts/mcp.md` says how an assistant connects.
8. **The TAI answer card contract** (`docs/contracts/tai-answer-card.md`): the card as JSON, the reference id TAI keeps
   in memory instead of the card, and the rule that TAI shows it unchanged. A test that the card's reference holds no
   figure.
9. **The evaluation harness:** `scripts/evaluate.py` runs the question set (40 today; any file of the 150 later)
   against the configured endpoint and reports: certified answers equal to the signed-off figure, right KPI and filters,
   exploratory correct and labelled. It never runs in tests.

## Acceptance, beyond the commands
- An answer, typed or spoken, equals the same KPI on a view, with its label and source; the spoken line has no figure.
- An assistant reading through the MCP gets the same figure, within its user's access.
- With "certified only" on, no model is called.

## Shared pieces to use (built in the first half of wave 3)
- `harness/memory/tasks-api.md` (raise and read tasks), `harness/memory/boards-api.md` (boards and tiles), and the last
  section of `harness/memory/kernel-api.md`: background jobs, work on the clock, tiles of your own, and the route list.
- A task or a membership never opens a figure outside the rows the person's role covers (docs/ARCHITECTURE.md section 4).
- A validation error never repeats what was sent, and nothing that could be a secret goes in the audit.
