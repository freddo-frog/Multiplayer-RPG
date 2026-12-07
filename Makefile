.PHONY: up down reset-db run test lint fmt migrate revision redis-flush

up:            ## start Postgres + Redis
	docker compose up -d --wait

down:
	docker compose down

reset-db:      ## wipe local volumes (dev + test DBs)
	docker compose down -v

run:
	uv run uvicorn app.main:app --reload

test:
	uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy app tests

fmt:
	uv run ruff check --fix .
	uv run ruff format .

migrate:
	uv run alembic upgrade head

revision:      ## make revision m="add characters"
	uv run alembic revision --autogenerate -m "$(m)"

redis-flush:
	docker compose exec redis redis-cli FLUSHALL
