# Project memory

Facts every agent needs. Decisions and contracts are in `docs/ARCHITECTURE.md`; this page is the short index.

## What is being built
- The execution plan: six two-week sprints from 14 December 2026; one module per sprint (Databoards, Data Lens,
  Datarooms, Evidence Intelligence), each with a core and an extended scope; all four live on 19 February 2027.
- The feature list by module is `docs/data-intelligence-features.md` in the Brain repo. Both S1 and S2 items are in
  scope ("extended"). Items marked L (later) are not.

## The few rules that decide most questions
1. Fail closed. No token, no access. Unknown person, no access.
2. Code computes every figure; the model chooses and explains.
3. No figure leaves the engine's access rules: not in a task, notification, title, URL or log.
4. The app's TypeScript contracts are the product API. Changes are additive.
5. Every write: audited, versioned, idempotent; deletes are soft; records are never deleted.
6. A change is told to people only when two loads agree. Nobody gets more than five data items a day.

## Shared files and their owners
| File | Owner | Others |
|---|---|---|
| `engine/app/main.py`, `engine/app/config.py`, `engine/app/platform/**`, `engine/tests/conftest.py`, `engine/pyproject.toml` | `kernel` | Request changes in your report |
| `engine/migrations/versions/*` | The module named in each file | Fill only your own revision |
| `engine/context/registry.yaml` | `figures-access` (adds a domain per measure) | Read only |
| `web/package.json`, `web/vite.config.ts`, `web/src/app/**`, `web/src/shared/**` | `web-shell` | Request changes |
| `web/src/features/data/types.ts` | Everyone, additive only: add fields and types in your module's section; never rename or remove |
| `web/src/data/styles/data.css` | `web-shell` | Put module styles in `web/src/data/styles/<module>.css` |
| `docs/ARCHITECTURE.md`, `docs/PLAN.md`, `harness/**` | The orchestrator | Propose changes in your report |

## Names
Databoards, Data Lens, Datarooms, Evidence Intelligence. "Company" in Brain is "business" in the data. A "load" is one
dated copy of the source data. A "signal" is a lens finding. "Certified" is a KPI the finance team signed off.

## Local stack
Engine API 8020 · devbrain 8021 · web 5195 · Postgres 5432 (`tdi_dev`). See `docs/ARCHITECTURE.md` section 9.
