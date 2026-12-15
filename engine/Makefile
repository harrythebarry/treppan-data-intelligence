.PHONY: setup sample reset-dev api worker test import context verify-data evaluate evaluate-ai lint
# The engine's own targets, run on this machine with uv. The whole stack (database, object storage, devbrain, web)
# is started from the repository root: see ../Makefile and ../deploy/compose.yaml.
API_PORT ?= 8020

setup:
	python3 scripts/setup_local.py
	uv sync --frozen
# Write the sample ledger (three loads) to data/input. Every figure in it is generated.
sample:
	uv run python -m app.cli sample
# Rebuild the local development database named in .env from nothing. Refuses any name but tdi_dev*.
reset-dev:
	./scripts/dev_reset.sh
api:
	uv run uvicorn app.main:app --host 127.0.0.1 --port $(API_PORT)
worker:
	uv run python -m app.worker
test:
	uv run pytest -q -p no:cacheprovider
lint:
	uv run ruff check app tests
import:
	uv run python -m app.cli import-data
# Calls the embedding endpoint (paid). Not part of any default target.
context:
	uv run python -m app.cli embed-context
verify-data:
	uv run python -m scripts.verify_data
evaluate:
	uv run python -m scripts.evaluate
# Calls a hosted model (paid). Never run by an agent or by CI.
evaluate-ai:
	uv run python -m scripts.evaluate --ai
