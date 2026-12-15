---
id: e2e
title: End-to-end and acceptance
wave: 4
model: opus
depends_on: [databoards, data-lens, datarooms, evidence, ask-mcp, admin-sources]
owns:
  - web/e2e/**
  - web/playwright.config.ts
  - web/src/**
  - web/package.json
  - web/package-lock.json
  - deploy/web/**
  - docs/acceptance/**
  - deploy/scripts/smoke.sh
budget:
  tool_calls: 350
  tokens: 800000
acceptance:
  - cd web && PATH=/opt/homebrew/bin:$PATH npx playwright test
  - bash deploy/scripts/smoke.sh
---

# Brief

Bring the whole local stack up from nothing and walk every acceptance point of the execution plan in a browser.
`docs/acceptance/` gets one script per milestone (M1 Databoards, M2 Data Lens, M3 Datarooms, M4 Evidence Intelligence),
each point as a step someone at Fakhruddin can follow, and a Playwright test that does the same.

The points are in `TDI_Plan_v1.0.docx` section 4 (in `/Users/palivelasrihari/FakhruddinAI/`; its text is summarised in
`docs/PLAN.md`). For each: run it, record pass or fail with what you saw, and fix what is a wiring defect in the web
app. A defect in an engine module goes in your report with the failing step. Points that need Fakhruddin's data or
people (figures matching the ERP's reports, first-user testing) are marked "needs real data" with what was checked on
the sample ledger instead.

Also: `deploy/scripts/smoke.sh` (stack up, signed in, one figure read, one write and its audit entry), the app at phone
width on every page, and both themes.

## Left over from earlier waves
- Your lines in `harness/memory/leftovers.md`.
