# Convenience targets (equivalent to run.bat / run.sh).
# NOTE: make eats --flags, so it's `make cli`, not `make run --cli`.

.PHONY: help cli discord mock test proxy install

help:
	@echo "Targets:"
	@echo "  make cli      - chat in the terminal, proxy auto-starts"
	@echo "  make discord  - run the Discord bot"
	@echo "  make mock     - offline smoke test: no keys, no proxy, no CLI"
	@echo "  make test     - run the test suite"
	@echo "  make proxy    - run only the LiteLLM proxy"
	@echo "  make install  - install python deps"

cli:
	uv run python -m src.main --cli

discord:
	uv run python -m src.main --discord

mock:
	uv run python -m src.main --cli --kernel mock

test:
	uv run python -m pytest -q

proxy:
	uv run litellm --config config/models.yaml --host 127.0.0.1 --port 4000

install:
	uv sync
