.PHONY: up down logs test lint typecheck migrations-check check evaluate

RUN = docker compose run --rm --build web

up:
	docker compose up --build -d --wait

down:
	docker compose down

logs:
	docker compose logs -f web

test:
	$(RUN) sh -c "pytest -p no:cacheprovider --cov && coverage report --include='engine/*' --fail-under=95"

lint:
	$(RUN) ruff check .
	$(RUN) ruff format --check .

typecheck:
	$(RUN) mypy

migrations-check:
	$(RUN) python manage.py makemigrations --check --dry-run

check: lint typecheck migrations-check test

evaluate:
	$(RUN) python -m datagen.evaluate
