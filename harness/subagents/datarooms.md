---
id: datarooms
title: Datarooms
wave: 3
model: opus
depends_on: [figures-access]
owns:
  - engine/tests/access/routes/rooms*.py
  - engine/app/modules/rooms/**
  - engine/migrations/versions/*rooms*
  - engine/tests/rooms/**
  - web/src/features/data/http/rooms.ts
  - web/src/data/rooms/**
  - web/src/data/styles/rooms.css
budget:
  tool_calls: 400
  tokens: 900000
acceptance:
  - cd engine && PATH=/opt/homebrew/bin:$PATH uv run pytest -q -p no:cacheprovider tests/rooms
  - cd web && PATH=/opt/homebrew/bin:$PATH npx vitest run src/data/rooms src/features/data
---

# Brief

Datarooms, core and extended. Contract: `rooms.repository.ts`, `types.ts` (Room, Member, Message, Decision, ScopeGrant,
AnswerCardRef, EvidenceRef), `http/rooms.ts`; behaviour in `mock/rooms.ts` and its tests. Features: section 3 of
`docs/data-intelligence-features.md` in the Brain repo. The engine has room mechanics in `app/api/workspace.py`
(shared chart, thread, evidence, a decision refused without evidence, a private Ask panel): reuse the logic, move it
behind the product API, and retire the old room routes from the route list.

## Deliver
**Core:** open a room from a figure, signal, widget, case or blank, declaring its data scope; invitations refused when
a person's scope does not cover the room's; nobody outside the scope can read it; one shared chart on the same load for
everyone; the thread with evidence (a figure, an answer card, transactions, a document reference); a message that
states a figure without evidence is held; propose a decision (needs evidence), agree, disagree with a reason, withdraw;
tasks raised from the room (through the tasks module); progress Opened, Discussing, Decision proposed, Closed; close
with an outcome; reopen within 30 days; file under a department or project; remove a member; hand over; edit or delete
your own message (a placeholder stays); delete only before a decision; closed rooms, decisions are records.

**Extended:** live updates without reloading (a streamed feed per room over the forwarder; members only); rooms on a
meeting series with a pre-read cut two hours before it meets (series from the Brain client); claims in messages
checked against the data (the engine's claim checker, `app/claims.py`: code decides the verdict, the model only words
it), with the verdict attached to the message.

## Acceptance, beyond the commands
- Someone outside a room's scope cannot be invited or read it, by any route.
- A decision cannot be recorded without evidence; a recorded decision raises its tasks.
- A message appears for another member without reloading.
- Members are told of new messages (digest), proposed decisions and closure through the outbox, with no figure.

## Shared pieces to use (built in the first half of wave 3)
- `harness/memory/tasks-api.md` (raise and read tasks), `harness/memory/boards-api.md` (boards and tiles), and the last
  section of `harness/memory/kernel-api.md`: background jobs, work on the clock, tiles of your own, and the route list.
- A task or a membership never opens a figure outside the rows the person's role covers (docs/ARCHITECTURE.md section 4).
- A validation error never repeats what was sent, and nothing that could be a secret goes in the audit.
- A live feed must end when a person leaves the room or loses access: check on each send, not only when it opens. Streams
  count against the forwarder's limits (`brain-side/data_proxy/settings.py`); say in your report what one open room uses.
- Your lines in `harness/memory/leftovers.md`.
