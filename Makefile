.PHONY: help install test unit integration coverage lint demo smoke serve worker bench clean

help:
	@echo "make install       install package + dev dependencies (editable)"
	@echo "make test          run the full test suite (unit + integration)"
	@echo "make unit          unit tests only"
	@echo "make integration   integration tests only"
	@echo "make coverage      full suite with coverage report"
	@echo "make lint          ruff check (style + correctness)"
	@echo "make demo          end-to-end demo with simulated drift (throwaway DB)"
	@echo "make smoke         live smoke: real server + worker processes"
	@echo "make serve         run the API server (DW_* env vars apply)"
	@echo "make worker        run the job worker"

install:
	pip install -e ".[dev]"

test:
	python -m pytest tests

unit:
	python -m pytest tests/unit

integration:
	python -m pytest tests/integration

coverage:
	python -m pytest tests --cov=driftwatch --cov-report=term-missing

lint:
	ruff check driftwatch tests

demo:
	python -m driftwatch demo

smoke:
	bash scripts/smoke.sh

serve:
	python -m driftwatch serve

worker:
	python -m driftwatch worker
