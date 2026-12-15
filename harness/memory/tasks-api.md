# Tasks and lens API (engine)

What other modules use from `engine/app/modules/tasks/` and `engine/app/modules/lens/`. Written by `data-lens`. The task
itself lives in Brain (decision D7); the engine keeps a link from it to a figure, and what each load said about it. The
spec is `docs/ARCHITECTURE.md` sections 4 and 8; the code is the source of truth.

## Raise a task from a figure

From the web: `POST /api/data/v1/tracked-tasks` (the sheet `raiseTask`; give it `room` or `signal` when there is one).
Ask `GET /tracked-tasks/suggest?kpi=&slice=&signal=` first: it answers the open tasks already on that figure, the
projects with their work areas, the owners, the direction, a title, and a target where the plan or a lens has one.

From a module, in two steps, because the link is committed before Brain is asked:

```python
from app.modules.tasks import service as tasks

link = tasks.prepare(actor, body, key)                                  # commits the link; same actor and key, same link
made = write(request, lambda conn: tasks.create(conn, actor, link["id"]), status=201)
```

- `body` is `RaiseTask(...).model_dump()` (`tasks/schemas.py`): `title, kpi, slice, owner, target, due, evidence{what,where}`
  are required; `project, workArea, parent, direction, signal, room, playbook, watchers` are not. Without `project` the
  place is read from `where` ("Project › Area"), else suggested.
- A title with a digit is refused (`figure_in_title`), no target is `needs_target`, a past due date is `invalid`, a
  figure the raiser does not see is `out_of_scope`.
- If Brain is away the answer is `data_unavailable` and the link waits. A retry with the same key finishes it; the
  sweeper finishes it after ten minutes by the link's id, which Brain also holds, so there is never a second task.

## Read a task, its link and its verdict

| Call | Answers |
|---|---|
| `tasks.task(actor, task_id)` | one task as the app shows it, or `not_found` for somebody it does not concern |
| `tasks.tracked_tasks(actor, kpi=None, slice_=None, open_=False)` | their own tasks and those on figures they see |
| `tasks.open_tasks_on(actor, kpi, slice_)` | open tasks already on this KPI and slice |
| `tasks.link_of(task_id)` | the raw link row: `kpi, slice, request, op, target, owner, raiser, watchers, room`. **No access is applied**: never answer it to a person |
| `tasks.verdict(task_id)` | `{verdict: met \| not_met \| under_review, load, asOf, state}` from the newest load that checked it; None before the first |

A task answered to a person always has its title, people, project, due date and state. `atRaise`, `now` and `target` are
there only when the figure is open to the reader; when they are missing the screen says "Outside your data access".
`state` is the app's (`open, in_progress, awaiting_evidence, verified, not_verified`): `awaiting_evidence` is done in Brain while the
figure has not followed.

**Who sees the figure**: `figures.sees(actor, kpi, slice)`. At the level Tracked, being on the task is not enough: the
person's rows must cover the place too. That rule is one function, `figures/domains.py tracked_opens`, and both APIs call
it. A place that could not be worked out must be passed as a value that matches nothing, never None (None is the group).

**When the verdict moves**: each load is followed once, after its last lens run. What Brain is told is a fact, never a
decision: done and met, at once; met but not done, when two loads agree; done and not met, at once (Brain shows it
awaiting evidence); met before and not met now, when two loads agree; a KPI under review, at once. A task raised from a
signal is checked on that signal's month; any other follows the figure's default period.

## Tell people, within five a day

Everything Data Intelligence tells a person goes through one function, so nobody gets more than five items a day:

```python
from app.modules.lens.attention import Item, tell

tell(conn, person_id, [Item(event_id="room.mention:<id>", type="room.mention", object_type="room", object_id=room_id,
                            text="Hana mentioned you in Tower collections", link=f"/data/rooms/{room_id}", severity=1)])
```

It keeps the gravest (`severity` 0 first), writes the outbox rows in your transaction and returns what was told. `event_id`
must be stable: the same news is told once. `text` holds names and directions (a digit is refused by the outbox); `link`
starts with `/data/`. Check the recipient may open the object before you call it.

## Let people watch your conversations

```python
from app.modules.lens import watches
watches.register_source("rooms", lambda actor, kpi, slice_: [...])      # newest first, only what this actor may open
```

Look at `watches.py` for the item's shape and at `tasks/service.py` (`conversations`) for an example. An item's id changes
when there is something new to say. Items that were there when the person started watching are not news.

## "Tell me when" from a meeting

Brain calls `POST /api/data/v1/me/alerts` as the speaker, with `source: {"meeting": "...", "statement": "..."}`. The same
statement always answers the same alert.

## Board followers

A lens's audience "Board followers" asks `app.modules.boards.service.followers_of_kpis(kpis) -> person ids` when that
function exists; until then it reaches nobody.

## Who may know of a task (wave 3)
`tasks.open_to(actor, link)` is the one rule: the task is theirs, or its figure's domain is open to them where it is.
`figures.sees` alone is the wrong question, because it is also true for somebody who sees the figure only through another
task of their own. Use `figures.sees` for a figure, and `open_to` for a task.
