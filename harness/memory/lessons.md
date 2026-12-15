# Lessons

What earlier runs learnt, newest first. Read before you start. The orchestrator adds to this after every wave.

## Before wave 1 (orchestrator)
- The engine's tests need the development database `tdi_dev` to exist, because the admin connection in `engine/.env`
  names it. If it is missing, every test errors with "database tdi_dev does not exist". Do not drop it.
- `scripts/dev_reset.sh` embeds the catalogue through the configured embedding endpoint. It is a paid call; run it
  only when the development database truly needs rebuilding.
- The engine's test files reference personas in about 124 places. They are the behaviour to preserve, not an obstacle:
  a change that needs many of them rewritten is probably changing behaviour.

## The baseline has one failure that is not yours

`tests/test_integrations.py::test_secrets_are_encrypted_and_never_returned` fails on this machine because the local
PostgreSQL accepts any password. See `harness/runs/baseline.md`. Every other test passed before you started: a second
failure in the full suite is yours or another agent's, so say which.

## From wave 1 (ops)

- The shell tool refuses a whole command whose text contains `rm -rf "$VAR"`, even inside a heredoc being written to
  a file. Write shell scripts with the file-writing tool, and use `rm -r` on a `mktemp` directory.
- Homebrew's `python3` has no PyYAML. Run anything that reads YAML with `engine/.venv/bin/python`.
- `engine/scripts/setup_local.py` reads `engine/.env.example` and replaces `replace-me`. Keep those markers.
- List settings (`CORS_ORIGINS`, `ALLOWED_HOSTS`) are read as JSON from the environment, not comma separated.
- The local compose stack publishes its PostgreSQL on 5433, because 5432 is this machine's own.

## From wave 1 (kernel, brain-bridge, web-shell)

- FastAPI 0.162 nests included routers, so `app.routes` holds no `APIRoute`s. Walk routes with
  `fastapi.routing.iter_route_contexts`.
- With `from __future__ import annotations`, FastAPI cannot resolve `Annotated[..., Depends(x)]` when `x` is defined
  inside a router factory. Leave that import out of such modules.
- A context variable set inside a handler does not reach the middleware. Use a per-request box, as `db.current_load`
  does.
- PyJWT checks `iat` against the real clock: a fixed future clock in a test fails verification.
- `httpx` `aiter_raw()` on a response built with `content=` raises `StreamConsumed`; relay with `aiter_bytes()`.
- On this machine port 8021 is held by another program (`netstat -anv -p tcp` shows it; `lsof` does not). Run
  devbrain with `DEVBRAIN_PORT=8031` and point the web app's `VITE_PROXY_TARGET` at it. 8021 stays the default.
- Faking `Date` in vitest without `shouldAdvanceTime: true` freezes `waitFor`. The dom tests pin `Date` in
  `src/data/test/renderData.tsx`; the sample data is dated November 2026.
- BSD sed needs `-i ''`. A failed command in an `&&` chain silently skips the rest: check exit codes.
- The first `npm install` in `web/` takes more than two minutes; run it in the background.
- Tests: the engine's client signs in as the CFO through the dev header; an autouse fixture makes direct calls act as
  the CFO (opt out with `@pytest.mark.no_actor`). Activating a load needs `headers=SOURCES` (the data administrator).
- devbrain's people (ids are the app's mock ids): `rania` CFO, `yusuf` CEO, `omar` finance manager, `hana`
  receivables at Development, `karim` head of department, `layla` project lead on Tréppan Tower, `yousef` team member
  with no finance access, `daniel` sales, `nadia` data administrator, `sami` with access switched off. Its role ids:
  `cfo`, `ceo`, `fc`, `recv`, `hod`, `lead`, `emp`, `data_admin`. `GET /brain/dev/mappings` gives its companies and
  projects for seeding `di.mappings`.
- Reaching Brain from a module: `app.brain.brain()`; in tests `with use_brain(StubBrain(...))`. Never call Brain
  directly with httpx.

## From wave 2 (orchestration)

- Agents can be stopped by the account's usage limit, not by their work. Their transcript is kept: resume the same
  agent with a message rather than starting a new one, so it does not redo its reading. The ledger counts a resumed
  agent's usage once, from its one transcript.
- Running two Opus agents and two Sonnet agents for 30 to 50 minutes used up a five-hour usage window. Expect a wave
  of six (wave 3) to need more than one window; launch it in two halves if the window is short.

## From wave 2 (finance-port)

- Brain's forwarder carries only engine routes that need a signed-in person. A public engine route answers 404 through
  Brain: check `/internal/v1/routes` before relying on one. Model readiness comes from `/data/status`.
- The ported finance screens live under `.fin`: styles are scoped there, and Radix menus and dialogs must be given the
  container from `PortalContext`, or they lose their styles.
- Newer `@testing-library/dom` computes accessible names with different spacing: match with `\s*`.
- Ending the Claude session stops every agent. Resume it with a message; its transcript is kept.

## From wave 2 (figures-access)

- `tdi_dev` is stamped at the last pre-allocated migration, so `alembic upgrade head` there does nothing for yours.
  Use your lane (`harness/scripts/lane.py create`), which steps back and runs it.
- A running engine does not pick up new modules. Restart it before diagnosing a 403 or a 404.
- `Decimal(str(x))` in a test hides an amount sent as text. Check the JSON type as well as the value.
- jsdom does not show clipped, empty or unreadable parts of a screen. Take a screenshot with live data and look at it.
- `BrainUnavailable` is not a `BrainError`: catch both.
- A test database is named for its pytest process. If you kill a run, drop `tdi_test_<pid>` yourself.
- The app's theme is `data-theme` on `.di-app`, not on the page's root element.

## From wave 2 (finance-port, second pass)

- A rule outside any cascade layer beats every layered one. Styles for a part of the app inside another app's page must
  be unlayered, or the page's base rules win.
- Reading theme or colour tokens: start from the component's own element, never `document.documentElement`.
- Passing tests said nothing about blank buttons and same-coloured series. Look at every screen you change, in both
  themes and at 390 px.
- Under zsh `$VAR` is not split into words: use `${=VAR}`.

## From the wave 2 gate (orchestrator)

- The worker is its own process. It loads every module and the people source through `prepare()` in `app/worker.py`;
  hooks set only in `app/main.py` do not exist there. A test of a background job that runs in the API's process proves
  nothing: run a real worker, as `engine/tests/platform/test_worker_process.py` does.
- A signed-in download cannot be a plain link, because a link carries no token. Fetch it with the person's token and
  save the result.
- A file is passed on. Whatever it leaves out, it says so, and it names the businesses it covers (`covers_text`).
- A check that expects "nothing found" needs a person for whom something is found, or it proves nothing.

## From wave 3 (first half)

- `lane.py create` now runs every newer migration, so other modules' tables exist. Restart the lane's engine after it.
- `ops.connections`, `ops.jobs` and `ops.watch_items` are not emptied between tests: clean what you add.
- Anything written to the audit stays for ever. Never put a setting there that could hold a secret.
- A test that moves from one person to another uses `repos.setPreviewAs`, and `mountDataApp(path, persona, repos)`.

## From wave 4 (proving access)
- "Group" is not one figure. Each person's is everything open to them. Anything one person stores, sends or offers to
  another on "Group" is checked with `figures.sees_rows(actor, kpi, slice, rows)`, never with `figures.sees`.
- The audit is read by people who may open no figure. It gets names and what changed, never a row.
- A stored answer to a repeated request is an answer to who the person was then: it is refused once their access changed.
- A check that asserts something is absent must also assert the request was answered (200). A 401 hides everything.
- A script run by hand has no signed-in person: run it once by itself, as `tests/test_scripts.py` does.
