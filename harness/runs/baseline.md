# Baseline: the engine as copied, before any agent ran

Date: 2026-12-15. Command: `cd engine && uv run pytest -q -p no:cacheprovider` against a fresh `tdi_dev`.

Result: **653 passed, 2 failed** in 4 min 44 s.

| Failing test | Why | What was done |
|---|---|---|
| `tests/test_backend.py::test_local_frontend_origins_are_explicitly_allowed` | It asked for port 5180; this repo's web app is on 5195 and `CORS_ORIGINS` says so | Test changed to 5195 by the orchestrator; passes |
| `tests/test_integrations.py::test_secrets_are_encrypted_and_never_returned` | It expects a wrong database password to be refused. This machine's PostgreSQL accepts local connections without a password (`trust`), so the wrong password signs in | Left as is: it depends on the machine, not the code. It passes where PostgreSQL asks for a password (the compose stack, CI). `admin-sources` owns the connector tests and may make it independent of the machine |

Any agent that sees only the second failure in the full suite has not broken anything.
