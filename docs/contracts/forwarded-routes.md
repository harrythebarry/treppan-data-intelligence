# Contract: the routes Brain forwards to the data engine

How a browser path becomes an engine path, which paths are forwarded, and what passes through. Code:
`brain-side/data_proxy/` (`router.py`, `routes.py`). Tokens: `docs/contracts/brain-integration.md` section 2.

## 1. Paths

The forwarder is mounted in Brain at `/brain/data` (devbrain does the same on port 8021).

| Browser | Engine |
|---|---|
| `/brain/data/v1/<rest>` | `/api/data/v1/<rest>` (the product API) |
| `/brain/data/engine/v1/<rest>` | `/api/v1/<rest>` (the engine API) |

`<rest>` is taken percent-decoded, re-encoded for the engine's URL, and signed decoded in the token's `pth`. The
query string is passed unchanged. Nothing else is reachable: `/internal/...`, `/health`, `/docs` and every other
engine path are never forwarded, whatever the route list says, and a path containing `/../` is refused.

## 2. Only listed routes

The list is **the engine's own route list**, served by the engine at `GET /internal/v1/routes` (service token), so
it cannot drift from the code:

```json
{"items": [{"method": "GET", "path": "/api/data/v1/boards/{board_id}", "access": "part:boards",
            "stream": false, "job": false}]}
```

- The engine lists every person route under `/api/data/v1/` and `/api/v1/` that has an access declaration, and no
  internal or public route. A route without a declaration is a defect the engine's own test fails on.
- Templates match one path segment per `{name}` and any number for `{name:path}`. When two templates fit, the one
  with more literal text wins (`/boards/templates` over `/boards/{board_id}`).
- `stream: true` gives the call the long read timeout (120 s between chunks). A request whose `Accept` is
  `text/event-stream` or `application/x-ndjson` gets it too.
- `job: true` counts the call against the person's running-jobs limit.
- Also read: `methods: [...]` instead of `method`, `routes` instead of `items`, and `forward: false` to leave an
  entry out.

The forwarder caches the list for 60 s. When the engine cannot be asked it keeps using the last list for up to
10 minutes more, then forwards nothing (503 `data_unavailable`). With no list ever read, nothing is forwarded.

A call to a path or method not on the list answers **404 `not_found`** without the engine being asked.

## 3. What passes through

| Request header | |
|---|---|
| `Authorization` | **Replaced** by the person token. Brain's own token never reaches the engine |
| `Content-Type`, `Accept`, `Accept-Language` | Passed |
| `Idempotency-Key`, `If-Match` | Passed (the engine requires them on writes) |
| `X-Data-Preview-As` | Passed; the engine honours it only for a Data administrator |
| `X-Request-ID` | Passed |
| Cookies and everything else | Dropped |

| Response header | |
|---|---|
| `Content-Type`, `Content-Disposition`, `Cache-Control`, `ETag`, `Location`, `Retry-After`, `X-Request-ID`, `X-Total-Count`, `X-Data-Contract` | Passed |
| `Content-Encoding` | Not passed: the body is relayed decoded |

The status and body are passed unchanged, problem+json included, and the body is streamed as it arrives.

## 4. What Brain refuses itself

All as `application/problem+json` with `code`, `title`, `detail`:

| Status | Code | When |
|---|---|---|
| 401 | (Brain's) | Not signed in to Brain: Brain's own `get_current_user` answer |
| 403 | `forbidden` | Brain knows nobody with data access for this sign-in (`claims_for` gave none) |
| 404 | `not_found` | The route is not on the engine's list |
| 413 | `invalid` | Body over 10 MiB |
| 429 | `data_unavailable` | Over the person's limits, with `Retry-After` |
| 502 | `data_unavailable` | The engine refused Brain's token (a server-side key or clock problem) |
| 503 | `data_unavailable` | The engine is down or slow, or the route list cannot be read; `Retry-After: 5` |

## 5. Limits and retries

Per person, per Brain process: 600 calls a minute (a page of tiles makes one call a tile), 24 running at once (open streams count), 2 running jobs. A call
that never reached the engine (connect error or connect timeout) is retried once with a new token when it is a
read or carries an `Idempotency-Key`. **A write without an `Idempotency-Key` is never retried.** A read timeout is
not retried. Timeouts: connect 2 s, read 15 s, streams 120 s between chunks. All are settings
(`data_proxy.DataProxySettings`).
