# Treppan Data Intelligence: web application

The four-module app (Databoards, Data Lens, Datarooms, Evidence Intelligence, plus Admin) as its own Vite + React 19 +
TypeScript build. Spec: `docs/ARCHITECTURE.md` (sections 1, 3, 5, 9). Start with `docs/HANDOVER.md` for what is checked. The app's own guide, with the routes, the
repositories and the component kit: `src/data/README.md`.

## Run

```bash
cd web
PATH=/opt/homebrew/bin:$PATH npm install
npm run dev                      # http://localhost:5195/data/  (real mode; needs devbrain on 8021 for sign-in and data)
VITE_DATA_MOCKS=1 npm run dev    # sample data, no backend: the top bar says "Sample data, not connected"
npm run typecheck && npm run lint && npm test && npm run build
```

Dev server: port 5195, base `/data/`. It proxies `/brain` (the forwarded Data API `/brain/data/v1`, the engine API
`/brain/data/engine/v1`, devbrain's `/brain/dev/*`) and `/api` (Brain's `/api/v1/auth/refresh`) to devbrain on
`http://127.0.0.1:8021` (`VITE_PROXY_TARGET` overrides).

## Environment variables

| Variable | Meaning | Default |
|---|---|---|
| `VITE_DATA_MOCKS` | `1` runs the in-memory sample data on purpose. Nothing else does: an empty API base does not | off |
| `VITE_API_BASE_URL` | Origin put before every API path; empty is the page's own origin (production, and the dev proxy) | empty |
| `VITE_BRAIN_LOGIN_URL` | Brain's sign-in page; the Data page to return to is added as `?return=<path>` | `/login` |
| `VITE_PROXY_TARGET` | Dev only: where `/brain` and `/api` are proxied | `http://127.0.0.1:8021` |

## Sign-in

One sign-in, Brain's (`src/shared/session`).

- **Production.** The app is on Brain's origin. On load it posts `{}` to `/api/v1/auth/refresh` with the httpOnly
  `brain_refresh` cookie, keeps the access token **in memory only**, renews it shortly before it expires and once more
  when a call returns 401. With no session, or when the renewal is refused, the browser goes to
  `<VITE_BRAIN_LOGIN_URL>?return=<current path>`. Signing out of Brain expires the cookie, so the next renewal (ahead of
  expiry, or when the tab is shown again) is refused and this app signs out too.
- **Development.** With no session `SessionGate` shows `DevSignIn`: it lists the people devbrain has seeded
  (`GET /brain/dev/people`) and signs in as the one chosen (`POST /brain/dev/sign-in {person}` answering the refresh
  shape and setting the cookie). It is loaded behind `import.meta.env.DEV` and is not in the production build
  (checked: no `dist` file contains it).
- **Mocks.** No sign-in.

## API

Every repository call goes through `src/features/data/http/request.ts` over `authorizedFetch`
(`src/shared/api/client.ts`): bearer token, `Idempotency-Key` on writes, `If-Match` on updates and deletes,
`X-Data-Preview-As` while an administrator previews a role.

- `DATA_BASE = /brain/data/v1`: the product API; every Data object (decision D2).
- `ENGINE_BASE = /brain/data/engine/v1`: the engine API, used by the finance screens (`src/finance`).
- Streamed bodies (Ask answers, job progress): `authorizedFetch` returns the response untouched, so read it with
  `streamLines(response, signal)` (newline-delimited or `data:` lines). A stream is read with `fetch`, not
  `EventSource`, because the token must be sent.

Errors: 401 renews once, then goes to sign-in; 403 draws `AccessLock`; 409 gives a toast with "Reload" (reads revalidate;
the person reapplies); 503 or a network failure draws `DataUnavailable` on that widget or page only.

## Production

`npm run build` writes `web/dist` with base `/data/`. Serve the files at `/data/` on Brain's origin with a fallback of
`/data/index.html` for any path under `/data/` (client-side routes). Hashed files under `/data/assets/` can be cached
for a year; `index.html` must not be. `/brain/*` and `/api/*` on that origin are Brain's. Phone width (390 px) is covered
by the rules at the end of `src/data/styles/data.css`; tables scroll inside `.di-tw`.

## Tests

`npm test` runs vitest in two projects: node (`*.test.ts`) and jsdom (`*.test.tsx`). No testing library and no mocking
library: fakes are hand-written `fetch` functions. `VITE_API_BASE_URL` and `VITE_DATA_MOCKS` are forced empty.

Last run for the handover: type check clean, `oxlint --deny-warnings src` clean, 681 tests in 67 files passed, build
succeeded. The sample mode (`VITE_DATA_MOCKS=1`) shows demo data and is for tests and design work only; it is never a
stand-in for the real API.
