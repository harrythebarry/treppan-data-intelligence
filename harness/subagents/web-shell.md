---
id: web-shell
title: The standalone web application
wave: 1
model: sonnet
depends_on: []
owns:
  - web/**
budget:
  tool_calls: 300
  tokens: 700000
acceptance:
  - cd web && PATH=/opt/homebrew/bin:$PATH npx tsc --noEmit -p .
  - cd web && PATH=/opt/homebrew/bin:$PATH npx vitest run
  - cd web && PATH=/opt/homebrew/bin:$PATH npx oxlint src
  - cd web && PATH=/opt/homebrew/bin:$PATH npm run build
---

# Brief

Make the Data Intelligence application its own buildable app in `web/`, ready to talk to the real API. Today it lives
inside Brain's frontend and runs on sample data only. Spec: `docs/ARCHITECTURE.md` sections 1, 3, 5 and 9. The app's
own guide is `/Users/palivelasrihari/FakhruddinAI/frontend/src/data/README.md`; read it first.

## Sources (read-only)
- `/Users/palivelasrihari/FakhruddinAI/frontend/src/data/**` and `.../src/features/data/**`: copy both, keeping paths
  (`web/src/data`, `web/src/features/data`).
- What they import from outside themselves is small: `shared/api/client` (`authorizedFetch`), `shared/config/env`,
  `features/auth/*` (the session and demo users, used by `data/persona/PersonaProvider.tsx`), `features/navigation/types`.
  Write lean versions of these in `web/src/shared` and `web/src/app`; do not copy Brain's shell.
- Tooling to match: Brain's `frontend/package.json`, `vite.config.ts`, `tsconfig*.json`, vitest and oxlint settings.

## Deliver

1. **The app:** Vite, React 19, TypeScript, React Router. Served under `/data/` (Vite `base`), with the routes the
   README lists. A production build in `web/dist`.
2. **Session.** One sign-in, Brain's. `web/src/shared/session`:
   - Production: the app is on Brain's origin. It renews an access token the way Brain's client does
     (`POST <brain api>/api/v1/auth/refresh` with the `brain_refresh` cookie; see
     `/Users/palivelasrihari/FakhruddinAI/frontend/src/shared/api/client.ts`), keeps it in memory, renews once on a 401,
     and sends an unsigned-in person to Brain's sign-in with a return address. Signing out of Brain signs out here.
   - Development: devbrain on port 8021 serves the same refresh route and a sign-in page's data (seeded people). Build a
     small development sign-in screen that lists them. It must not exist in a production build.
3. **Real mode.** The HTTP repositories are used whenever an API base is configured. Remove the "not connected" gate.
   Mocks run only when `VITE_DATA_MOCKS=1` is set on purpose (tests, design work), and the screen then says "Sample
   data, not connected" in the top bar. Demo data never stands in for a real API silently.
4. **One API base.** Per decision D2 every Data object is served by the engine. Change the routes that used
   `BRAIN_BASE` (`/brain/v1`) to the data base (`/brain/data/v1`) in `web/src/features/data/http/`, keeping paths
   otherwise. Add a second base for the engine API, `/brain/data/engine/v1`, exported for the finance screens that
   arrive next wave. Vite proxies `/brain` to `http://127.0.0.1:8021`.
5. **Streams.** `authorizedFetch` must support a streamed response body (Ask answers and job progress arrive as a
   fetch stream, not `EventSource`, because a token must be sent).
6. **Errors as the architecture says:** 401 goes to sign-in; 403 shows `AccessLock`; 409 offers reload and reapply;
   503 or a network failure shows `DataUnavailable` on that widget only. Check the existing components do this in real
   mode and fix what does not.
7. **Phone width:** the frame (sidebar, top bar, page) works at 390 px wide; tables scroll inside their box.
8. **Tests:** bring every existing test across and keep them passing; add tests for the session (renew once, then
   sign-in), the mocks switch, and the base paths. No testing library and no mocking library, as the README says.
9. **`web/README.md`:** how to run, the environment variables, how it is served in production.

## Constraints
- Do not redesign. Keep `data.css` and the look as they are.
- Do not change what a repository contract means. Type changes are additive.
- The engine's product API is not built yet. Real mode will show errors on most screens today; that is expected. What
  must be right is the plumbing: the right URL, headers, token and error handling. Prove it with tests using a
  hand-written fake `fetch`.
- Module folders (`boards`, `lens`, `rooms`, `evidence`, `admin`) come across unchanged; other agents own them later.
