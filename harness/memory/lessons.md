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
