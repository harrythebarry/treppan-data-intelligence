.PHONY: setup sample up reset-dev api worker test logs down import context verify-data evaluate evaluate-ai frontend-dev frontend-test
API_PORT ?= 8000

setup:
	python3 scripts/setup_local.py
	uv sync --frozen
# Write the sample ledger (three loads) to data/input. Every figure in it is generated.
sample:
	uv run python -m app.cli sample
up:
	uv run python -m app.cli sample-if-missing
	docker compose up -d db
	docker compose run --rm --no-deps api python -m app.cli bootstrap
	docker compose up -d api worker frontend
# Without Docker: rebuild the local development database named in .env from nothing.
reset-dev:
	./scripts/dev_reset.sh
api:
	uv run uvicorn app.main:app --host 127.0.0.1 --port $(API_PORT)
worker:
	uv run python -m app.worker
test:
	uv run pytest -q -p no:cacheprovider
logs:
	docker compose logs --tail=100 api worker
down:
	docker compose down
import:
	uv run python -m app.cli import-data
context:
	uv run python -m app.cli embed-context

verify-data:
	uv run python -m scripts.verify_data
evaluate:
	uv run python -m scripts.evaluate
evaluate-ai:
	uv run python -m scripts.evaluate --ai

frontend-dev:
	cd frontend && SYNCRA_API_TARGET=http://127.0.0.1:$(API_PORT) npm run dev
frontend-test:
	cd frontend && npm test
