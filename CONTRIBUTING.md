# Contributing

Thanks for taking a look at Local AI Test Center. This is a small local-first
project, so the contribution process is intentionally lightweight.

## Setup

```powershell
python -m pip install -r requirements-dev.txt
```

The project requires Python 3.10 or newer. `requirements-dev.txt` adds Ruff, mypy,
and pytest-cov to the runtime dependencies.

## Before opening a pull request

Run the same checks as CI:

```powershell
python -m ruff check app tests
python -m mypy
python -m pytest --cov=app --cov-fail-under=88
```

Real Ollama tests are opt-in and are not part of the CI suite:

```powershell
python -m pytest --run-api
```

Only run the real API suite when Ollama is running and the configured model is
installed. Do not add API keys, model output containing sensitive data, or
machine-specific configuration to the repository.

## Guidelines

- Keep the offline path deterministic and free of model calls.
- Add or update tests for behavior changes.
- Preserve the local-only design: the web console must listen on `127.0.0.1`.
- Do not expose prompt content, answers, or credentials in logs or reports.
- Use conventional commit messages.
- Keep changes focused; avoid unrelated refactors.

## Reporting problems

For security-sensitive issues, follow [SECURITY.md](SECURITY.md) instead of
opening a public issue with reproduction secrets.
