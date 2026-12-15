# Datarooms API (engine module `app/modules/rooms`)

For `evidence` (a case from a message, a pack from a decision), `ask-mcp` (the private Ask in a room, an answer card in
a room, search) and anybody who links to a room. Written by `datarooms`. The code is the source of truth.

## Who may read a room

Both must hold, and both are checked on every call and on every send of the live feed:

1. the person is a member now, and has the `rooms` part;
2. their own View on the room's figure covers **every row** of the room's declared place. Tracked does not count.
   A room on the group needs the whole group: "Group" for somebody who sees one company is that company.

Errors: a room that is not there is `not_found`; not a member is `forbidden`; a member whose access no longer covers the
room is `out_of_scope`. A room's id in a link opens nothing by itself.

Each message, card and decision also records what it rests on (`reads`: domain -> rows). A member who does not cover that
gets the message with its figures left out (`textHidden`, `cardHidden`, `values` missing), never somebody else's number.

## Call from another module

```python
from app.modules.rooms import service as rooms

rooms.ask_context(actor, room_id)            # {id, title, kpi, slice}: what a private Ask in the room is about
rooms.search(actor, words, limit=10)         # [{id, title, state}]: the rooms this person may open, by title
rooms.open_rooms_on(actor, kpi, slice_)      # [{id, title}]: their open rooms on a figure
rooms.statement(actor, room_id, message_id)  # {room, title, message, text, kpi, slice, reads}: to check it as a claim.
                                             # Only its author. Takes no lock, so it is safe inside a transaction
                                             # that called link_case; link_case refuses a closed room
rooms.may_open(actor, room_ids)              # set of the ids this person may open now (member and scope, one query).
                                             # No words, titles or counts; a missing room and a closed-off one are both
                                             # left out. Takes no lock. Ask on every read: never keep the answer
rooms.may_read(actor, pairs)                 # pairs of (room_id, message_id); set of those whose words this person gets
                                             # in the room now (open room, not deleted, theirs or not held, its figures
                                             # covered). The same code as the thread, two queries, no lock, never asks
                                             # Evidence. Use it, not may_open, before showing what a message says
rooms.link_case(conn, actor, room_id, message_id, case_id)   # the message shows "see the case"; inside your write()
rooms.decision_record(actor, room_id)        # {room, title, state, outcome, decision, recorded, tasks}, cut to the actor
                                             # decision["reads"]: {domain: grants setting} its evidence was computed
                                             # from, or None when not wholly known (a document or a case is among it).
                                             # Server side only: never put it in an API answer
```

Every one raises the errors above; none answers for somebody else. Never read `di.rooms_*` yourself.

## What rooms calls, when it is there (imported lazily; the app says so when it is not)

```python
# app/modules/ask/service.py
card_for_room(actor, answer_id) -> {"card": {route, title, value, note, widget?},   # the app's AnswerCard
                                    "kpi"?, "slice"?,
                                    "reads": {domain: grants setting}}              # ops.queries-style computed_reads
# app/modules/evidence/service.py
case(actor, case_id) -> dict         # raises DataError when this person may not open the case
```

- **An answer card is posted by its id, never by its content**: `POST /rooms/{id}/messages {"answer": "<answer id>"}`. A
  card sent by the browser would let anybody post a "Certified" figure of their own, so `card` in a post is refused.
  The web app therefore needs `AskAnswer.id` (additive); `MessageCreate.answer` is its other half.
- A private answer stays private until its asker posts it: rooms asks for it as the poster.

## The app's additions (additive to `RoomsRepository`; `extendedRooms(repo)` in `web/src/features/data/http/rooms.ts`)

- `GET /rooms/{id}/events`: `open` and `change` carry only `{"seq"}`, `end` carries `{"reason": removed | access | deleted |
  unavailable | time}`. Access is checked before every send and on every 20 s beat. The page then reads the room again over
  the ordinary routes. One room on screen is one of the person's 24 calls in flight at the forwarder; hidden tabs close it.
- `POST /rooms/{id}/messages {"answer": id}`; `POST /rooms/{id}/decision {"tasks": [...]}` (raised when the room closes with
  that decision); `GET /rooms/meeting-series`, `PUT|DELETE /rooms/{id}/meeting`, `GET /rooms/{id}/pre-read`.
- Room: `meeting`, `preReadFor`, `decision.tasks`. Message: `check`; `claim` only for somebody who may open the case (for anybody else nothing says there is one). Evidence: `slice`, `hidden`.
