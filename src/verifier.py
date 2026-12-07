"""Deterministic verification rules before calling the Accounting API."""

from __future__ import annotations

import math
from datetime import date

from src.models import (
    NormalizedInvoicePayload,
    RawExtractedInvoice,
    VerificationIssue,
)

TAX_RATES = {"T10": 0.10, "T08": 0.08}
MIN_CONFIDENCE = 0.85


def verify_invoice(
    raw: RawExtractedInvoice,
    payload: NormalizedInvoicePayload,
    prior_issues: list[VerificationIssue],
) -> list[VerificationIssue]:
    """Run deterministic arithmetic, date, and risk checks on a normalized invoice."""
    issues = list(prior_issues)

    # 1. Date ordering
    try:
        if date.fromisoformat(payload.due_date) < date.fromisoformat(payload.issue_date):
            issues.append(
                VerificationIssue(
                    code="DUE_DATE_BEFORE_ISSUE_DATE",
                    severity="error",
                    message=f"due_date ({payload.due_date}) precedes issue_date ({payload.issue_date}).",
                )
            )
    except ValueError:
        pass  # Already flagged by normalizer

    # 2. Line-level quantity * unit_price sanity check
    for idx, line in enumerate(payload.lines):
        if line.quantity is not None and line.unit_price is not None:
            expected_line = line.quantity * line.unit_price
            if expected_line != line.amount:
                issues.append(
                    VerificationIssue(
                        code="LINE_MATH_MISMATCH",
                        severity="warning",
                        message=(
                            f"Line {idx + 1} ('{line.description}'): "
                            f"{line.quantity} x {line.unit_price} = {expected_line}, "
                            f"but printed amount is {line.amount}."
                        ),
                    )
                )

    # 3. Subtotal == sum(lines)
    expected_subtotal = sum(item.amount for item in payload.lines)
    if payload.subtotal != expected_subtotal:
        issues.append(
            VerificationIssue(
                code="SUBTOTAL_MISMATCH",
                severity="error",
                message=(
                    f"Sum of line amounts ({expected_subtotal:,}) does not match "
                    f"printed subtotal ({payload.subtotal:,})."
                ),
                details={
                    "expected_subtotal": expected_subtotal,
                    "received_subtotal": payload.subtotal,
                },
            )
        )

    # 4. Per-tax-code floor rounding (mirrors accounting_api.py)
    subtotal_by_code: dict[str, int] = {}
    for item in payload.lines:
        subtotal_by_code[item.tax_code] = (
            subtotal_by_code.get(item.tax_code, 0) + item.amount
        )
    tax_by_code = {
        code: math.floor(sub * TAX_RATES[code])
        for code, sub in subtotal_by_code.items()
        if code in TAX_RATES
    }
    expected_tax = sum(tax_by_code.values())
    if payload.tax_amount != expected_tax:
        issues.append(
            VerificationIssue(
                code="TAX_MISMATCH",
                severity="error",
                message=(
                    f"Recalculated tax ({expected_tax:,}) does not match "
                    f"printed tax ({payload.tax_amount:,})."
                ),
                details={
                    "expected_tax": expected_tax,
                    "received_tax": payload.tax_amount,
                    "tax_by_code": tax_by_code,
                },
            )
        )

    # 5. Total == expected_subtotal + expected_tax
    expected_total = expected_subtotal + expected_tax
    if payload.total_amount != expected_total:
        issues.append(
            VerificationIssue(
                code="TOTAL_MISMATCH",
                severity="error",
                message=(
                    f"Recalculated total ({expected_total:,}) does not match "
                    f"printed total ({payload.total_amount:,})."
                ),
                details={
                    "expected_total": expected_total,
                    "received_total": payload.total_amount,
                },
            )
        )

    # 6. Handwritten annotation gate
    if raw.has_handwriting:
        issues.append(
            VerificationIssue(
                code="HANDWRITTEN_ANNOTATION",
                severity="error",
                message=(
                    f"Handwritten note/edit detected: "
                    f"{raw.handwriting_notes or 'requires human verification'}."
                ),
            )
        )

    # 7. Low-confidence gate
    if raw.confidence < MIN_CONFIDENCE:
        issues.append(
            VerificationIssue(
                code="LOW_CONFIDENCE",
                severity="error",
                message=f"Extraction confidence ({raw.confidence:.2f}) is below {MIN_CONFIDENCE:.2f}.",
            )
        )

    return issues


def has_blocking_issues(issues: list[VerificationIssue]) -> bool:
    return any(issue.severity == "error" for issue in issues)
