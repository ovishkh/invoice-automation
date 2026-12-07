# Invoice Automation — Project Guide

## Overview
Automated Japanese invoice intake pipeline: renders PDF/image invoices, extracts structured fields via a multimodal LLM, runs deterministic normalization and verification, registers valid invoices to `accounting_api.py`, and routes flagged invoices to a FastAPI Review UI.

## Key Commands
- **Run full pipeline + Review UI:** `python3 run.py`
- **Run batch only (no UI):** `python3 run.py --no-ui`
- **Launch Review UI on existing results:** `python3 run.py --ui-only`
- **Run tests:** `pytest -v`

## Architecture & Rules
- `accounting_api.py` is the fixed target accounting system — **never modify its behavior**.
- `src/pdf_utils.py`: Renders all PDF pages (including scanned-image PDFs and multi-page PDFs) to PNGs in `output/cache/`.
- `src/extractor.py`: Multimodal LLM extraction (`GEMINI_API_KEY`, `OPENAI_API_KEY`, or `ANTHROPIC_API_KEY` loaded from `.env`).
- `src/normalizer.py`: Deterministic parsing of Japanese era dates (`令和8年` → `YYYY-MM-DD`), `△`/`▲` negative amounts, missing `unit` fallback (`式`), and partner matching (`registration_no` → `name`/`aliases`).
- `src/verifier.py`: Pre-API verification (date ordering, line math, per-tax-code `math.floor` tax check, handwritten annotation gate, confidence gate).
- `src/web_ui.py`: Human-in-the-loop review UI at `http://localhost:8000` backed by `output/results/results.json`.
- Never commit `.env`, `TAKE_HOME.md`, or generated files under `output/`.
