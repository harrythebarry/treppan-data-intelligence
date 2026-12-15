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
