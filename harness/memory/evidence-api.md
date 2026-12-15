# Evidence API (engine module `app/modules/evidence`)

For `datarooms` (a case from a message), `ask-mcp` (claims from an answer, packs) and anybody who links to a case.
Written by `evidence`. The code is the source of truth.

## Two rules that bind callers too

1. **Code decides a verdict.** `verdicts.py` holds every rule. A model only restates a statement as assertions, and words
   an explanation that is dropped when it names another verdict.
2. **Everything is read as the viewer.** A record of Brain (mail, document, meeting, WhatsApp) is kept as its kind and id;
   its title is read from Brain again for each reader. What a reader may not open is a number and nothing else. A check
   that states a figure reads "A check of a figure outside your data access" for somebody who does not cover it.

## Call from another module (import lazily)

```python
from app.modules.evidence import service as evidence

evidence.case(actor, case_id) -> dict        # the case as this person may read it; not_found when they may not open it,
                                             # the same as for a case that does not exist
evidence.claim(conn, actor, {"text": "", "where": "Dataroom", "kpi": "...",
                             "source": {"room": room_id, "message": message_id}}) -> dict
                                             # inside your write(). Then, after it commits:
from app.modules.evidence import claims
claims.queue(case["id"])                     # does nothing when the verdict is already there (state "checked")
```

- With a `source`, send no words: the engine reads the statement itself as the person, through `rooms.statement(...)` or
  Brain's meeting statements, and reads it again for every reader. The words are never stored in the case. A room claim
  calls `rooms.link_case(conn, actor, room, message, case)` in the same transaction.
- `kpi` is required: a claim is checked against a figure its claimant sees (`out_of_scope` otherwise).
- `state`: `checking` (the model has to read it, a job runs), `checked`, `failed` (the summary says why). With no model set
  up, a statement code can read whole still works ("Collections vs plan is 92% at Treppan Tower"); any other answers
  `data_unavailable` with words for the person.
- A claim's reviewer is whoever asked for it.
- **A claim with a `source` is as private as its source.** It opens for its claimant, and for whoever may read that
  message or statement now. For everybody else it is `not_found` and is not counted, whatever figures they see. `cases.readable`
  decides it for every path, on every read, and keeps no answer. For a room it asks `rooms.may_read(actor, {(room, message)})`
  (a held or withdrawn message gives a member no words). When Brain is away, a claim from a meeting opens for its claimant only. The audit keeps that it changed and never what it held, and Recently deleted
  lists it only to its claimant (`is_private` in `cases.py`; the table refuses an empty `source`). Never read `di.evidence_cases` yourself.

## A case

`{id, kind: task_done|claim, state, verdict: supported|not_yet|contradicted|cannot_check, subject, summary, note?,
explanation?, assertions[{verdict, text, closed?}], artifacts[{kind, title, where, side, link?, matched?}], hiddenCount,
recordsUnread?, reviewer, claimant?, owner?, task?, kpi?, slice?, decision?, overrideRequest?, load?, checked}`

- `matched`: found by words and dates. Nobody read its contents; say so on a screen.
- `recordsUnread`: Brain did not answer, so `hiddenCount` counts records nobody could check. Not the same as "nothing found".
- `brief: true` (lists): no artifacts and no count were worked out. Read the case for them.
- A decided case is a record: `is_record` on any change.

## Routes (all under `/api/data/v1`)

See the docstring of `app/modules/evidence/router.py`. Packs:

```
POST /evidence-packs {"type": "case"|"task"|"decision", "id"} or {"type": "figure", "kpi", "slice"}  -> 202 {id, status}
GET  /evidence-packs/{id}            -> {id, status: working|ready|failed, detail?}    the asker only
GET  /evidence-packs/{id}/download   -> the PDF, checked again: needs export on its figures, and its records still open
```

A decision pack calls `rooms.decision_record(actor, room_id)` and `rooms.ask_context(actor, room_id)`.

Its words show only to whoever may export all of `decision["reads"]` and the room's own figure. `reads` None is unknown, and
figures then stay out for everybody. `reads` never leaves the engine.

## For Brain (through its gateway)

- `PUT /tasks/{id}/evidence-description` writes how a task will be checked, for a task from any source, as its owner or
  raiser. `GET /tasks/{id}/evidence-description:draft?source=meeting` gives a first version by rule. No figure in it.
- `POST /meetings/{id}/claims:check` after the minutes are approved, as somebody who may read the meeting.
