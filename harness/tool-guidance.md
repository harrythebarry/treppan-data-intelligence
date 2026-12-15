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
