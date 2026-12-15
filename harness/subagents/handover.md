---
id: handover
title: Documentation and handover
wave: 4
model: sonnet
depends_on: [databoards, data-lens, datarooms, evidence, ask-mcp, admin-sources]
owns:
  - docs/API.md
  - docs/HANDOVER.md
  - docs/RUNBOOK.md
  - README.md
  - engine/README.md
  - web/README.md
  - brain-side/README.md
budget:
  tool_calls: 200
  tokens: 450000
acceptance:
  - PATH=/opt/homebrew/bin:$PATH python3 deploy/scripts/validate_manifests.py
---

# Brief

Make the repository something GYTWorkz's two engineers and Fakhruddin's administrators can pick up.

1. **`docs/API.md`:** every route of the product API and the engine API, generated from the route list where possible:
   path, what it needs, request, response, errors.
2. **`docs/HANDOVER.md`:** what is built and verified (with the check), what is built and not verified here, what is
   not built, and for each open item who owns it: the data workstream, the Brain wiring, the cluster, the model
   measurement, first-user testing. Use the reports in `harness/runs/`.
3. **`docs/RUNBOOK.md`:** check every command against the running local stack and correct it.
4. **READMEs:** root, `engine/`, `web/`, `brain-side/`: what it is, how to run it, how to test it.

Write for a reader who was not here. State what was run. Do not describe as working anything you did not see work.

## Left over from earlier waves
- Your lines in `harness/memory/leftovers.md`.
