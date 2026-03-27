# Credit Card Transaction Review Agent

This project is a lightweight, policy-grounded transaction review agent for the Orion take-home assignment.

It reviews one case at a time and returns one of three decisions:
- `APPROVE`
- `DENY`
- `ESCALATE`

The system retrieves relevant policies first, asks an LLM to interpret the case against those retrieved policies, and then uses Python guardrails to validate schema, citations, precedence, and safe fallback behavior.

## Tech stack
- Python 3.11
- OpenRouter for the LLM API
- Pydantic for schema validation
- `xiaomi/mimo-v2-pro` as the default model in this repo

Note:
- You will need an OpenRouter API key to run the live model path.
- I built and tested this repo using `xiaomi/mimo-v2-pro`.
- Model pricing and availability can change on OpenRouter, so check the current model page before relying on promotional or free access.

## Clone and install
1. Clone the repo and move into it.
2. Create a virtual environment.
3. Install dependencies.

```powershell
git clone <your-repo-url>
cd mogo
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Configure environment
Copy `.env.example` to `.env` and set your OpenRouter key.

```powershell
Copy-Item .env.example .env
```

Then edit `.env`:

```env
OPENROUTER_API_KEY=your_openrouter_api_key
OPENROUTER_MODEL=xiaomi/mimo-v2-pro
```

You can create an OpenRouter key here:
- [OpenRouter Keys](https://openrouter.ai/settings/keys)

## Project files
- `policies.md`: source-of-truth policy file
- `cases.json`: curated evaluation dataset
- `agent.py`: root CLI entrypoint for running the agent on one case
- `evaluate.py`: root CLI entrypoint for running the full dataset
- `src/`: core implementation
- `tests/`: offline robustness and contract tests

## Run the tests
Run the offline test suite:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

## Run the full evaluation
This runs all cases in `cases.json`:

```powershell
.\.venv\Scripts\python.exe evaluate.py
```

If you want per-case tracing:

```powershell
.\.venv\Scripts\python.exe evaluate.py --trace
```

## Run one custom case
Pass a JSON file containing one case object:

```powershell
.\.venv\Scripts\python.exe agent.py --case-file path\to\case.json
```

With tracing:

```powershell
.\.venv\Scripts\python.exe agent.py --case-file path\to\case.json --trace
```

## Expected behavior
- The agent retrieves relevant policies before decisioning.
- The LLM only interprets the retrieved policy set and case facts.
- Python normalizes minor schema quirks in model output.
- Python validates the final result strictly.
- If the model output is invalid twice, the system fails safe to `ESCALATE`.

## Notes for reviewers
- The main user-facing entrypoint for the full run is `evaluate.py`.
- The main single-case entrypoint is `agent.py`.
- The repo includes stress tests for malformed model outputs, retries, normalization, and safe fallback behavior.
