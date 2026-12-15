# API reference

This file is generated. Do not edit it by hand. To refresh it, run this from `engine/`:

```bash
uv run python -m scripts.write_api_doc
```

It reads the engine's own route list, so a route that exists is listed and a route that is gone is not. Check it is
current with `uv run python -m scripts.write_api_doc --check`.

**281 routes**: 197 in the product API, 80 in the engine API, 4 internal.

## How to read this file

There are three sets of routes.

| Set | Base path | Who calls it | Sign-in |
|---|---|---|---|
| Product API | `/api/data/v1` | The web app, through Brain's forwarder (`/brain/data/v1/...`) | A 60-second person token from Brain |
| Engine API | `/api/v1` | The finance screens, through the forwarder (`/brain/data/engine/v1/...`) | The same person token |
| Internal | `/internal/v1` | Brain's backend only | A service token (`aud: data-engine-internal`) |

The engine has no public route. Two health routes and one `/metrics` route answer with no sign-in and carry no data.

### What every product route does the same way

- **Sign-in.** A missing, expired, replayed or wrongly addressed token is 401 before the route runs. Every route
  declares what it needs; the "Needs" line says which. A route with no declaration is a defect, and a test fails on it.
- **Needs.** "A part" is a right of the person's role or a Brain permission (boards, publish, lens, lensManage, rooms,
  evidence, playbooks, admin, certify, sources). "A level on a domain" is `tracked`, `view` or `export` on one of
  cash, receivables, payables, vat, close, projects, sales, profit, work. "Owner" means the person made the object.
  Figures are always cut to the rows the person's scope covers, even when the route itself is open.
- **Reads.** Lists answer `{"items": [...], "next": "<cursor>" or null}`; pass `?cursor=&limit=`. A field outside the
  person's access is left out and `hiddenCount` says how many.
- **Writes.** Send `Idempotency-Key`. A repeat with the same key and body returns the first answer. Updates and
  deletes send `If-Match: <version>`; a stale version answers 409 with the present object in `current`.
- **Deletes** are soft. `DELETE` answers the `SoftDeleted` shape with `restoreUntil` (30 days); `POST .../{id}:restore`
  brings it back. Records (a closed room, a recorded decision, a decided case, an audit entry) answer 409 `is_record`.
- **Previewing.** `X-Data-Preview-As: <role id>` is honoured only for a data administrator, and writes are refused
  while previewing.
- **Errors** on the product and internal routes are `application/problem+json`:
  `{"type", "code", "title", "status", "detail", "current"?, "requestId"?}`. Codes: `out_of_scope` 403, `forbidden`
  403, `not_owner` 403, `unauthenticated` 401, `not_found` 404, `version_conflict` 409, `has_decision` 409,
  `last_page` 409, `is_record` 409, `needs_reason` 422, `figure_in_title` 422, `needs_target` 422,
  `needs_evidence` 422, `invalid` 422, `data_unavailable` 503. The engine API keeps its own shape,
  `{"error": {"code", "message"}, "request_id"}`.
- **No figure in words that leave the engine.** A title, task text, notification or link holding a digit that is a
  figure is refused with `figure_in_title`.
- **Forwarding.** Brain forwards only the routes in this file that need a signed-in person (not internal, not public).
  Anything else answers 404 through Brain. See `docs/contracts/forwarded-routes.md`.

### What this file does not say

- The **Response** line shows a shape only where the handler declares one. Many handlers return a plain object and the
  line says so. The contract for those shapes is the web app's TypeScript: `web/src/features/data/types.ts` and the
  `*.repository.ts` files beside it.
- The **Errors** line lists what the route's declaration and the handler's own source show. An error raised deeper in a
  service is not traced, so a route can answer a code that is not listed. `422` from FastAPI's own check of a body is
  listed as `invalid`.
- The model-backed routes (Ask, boards from a sentence, claim checks) have been tested against stub transports only.
  No model has been called for real in this build.


## Product API

### Access

#### `GET /api/data/v1/access/domains/{domain}/who`

- Needs: the Admin part (`part:admin`)
- Path: `domain`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.access.router.who_can_see`

#### `GET /api/data/v1/access/mappings`

- Needs: the Admin part (`part:admin`)
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.access.router.mappings`

#### `PUT /api/data/v1/access/mappings/{kind}/{brain_id}`

- Needs: the Admin part (`part:admin`)
- Path: `kind`, `brain_id`
- Request body: MappingIn {items: list of MappingItem; reason?: string or null}
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.access.router.set_mapping`

#### `GET /api/data/v1/access/me`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.access.router.me`

#### `GET /api/data/v1/access/people`

- Needs: any signed-in person (`signed_in`)
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.access.router.people`

#### `GET /api/data/v1/access/people/{person_id}/effective`

- Needs: the Admin part (`part:admin`)
- Path: `person_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.access.router.effective`

#### `GET /api/data/v1/access/personas`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.access.router.personas`

#### `GET /api/data/v1/access/presets`

- Needs: the Admin part (`part:admin`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.access.router.presets`

#### `GET /api/data/v1/access/roles`

- Needs: the Admin part (`part:admin`)
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.access.router.roles`

#### `POST /api/data/v1/access/roles`

- Needs: the Admin part (`part:admin`)
- Request body: RoleCreateIn {id: string; name: string; preset: string; scope?: string or null; reason?: string or null}
- Headers required: `Idempotency-Key`
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.access.router.create_role`

#### `PATCH /api/data/v1/access/roles/{role_id}/grants`

- Needs: the Admin part (`part:admin`)
- Path: `role_id`
- Request body: GrantChangeIn {levels?: object or null; parts?: object or null; controls?: object or null; reason?: string or null}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.access.router.update_grants`

### Admin and sources

#### `GET /api/data/v1/admin/kpis`

- Needs: the Certify KPIs or Admin part (`part:certify|admin`)
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.admin.router.kpis`

#### `POST /api/data/v1/admin/kpis/{kpi_id}:certify`

- Needs: the Certify KPIs part (`part:certify`)
- Path: `kpi_id`
- Request body: app__modules__admin__schemas__ReasonIn {reason?: string or null}
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.admin.router.certify`

#### `GET /api/data/v1/admin/loads`

- Needs: the Sources part (`part:sources`)
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.admin.router.loads`

#### `GET /api/data/v1/admin/loads/{load_id}/controls`

- Needs: the Sources part (`part:sources`)
- Path: `load_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.admin.router.load_controls`

#### `POST /api/data/v1/admin/loads/{load_id}:activate`

- Needs: the Sources part (`part:sources`)
- Path: `load_id`
- Request body: app__modules__admin__schemas__ReasonIn {reason?: string or null}
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.admin.router.activate`

#### `GET /api/data/v1/admin/mappings/suggestions`

- Needs: the Admin part (`part:admin`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); named in the handler: data_unavailable
- Code: `app.modules.admin.router.mapping_suggestions`

#### `GET /api/data/v1/admin/schedule`

- Needs: the Sources part (`part:sources`)
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.admin.router.schedule`

#### `PUT /api/data/v1/admin/schedule/{connection_id}`

- Needs: the Sources part (`part:sources`)
- Path: `connection_id`
- Request body: ScheduleIn {schedule: string; scheduleTime?: string; enabled?: boolean; reason?: string or null}
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.admin.router.set_schedule`

#### `GET /api/data/v1/admin/source-changes`

- Needs: the Certify KPIs part (`part:certify`)
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.admin.router.source_changes`

#### `POST /api/data/v1/admin/source-changes/{item_id}:explain`

- Needs: the Certify KPIs part (`part:certify`)
- Path: `item_id`
- Request body: app__modules__admin__schemas__ReasonIn {reason?: string or null}
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.admin.router.explain`

#### `GET /api/data/v1/audit`

- Needs: the Admin part (`part:admin`)
- Query: `actor`?: string or null, `type`?: string or null, `object`?: string or null, `q`?: string or null, `limit`?: integer, `cursor`?: string or null
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.admin.router.audit`

#### `GET /api/data/v1/deleted`

- Needs: any signed-in person (`signed_in`)
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.admin.router.deleted`

#### `POST /api/data/v1/deleted/{type}/{object_id}:restore`

- Needs: any signed-in person (`signed_in`)
- Path: `type`, `object_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.admin.router.restore`

### Ask, search and MCP

#### `POST /api/data/v1/ask`

- Needs: any signed-in person (`signed_in`)
- Request body: AskIn {question: string; context?: AskContext or null}
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.ask.router.ask`

#### `GET /api/data/v1/ask/answers/{answer_id}`

- Needs: any signed-in person (`signed_in`)
- Path: `answer_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.modules.ask.router.answer`

#### `GET /api/data/v1/ask/answers/{answer_id}/reference`

- Needs: any signed-in person (`signed_in`)
- Path: `answer_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.modules.ask.router.reference`

#### `GET /api/data/v1/ask/suggestions`

- Needs: any signed-in person (`signed_in`)
- Query: `board`?: string or null, `widget`?: string or null, `room`?: string or null, `case`?: string or null
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.ask.router.suggestions`

#### `POST /api/data/v1/ask/tiles`

Reads nothing but names. A tile made twice from the same words is the same tile, so a repeat is harmless.

- Needs: any signed-in person (`signed_in`)
- Request body: SentenceIn {sentence: string}
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.ask.router.tiles`

#### `POST /api/data/v1/mcp`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.mcp.router.mcp`

#### `GET /api/data/v1/search`

- Needs: any signed-in person (`signed_in`)
- Query: `q`?: string
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.search.router.search`

### Data Lens

#### `GET /api/data/v1/lenses`

- Needs: the Lens part (`part:lens`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.lens.router.lenses`

#### `POST /api/data/v1/lenses`

- Needs: the Lens part (`part:lens`)
- Request body: LensCreate {name: string; objective: string; kind: one of plan, threshold, trend, reconciliation, restatement, quality, opportunity; watches?: Watches; rule: Rule; slice: one of project, company, counterparty, account; audience: Audience; escalateAfterDays?: integer; owner?: string; kpi?: string or null; goal?: Goal or null}
- Headers required: `Idempotency-Key`
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.lens.router.create_lens`

#### `DELETE /api/data/v1/lenses/{lens_id}`

- Needs: the Lens part (`part:lens`)
- Path: `lens_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.lens.router.remove_lens`

#### `GET /api/data/v1/lenses/{lens_id}`

- Needs: the Lens part (`part:lens`)
- Path: `lens_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.lens.router.lens`

#### `PATCH /api/data/v1/lenses/{lens_id}`

- Needs: the Lens part (`part:lens`)
- Path: `lens_id`
- Request body: LensPatch {name?: string or null; objective?: string or null; kind?: one of plan, threshold, trend, reconciliation, restatement, quality, opportunity or null; watches?: Watches or null; rule?: Rule or null; slice?: one of project, company, counterparty, account or null; audience?: Audience or null; escalateAfterDays?: integer or null; owner?: string or null; kpi?: string or null; goal?: Goal or null}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.lens.router.update_lens`

#### `POST /api/data/v1/lenses/{lens_id}:approve`

- Needs: the Manage lenses part (`part:lensManage`)
- Path: `lens_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.lens.router.approve_lens`

#### `POST /api/data/v1/lenses/{lens_id}:pause`

- Needs: the Lens part (`part:lens`)
- Path: `lens_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.lens.router.pause_lens`

#### `POST /api/data/v1/lenses/{lens_id}:reject`

- Needs: the Manage lenses part (`part:lensManage`)
- Path: `lens_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.lens.router.reject_lens`

#### `POST /api/data/v1/lenses/{lens_id}:restore`

- Needs: the Lens part (`part:lens`)
- Path: `lens_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.lens.router.restore_lens`

#### `POST /api/data/v1/lenses/{lens_id}:resume`

- Needs: the Lens part (`part:lens`)
- Path: `lens_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.lens.router.resume_lens`

#### `GET /api/data/v1/signals`

- Needs: the Lens part (`part:lens`)
- Query: `state`?: string or null, `lens`?: string or null, `mine`?: boolean
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.lens.router.list_signals`

#### `GET /api/data/v1/signals/monday`

- Needs: the Lens part (`part:lens`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.lens.router.monday`

#### `GET /api/data/v1/signals/{signal_id}`

- Needs: the Lens part (`part:lens`)
- Path: `signal_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.lens.router.signal`

#### `POST /api/data/v1/signals/{signal_id}:acknowledge`

- Needs: the Lens part (`part:lens`)
- Path: `signal_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.lens.router.acknowledge`

#### `POST /api/data/v1/signals/{signal_id}:dismiss`

- Needs: the Lens part (`part:lens`)
- Path: `signal_id`
- Request body: Dismiss {reason?: string}
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.lens.router.dismiss`

#### `POST /api/data/v1/signals/{signal_id}:reopen`

- Needs: the Lens part (`part:lens`)
- Path: `signal_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.lens.router.reopen`

#### `POST /api/data/v1/signals/{signal_id}:snooze`

- Needs: the Lens part (`part:lens`)
- Path: `signal_id`
- Request body: Snooze {until: string}
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.lens.router.snooze`

#### `GET /api/data/v1/tasks`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.evidence.router.list_tasks`

#### `GET /api/data/v1/tasks/{ref}`

- Needs: any signed-in person (`signed_in`)
- Path: `ref`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.modules.evidence.router.task`

#### `DELETE /api/data/v1/tasks/{ref}/evidence-description`

- Needs: any signed-in person (`signed_in`)
- Path: `ref`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.evidence.router.undescribe`

#### `GET /api/data/v1/tasks/{ref}/evidence-description`

- Needs: any signed-in person (`signed_in`)
- Path: `ref`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.modules.evidence.router.description`

#### `PUT /api/data/v1/tasks/{ref}/evidence-description`

- Needs: any signed-in person (`signed_in`)
- Path: `ref`
- Request body: DescriptionIn {what: string; where: list of Source; by?: string or null; confirm?: string or null; draftedFrom?: one of meeting, figure, room, checklist, playbook, manual; playbook?: string or null}
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.evidence.router.describe`

#### `GET /api/data/v1/tasks/{ref}/evidence-description:draft`

- Needs: any signed-in person (`signed_in`)
- Path: `ref`
- Query: `source`?: one of meeting, manual
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.modules.evidence.router.draft`

#### `POST /api/data/v1/tasks/{ref}/evidence-description:restore`

- Needs: any signed-in person (`signed_in`)
- Path: `ref`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.evidence.router.restore_description`

#### `POST /api/data/v1/tasks/{ref}:check`

- Needs: any signed-in person (`signed_in`)
- Path: `ref`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.evidence.router.check_task`

#### `POST /api/data/v1/tasks/{ref}:override`

- Needs: any signed-in person (`signed_in`)
- Path: `ref`
- Request body: app__modules__evidence__schemas__ReasonIn {reason?: string}
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.evidence.router.override`

#### `GET /api/data/v1/tracked-tasks`

- Needs: any signed-in person (`signed_in`)
- Query: `kpi`?: string or null, `slice`?: string or null, `open`?: boolean
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.tasks.router.tracked_tasks`

#### `POST /api/data/v1/tracked-tasks`

- Needs: any signed-in person (`signed_in`)
- Request body: RaiseTask {title: string; kpi: string; slice?: string; where?: string; owner: string; target?: number or null; due: string; evidence: Evidence; playbook?: string or null; room?: string or null; project?: string or null; workArea?: string or null; parent?: string or null; direction?: one of min, max or null; signal?: string or null; watchers?: list of string}
- Headers required: `Idempotency-Key`
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.tasks.router.raise_task`

#### `GET /api/data/v1/tracked-tasks/suggest`

- Needs: any signed-in person (`signed_in`)
- Query: `kpi`: string, `slice`?: string, `signal`?: string or null
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.tasks.router.suggest`

#### `GET /api/data/v1/tracked-tasks/{tracked_id}`

- Needs: any signed-in person (`signed_in`)
- Path: `tracked_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.modules.tasks.router.task`

#### `POST /api/data/v1/tracked-tasks/{tracked_id}:watch`

- Needs: any signed-in person (`signed_in`)
- Path: `tracked_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.tasks.router.watch`

### Databoards

#### `GET /api/data/v1/board-subscriptions`

- Needs: the Boards part (`part:boards`)
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.boards.router.subscriptions`

#### `DELETE /api/data/v1/board-subscriptions/{subscription_id}`

- Needs: the Boards part (`part:boards`)
- Path: `subscription_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.boards.router.unsubscribe`

#### `POST /api/data/v1/board-subscriptions/{subscription_id}:restore`

- Needs: the Boards part (`part:boards`)
- Path: `subscription_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.boards.router.resubscribe`

#### `GET /api/data/v1/boards`

- Needs: the Boards part (`part:boards`)
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.boards.router.boards`

#### `POST /api/data/v1/boards`

- Needs: the Boards part (`part:boards`)
- Request body: BoardIn {title: string; description?: string or null; widgets?: list of string}
- Headers required: `Idempotency-Key`
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.create`

#### `GET /api/data/v1/boards/deleted`

- Needs: the Boards part (`part:boards`)
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.boards.router.deleted`

#### `GET /api/data/v1/boards/designs/{job_id}`

- Needs: the Boards part (`part:boards`)
- Path: `job_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.boards.router.design_status`

#### `GET /api/data/v1/boards/exports/{job_id}`

- Needs: the Boards part (`part:boards`)
- Path: `job_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.boards.router.export_status`

#### `GET /api/data/v1/boards/others`

- Needs: the Admin part (`part:admin`)
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.boards.router.others`

#### `GET /api/data/v1/boards/places`

- Needs: the Boards part (`part:boards`)
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.boards.router.open_places`

#### `DELETE /api/data/v1/boards/{board_id}`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.boards.router.remove`

#### `GET /api/data/v1/boards/{board_id}`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.boards.router.board`

#### `PATCH /api/data/v1/boards/{board_id}`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Request body: BoardPatch {title?: string or null; description?: string or null; defaultPage?: integer or null}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.update`

#### `GET /api/data/v1/boards/{board_id}/audience`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Query: `scope`: one of department, company, group, `ref`?: string or null
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.boards.router.audience`

#### `GET /api/data/v1/boards/{board_id}/copies`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.boards.router.copies`

#### `GET /api/data/v1/boards/{board_id}/filter-sets`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.boards.router.filter_sets`

#### `POST /api/data/v1/boards/{board_id}/filter-sets`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Request body: FilterSetIn {name: string; filters: app__modules__boards__schemas__Filters}
- Headers required: `Idempotency-Key`
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.save_filters`

#### `DELETE /api/data/v1/boards/{board_id}/filter-sets/{set_id}`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`, `set_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.boards.router.remove_filters`

#### `PATCH /api/data/v1/boards/{board_id}/filter-sets/{set_id}`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`, `set_id`
- Request body: FilterSetPatch {name?: string or null; filters?: app__modules__boards__schemas__Filters or null}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.change_filters`

#### `POST /api/data/v1/boards/{board_id}/filter-sets/{set_id}:restore`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`, `set_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.boards.router.restore_filters`

#### `POST /api/data/v1/boards/{board_id}/pages`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Request body: PageIn {name?: string; template?: string or null}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.create_page`

#### `DELETE /api/data/v1/boards/{board_id}/pages/{page_id}`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`, `page_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.boards.router.remove_page`

#### `PATCH /api/data/v1/boards/{board_id}/pages/{page_id}`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`, `page_id`
- Request body: PagePatch {name?: string or null; filters?: app__modules__boards__schemas__Filters or null}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.update_page`

#### `POST /api/data/v1/boards/{board_id}/pages/{page_id}/widgets`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`, `page_id`
- Request body: TileIn {widget: string; size?: one of kpi, half, wide or null; ownFilters?: app__modules__boards__schemas__Filters or null}
- Headers required: `Idempotency-Key`
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.add_widget`

#### `DELETE /api/data/v1/boards/{board_id}/pages/{page_id}/widgets/{tile_id}`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`, `page_id`, `tile_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.boards.router.remove_widget`

#### `PATCH /api/data/v1/boards/{board_id}/pages/{page_id}/widgets/{tile_id}`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`, `page_id`, `tile_id`
- Request body: TilePatch {move?: one of -1, 1 or null; size?: one of kpi, half, wide or null}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.change_widget`

#### `POST /api/data/v1/boards/{board_id}/pages/{page_id}:move`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`, `page_id`
- Request body: Move {delta: one of -1, 1}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.move_page`

#### `POST /api/data/v1/boards/{board_id}/pages/{page_id}:restore`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`, `page_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.boards.router.restore_page`

#### `PUT /api/data/v1/boards/{board_id}/subscription`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Request body: SubscriptionIn {cadence?: one of daily, weekly, monthly; hour?: integer; weekday?: integer or null; channels?: list of one of app, email, whatsapp}
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.subscribe`

#### `GET /api/data/v1/boards/{board_id}/versions`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.boards.router.versions`

#### `POST /api/data/v1/boards/{board_id}/widgets/{tile_id}:restore`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`, `tile_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.boards.router.restore_widget`

#### `POST /api/data/v1/boards/{board_id}:apply`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Request body: ApplyIn {page: string; changes: list of Change}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.apply_changes`

#### `POST /api/data/v1/boards/{board_id}:certify`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.boards.router.certify`

#### `POST /api/data/v1/boards/{board_id}:default`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Request body: DefaultIn {on: boolean}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.set_default`

#### `POST /api/data/v1/boards/{board_id}:duplicate`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Headers required: `Idempotency-Key`
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.boards.router.duplicate`

#### `POST /api/data/v1/boards/{board_id}:export`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Request body: ExportIn {page: string; format?: one of pdf, xlsx; filters?: app__modules__boards__schemas__Filters}
- Headers required: `Idempotency-Key`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.export`

#### `POST /api/data/v1/boards/{board_id}:follow`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.boards.router.follow`

#### `POST /api/data/v1/boards/{board_id}:publish`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Request body: Place {scope: one of department, company, group; ref?: string or null}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.publish_board`

#### `POST /api/data/v1/boards/{board_id}:restore`

- Needs: the Boards or Admin part (`part:boards|admin`)
- Path: `board_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.boards.router.restore`

#### `POST /api/data/v1/boards/{board_id}:restore-version`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Request body: VersionIn {version: integer}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.restore_version`

#### `POST /api/data/v1/boards/{board_id}:shape`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Request body: ShapeIn {page: string; text: string}
- Headers required: `Idempotency-Key`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.shape`

#### `POST /api/data/v1/boards/{board_id}:template`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Request body: TemplateIn {title: string; question?: string or null; shared?: boolean}
- Headers required: `Idempotency-Key`
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.make_template`

#### `POST /api/data/v1/boards/{board_id}:transfer`

- Needs: the Boards or Admin part (`part:boards|admin`)
- Path: `board_id`
- Request body: Transfer {to: string}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.transfer`

#### `POST /api/data/v1/boards/{board_id}:uncertify`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Request body: app__modules__boards__schemas__Reason {reason?: string or null}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.uncertify`

#### `POST /api/data/v1/boards/{board_id}:unfollow`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.boards.router.unfollow`

#### `POST /api/data/v1/boards/{board_id}:unpublish`

- Needs: the Boards part (`part:boards`)
- Path: `board_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.boards.router.unpublish`

#### `POST /api/data/v1/boards:from-sentence`

- Needs: the Boards part (`part:boards`)
- Request body: FromSentence {sentence: string}
- Headers required: `Idempotency-Key`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.from_sentence`

#### `POST /api/data/v1/boards:from-template`

- Needs: the Boards part (`part:boards`)
- Request body: FromTemplate {template: string; title?: string or null}
- Headers required: `Idempotency-Key`
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.from_template`

#### `GET /api/data/v1/templates`

- Needs: the Boards part (`part:boards`)
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.boards.router.templates`

#### `DELETE /api/data/v1/templates/{template_id}`

- Needs: the Boards part (`part:boards`)
- Path: `template_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.boards.router.remove_template`

#### `POST /api/data/v1/templates/{template_id}:restore`

- Needs: the Boards part (`part:boards`)
- Path: `template_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.boards.router.restore_template`

#### `PUT /api/data/v1/weekly-brief/subscription`

- Needs: the Boards part (`part:boards`)
- Request body: SubscriptionIn {cadence?: one of daily, weekly, monthly; hour?: integer; weekday?: integer or null; channels?: list of one of app, email, whatsapp}
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.boards.router.subscribe_brief`

#### `GET /api/data/v1/work-tiles`

- Needs: the Boards part (`part:boards`)
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.boards.router.work_tiles`

#### `GET /api/data/v1/work-tiles/{widget_id}/data`

- Needs: the Boards part (`part:boards`)
- Path: `widget_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.boards.router.work_data`

### Datarooms

#### `GET /api/data/v1/rooms`

- Needs: the Rooms part (`part:rooms`)
- Query: `view`?: one of mine, department, closed or null, `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.rooms.router.rooms`

#### `POST /api/data/v1/rooms`

- Needs: the Rooms part (`part:rooms`)
- Request body: RoomIn {title: string; description?: string or null; subject: Subject; kpi: string; slice?: string}
- Headers required: `Idempotency-Key`
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.rooms.router.create`

#### `GET /api/data/v1/rooms/filing-options`

- Needs: the Rooms part (`part:rooms`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.rooms.router.filing_options`

#### `GET /api/data/v1/rooms/meeting-series`

- Needs: the Rooms part (`part:rooms`)
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.rooms.router.meeting_series`

#### `DELETE /api/data/v1/rooms/{room_id}`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.rooms.router.remove`

#### `GET /api/data/v1/rooms/{room_id}`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.rooms.router.room`

#### `PATCH /api/data/v1/rooms/{room_id}`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Request body: RoomPatch {title?: string or null; description?: string or null; filedUnder?: Filing or null}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.rooms.router.update`

#### `POST /api/data/v1/rooms/{room_id}/decision`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Request body: app__modules__rooms__schemas__DecisionIn {text: string; evidence: list of EvidenceIn; tasks?: list of DecisionTask}
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (the body does not fit the shape)
- Code: `app.modules.rooms.router.propose`

#### `POST /api/data/v1/rooms/{room_id}/decision:agree`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.rooms.router.agree`

#### `POST /api/data/v1/rooms/{room_id}/decision:disagree`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Request body: app__modules__rooms__schemas__Reason {reason?: string}
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (the body does not fit the shape)
- Code: `app.modules.rooms.router.disagree`

#### `POST /api/data/v1/rooms/{room_id}/decision:restore`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.rooms.router.restore_decision`

#### `POST /api/data/v1/rooms/{room_id}/decision:withdraw`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.rooms.router.withdraw`

#### `GET /api/data/v1/rooms/{room_id}/events`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.rooms.router.events`

#### `DELETE /api/data/v1/rooms/{room_id}/meeting`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Headers required: `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.rooms.router.drop_meeting`

#### `PUT /api/data/v1/rooms/{room_id}/meeting`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Request body: Series {series: string; meetsAt: string; everyDays?: integer or null}
- Headers required: `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.rooms.router.set_meeting`

#### `POST /api/data/v1/rooms/{room_id}/members`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Request body: MemberIn {person: string}
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.rooms.router.add_member`

#### `DELETE /api/data/v1/rooms/{room_id}/members/{person}`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`, `person`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.rooms.router.remove_member`

#### `POST /api/data/v1/rooms/{room_id}/members/{person}:restore`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`, `person`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.rooms.router.restore_member`

#### `GET /api/data/v1/rooms/{room_id}/messages`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.rooms.router.messages`

#### `POST /api/data/v1/rooms/{room_id}/messages`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Request body: MessageIn {text?: string or null; evidence?: list of EvidenceIn; data?: DataIn or null; answer?: string or null}
- Headers required: `Idempotency-Key`
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.rooms.router.post`

#### `DELETE /api/data/v1/rooms/{room_id}/messages/{message_id}`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`, `message_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.rooms.router.delete_message`

#### `PATCH /api/data/v1/rooms/{room_id}/messages/{message_id}`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`, `message_id`
- Request body: MessageEdit {text: string}
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.rooms.router.edit`

#### `POST /api/data/v1/rooms/{room_id}/messages/{message_id}/evidence`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`, `message_id`
- Request body: EvidenceList {evidence: list of EvidenceIn}
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.rooms.router.add_evidence`

#### `POST /api/data/v1/rooms/{room_id}/messages/{message_id}:check`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`, `message_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.rooms.router.check`

#### `POST /api/data/v1/rooms/{room_id}/messages/{message_id}:restore`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`, `message_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.rooms.router.restore_message`

#### `GET /api/data/v1/rooms/{room_id}/pre-read`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.rooms.router.pre_read`

#### `GET /api/data/v1/rooms/{room_id}/tasks`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.rooms.router.tasks`

#### `POST /api/data/v1/rooms/{room_id}:archive`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.rooms.router.archive`

#### `POST /api/data/v1/rooms/{room_id}:close`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Request body: Close {outcome: one of decision, tasks, none; filedUnder?: Filing or null}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.rooms.router.close`

#### `POST /api/data/v1/rooms/{room_id}:handover`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Request body: Handover {to: string}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.rooms.router.handover`

#### `POST /api/data/v1/rooms/{room_id}:read`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.rooms.router.mark_read`

#### `POST /api/data/v1/rooms/{room_id}:reopen`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.rooms.router.reopen`

#### `POST /api/data/v1/rooms/{room_id}:restore`

- Needs: the Rooms part (`part:rooms`)
- Path: `room_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.rooms.router.restore`

### Evidence Intelligence

#### `GET /api/data/v1/cases`

- Needs: any signed-in person (`signed_in`)
- Query: `queue`?: one of review, all, `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.evidence.router.list_cases`

#### `GET /api/data/v1/cases/{case_id}`

- Needs: any signed-in person (`signed_in`)
- Path: `case_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.modules.evidence.router.get_case`

#### `POST /api/data/v1/cases/{case_id}:decide`

- Needs: any signed-in person (`signed_in`)
- Path: `case_id`
- Request body: app__modules__evidence__schemas__DecisionIn {what: one of accept, wait, more, correct, confirm, reopen, override; reason?: string or null}
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.evidence.router.decide`

#### `POST /api/data/v1/cases/{case_id}:rerun`

- Needs: any signed-in person (`signed_in`)
- Path: `case_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.evidence.router.rerun`

#### `POST /api/data/v1/claims`

- Needs: the Evidence part (`part:evidence`)
- Request body: ClaimIn {text?: string; where?: string; kpi: string; source?: ClaimSource or null}
- Headers required: `Idempotency-Key`
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.evidence.router.claim`

#### `DELETE /api/data/v1/claims/{claim_id}`

- Needs: the Evidence part (`part:evidence`)
- Path: `claim_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.evidence.router.withdraw`

#### `POST /api/data/v1/claims/{claim_id}:restore`

- Needs: the Evidence part (`part:evidence`)
- Path: `claim_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.evidence.router.restore_claim`

#### `POST /api/data/v1/evidence-packs`

- Needs: any signed-in person (`signed_in`)
- Request body: PackIn {type: one of case, figure, decision, task; id?: string or null; kpi?: string or null; slice?: string or null}
- Headers required: `Idempotency-Key`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.evidence.router.ask_pack`

#### `GET /api/data/v1/evidence-packs/{pack_id}`

- Needs: any signed-in person (`signed_in`)
- Path: `pack_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.modules.evidence.router.pack`

#### `GET /api/data/v1/evidence-packs/{pack_id}/download`

- Needs: any signed-in person (`signed_in`)
- Path: `pack_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.modules.evidence.router.download_pack`

#### `GET /api/data/v1/evidence/context`

- Needs: any signed-in person (`signed_in`)
- Query: `kpi`: string, `slice`?: string or null, `counterparty`?: string or null, `from`?: string or null, `to`?: string or null
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.evidence.router.figure_context`

#### `GET /api/data/v1/evidence/figure`

- Needs: any signed-in person (`signed_in`)
- Query: `kpi`: string, `slice`?: string or null
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.figures.router.figure_evidence`

#### `GET /api/data/v1/evidence/tracked`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.evidence.router.tracked`

#### `GET /api/data/v1/meetings/{meeting_id}/claims`

- Needs: the Evidence part (`part:evidence`)
- Path: `meeting_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.modules.evidence.router.meeting_claims`

#### `POST /api/data/v1/meetings/{meeting_id}/claims:check`

- Needs: the Evidence part (`part:evidence`)
- Path: `meeting_id`
- Headers required: `Idempotency-Key`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.evidence.router.check_meeting`

#### `GET /api/data/v1/playbooks`

- Needs: any signed-in person (`signed_in`)
- Query: `retired`?: boolean
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.evidence.router.list_playbooks`

#### `POST /api/data/v1/playbooks`

- Needs: the Playbooks part (`part:playbooks`)
- Request body: PlaybookIn {name: string; what: string; where: list of Source}
- Headers required: `Idempotency-Key`
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.evidence.router.create_playbook`

#### `PATCH /api/data/v1/playbooks/{playbook_id}`

- Needs: the Playbooks part (`part:playbooks`)
- Path: `playbook_id`
- Request body: PlaybookPatch {name?: string or null; what?: string or null; where?: list of Source or null}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.evidence.router.update_playbook`

#### `POST /api/data/v1/playbooks/{playbook_id}:restore`

- Needs: the Playbooks part (`part:playbooks`)
- Path: `playbook_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.evidence.router.restore_playbook`

#### `POST /api/data/v1/playbooks/{playbook_id}:retire`

- Needs: the Playbooks part (`part:playbooks`)
- Path: `playbook_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.evidence.router.retire_playbook`

### Home

#### `GET /api/data/v1/home/daily`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.home.router.daily`

#### `GET /api/data/v1/home/followed`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.home.router.followed`

#### `GET /api/data/v1/home/needs-you`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.home.router.needs_you`

#### `GET /api/data/v1/home/summary`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.home.router.summary`

### KPIs, figures and widgets

#### `GET /api/data/v1/dimensions`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.figures.router.dimensions`

#### `GET /api/data/v1/figures`

- Needs: any signed-in person (`signed_in`)
- Query: `kpi`: string, `slice`?: string or null, `load`?: string or null, `period`?: string or null
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.figures.router.figure`

#### `GET /api/data/v1/figures/transactions`

- Needs: any signed-in person (`signed_in`)
- Query: `kpi`: string, `slice`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.figures.router.transactions`

#### `GET /api/data/v1/kpis`

- Needs: any signed-in person (`signed_in`)
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.figures.router.kpis`

#### `GET /api/data/v1/kpis/{kpi_id}`

- Needs: any signed-in person (`signed_in`)
- Path: `kpi_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.modules.figures.router.kpi`

#### `GET /api/data/v1/widgets`

- Needs: any signed-in person (`signed_in`)
- Query: `cursor`?: string or null, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.figures.router.widgets`

#### `GET /api/data/v1/widgets/{widget_id}`

- Needs: any signed-in person (`signed_in`)
- Path: `widget_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.modules.figures.router.widget`

#### `GET /api/data/v1/widgets/{widget_id}/data`

- Needs: any signed-in person (`signed_in`)
- Path: `widget_id`
- Query: `period`?: string or null, `company`?: string or null, `project`?: string or null, `cross`?: string or null, `compare`?: string or null
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.modules.figures.router.widget_data`

#### `GET /api/data/v1/widgets/{widget_id}/rows/{row:path}/transactions`

- Needs: the Boards part (`part:boards`)
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.modules.boards.router.row_transactions`

#### `POST /api/data/v1/widgets/{widget_id}:export`

- Needs: any signed-in person (`signed_in`)
- Path: `widget_id`
- Request body: FiltersIn {period?: string or null; company?: string or null; project?: string or null; cross?: string or null; compare?: string or null}
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.figures.router.export_widget`

### The signed-in person

#### `GET /api/data/v1/me/alerts`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.lens.router.my_alerts`

#### `POST /api/data/v1/me/alerts`

- Needs: any signed-in person (`signed_in`)
- Request body: AlertCreate {widget: string; slice?: string; op: one of below, above, changes_by; value: number; frequency?: one of first_load, every_load; alsoTell?: list of string; channels?: list of one of app, email, whatsapp; source?: Statement or null}
- Headers required: `Idempotency-Key`
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.lens.router.create_alert`

#### `GET /api/data/v1/me/alerts/recipients`

- Needs: any signed-in person (`signed_in`)
- Query: `widget`: string, `slice`?: string
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.lens.router.recipients`

#### `DELETE /api/data/v1/me/alerts/{alert_id}`

- Needs: the owner of the alert (`owner:alert`)
- Path: `alert_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 403 not_owner; 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.lens.router.remove_alert`

#### `PATCH /api/data/v1/me/alerts/{alert_id}`

- Needs: the owner of the alert (`owner:alert`)
- Path: `alert_id`
- Request body: AlertPatch {widget?: string or null; slice?: string or null; op?: one of below, above, changes_by or null; value?: number or null; frequency?: one of first_load, every_load or null; alsoTell?: list of string or null; channels?: list of one of app, email, whatsapp or null; status?: one of on, paused or null}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 403 not_owner; 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.lens.router.update_alert`

#### `POST /api/data/v1/me/alerts/{alert_id}:restore`

- Needs: the owner of the alert (`owner:alert`)
- Path: `alert_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 403 not_owner; 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.lens.router.restore_alert`

#### `GET /api/data/v1/me/lens-subscriptions`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.lens.router.subscriptions`

#### `POST /api/data/v1/me/lens-subscriptions`

- Needs: the Lens part (`part:lens`)
- Request body: Subscription {lens: string; widget: string}
- Headers required: `Idempotency-Key`
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.lens.router.subscribe`

#### `DELETE /api/data/v1/me/lens-subscriptions/{lens_id}/{widget}`

- Needs: any signed-in person (`signed_in`)
- Path: `lens_id`, `widget`
- Headers required: `Idempotency-Key`
- Response 204: no body
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.lens.router.unsubscribe`

#### `GET /api/data/v1/me/watches`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.modules.lens.router.my_watches`

#### `POST /api/data/v1/me/watches`

- Needs: any signed-in person (`signed_in`)
- Request body: WatchCreate {widget: string; sources: list of one of rooms, meetings, tasks, mail, whatsapp; about?: string; frequency?: one of digest, live}
- Headers required: `Idempotency-Key`
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.modules.lens.router.create_watch`

#### `DELETE /api/data/v1/me/watches/{watch_id}`

- Needs: the owner of the watch (`owner:watch`)
- Path: `watch_id`
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 403 not_owner; 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object)
- Code: `app.modules.lens.router.remove_watch`

#### `PATCH /api/data/v1/me/watches/{watch_id}`

- Needs: the owner of the watch (`owner:watch`)
- Path: `watch_id`
- Request body: WatchPatch {sources?: list of one of rooms, meetings, tasks, mail, whatsapp or null; about?: string or null; frequency?: one of digest, live or null}
- Headers required: `Idempotency-Key`, `If-Match`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 403 not_owner; 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 409 version_conflict (stale If-Match; `current` holds the present object); 422 invalid (the body does not fit the shape)
- Code: `app.modules.lens.router.update_watch`

#### `POST /api/data/v1/me/watches/{watch_id}:restore`

- Needs: the owner of the watch (`owner:watch`)
- Path: `watch_id`
- Headers required: `Idempotency-Key`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 403 not_owner; 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.modules.lens.router.restore_watch`

## Engine API

### alerts

#### `GET /api/v1/alerts`

What needs this person's attention: fired thresholds and tasks waiting on a figure.

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.api.workspace.alerts`

### briefs

#### `POST /api/v1/briefs/daily`

- Needs: any signed-in person (`signed_in`)
- Request body: BriefCreate {regenerate?: boolean}
- Headers required: `Idempotency-Key`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.api.briefs_insights.generate_brief`

#### `GET /api/v1/briefs/today`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); named in the handler: brief_not_generated
- Code: `app.api.briefs_insights.get_brief`

#### `POST /api/v1/briefs/{brief_id}/exports`

- Needs: any signed-in person (`signed_in`)
- Path: `brief_id`
- Request body: ExportCreate {format?: one of pdf, xlsx}
- Headers required: `Idempotency-Key`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.api.export_routes.export_brief`

### catalog

#### `GET /api/v1/catalog`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.api.core.catalog`

### charts

#### `POST /api/v1/charts/drill`

The chart one level down from the point clicked: the value becomes a filter and the chart is drawn by the dimension chosen.

- Needs: any signed-in person (`signed_in`)
- Request body: ChartDrill {chart: object; value: string or integer or number; series_value?: string or null; to: string; filters?: app__contracts__Filters}
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 422 invalid (the body does not fit the shape)
- Code: `app.api.core.drill_chart`

### claims

#### `POST /api/v1/claims/recheck`

The same claim tested on every load, oldest first. Code only, so no model is needed: a verdict that changes between loads shows when the evidence changed.

- Needs: any signed-in person (`signed_in`)
- Request body: ClaimRecheck {plan: ClaimPlan; filters?: app__contracts__Filters}
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 422 invalid (the body does not fit the shape); named in the handler: invalid_request
- Code: `app.api.conversations.recheck_claim`

### context

#### `GET /api/v1/context`

- Needs: any signed-in person (`signed_in`)
- Query: `status`?: one of approved, draft, all, `limit`?: integer, `offset`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.api.core.inspect_context`

### controls

#### `GET /api/v1/controls`

- Needs: the Sources or Certify KPIs part (`part:sources|certify`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.api.core.controls`

### conversations

#### `GET /api/v1/conversations`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.api.conversations.conversations`

#### `POST /api/v1/conversations`

- Needs: any signed-in person (`signed_in`)
- Request body: ConversationCreate {assistant_type: one of analytics, reports, dashboards; title?: string}
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 422 invalid (the body does not fit the shape)
- Code: `app.api.conversations.create_conversation`

#### `DELETE /api/v1/conversations/{conversation_id}`

Delete this user's chat and fence any unfinished work; saved reports remain.

- Needs: any signed-in person (`signed_in`)
- Path: `conversation_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.api.conversations.delete_conversation`

#### `GET /api/v1/conversations/{conversation_id}`

- Needs: any signed-in person (`signed_in`)
- Path: `conversation_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.api.conversations.conversation`

#### `POST /api/v1/conversations/{conversation_id}/messages`

- Needs: any signed-in person (`signed_in`)
- Path: `conversation_id`
- Request body: MessageCreate {question: string; filters?: app__contracts__Filters; mode?: one of ask, claim}
- Headers required: `Idempotency-Key`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.api.conversations.post_message`

### dashboards

#### `GET /api/v1/dashboards`

- Needs: the Boards part (`part:boards`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.api.dashboards_studio.list_dashboards`

#### `POST /api/v1/dashboards`

- Needs: the Boards part (`part:boards`)
- Request body: DashboardCreate {instruction: string; template_id?: string or null; filters?: app__contracts__Filters}
- Headers required: `Idempotency-Key`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.api.dashboards_studio.create_dashboard`

#### `POST /api/v1/dashboards/from-template`

A dashboard drawn straight from a template, with no model call. It opens in the studio, where each figure can be edited and the whole changed by instruction.

- Needs: the Boards part (`part:boards`)
- Request body: DashboardFromTemplate {template_id: string; title?: string or null; filters?: app__contracts__Filters}
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 422 invalid (the body does not fit the shape)
- Code: `app.api.dashboards_studio.dashboard_from_template`

#### `GET /api/v1/dashboards/library`

Everything a dashboard can start from: the standard views, the finance template library by category, and the templates people saved from their own prompts.

- Needs: the Boards part (`part:boards`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.api.dashboards_studio.dashboard_library`

#### `GET /api/v1/dashboards/standard/{template_id}`

- Needs: any signed-in person (`signed_in`)
- Path: `template_id`
- Query: `business`?: string or null, `entity`?: string or null, `project`?: string or null, `period`?: string or null, `date_from`?: string or null, `date_to`?: string or null, `compare`?: one of previous_period, previous_year, previous_load or null
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.api.core.standard_dashboard`

#### `POST /api/v1/dashboards/standard/{template_id}/exports`

A standard view as drawn on the current load with these filters.

- Needs: any signed-in person (`signed_in`)
- Path: `template_id`
- Request body: StandardExportCreate {format?: one of pdf, xlsx; filters?: app__contracts__Filters}
- Headers required: `Idempotency-Key`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.api.export_routes.export_standard_dashboard`

#### `GET /api/v1/dashboards/templates`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.api.core.dashboard_templates`

#### `DELETE /api/v1/dashboards/{dashboard_id}`

- Needs: the owner of the dashboard (`owner:dashboard`)
- Path: `dashboard_id`
- Response 204: no body
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 403 not_owner; 404 not_found (also for an object the person may not open); named in the handler: dashboard_busy
- Code: `app.api.dashboards_studio.delete_dashboard`

#### `GET /api/v1/dashboards/{dashboard_id}`

- Needs: the Boards part (`part:boards`)
- Path: `dashboard_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.api.dashboards_studio.get_dashboard`

#### `PATCH /api/v1/dashboards/{dashboard_id}`

- Needs: the owner of the dashboard (`owner:dashboard`)
- Path: `dashboard_id`
- Request body: DashboardUpdate {title?: string or null; saved?: boolean or null; is_template?: boolean or null}
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 403 not_owner; 404 not_found (also for an object the person may not open); 422 invalid (the body does not fit the shape); named in the handler: dashboard_not_ready
- Code: `app.api.dashboards_studio.update_dashboard`

#### `POST /api/v1/dashboards/{dashboard_id}/edits`

A direct change to one tile or chart: no model call, checked against the catalogue like a generated dashboard, and kept as a new revision.

- Needs: the Boards part (`part:boards`)
- Path: `dashboard_id`
- Request body: DashboardEdit {revision_id: string; element: ElementRef; action: one of update, remove, move_earlier, move_later; tile?: TileSpec or null; chart?: ChartSpec or null}
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (the body does not fit the shape); named in the handler: dashboard_busy, dashboard_not_ready, revision_conflict
- Code: `app.api.dashboards_studio.edit_dashboard`

#### `POST /api/v1/dashboards/{dashboard_id}/exports`

The dashboard as drawn on the current load, captured once at submission.

- Needs: the Boards part (`part:boards`)
- Path: `dashboard_id`
- Request body: DashboardExportCreate {format?: one of pdf, xlsx; revision_id?: string or null; filters?: app__contracts__Filters or null}
- Headers required: `Idempotency-Key`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape); named in the handler: dashboard_not_ready
- Code: `app.api.dashboards_studio.export_dashboard`

#### `GET /api/v1/dashboards/{dashboard_id}/render`

- Needs: the Boards part (`part:boards`)
- Path: `dashboard_id`
- Query: `business`?: string or null, `entity`?: string or null, `project`?: string or null, `period`?: string or null, `date_from`?: string or null, `date_to`?: string or null, `compare`?: one of previous_period, previous_year, previous_load or null, `revision_id`?: string or null
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.api.dashboards_studio.render_dashboard`

#### `GET /api/v1/dashboards/{dashboard_id}/revisions`

- Needs: the Boards part (`part:boards`)
- Path: `dashboard_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.api.dashboards_studio.dashboard_revisions`

#### `POST /api/v1/dashboards/{dashboard_id}/revisions`

- Needs: the Boards part (`part:boards`)
- Path: `dashboard_id`
- Request body: DashboardRevise {instruction: string; filters?: app__contracts__Filters or null}
- Headers required: `Idempotency-Key`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape); named in the handler: dashboard_busy
- Code: `app.api.dashboards_studio.revise_dashboard`

### data

#### `GET /api/v1/data/status`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.api.core.data_status`

### drill

#### `POST /api/v1/drill`

The figure, a breakdown by one dimension, and the transactions behind it.

- Needs: any signed-in person (`signed_in`)
- Request body: DrillRequest {measure: string; filters?: object; page_filters?: app__contracts__Filters; period?: string or null; breakdown?: string or null; limit?: integer; offset?: integer}
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 422 invalid (the body does not fit the shape)
- Code: `app.api.core.drill_figure`

#### `POST /api/v1/drill/export`

The transactions behind a figure as CSV, up to the query row cap.

- Needs: any signed-in person (`signed_in`)
- Request body: DrillRequest {measure: string; filters?: object; page_filters?: app__contracts__Filters; period?: string or null; breakdown?: string or null; limit?: integer; offset?: integer}
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 422 invalid (the body does not fit the shape)
- Code: `app.api.core.drill_export`

### elements

#### `POST /api/v1/elements/render`

Render one tile or chart specification on the current load.

- Needs: any signed-in person (`signed_in`)
- Request body: ElementRender {kind: one of tile, chart; element: object; filters?: app__contracts__Filters}
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 422 invalid (the body does not fit the shape)
- Code: `app.api.core.render_element`

### exports

#### `GET /api/v1/exports`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.api.report_routes.saved_exports`

#### `GET /api/v1/exports/{export_id}/download`

- Needs: any signed-in person (`signed_in`)
- Path: `export_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open); named in the handler: export_not_ready, export_unavailable
- Code: `app.api.report_routes.download_export`

### filters

#### `GET /api/v1/filters`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.api.core.filters`

#### `GET /api/v1/filters/values`

The values each dimension filter offers, within access and the page's scope filters.

- Needs: any signed-in person (`signed_in`)
- Query: `dimension`: list of string, `business`?: string or null, `entity`?: string or null, `project`?: string or null
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.api.core.filter_values`

### findings

#### `GET /api/v1/findings`

Findings you can see, largest score first. 'active' means open or acknowledged; surfaced=true keeps the ones the lenses put forward on the current load.

- Needs: the Lens part (`part:lens`)
- Query: `lens`?: string or null, `status`?: one of open, acknowledged, dismissed, resolved, active, all, `polarity`?: one of risk, opportunity, trust or null, `severity`?: one of high, watch, info or null, `business`?: string or null, `project`?: string or null, `surfaced`?: boolean, `limit`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.api.lenses.list_findings`

#### `GET /api/v1/findings/{finding_id}`

- Needs: the Lens part (`part:lens`)
- Path: `finding_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.api.lenses.get_finding`

#### `POST /api/v1/findings/{finding_id}/acknowledge`

- Needs: the Lens part (`part:lens`)
- Path: `finding_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.api.lenses.acknowledge`

#### `POST /api/v1/findings/{finding_id}/dismiss`

Dismiss with a reason. The finding stays quiet until it grows past 1.5 times its impact now.

- Needs: the Lens part (`part:lens`)
- Path: `finding_id`
- Request body: DismissBody {reason: one of expected, seasonal, known_event, definition_issue, not_material, other; note?: string}
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (the body does not fit the shape)
- Code: `app.api.lenses.dismiss`

### health

#### `GET /api/v1/health/live`

Public: the process answers. No data.

- Needs: no sign-in (`public`)
- Response 200: a JSON body whose shape the handler does not declare
- Code: `app.api.core.live`

#### `GET /api/v1/health/ready`

Public: the database answers and a load is published. No data, no configuration.

- Needs: no sign-in (`public`)
- Response 200: a JSON body whose shape the handler does not declare
- Code: `app.api.core.ready`

### insights

#### `POST /api/v1/insights`

- Needs: any signed-in person (`signed_in`)
- Request body: InsightCreate {target_type: one of metric, chart; target_id?: string or null; element?: object or null; filters?: app__contracts__Filters; question?: string or null; publication_id?: string or null}
- Headers required: `Idempotency-Key`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.api.briefs_insights.generate_insight`

### integrations

#### `GET /api/v1/integrations/connections`

- Needs: the Sources part (`part:sources`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.api.integrations.list_connections`

#### `POST /api/v1/integrations/connections`

- Needs: the Sources part (`part:sources`)
- Request body: ConnectionIn {name: string; connector: string; settings?: object; secrets?: object; datasets?: list of Mapping; schedule?: one of manual, hourly, daily, weekly; schedule_time?: string; enabled?: boolean}
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 422 invalid (the body does not fit the shape); named in the handler: duplicate_name
- Code: `app.api.integrations.create_connection`

#### `DELETE /api/v1/integrations/connections/{connection_id}`

- Needs: the Sources part (`part:sources`)
- Path: `connection_id`
- Response 204: no body
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.api.integrations.delete_connection`

#### `GET /api/v1/integrations/connections/{connection_id}`

- Needs: the Sources part (`part:sources`)
- Path: `connection_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.api.integrations.get_connection`

#### `PATCH /api/v1/integrations/connections/{connection_id}`

- Needs: the Sources part (`part:sources`)
- Path: `connection_id`
- Request body: ConnectionPatch {name?: string or null; settings?: object or null; secrets?: object; clear_secrets?: list of string; datasets?: list of Mapping or null; schedule?: one of manual, hourly, daily, weekly or null; schedule_time?: string or null; enabled?: boolean or null}
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (the body does not fit the shape); named in the handler: duplicate_name, invalid_settings
- Code: `app.api.integrations.update_connection`

#### `POST /api/v1/integrations/connections/{connection_id}/sync`

Collect and import what is new, as a background job with progress.

- Needs: the Sources part (`part:sources`)
- Path: `connection_id`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); named in the handler: connection_disabled, sync_running, sync_unavailable
- Code: `app.api.integrations.sync_connection`

#### `POST /api/v1/integrations/connections/{connection_id}/test`

Reach the system and sign in where the connector can; recorded as a run.

- Needs: the Sources part (`part:sources`)
- Path: `connection_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.api.integrations.test_connection`

#### `GET /api/v1/integrations/connectors`

- Needs: the Sources part (`part:sources`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.api.integrations.connector_catalogue`

### jobs

#### `GET /api/v1/jobs/{job_id}`

- Needs: any signed-in person (`signed_in`)
- Path: `job_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.api.job_routes.job_status`

#### `GET /api/v1/jobs/{job_id}/events`

- Needs: any signed-in person (`signed_in`)
- Path: `job_id`
- Query: `after`?: integer
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open); named in the handler: invalid_event_id
- Code: `app.api.job_routes.job_events`

#### `POST /api/v1/jobs/{job_id}/retry`

- Needs: any signed-in person (`signed_in`)
- Path: `job_id`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.api.job_routes.retry_failed_job`

### lenses

#### `GET /api/v1/lenses`

Every lens with its last run on the current load and the open findings you can see.

- Needs: the Lens part (`part:lens`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.api.lenses.list_lenses`

#### `GET /api/v1/lenses/{lens_id}`

- Needs: the Lens part (`part:lens`)
- Path: `lens_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.api.lenses.get_lens`

#### `POST /api/v1/lenses/{lens_id}/run`

Run a lens on the current load again. Lenses total the whole organisation, so only a person who sees all of it may start one.

- Needs: the Lens part (`part:lens`)
- Path: `lens_id`
- Headers required: `Idempotency-Key`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change)
- Code: `app.api.lenses.run_lens`

### loads

#### `GET /api/v1/loads`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.api.core.loads`

#### `POST /api/v1/loads/{publication_id}/activate`

Make a load the current one. Stands in for the next scheduled load arriving.

- Needs: the Sources part (`part:sources`)
- Path: `publication_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.api.core.activate_load`

### me

#### `GET /api/v1/me`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.api.core.me`

### messages

#### `GET /api/v1/messages/{message_id}`

- Needs: any signed-in person (`signed_in`)
- Path: `message_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.api.conversations.get_message`

### metrics

#### `POST /api/v1/metrics/query`

- Needs: any signed-in person (`signed_in`)
- Request body: MetricQuery {request: MetricRequest; filters?: app__contracts__Filters}
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 422 invalid (the body does not fit the shape)
- Code: `app.api.core.metrics_query`

### metrics (no sign-in; Prometheus only)

#### `GET /metrics`

- Needs: no sign-in (`public`)
- Response 200: string
- Code: `app.platform.metrics.metrics`

### pins

#### `GET /api/v1/pins`

- Needs: the Boards part (`part:boards`)
- Query: `page`?: string or null
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.api.workspace.list_pins`

#### `POST /api/v1/pins`

- Needs: the Boards part (`part:boards`)
- Request body: PinCreate {title: string; kind: one of tile, chart; element: object; filters?: app__contracts__Filters; page?: string; source?: object; alert?: Alert or null}
- Response 201: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 422 invalid (the body does not fit the shape); named in the handler: invalid_request
- Code: `app.api.workspace.create_pin`

#### `DELETE /api/v1/pins/{pin_id}`

- Needs: the owner of the pin (`owner:pin`)
- Path: `pin_id`
- Response 204: no body
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 403 not_owner; 404 not_found (also for an object the person may not open)
- Code: `app.api.workspace.delete_pin`

#### `PATCH /api/v1/pins/{pin_id}`

- Needs: the owner of the pin (`owner:pin`)
- Path: `pin_id`
- Request body: PinUpdate {title?: string or null; page?: string or null; position?: integer or null; alert?: Alert or null; clear_alert?: boolean}
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 403 not_owner; 404 not_found (also for an object the person may not open); 422 invalid (the body does not fit the shape); named in the handler: invalid_request
- Code: `app.api.workspace.update_pin`

### profile

#### `GET /api/v1/profile`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.api.report_routes.profile`

### queries

#### `GET /api/v1/queries/{query_id}`

- Needs: any signed-in person (`signed_in`)
- Path: `query_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.api.job_routes.query_evidence`

### report-templates

#### `GET /api/v1/report-templates`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.api.report_routes.templates`

### reports

#### `GET /api/v1/reports`

- Needs: any signed-in person (`signed_in`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.api.report_routes.reports`

#### `POST /api/v1/reports`

- Needs: any signed-in person (`signed_in`)
- Request body: ReportCreate {question: string; filters?: app__contracts__Filters; mode?: one of ask, claim; template_id?: one of monthly_finance_pack, collections_review, project_cash_exposure or null}
- Headers required: `Idempotency-Key`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape)
- Code: `app.api.report_routes.create_report`

#### `GET /api/v1/reports/{report_id}`

- Needs: any signed-in person (`signed_in`)
- Path: `report_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.api.report_routes.report`

#### `POST /api/v1/reports/{report_id}/exports`

- Needs: any signed-in person (`signed_in`)
- Path: `report_id`
- Request body: ReportExportCreate {format?: one of pdf, xlsx; revision_id?: string or null}
- Headers required: `Idempotency-Key`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape); named in the handler: report_not_ready
- Code: `app.api.report_routes.export_report`

#### `GET /api/v1/reports/{report_id}/revisions`

- Needs: any signed-in person (`signed_in`)
- Path: `report_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.api.report_routes.report_revisions`

#### `POST /api/v1/reports/{report_id}/revisions`

- Needs: any signed-in person (`signed_in`)
- Path: `report_id`
- Request body: ReportCreate {question: string; filters?: app__contracts__Filters; mode?: one of ask, claim; template_id?: one of monthly_finance_pack, collections_review, project_cash_exposure or null}
- Headers required: `Idempotency-Key`
- Response 202: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open); 422 invalid (no Idempotency-Key, or one reused for a different change); 422 invalid (the body does not fit the shape); named in the handler: report_busy
- Code: `app.api.report_routes.revise_report`

#### `GET /api/v1/reports/{report_id}/revisions/{revision_id}`

- Needs: any signed-in person (`signed_in`)
- Path: `report_id`, `revision_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 404 not_found (also for an object the person may not open)
- Code: `app.api.report_routes.report_revision`

### watch

#### `GET /api/v1/watch`

- Needs: the Sources or Certify KPIs part (`part:sources|certify`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it)
- Code: `app.api.core.watch`

#### `POST /api/v1/watch/{item_id}/explain`

The data owner has explained this item; its KPIs leave review.

- Needs: the Certify KPIs part (`part:certify`)
- Path: `item_id`
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 403 forbidden or out_of_scope (the role or the rows do not cover it); 404 not_found (also for an object the person may not open)
- Code: `app.api.core.explain_watch`

## Internal routes (Brain's service)

### Brain's service

#### `GET /internal/v1/health`

- Needs: Brain's service token (`internal`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.platform.internal.health`

#### `POST /internal/v1/outbox:ack`

- Needs: Brain's service token (`internal`)
- Request body: Ack {ids: list of string}
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 422 invalid (the body does not fit the shape)
- Code: `app.platform.internal.acknowledge`

#### `POST /internal/v1/outbox:claim`

- Needs: Brain's service token (`internal`)
- Request body: Claim {limit?: integer; leaseSeconds?: integer}
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in); 422 invalid (the body does not fit the shape)
- Code: `app.platform.internal.claim`

#### `GET /internal/v1/routes`

Every person route with what it needs. Internal and public routes are not forwarded.

- Needs: Brain's service token (`internal`)
- Response 200: a JSON body whose shape the handler does not declare
- Errors: 401 unauthenticated (no valid sign-in)
- Code: `app.platform.internal.routes`
