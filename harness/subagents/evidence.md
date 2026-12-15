---
id: evidence
title: Evidence Intelligence
wave: 3
model: opus
depends_on: [figures-access]
owns:
  - engine/tests/access/routes/evidence*.py
  - engine/app/modules/evidence/**
  - engine/migrations/versions/*evidence*
  - engine/tests/evidence/**
  - web/src/features/data/http/evidence.ts
  - web/src/data/sheets/EvidenceSheet.tsx
  - web/src/features/data/access.ts
  - web/src/data/evidence/**
  - web/src/data/styles/evidence.css
budget:
  tool_calls: 450
  tokens: 1000000
acceptance:
  - cd engine && PATH=/opt/homebrew/bin:$PATH uv run pytest -q -p no:cacheprovider tests/evidence
  - cd web && PATH=/opt/homebrew/bin:$PATH npx vitest run src/data/evidence src/features/data
---

# Brief

Evidence Intelligence, core and extended. Contract: `evidence.repository.ts`, `evidence.gate.ts`, `types.ts` (Case,
Assertion, Artifact, EvidenceDescription, Playbook, tracked tasks), `http/evidence.ts`; behaviour in `mock/evidence.ts`,
`mock/evidenceTasks.ts` and their tests. Features: section 4 of `docs/data-intelligence-features.md` in the Brain repo.
The engine's claim checker is `app/claims.py` (plan by model, test by code, attribute causes by code, explain by
model): cases are built on it. Per decision D2 evidence descriptions and playbooks are stored in the engine.

## Deliver
**Core:** the Evidence panel's context around a figure (meetings, mail, WhatsApp, tasks about its project,
counterparty and period, searched through the Brain client as the viewer, listing nothing they could not open and
counting the rest); evidence descriptions on tasks from Data and from meetings (what to look for, where, by when, who
can confirm; drafted from the task's source); a case opens when a task is marked done or a claim is checked; verdicts
Supported, Not yet supported, Contradicted, Cannot be checked, with what was checked and artifacts for and against,
within the viewer's access; the To review list; reviewer decisions (accept, wait for the figure, ask for more evidence,
ask for a correction, ask who can confirm, reopen the task, accept anyway with a reason); re-run after new evidence;
withdraw your own undecided claim; tracked tasks (when raised, now, target, state); decided cases are records.

**Extended:** descriptions on every task, checked against documents, mail, WhatsApp and meetings (artifacts from Brain
are stored as references only); playbooks: create, edit, retire, restore, and a task keeps its copy; claims from
meeting statements (up to five per meeting about a tracked figure, verdicts keyed by the meeting and fetched as the
viewer, worded as a difference with dates and a tolerance, never in minutes or search copies); evidence packs as PDF
from a case, figure, decision or tracked task (the engine's PDF export path), cut to the reader's access.

## Acceptance, beyond the commands
- A task marked done opens a case with a verdict and what was checked; the reviewer decides it.
- A task from any source carries an evidence description; its case shows what was checked in documents and mail.
- An evidence pack opens as a PDF with the case's sources.
- The context around a figure lists nothing its viewer could not open.
- A verdict is decided by code. A test proves the model's text cannot change it.

## Shared pieces to use (built in the first half of wave 3)
- `harness/memory/tasks-api.md` (raise and read tasks), `harness/memory/boards-api.md` (boards and tiles), and the last
  section of `harness/memory/kernel-api.md`: background jobs, work on the clock, tiles of your own, and the route list.
- A task or a membership never opens a figure outside the rows the person's role covers (docs/ARCHITECTURE.md section 4).
- A validation error never repeats what was sent, and nothing that could be a secret goes in the audit.
- A pack is an export: closed items read "Outside your export access", and it names the businesses it covers
  (`app/reports.py`, `covers_text`). Prove one in the worker, which is a separate process.
- Your lines in `harness/memory/leftovers.md`.
