# Databoards API (engine module `app/modules/boards`)

For `ask-mcp` (make boards and tiles from a sentence) and `datarooms` (show a board's chart in a room). Written by
`databoards`. The code is the source of truth. Kernel parts (writes, versions, jobs): `kernel-api.md`.

## Four rules

1. **A board holds no figure.** It holds tile ids and names. Draw each tile with `figures.widget_data(reader, tile["widget"],
   filters)` as whoever is looking, never as the owner, and keep nothing it answers. A tile the reader may not see
   raises `out_of_scope`: draw that tile closed and the others as usual.
2. **Every function checks the actor.** `service.board(actor, id)` raises `not_found` for a board they may not open.
   Do not read `di.boards_*` yourself.
3. **Writers take an open `conn`** and write their own audit rows. Call them inside `write(request, lambda c: ...)` or a job's `persist`,
   so the change, its audit and its messages commit together. `version` is the one the caller read; a stale one raises
   `version_conflict` with the current board. They answer the whole board.
4. **Titles, names and descriptions refuse figures** (`figure_in_title`). `design.plain_sentence(words)` and
   `design.title_from(words)` take the figures out of a sentence.

## Read

```python
from app.modules.boards import design, places, publish, service, tiles

service.boards(actor)                  # their own, the copies published where they belong, the finance views
service.board(actor, board_id)         # {id, title, owner, scope, version, pages: [{id, name, widgets: [tile]}]}
service.templates(actor)               # {id, title, question, widgets, own?}; `own`: tiles the library does not list
tiles.definitions(ids)                 # widget id -> {type, title, kpi, domain, route, request, spec}; no access check
places.belongs(positions, scope, ref)  # is a person of a department, a company or the group
```

A tile is `{id, widget, title, size, position, ownFilters?}`. If it has `ownFilters`, draw it with those and not with the
page's filters. Keep both the board's id and the tile's `widget` when you show one elsewhere.

## Widget ids

| Starts with | What | Drawn by |
|---|---|---|
| `w-` | the library | `figures.widget_data` |
| `tt-` | a template's figure of one business, project or kind, named after it ("Revenue, Hospitality") | `figures.widget_data` |
| `bt-` | made from a sentence; opens for its maker and for whoever may open a board or shared template holding it | `figures.widget_data` |
| `w-tracked-` | the figure of a person's own task | `figures.widget_data` |
| `wk-` | open work from Brain, read live as the viewer; not a figure, no evidence and no export | `work.data(actor, id)` |

Do not use library ids ending `-filtered`. They are named after the measure alone, but hold one business's filter.

## Make

```python
return write(request, lambda c: service.create(c, actor, "Cash watch", ["w-free-cash", "w-ar-open"]), 201)
service.create_from_template(c, actor, template_id, None)
service.duplicate(c, actor, board_id)
service.add_widget(c, actor, board_id, None, "w-free-cash")      # page None: the first page
```

**From a sentence** runs in the worker, because it calls the model:

```python
job = design.from_sentence(actor, "Overdue by project", key)["job"]      # or design.shape(actor, board, page, words, key)
design.answer(actor, job)   # {status: working | ready | failed, board? | changes?, notes, code?, detail?}
service.apply_changes(conn, actor, board_id, page_id, changes, version)  # a shape is a preview until this
```

With no model set up both raise `data_unavailable`: show its words. One job reads the sentence; do not call the model
again for the title. Each change says its `route`: `certified` or `composed`.

To add a tile of your own making, use `tiles.make(conn, actor, definition)` (the library's shape, `spec.element` in the
compiler's terms) and pass the id to `service.add_widget`. Check the measures and dimensions against the semantic model
first, as `design._definition` does; `make` stores what it is given.

## Publish and send

`publish.publish(conn, actor, board_id, scope, ref, version)` makes or updates the copy at a place. It needs the `publish`
part held at or above that place. Positions at the group do not belong to a department or a company: a board published
there is seen by its people and by its owner. `publish.audience(conn, actor, board_id, scope, ref)` counts who would see
it and how many would see no figure. Tell the person those counts before publishing; never publish from a sentence alone.

Sending (`sending.py`) goes through the outbox with a link, names and directions, and never an amount.

## Events

Audit actions are `board.<what happened>` (`created`, `renamed`, `published`, `certified`, `transferred`, `exported`, `designed`,
`shaped`...), with `page.*`, `widget.*`, `filter_set.*` and `board_template.*` for the parts. Lifecycle types: `board`, `page`,
`widget_ref`, `filter_set`, `board_subscription`, `board_template`.
