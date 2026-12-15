# Guardrails

No agent breaks these. If a task seems to need it, stop and report.

## Secrets and data
- Never print, copy, log or commit a secret. `engine/.env` is local: read settings through the code, never `cat` it.
- Never put a secret, a person's contact detail or a real figure in a test, a fixture, a report or a commit message.
- The sample ledger is generated data and is labelled "Sample data" wherever it is shown. Keep the label.

## Environments
- Local Postgres only, and only databases named `tdi_dev`, `tdi_dev_<your agent id>` or `tdi_test_*`. Never `treppan_finance`, never anything
  named `brain*`. Never a remote host.
- Do not start, stop or change the processes on ports 8010, 5180 and 5191 (the two source applications).
- Do not change anything under `/Users/palivelasrihari/FakhruddinAI` outside `treppan-data-intelligence/`. The Brain
  repository and `Decision-Intelligence/` are read-only references.

## Things that reach people or cost money
- No real email, WhatsApp message, invitation or webhook. Delivery ends at the outbox and devbrain's log.
- No billable model call: do not run `make evaluate-ai`, `scripts.smoke --ai`, or anything that calls a hosted model.
  Model-backed code is tested against stub transports. Do not re-run `scripts/dev_reset.sh` or `make context` without
  need: they call the embedding endpoint.
- No downloads from the internet beyond package installs from the lockfiles' registries.

## Security of the product
- Never weaken sign-in, permissions, scope or validation to make a test pass. Fix the test or the code.
- A route with no access declaration is a defect. A default identity with access is a defect.
- No figure in a title, URL, task, notification, log line or local storage.
- A model never writes a figure. It chooses and explains; code computes.

## Working together
- The scratchpad folder is shared by every agent. Keep your files in `<scratchpad>/<your agent id>/`, and never run a
  script there that you did not write.
- Write only inside the paths your definition owns. Shared files have named owners in `memory/project.md`.
- Do not run `git add`, `git commit`, `git stash`, `git checkout` or `git reset`. The orchestrator commits at each gate.
- Do not reformat files you did not change. Do not rename shared types; add to them.
- If another agent's unfinished work breaks a project-wide check, say so in your report and carry on with the checks
  scoped to your own paths. Do not fix their files.
