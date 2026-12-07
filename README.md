# Automated Invoice Intake

Automates extraction, deterministic verification, human-in-the-loop review, and registration of Japanese supplier invoices into the accounting system API.

## Quick Start (Single Command)

1. Copy `.env.example` to `.env` and set an LLM API key (`GEMINI_API_KEY`, `OPENAI_API_KEY`, or `ANTHROPIC_API_KEY`):

```bash
cp .env.example .env
```

2. Run the full pipeline + Review UI with one command:

```bash
python3 run.py
```

This automatically:
- Loads environment variables from `.env`,
- Starts `accounting_api.py` on `http://localhost:8080` (if not already running),
- Processes all files in `invoices/` (PDFs with text layers, scanned PDFs, and JPGs),
- Registers verified invoices via `POST /invoices`,
- Saves structured results to `output/results/results.json` and summary CSV to `output/reports/summary.csv`,
- Routes flagged invoices (math mismatches, unknown partners, handwritten edits) to the Review UI at `http://localhost:8000`.

### Useful Flags

- `python3 run.py --no-ui` — Run batch processing and print the summary table without starting the web UI.
- `python3 run.py --ui-only` — Open the Review UI on existing `output/results/results.json`.

## Project Structure

```text
├── accounting_api.py          # Accounting system API
├── invoices/                  # Input supplier invoices (PDF/JPG)
├── output/
│   ├── cache/                 # Rendered PDF page images
│   ├── results/               # Extracted & verified JSON results
│   └── reports/               # CSV batch summary reports
├── src/                       # Pipeline, normalizer, verifier, API client, web UI
├── tests/                     # Pytest suite
├── .env.example               # Environment variable template
└── run.py                     # Single-command entrypoint
```

## Running Tests

```bash
pytest -v
```
