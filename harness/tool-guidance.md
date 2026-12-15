# Tool guidance

Commands that work in this repository. Paths are relative to the repo root,
`/Users/palivelasrihari/FakhruddinAI/treppan-data-intelligence`.

## Shell
- Homebrew is not on the default PATH. Start commands with `PATH=/opt/homebrew/bin:$PATH`.
- Shell state does not persist between calls. Use absolute paths or `cd <dir> && ...` in one command.

## Engine (Python 3.12, uv)
```bash
cd engine && PATH=/opt/homebrew/bin:$PATH uv run pytest -q -p no:cacheprovider tests/<module>     # your module
cd engine && PATH=/opt/homebrew/bin:$PATH uv run pytest -q -p no:cacheprovider                     # everything (about 2 minutes)
cd engine && PATH=/opt/homebrew/bin:$PATH uv run ruff check app tests
cd engine && PATH=/opt/homebrew/bin:$PATH uv add <package>                                          # kernel only; others request it
```
- Each test session creates and drops its own database `tdi_test_<pid>`, so several agents can test at once.
- Tests blank the model and embedding keys. Keep it that way.
- The development database is `tdi_dev`. `./scripts/dev_reset.sh` rebuilds it (it calls the embedding endpoint: avoid).
- Run the API on 8020: `uv run uvicorn app.main:app --host 127.0.0.1 --port 8020`. Stop what you start.

## Web (Node 23, npm)
```bash
cd web && PATH=/opt/homebrew/bin:$PATH npx tsc --noEmit -p .
cd web && PATH=/opt/homebrew/bin:$PATH npx vitest run src/data/<module> src/features/data
cd web && PATH=/opt/homebrew/bin:$PATH npx oxlint src
cd web && PATH=/opt/homebrew/bin:$PATH npm run build
```
- npm warns about Node 23 not being in a package's engine list. It works; ignore the warning.
- The dev server is port 5195 and proxies `/brain` to devbrain on 8021.

## Reading the sources (read-only)
- Engine source: `/Users/palivelasrihari/FakhruddinAI/Decision-Intelligence` (already copied to `engine/`; its web app
  is in `frontend/`).
- The Data app: `/Users/palivelasrihari/FakhruddinAI/frontend/src/data` and `.../frontend/src/features/data`.
- Design notes in the Brain repo: `docs/data-intelligence-features.md`, `-design.md`, `-app-architecture.md`,
  `-integration-plan.md`; `docs-claude/frontend/data-intelligence.md`.
- Brain's API and conventions: `docs-api/API.md`, `docs-claude/backend/`, `CLAUDE.md`.

## Searching
Use `grep -rn` / `find` with a path, not the whole home folder. Never search inside `node_modules` or `.venv`.

## Looking at screens

The Chrome extension is not available to agents. Use `harness/scripts/look.mjs`: it signs in through devbrain, opens
pages in a headless Chrome, writes screenshots and prints console errors and failed requests. Then open the PNG with
the Read tool and look at it. A screen nobody has looked at is "not seen in a browser".

## Your own stack (wave 3 on)

Six agents work at once, so nobody uses `tdi_dev` or ports 8020, 8031 and 5195 directly. `harness/scripts/lane.py`
(run it with `engine/.venv/bin/python`) gives you a database copy, an engine, a devbrain and a web port of your own:
`create`, then `devbrain`, `engine`, `worker` and `web` each in the background; `ports` prints the numbers. Screens:
`BASE=http://localhost:<your web port> node harness/scripts/look.mjs <person> <folder> <paths>`.

- Run `create` again whenever your migration changes. It takes seconds and throws away what your copy held.
- Your lane has no model keys, on purpose. Screens that need a model must say it is unavailable.
- `uv run pytest` builds its own database from every migration in the tree. If it fails in another agent's migration,
  wait a few minutes and try again before reporting it. Keep your own migration valid at every save.
- A running engine does not pick up new code: restart yours. Stop everything and `drop` your copy before you report.
