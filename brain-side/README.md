# Brain's side

What goes into the Fakhruddin Brain backend for Data Intelligence, and `devbrain`, a stand-in for Brain that runs
locally. Python 3.12, FastAPI, httpx. Nothing here imports Brain: the two packages take Brain's pieces as arguments, so
their tests run alone.

**Status.** The packages and their tests exist and pass here. They have never been copied into the Brain repository or
run against the real Brain. `docs/HANDOVER.md` lists what Brain must also provide.

## What is here

| Path | What |
|---|---|
| `data_proxy/` | The forwarder: signs a 60-second person token per call, forwards only the routes the engine lists, limits per person, and polls the engine's outbox. Goes to `services/data_proxy/` in Brain |
| `integration_api/` | The routes the engine calls on Brain (people, org, tasks, notifications, context search, meetings) and the `BrainServices` protocol Brain implements. Goes to `services/data_integration/` |
| `devbrain/` | Local and CI only. Signs people in from `seed.yaml`, signs the same token, forwards the same routes, serves the same integration API from SQLite. It refuses `APP_ENV=production` |
| `contract/` | Recorded examples of every integration route, generated from the real router |
| `tests/` | Contract and unit tests; `test_integration_api.py` uses devbrain's services as its fake |
| `WIRING.md` | The exact steps to put it into Brain: copy, settings, key pair, `main.py`, who the person is, the services, the eight permissions, how to test there |

Contracts: `../docs/contracts/brain-integration.md` (both directions, version 1), `forwarded-routes.md`, `mcp.md`,
`tai-answer-card.md`.

## Run devbrain

```bash
export PATH=/opt/homebrew/bin:$PATH
cd brain-side
uv run python -m devbrain         # 127.0.0.1:8021; DEVBRAIN_PORT=8031 if something else holds 8021
```

Or from the root: `make devbrain`. It reads the engine's service token from `engine/.env` and writes its key pair to
`brain-side/devbrain/.local` (ignored by git); the engine reads `public.pem` from there. Seeded people (invented):
`rania` CFO, `yusuf` CEO, `omar` finance manager, `hana` receivables at Development, `karim` head of department,
`layla` project lead, `yousef` team member, `daniel` sales, `nadia` data administrator, `sami` with access off.
`GET /brain/dev/people` lists them; `POST /brain/dev/sign-in {"person": "rania"}` signs one in.

## Test it

```bash
cd brain-side && uv run pytest -q -p no:cacheprovider
cd engine && uv run pytest -q -p no:cacheprovider tests/brain     # the engine's client against the same examples
```

If you change the integration router, regenerate the recorded examples (`python -m devbrain.contract_examples` in
`brain-side/`) and both suites say what else must move. That command rewrites a tracked file, so commit or check the result.
