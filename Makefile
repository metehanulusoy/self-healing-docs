.PHONY: help install test lint typecheck check fmt index check-cli docker clean

help:
	@echo "install     pip install -e .[dev]"
	@echo "test        pytest with coverage"
	@echo "lint        ruff check"
	@echo "typecheck   mypy --strict"
	@echo "check       lint + typecheck + test"
	@echo "fmt         ruff format + ruff check --fix"
	@echo "index       healdocs index"
	@echo "check-cli   healdocs check"
	@echo "docker      build the action docker image locally"
	@echo "clean       caches + index"

install:
	python3 -m pip install -e ".[dev]"

test:
	pytest --cov

lint:
	ruff check src tests

typecheck:
	mypy src

check: lint typecheck test

fmt:
	ruff format src tests
	ruff check src tests --fix

index:
	healdocs index

check-cli:
	healdocs check

docker:
	docker build -t self-healing-docs:local .

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache .coverage coverage.xml htmlcov build dist *.egg-info
	rm -rf .healdocs/
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
