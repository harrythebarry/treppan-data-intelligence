# Add a route to the product API

A route under `/api/data/v1` in your module's `router.py`. The contract is the app's TypeScript
(`web/src/features/data/types.ts`, `*.repository.ts`, `http/<module>.ts`): the path, method and shapes come from there.
Kernel reference: `harness/memory/kernel-api.md`.

## 1. Declare what it needs

Every route has exactly one `Depends(needs(...))` (or an entry in a `declare(router, {...})` table):

| Requirement | Use when |
|---|---|
| `signed_in()` | Any signed-in person; scope still cuts every figure |
| `part("publish")`, `part("rooms", "evidence")` | A module right (any of the named parts) |
| `level("receivables", "export")` | A level on one domain, known from the route alone |
| `owner("board")` | Signed in; the handler calls `ensure_owner(actor, row["created_by"])` (403 `not_owner`) |
| `public()` / `internal()` | Health only / Brain's service on `/internal/v1` — not for module routes |

When the domain depends on the KPI asked for, declare `signed_in()` or the part, and let the figures service check
the level for that KPI.

## 2. A read

```python
@router.get("/boards")
def boards(page: PageParams = Depends(), actor: Actor = Depends(needs(part("boards")))):
    rows = service.boards_after(actor, page.after, page.limit + 1)        # keyset order, LIMIT limit+1
    return paged(rows, page.limit, key=lambda r: (r["updated_at"], r["id"]), present=present)
```
Lists answer `{"items": [...], "next": "<cursor>" | null}`. Figures come only from the figures service, as the actor;
a field the actor may not see is left out and `hiddenCount` says how many. A stored result is served through
`results.require_visible(row)`.

## 3. A write

```python
@router.post("/boards", status_code=201)
def create(body: BoardIn, request: Request, actor: Actor = Depends(needs(part("boards")))):
    guard_words(body.title)                                   # 422 figure_in_title
    return write(request, lambda conn: service.create(conn, actor, body), status=201)

@router.patch("/boards/{board_id}")
def rename(board_id: UUID, body: BoardIn, request: Request, actor=Depends(needs(owner("board")))):
    version = if_match(request)
    return write(request, lambda conn: service.rename(conn, actor, board_id, version, body))

@router.delete("/boards/{board_id}")
def delete(board_id: UUID, request: Request, actor=Depends(needs(owner("board")))):
    version = if_match(request)
    return write(request, lambda conn: lifecycle.soft_delete(conn, "board", board_id, version, present))

@router.post("/boards/{board_id}:restore")
def restore(board_id: UUID, request: Request, actor=Depends(needs(owner("board")))):
    return write(request, lambda conn: present(lifecycle.restore(conn, "board", board_id)))
```
- `write` requires `Idempotency-Key`, runs your function in one transaction with the key's reservation, and answers
  a repeat with the stored answer. It refuses writes while previewing a role.
- In that same `conn`: `audit.record(conn, "board.created", "board", id, before=, after=, reason=)` for every change
  (`lifecycle.update/soft_delete/restore` record their own), and `outbox.emit(conn, ...)` for anything people are told.
- A reason the app asks for (access changes, dismissing a signal): refuse without it, `DataError("needs_reason")`.
- Words that leave the engine (titles, task text, notification text, links) carry no figure: `guard_words`.

## 4. Errors

Raise `DataError(code, detail=None, current=None)` with one of the app's codes; the engine answers problem+json.
Never return a 200 with an error inside. A missing object is `not_found`; outside the actor's scope is `out_of_scope`
(or `not_found` when even its existence must not show).

## 5. Test it

For each route: the happy path with the shape the app expects; the requirement refused (a persona or token without
the part or level gets 403 `forbidden`); no sign-in gets 401 (the route-list test covers this for you); for writes,
the replay of an `Idempotency-Key`, a stale `If-Match` answering 409 with `current`, and the audit row. Sign in as in
`add-a-module.md` section 5.
