---
id: admin-sources
title: Data admin and sources
wave: 3
model: sonnet
depends_on: [figures-access, finance-port]
owns:
  - engine/tests/access/routes/admin*.py
  - engine/app/modules/admin/**
  - engine/migrations/versions/*admin_sources*
  - engine/app/connectors.py
  - engine/tests/admin/**
  - engine/tests/connectors/**
  - web/src/data/admin/**
  - web/src/features/data/access.repository.ts
  - web/src/features/data/http/access.ts
  - web/src/features/data/mock/access.ts
  - web/src/data/styles/admin.css
  - docs/CONFIGURING_A_SOURCE.md
budget:
  tool_calls: 350
  tokens: 800000
acceptance:
  - cd engine && PATH=/opt/homebrew/bin:$PATH uv run pytest -q -p no:cacheprovider tests/admin tests/connectors
  - cd web && PATH=/opt/homebrew/bin:$PATH npx vitest run src/data/admin src/features/data
---

# Brief

The Data admin pages on the real API, and a connector portal safe to switch on. The access API itself is built by
`figures-access` (`app/modules/access/`); you build the screens on it and the admin routes it does not cover.

## Deliver
1. **Admin screens in real mode** (`web/src/data/admin/`): roles and access (the matrix, presets, add a role, a reason
   on every change), people and effective access, who can see a domain or a KPI, preview as a role.
2. **Recently deleted and retention** (`app/modules/admin/`): one list across modules (each module registers its
   deletable types with the kernel), restore within 30 days, a purge job after; records are never purged.
3. **Audit:** every request, answer, verdict, decision, override and access change, searchable and exportable.
4. **KPIs and definitions:** the catalogue with owner, domain and sign-off state; sign off a KPI (`certify`); explain a
   source change. A KPI that does not reconcile shows "under review", never certified.
5. **Sources and loads:** loads with dates and controls, activate a load, the refresh schedule (`sources`).
6. **Mappings:** Brain companies and projects to data businesses and project codes; a name match is only a suggestion
   until a person accepts it; anything unmapped is visible only at the group; every change audited.
7. **The connector portal, hardened** (`engine/app/connectors.py`, execution plan sprint 4): known hosts only (an
   allow-list in settings), pinned SSH host keys for SFTP, cleaned file names, one mounted folder, no arbitrary URL or
   TCP target, secrets never returned. In production only the file and SFTP load path is on unless a setting lists
   more. Tests for each refusal.
8. **`docs/CONFIGURING_A_SOURCE.md`:** the guide for registering a further source: the load contract, mapping datasets,
   control totals, the schedule, what to check before the first load is activated.

## Acceptance, beyond the commands
- Preview as a role shows exactly what that role sees.
- A connector pointed at a host that is not listed, or an SFTP host whose key does not match, is refused.
- Activating a load, signing off a KPI and changing a mapping each need their part and are audited.

## Carried over from wave 1
- `connectors.queue_due` still runs as the persona `data_admin`; in `brain` mode that persona has no access. Make it
  run as `system:schedule`.
- Production refuses to start without `CONNECTOR_ROOT` and `CONNECTOR_ALLOWED_HOSTS` / `CONNECTOR_HOST_KEYS`
  (`app/config.py`, `start_refusals`). Build the portal's checks on those settings rather than new ones.
- The baseline failure `test_integrations.py::test_secrets_are_encrypted_and_never_returned` is in your tests: make it
  independent of whether the local PostgreSQL asks for a password.

## Carried over from wave 2
- `AccessRepository` has no methods for presets, adding a role, or mappings; the API has the routes. You may add them to
  `web/src/features/data/access.repository.ts` and its mock and http files.
- Publishing a load writes no audit entry yet. Activating one must.
- Nobody has seen the connector form with live data, in either theme or at 390 px. Look at it.
