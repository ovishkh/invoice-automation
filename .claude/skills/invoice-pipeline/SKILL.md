---
name: invoice-pipeline
description: Run, debug, and extend the Japanese invoice intake pipeline (extraction, normalization, deterministic verification, and accounting API registration).
---

# Invoice Pipeline Skill

Use this skill when running the batch pipeline, adding normalization/verification rules, or debugging extraction or API registration failures.

## Workflow
1. Ensure `.env` exists (copied from `.env.example`) with a valid `GEMINI_API_KEY`, `OPENAI_API_KEY`, or `ANTHROPIC_API_KEY`.
2. Run `python3 run.py --no-ui` to process `invoices/` and inspect `output/reports/summary.csv` and `output/results/results.json`.
3. Never modify `accounting_api.py`. All API constraints must be enforced in `src/normalizer.py` and `src/verifier.py`:
   - Dates: `YYYY-MM-DD`, `due_date >= issue_date`
   - Amounts: integer JPY (no decimals); `△` / `▲` treated as negative
   - Tax: `T10` (10%) / `T08` (8%), `math.floor(subtotal_for_code * rate)` per tax code
   - `lines[*].unit`: non-empty string required
4. After any code change, run `pytest -v` and verify all tests pass.
