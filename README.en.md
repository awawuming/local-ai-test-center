# Local AI Test Center

**本地 AI 测试小工具** · A local LLM API testing and visualization console built with Ollama and pytest

[简体中文](README.md) · [English](README.en.md)

A runnable, reproducible learning project for testing local AI APIs. It goes beyond HTTP 200 checks by covering response schemas, malformed data, network failures, and deterministic answer rules. A one-click dark web console provides live logs, structured results, and self-contained HTML reports.

> Project scope: an automation testing learning asset and portfolio project, not a model benchmark or a production-grade quality certification system.

![Local AI Test Center web console](docs/images/dashboard.png)

## Highlights

- **One-click web console**: launch the local server and open the browser with a Windows batch file.
- **Real model testing**: select an Ollama model, request timeout, and prompt scenarios.
- **Fast offline suite**: run unit tests and fault simulations without a model service.
- **Broad error coverage**: connection failures, timeouts, HTTP errors, invalid JSON, missing fields, and invalid field types.
- **Batch answer checks**: keyword, regular-expression, and JSON-object rules.
- **Structured results**: pass rate, elapsed time, per-test outcomes, and failure details.
- **Multiple report formats**: live web results, a self-contained HTML report, and JSON/Markdown summaries.
- **Local-first design**: listens only on `127.0.0.1`, with no telemetry or prompt/result uploads.
- **No frontend dependencies**: HTML, CSS, vanilla JavaScript, and a Python standard-library web server.

## Code Learning Map

[Open the interactive learning map](docs/learning-map.html) for a guided path through the architecture, execution flows, test landscape, module index, and suggested reading routes. The page is self-contained HTML and works offline.

## Technology Stack

| Layer | Technology |
|---|---|
| API client | Python, requests |
| Test automation | pytest, pytest-html, Mock |
| Web server | Python `ThreadingHTTPServer`, subprocess |
| Frontend | HTML5, CSS3, vanilla JavaScript |
| Local models | Ollama; default model: `deepseek-r1:8b` |
| Configuration and data | JSON |

## Requirements

- Windows 11; the command-line workflow can also run on other systems supported by Python and Ollama
- Python 3.10+
- Ollama, required only for real API tests
- Default model: `deepseek-r1:8b`

## Quick Start

### 1. Install dependencies

After cloning the repository, open PowerShell in the project root:

```powershell
cd local-ai-test-center
python -m pip install -r requirements.txt
```

### 2. Prepare a local model (optional)

Skip this step for offline tests. For real API tests, start Ollama and pull the model:

```powershell
ollama pull deepseek-r1:8b
```

You do not need to run `ollama serve` again if the Ollama service is already running.

### 3. Launch the console

Double-click this file in Windows Explorer:

```text
启动测试中心.bat
```

The filename means “Start Test Center.” The launcher checks and, if necessary, installs dependencies, starts the console, and opens:

```text
http://127.0.0.1:8765
```

Keep the terminal window open while using the console. Press `Ctrl+C` to stop the server. You can also start it manually:

```powershell
python -m app.web
```

### Optional: install as commands

The project can be installed into the current Python environment to provide the `latc` and `latc-doctor` commands:

```powershell
python -m pip install .
latc
latc-doctor
```

The installed package includes the web assets, default configuration, and prompt data. `latc` prefers a `config.json` in the current directory and otherwise uses the packaged default. Reports are written to `reports/` under the current directory. Set `LATC_CONFIG` to use a specific configuration file.

## Using the Web Console

| Test scope | Purpose | Ollama required |
|---|---|---|
| Full suite | Unit tests and real model tests | Yes |
| Fast offline | Client, configuration, edge cases, and fault handling | No |
| Real API | Only the selected model and prompt scenarios | Yes |
| Error handling | Simulated connection, timeout, and transport failures | No |
| Response validation | JSON schemas and field boundaries | No |

1. Select a test scope.
2. For real tests, select a model, timeout, and at least one prompt scenario.
3. Click **Start Test**（开始测试）.
4. Watch live pytest output in the execution monitor.
5. Filter passed, failed, and skipped tests in the results table.
6. Open the self-contained HTML report from the execution panel.

Only one test run is allowed at a time to prevent concurrent model requests from interfering with each other. While a run is active, click **取消测试** (Cancel Test) to terminate the local pytest process; a cancelled run does not produce a report and is not counted as a completed result. The current interface labels are Simplified Chinese; this document explains the complete workflow in English.

## Command-Line Usage

The web console and CLI run the same pytest suite and share the same assertions.

```powershell
# Check configuration, Ollama connectivity, and model availability
python -m app.doctor

# Offline tests; real API tests are reported as skipped
python -m pytest

# Run everything, including real model tests
python -m pytest --run-api

# Run only real API tests
python -m pytest --run-api -m api

# Run only error-handling tests
python -m pytest -m errors

# Run one named prompt scenario
python -m pytest --run-api --case-id addition

# Select multiple scenarios and override the model and timeout
python -m pytest --run-api --model deepseek-r1:8b --api-timeout 120 --case-id addition --case-id capital

# Run offline tests and generate JSON and Markdown reports
python -m pytest -p app.result_plugin --results-json=reports/test-results.json --results-md=reports/test-results.md

# Run real API tests and generate reports
python -m pytest --run-api -p app.result_plugin --results-json=reports/api-results.json --results-md=reports/api-results.md
```

Report paths:

- Default CLI report: `reports/report.html`
- Web test report: `reports/web-report.html`
- Structured web results: `reports/web-results.json`
- Web Markdown report: `reports/web-results.md`

JSON and Markdown reports are generated by `app.result_plugin`; load it from the command line with `-p app.result_plugin`. Reports include the start and completion times, Python and pytest versions, total/passed/failed/skipped counts, failed test names and error summaries, and the reliable test mode (offline or real API). Model names are never inferred or fabricated.

`python -m pytest` runs offline tests only and skips real API tests. Ollama is contacted only when `--run-api` is explicitly provided.

## Configuration

Edit `config.json` to change the service, model, timeout, or test-case file:

```json
{
  "base_url": "http://127.0.0.1:11434",
  "model": "deepseek-r1:8b",
  "timeout_seconds": 180,
  "test_cases_file": "app/data/test_cases.json"
}
```

Relative test-data paths are resolved from the configuration file's directory. The client sets `trust_env = False` to prevent system proxies from intercepting local requests. No API key or `.env` file is required.

## Prompt Scenarios and Answer Rules

Prompt scenarios live in `app/data/test_cases.json`. Each item has a unique `id`, a non-empty `prompt`, and at least one rule:

| Rule `type` | Additional field | Behavior |
|---|---|---|
| `contains_any` | `values` | At least one keyword must be present |
| `contains_all` | `values` | All required keywords must be present |
| `regex` | `pattern` | Checks the answer with `re.search` |
| `json_object` | `expected` | Requires a JSON object with the specified fields and values; extra fields are allowed |

Model output is non-deterministic, so the project avoids exact matching for free-form text. API contracts and answer quality are asserted separately to distinguish transport/schema failures from a model not following instructions.

## Project Structure

```text
local-ai-test-center/
├─ app/
│  ├─ static/              # HTML, CSS, and JavaScript console
│  ├─ data/test_cases.json # Reusable prompts and rules
│  ├─ config.json          # Packaged default configuration
│  ├─ cases.py             # Prompt-case loading and validation
│  ├─ client.py            # Ollama requests, response parsing, and logging
│  ├─ config.py            # JSON configuration and validation
│  ├─ doctor.py            # Standalone environment checks
│  ├─ errors.py            # Domain-specific exceptions
│  ├─ result_plugin.py     # pytest JSON/Markdown report plugin
│  ├─ validation.py        # Deterministic answer rules
│  └─ web.py               # Local web server and test process manager
├─ docs/
│  ├─ images/              # README screenshots
│  └─ learning-map.html    # Interactive code learning map
├─ reports/                # Generated locally; artifacts are gitignored
├─ tests/                  # Unit, fault-simulation, and real API tests
├─ config.json
├─ pyproject.toml          # Packaging, Ruff, mypy, and coverage configuration
├─ pytest.ini
├─ requirements.txt
├─ requirements-dev.txt    # Ruff, mypy, and pytest-cov
├─ LICENSE                 # MIT license
├─ CONTRIBUTING.md         # Contribution guide
├─ SECURITY.md             # Security boundaries and reporting
├─ 启动测试中心.bat        # Windows one-click launcher
├─ README.md               # Simplified Chinese documentation
└─ README.en.md            # English documentation
```

## Learning Topics

1. Manage connections with `requests.Session` and handle local proxy issues.
2. Reuse model responses with pytest fixtures to avoid duplicate requests.
3. Organize and filter tests with markers, parameterization, and `-k`.
4. Simulate failures deterministically with `Mock` instead of shutting down real services.
5. Validate JSON schemas, field types, and blank answers defensively.
6. Preserve actionable errors with custom exceptions and exception chaining.
7. Log model names, HTTP statuses, and elapsed time without recording full prompts or answers.
8. Start tests safely with `subprocess` argument arrays instead of shell command strings.
9. Build a lightweight local test console with the Python standard library and vanilla JavaScript.

## Continuous Integration

GitHub Actions runs the following jobs on pushes and pull requests:

- an offline test matrix across Python 3.10–3.14;
- Ruff linting, mypy type checking, and an 88% coverage gate;
- offline tests on Windows with Python 3.12.

Real Ollama API tests are not run in CI, so no model service or GPU hardware is required.

## Verified Locally

Verification environment: Windows 11, Python 3.14.4, and pytest 9.2.0.

- Offline regression: **112 passed, 9 skipped**; skipped tests are real API tests that were not explicitly enabled.
- Coverage: **90%** for the `app` package; the CI threshold is 88%.
- A web-initiated `addition` scenario against the real `deepseek-r1:8b` model: **3 passed, 0 failed**.
- Model, prompt, and timeout propagation, live status polling, and HTML report access were verified.
- Desktop and narrow-screen layouts were rendered and inspected.
- `langsmith` deprecation warnings in the test output do not affect this project's results.

## Troubleshooting and Limitations

- **Launcher exits immediately**: a Windows `cmd.exe` parsing issue with UTF-8 Chinese batch blocks was fixed. The launcher now uses ASCII content and pauses on failures.
- **Cannot connect to Ollama**: run `python -m app.doctor` and check the service and port.
- **Request timeout**: check whether the model is loading or the machine is resource-constrained before increasing the timeout.
- **HTTP 404**: configure only the service root in `base_url`; the client appends `/api/chat` automatically.
- **Answer-quality failure**: inspect the actual answer and failed rule; this does not necessarily indicate an API failure.
- **Meaning of results**: passing tests only demonstrate conformance to current assertions, not coverage of every model risk.
- **Execution time**: real test duration depends on model loading, hardware, and response length.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).

## Open with GitHub Desktop

Choose **File → Add local repository** and select this repository directory. After creating the initial commit, use **Publish repository** to publish it to your own GitHub account. Before publishing, review repository visibility and keep the copyright notice in `LICENSE`.
