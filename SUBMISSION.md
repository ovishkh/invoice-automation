# Submission

- Name: [YOUR NAME]
- Submission date (YYYY-MM-DD): [YYYY-MM-DD]
- Hours actually spent: ~6 hours
- Repository / how to run it: `https://github.com/ovishkh/invoice-automation` — `cp .env.example .env` (set `GEMINI_API_KEY`), then run `python3 run.py`

## 1. Understanding the request

**What the client described:** Accounting staff manually enter diverse supplier invoices (PDFs, office copier scans, and documents with handwritten notes) into the accounting system every month, causing month-end overtime and a near-duplicate payment from a typo.

**What I set out to solve:** Build a **verified, duplicate-safe invoice intake pipeline with human-in-the-loop review** rather than blind end-to-end automation. Specifically:
1. Extract structured fields uniformly across text PDFs, image-only PDFs, multi-page PDFs, and JPG scans.
2. Never trust raw LLM output or printed invoice totals at face value—enforce deterministic arithmetic, tax-rounding, date, and partner-master checks before calling `POST /invoices`.
3. Route anomalies (handwritten edits, unknown suppliers, math mismatches) to a side-by-side Review UI instead of auto-registering them, while handling duplicates idempotently.

## 2. What you would have asked the client

| What you wanted to ask | The assumption you made | Why |
|---|---|---|
| When a handwritten note changes bank transfer details (as in `invoice_08.jpg`), should we block registration or only warn? | Block auto-registration and route to `needs_review` (`HANDWRITTEN_ANNOTATION`). | Bank account changes on invoices are a classic payment-fraud / BEC risk and cannot be updated via the current API anyway; staff must verify them manually. |
| When an invoice line omits `unit` (e.g., `invoice_01.pdf` line 3), what default unit is acceptable? | Default blank `unit` to `"式"` (lump sum) and attach a non-blocking `MISSING_UNIT_DEFAULTED` warning. | `accounting_api.py` rejects empty `unit` with `422 VALIDATION_ERROR`, and `"式"` is the standard Japanese invoice unit for unquantified fees. |
| When a printed invoice has a 1 JPY rounding/math discrepancy (`invoice_09.pdf`: `147,497` vs `147,496`), should we auto-adjust or hold? | Hold in `needs_review` (`TOTAL_MISMATCH`) before calling the API. | Silently altering a supplier's billed total without accounting approval creates reconciliation discrepancies; the API also rejects it with `422 AMOUNT_MISMATCH`. |
| How should suppliers not in `GET /partners` (`invoice_10.jpg`) be handled? | Hold in `needs_review` (`PARTNER_NOT_FOUND`) rather than auto-creating partners. | The API has no `POST /partners` endpoint, and vendor master creation requires accounting/procurement approval. |
| Are duplicate invoice numbers across different months possible? | Rely on the API's `(partner_code, invoice_number)` uniqueness and treat `409 DUPLICATE_INVOICE` as a non-fatal `duplicate` status. | Mirrors the accounting system's built-in duplicate guard without crashing the batch. |

## 3. Scoping decisions

**What you built**
- Unified PDF-to-PNG rendering (`src/pdf_utils.py`) supporting multi-page and image-only PDFs.
- Provider-agnostic multimodal LLM extractor (`src/extractor.py`) supporting Gemini, OpenAI, or Anthropic.
- Deterministic normalizer & verifier (`src/normalizer.py`, `src/verifier.py`) handling Japanese era dates (`令和8年`), `△` negative discounts, partner matching (`registration_no` → `name`/`aliases`), per-tax-code floor rounding, and handwriting/confidence gates.
- Accounting API integration (`src/api_client.py`, `src/pipeline.py`) with single-command startup (`run.py`) and CSV/JSON reporting (`output/`).
- Lightweight FastAPI Human Review UI (`src/web_ui.py`) for side-by-side image inspection, JSON editing, and manual approval.
- Pytest unit/integration suite (`tests/test_pipeline.py`) + GitHub Actions CI (`.github/workflows/ci.yml`).

**What you left out, and why**
- **Automated email / folder-watcher ingestion:** Out of scope for an 8-hour prototype; batch folder input (`invoices/`) validates the core intake problem first.
- **Persistent database & user authentication for the Review UI:** Replaced with `output/results/results.json` to keep local setup zero-dependency and single-command.
- **Automated vendor-master onboarding:** The mock API does not expose partner creation, and new suppliers require human approval in production.

## 4. Design and technology choices

```
invoices/* (PDF / JPG)
  └─▶ pdf_utils.py (PyMuPDF: render all pages to PNG)
        └─▶ extractor.py (Gemini 2.5 Flash multimodal -> strict JSON)
              └─▶ normalizer.py (era dates, △ negatives, unit default, partner match)
                    └─▶ verifier.py (line sum, floor tax per code, total, handwriting gate)
                          ├─[pass]──▶ POST /invoices ─▶ registered / duplicate (409)
                          └─[fail]──▶ needs_review ──▶ web_ui.py (Human Review & Approve)
```

- **Image-first multimodal LLM (`gemini-2.5-flash`) over text-only PDF parsing + Tesseract OCR:** Chosen because `invoice_09.pdf` has no text layer and `invoice_08.jpg` contains handwritten red-ink edits. A single vision path avoids maintaining separate OCR and PDF-layout parsers. Decided against local VLMs (slower setup, lower Japanese accuracy) and paid enterprise OCR suites (overkill for 1,000 invoices/month).
- **Deterministic Python verification (`normalizer.py` + `verifier.py`) over LLM self-checking:** LLMs are good at reading layouts but unreliable at exact integer arithmetic and calendar rules. Separating transcription from calculation guarantees zero `AMOUNT_MISMATCH` surprises.
- **FastAPI + single-file HTML Review UI over Streamlit:** Faster startup, shares the Python runtime cleanly, and keeps the API + UI lightweight.

## 5. How you used AI, and how you checked it

**What you delegated to AI**
- Multimodal extraction (`gemini-2.5-flash`) of supplier metadata, dates, line items, tax rates, totals, and handwritten annotation flags from page images.
- Coding assistance for boilerplate scaffolding, test cases, and the Review UI HTML/JS.

**How you verified the output**
- Deterministic Python checks in `src/normalizer.py` and `src/verifier.py`: partner-master lookup, ISO date validation (`due_date >= issue_date`), `sum(lines) == subtotal`, `math.floor(subtotal_by_code * rate) == tax_amount`, and `subtotal + tax_amount == total_amount`.
- Automated pytest suite (`tests/test_pipeline.py`) running against a live `accounting_api.py` instance.

**A case where the AI got it wrong**
- On `invoice_04.jpg`, the model flagged the standard office receipt stamp (`受領 1/20 経理`) as `has_handwriting = true` (`HANDWRITTEN_ANNOTATION`), routing a clean invoice to `needs_review`. Keeping that conservative gate is safe in production (staff can approve it in one click in the Review UI), and the prompt can be tuned to distinguish receipt stamps from edits to financial/bank fields.

## 6. Integrating with the accounting system

Observed results from running `python3 run.py --no-ui` against all 12 sample invoices:

| Invoice | Result | How you handled it |
|---|---|---|
| `invoice_01.pdf` | `registered` (`ACC-0001`) | Matched `P-1001` via `T1010001000101`; defaulted missing `unit` on shipping line to `"式"` |
| `invoice_02.pdf` | `registered` (`ACC-0002`) | Rendered both PDF pages and combined all 26 lines before verification and `POST /invoices` |
| `invoice_03.pdf` | `registered` (`ACC-0003`) | Grouped `8%` (`T08`) and `10%` (`T10`) lines separately with per-code floor tax rounding |
| `invoice_04.jpg` | `needs_review` | Flagged `HANDWRITTEN_ANNOTATION` on `受領 1/20 経理` receipt stamp; ready for 1-click approval in Review UI |
| `invoice_05.jpg` | `registered` (`ACC-0004`) | Matched `P-1005` and registered cleanly |
| `invoice_06.jpg` | `registered` (`ACC-0005`) | Matched alias `ヤマダ製作所` to `P-1001` via `registration_no` / `aliases` |
| `invoice_07.jpg` | `duplicate` | Caught `409 DUPLICATE_INVOICE` for `(P-1001, YM-2026-0107)` without failing the batch |
| `invoice_08.jpg` | `needs_review` | Caught red handwritten bank-account change (`1234567` → `5 に変更`) and held for human review |
| `invoice_09.pdf` | `needs_review` | Image-only PDF rendered to PNG; caught 1 JPY printed math error (`147,497` vs `147,496`) before API call |
| `invoice_10.jpg` | `needs_review` | Caught `PARTNER_NOT_FOUND` for `新星ロジスティクス株式会社` (`T9090009000909`) before API call |
| `invoice_11.jpg` | `registered` (`ACC-0006`) | Normalized Japanese era dates (`令和8年2月5日` → `2026-02-05`) and defaulted missing `unit` |
| `invoice_12.jpg` | `registered` (`ACC-0007`) | Parsed `△ 30,000` discount line as `-30000` and registered cleanly |

## 7. Cost, limits, and risk in production

- **Cost per invoice:** ~\$0.0005–\$0.0015 per invoice using `gemini-2.5-flash` (~1,500–2,500 input tokens including 1–2 page images at 180 DPI + ~500 output tokens), plus negligible local compute.
- **Monthly cost at 1,000 invoices per month:** ~\$0.50–\$1.50/month in LLM API fees (well under \$5/month even with retries and multi-page invoices).
- **Processing time per invoice:** ~3 seconds average (12 invoices completed in 37 seconds sequentially).
- **Where this breaks first:**
  1. Sequential processing (`for f in files`) hits throughput limits if hundreds of invoices arrive simultaneously at month-end close; needs bounded concurrency (`asyncio` / worker queue) and rate-limit backoff.
  2. Very long multi-page invoices (10+ pages) increase image token cost and risk context/truncation issues.
  3. Local JSON state (`output/results/results.json`) is not safe for concurrent multi-user Review UI edits; needs SQLite/Postgres in production.
- **How you would find out if something was registered incorrectly:**
  1. Persist an immutable audit log linking `accounting_id`, original file hash, raw LLM JSON, normalized payload, and reviewer ID.
  2. Reconcile `GET /invoices` totals against bank payment runs and flag any manual overrides (`HANDWRITTEN_ANNOTATION`, `MISSING_UNIT_DEFAULTED`) for monthly spot-check sampling.

## 8. What you would do with another 8 hours

1. **Automated ingestion & durable state (SQLite/Postgres + email/S3 watch):** Replace `results.json` with a relational store and add idempotent file-hash deduplication so re-dropped files aren't re-billed to the LLM.
2. **Async batch worker + retry/backoff:** Process invoices concurrently with exponential backoff for LLM `429`/`5xx` errors and structured logging/metrics.
3. **Golden-dataset evals & prompt tuning:** Build a labeled regression suite of 30+ real invoices (distinguishing harmless receipt stamps like `受領` from actual financial/bank edits) to measure field-level accuracy across model updates.
