---
name: review-flagged-invoices
description: Triage and resolve invoices marked as needs_review, duplicate, or failed in output/results/results.json.
---

# Review Flagged Invoices Skill

Use this skill when inspecting `output/reports/summary.csv` or `output/results/results.json` after a batch run.

## Triage Rules
- `registered`: Successfully posted to `POST /invoices` with an `accounting_id`. No action needed.
- `duplicate` (`409 DUPLICATE_INVOICE`): Same `(partner_code, invoice_number)` was already registered. Confirm it is an intentional duplicate scan rather than a numbering collision.
- `needs_review`:
  - `PARTNER_NOT_FOUND`: Supplier is missing from `GET /partners` (register partner in master before retrying).
  - `HANDWRITTEN_ANNOTATION`: Human-written edit (e.g. bank account change) detected — verify against the original scan in `src/web_ui.py` (`python3 run.py --ui-only`).
  - `SUBTOTAL_MISMATCH` / `TAX_MISMATCH` / `TOTAL_MISMATCH`: Printed invoice math disagrees with line-item recalculation — contact supplier or adjust in Review UI if authorized.
- `failed`: Extraction error (check API key, quota, or file readability).
