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

## Edge Cases Handled

| Edge Case | Handling |
|---|---|
| Multi-page & image-only PDFs | All PDF pages rendered to PNG via PyMuPDF for a unified vision path |
| Japanese era dates (`令和8年`) | Normalized deterministically to `YYYY-MM-DD` and checked (`due_date >= issue_date`) |
| Negative discount lines (`△ 30,000`) | Parsed as negative integer JPY (`-30000`) |
| Mixed tax rates (`8%` & `10%`) | Grouped per tax code (`T08` / `T10`) with `math.floor(subtotal * rate)` |
| Missing line `unit` | Defaulted to `式` with a non-blocking warning |
| Supplier aliases & `T...` reg numbers | Matched via `registration_no` first, then `name` / `aliases` |
| Arithmetic errors / unknown partners / handwriting | Blocked before API submission and routed to `needs_review` in the Review UI |
| Duplicate invoices | `409 DUPLICATE_INVOICE` recorded as `duplicate` without failing the batch |

## Project Structure

```text
├── .github/workflows/ci.yml   # GitHub Actions CI (compileall + pytest)
├── accounting_api.py          # Accounting system API
├── invoices/                  # Input supplier invoices (PDF/JPG)
├── output/
│   ├── cache/                 # Rendered PDF page images
│   ├── results/               # Extracted & verified JSON results
│   └── reports/               # CSV batch summary reports
├── src/                       # Pipeline, normalizer, verifier, API client, web UI
├── tests/                     # Pytest unit & integration suite
├── .env.example               # Environment variable template
├── CLAUDE.md                  # Agent & project instructions
└── run.py                     # Single-command entrypoint
```

## Running Tests & QA

```bash
python3 -m compileall -q accounting_api.py run.py src tests
pytest -v
```
