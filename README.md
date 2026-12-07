# Automated Invoice Intake

Automates extraction, deterministic verification, human-in-the-loop review, and registration of Japanese supplier invoices into the accounting system API.

## Quick Start (Single Command)

1. Export an LLM API key (any one of Gemini, OpenAI, or Anthropic):

```bash
export GEMINI_API_KEY="your-key"
# or OPENAI_API_KEY / ANTHROPIC_API_KEY
```

2. Run the full pipeline + Review UI with one command:

```bash
python3 run.py
```

This automatically:
- Starts `accounting_api.py` on `http://localhost:8080` (if not already running),
- Processes all files in `invoices/` (PDFs with text layers, scanned PDFs, and JPGs),
- Registers verified invoices via `POST /invoices`,
- Routes flagged invoices (math mismatches, unknown partners, handwritten edits) to the Review UI at `http://localhost:8000`.

### Useful Flags

- `python3 run.py --no-ui` — Run batch processing and print the summary table without starting the web UI.
- `python3 run.py --ui-only` — Open the Review UI on existing `data/results.json`.

## Running Tests

```bash
pytest -v
```
