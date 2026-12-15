---
id: data-lens
title: Data Lens and tasks in Brain
wave: 3
model: opus
depends_on: [figures-access]
owns:
  - engine/tests/access/routes/lens*.py
  - engine/tests/access/routes/tasks*.py
  - engine/app/modules/lens/**
  - engine/app/modules/tasks/**
  - engine/migrations/versions/*lens*
  - engine/tests/lens/**
  - engine/tests/tasks/**
  - web/src/features/data/http/lens.ts
  - web/src/data/lens/**
  - web/src/data/sheets/**
  - web/src/data/styles/lens.css
budget:
  tool_calls: 450
  tokens: 1000000
acceptance:
  - cd engine && PATH=/opt/homebrew/bin:$PATH uv run pytest -q -p no:cacheprovider tests/lens tests/tasks
  - cd web && PATH=/opt/homebrew/bin:$PATH npx vitest run src/data/lens src/data/sheets src/features/data
---

# Brief

Data Lens, core and extended, and tasks raised in Brain. Contract: `lens.repository.ts`, `types.ts` (Lens, Signal,
Alert, Watch), `http/lens.ts`; behaviour in `mock/lens.ts`, its tests, and the Data Lens section of
`docs-claude/frontend/data-intelligence.md` in the Brain repo. The engine already has the machinery: `app/lenses.py`,
`app/lens_detectors.py`, `engine/docs/DATA_LENSES.md`, `app/tasks_service.py`. Reuse it; do not write a second engine.

## Deliver
**Core:** lenses checked on every activated load; signals with their lifecycle (new, persisting, escalated,
acknowledged, snoozed, dismissed with a reason, resolved when two loads agree, lens removed, reopened) and history;
the signal detail drawn on its KPI; subscribe to a lens; personal alerts (condition, slice, frequency, also tell,
channels) checked on each load; the daily bundle in the app and by email through the outbox, at most five items a
person a day, told from the day's first load only.

**Extended:** lenses created, edited and proposed in the app (a lens is tied to one KPI with a goal; a proposed lens
runs once the KPI's owner approves); pause, resume, snooze; delete with its signals becoming "lens removed" and coming
back on restore; WhatsApp as a channel (names and directions only, through the outbox); "tell me when" from a meeting
line as an alert for the speaker (a Brain-side call creates it); watching conversations on a widget (rooms, meeting
statements, tracked tasks, mail, WhatsApp; digest or live); the Monday page: what moved, open signals, tasks awaiting a
figure. Today lenses are YAML files: keep those as shipped lenses and add stored ones beside them.

**Tasks in Brain** (`app/modules/tasks/`, decision D7): raise from any figure, signal or tile; first offer open tasks
on the same KPI and slice; suggest the project or the Finance operations project and a work area, and the owner from
the KPI's owner; a title with no figure; the target from plan where one exists, else required. Write order: the link
first with an idempotency key, then the Brain task carrying the link id, then confirm; a sweeper removes links that
never got a task. On every load verify with full scope and send Brain a fact (target met on load X, not met, under
review); "moved" only after two loads agree. Tracked tasks feed the access model's tracked exception. The engine's
local task table is retired from the route list.

## Acceptance, beyond the commands
- The planted collections case end to end: a signal on load 1, a task in Brain (the stub), done on load 2, verified on
  load 3, with a repeated event ignored.
- A lens created in the app runs on the next load and reaches its audience.
- A department-level role sees only its department's signals. No figure in any task, notification or outbox text.
- Nobody receives more than five data items in a day.

## Carried over from wave 2
- `/me/alerts`, `/me/watches` and `/me/lens-subscriptions` answer 404 until you build them; Home and the bell ask for
  them.
- The `tracked` rule (a person sees the one figure of a task they own) differs slightly between `/api/v1` and
  `/api/data/v1`. Make both use one function, the stricter reading, with a test that asks both.
- Lens runs happen in the worker, which is its own process: anything you register must be reached by `load_modules()`.
