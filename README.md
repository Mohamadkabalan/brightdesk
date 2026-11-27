# brightdesk

My working repository for the exercises in the book *From Python Developer to Applied AI Engineer*, which builds a "Brightdesk Support Copilot" step by step. This repo is at the Chapter 1 stage: a packaged Python CLI with typed, environment-driven configuration and a quality-check script. It does not call any LLM yet; the provider settings are configuration only.

> Built on the book's companion exercises. The project structure and much of the code follow the book; this repo is my own run through them.

## What it contains

- **`brightdesk` CLI** (`src/brightdesk/cli.py`), built with `argparse` and registered as a console script:
  - `brightdesk hello [--name NAME]` prints a greeting to confirm the install works.
  - `brightdesk info [--json]` prints the active configuration with secrets masked (API keys show only the last 4 characters; passwords inside `DATABASE_URL` are replaced with `****`).
  - `brightdesk --version`
- **Typed settings** (`src/brightdesk/config.py`), a `pydantic-settings` model read from environment variables or a local `.env`: LLM provider (`anthropic`, `openai`, `local`, `fake`), model names, timeout/retry limits, embedding backend, database URL and log level. Invalid values exit with code 2 and a readable error.
- **`scripts/check.py`** runs `ruff format --check`, `ruff check` and `pytest` in order and stops at the first failure (Exercise 1.5).
- **Tests**: `tests/test_cli.py` checks that `info` never prints a raw API key.

## Stack

Python 3.13, uv, pydantic / pydantic-settings, Ruff, pytest.

## Getting started

```bash
uv sync
cp .env.example .env              # optional; fill in values as needed
uv run brightdesk hello --name you
uv run brightdesk info
uv run python scripts/check.py    # format check, lint, tests
```

## Project structure

```
src/brightdesk/   package: CLI and settings
scripts/check.py  one-command quality gate
tests/            pytest tests
scratch/          small lint-fix exercise (not part of the package)
.env.example      every supported setting, no secrets
```
