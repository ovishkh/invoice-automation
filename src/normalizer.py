"""Deterministic normalization from raw LLM output to Accounting API schema."""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from typing import Any, Optional

from src.models import (
    NormalizedInvoicePayload,
    NormalizedLineItem,
    RawExtractedInvoice,
    VerificationIssue,
)

ERA_START_YEAR = {
    "令和": 2018,  # 令和1年 = 2019 -> 2018 + 1
    "R": 2018,
    "平成": 1988,  # 平成1年 = 1989 -> 1988 + 1
    "H": 1988,
}

CORP_PREFIXES = ("株式会社", "有限会社", "合同会社", "(株)", "（株）", "(有)", "（有）")


def _nfkc(text: str) -> str:
    return unicodedata.normalize("NFKC", text).strip()


def parse_jpy_int(value: Any) -> Optional[int]:
    """Parse an integer JPY amount, handling commas, yen signs, and △/▲ negatives."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(round(value))

    s = _nfkc(str(value))
    if not s:
        return None

    negative = False
    if s.startswith(("△", "▲", "-", "−")):
        negative = True
        s = s[1:].strip()

    s = s.replace("¥", "").replace("\\", "").replace("円", "").replace(",", "").strip()
    if not re.fullmatch(r"\d+", s):
        return None

    num = int(s)
    return -num if negative else num


def parse_japanese_date(raw_date: str) -> Optional[str]:
    """Convert Western or Japanese era date strings into YYYY-MM-DD."""
    s = _nfkc(raw_date)
    if not s:
        return None

    # ISO-like: 2026-01-07 or 2026/1/7
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            return None

    # Japanese Western: 2026年1月7日
    m = re.fullmatch(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日?", s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            return None

    # Japanese Era: 令和8年2月5日 / 令和元年5月1日 / R8.2.5
    m = re.fullmatch(
        r"(令和|平成|R|H)\s*(元|\d{1,2})\s*[年./-]\s*(\d{1,2})\s*[月./-]\s*(\d{1,2})\s*日?",
        s,
    )
    if m:
        era, era_yr_str, mo, d = m.group(1), m.group(2), int(m.group(3)), int(m.group(4))
        era_yr = 1 if era_yr_str == "元" else int(era_yr_str)
        y = ERA_START_YEAR[era] + era_yr
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            return None

    return None


def normalize_tax_code(raw_rate: Any) -> tuple[Optional[str], bool]:
    """Map raw tax rate / code to ('T10' | 'T08', was_inferred)."""
    if raw_rate is None or str(raw_rate).strip() == "":
        return "T10", True

    s = _nfkc(str(raw_rate)).upper().replace("%", "").strip()
    if s in {"T10", "10", "0.1", "0.10"}:
        return "T10", False
    if s in {"T08", "8", "0.08"}:
        return "T08", False
    return None, False


def _clean_company_name(name: str) -> str:
    s = _nfkc(name)
    for prefix in CORP_PREFIXES:
        s = s.replace(prefix, "")
    return re.sub(r"\s+", "", s).lower()


def match_partner(
    supplier_name: str,
    registration_no: Optional[str],
    partners: list[dict[str, Any]],
) -> tuple[Optional[str], str]:
    """Match extracted supplier against partner master.

    Priority:
      1. Exact Qualified Invoice System registration_no (e.g. T1010001000101)
      2. Exact NFKC match on name or aliases
      3. Normalized match (ignoring corporate prefixes and spaces)
    """
    if registration_no:
        reg = re.sub(r"\s+", "", _nfkc(registration_no)).upper()
        for p in partners:
            p_reg = (p.get("registration_no") or "").upper()
            if p_reg and p_reg == reg:
                return p["partner_code"], "registration_no"

    norm_name = _nfkc(supplier_name)
    if norm_name:
        for p in partners:
            candidates = [p["name"], *p.get("aliases", [])]
            if any(_nfkc(c) == norm_name for c in candidates):
                return p["partner_code"], "exact_name_or_alias"

        cleaned = _clean_company_name(norm_name)
        if cleaned:
            for p in partners:
                candidates = [p["name"], *p.get("aliases", [])]
                if any(_clean_company_name(c) == cleaned for c in candidates):
                    return p["partner_code"], "normalized_name"

    return None, "unmatched"


def normalize_invoice(
    raw: RawExtractedInvoice,
    partners: list[dict[str, Any]],
    default_unit: str = "式",
) -> tuple[Optional[NormalizedInvoicePayload], list[VerificationIssue]]:
    """Normalize raw LLM extraction into an Accounting API payload + issues."""
    issues: list[VerificationIssue] = []

    partner_code, match_method = match_partner(
        raw.supplier_name, raw.registration_no, partners
    )
    if not partner_code:
        issues.append(
            VerificationIssue(
                code="PARTNER_NOT_FOUND",
                severity="error",
                message=f"Supplier '{raw.supplier_name}' (reg: {raw.registration_no}) not in partner master.",
                details={
                    "supplier_name": raw.supplier_name,
                    "registration_no": raw.registration_no,
                },
            )
        )

    issue_date = parse_japanese_date(raw.issue_date_raw)
    if not issue_date:
        issues.append(
            VerificationIssue(
                code="INVALID_ISSUE_DATE",
                severity="error",
                message=f"Could not parse issue_date '{raw.issue_date_raw}'.",
            )
        )

    due_date = parse_japanese_date(raw.due_date_raw)
    if not due_date:
        issues.append(
            VerificationIssue(
                code="INVALID_DUE_DATE",
                severity="error",
                message=f"Could not parse due_date '{raw.due_date_raw}'.",
            )
        )

    if not raw.invoice_number.strip():
        issues.append(
            VerificationIssue(
                code="MISSING_INVOICE_NUMBER",
                severity="error",
                message="Invoice number is empty.",
            )
        )

    norm_lines: list[NormalizedLineItem] = []
    inferred_tax_count = 0
    defaulted_unit_count = 0

    for idx, line in enumerate(raw.lines):
        amount = parse_jpy_int(line.amount)
        if amount is None:
            issues.append(
                VerificationIssue(
                    code="INVALID_LINE_AMOUNT",
                    severity="error",
                    message=f"Line {idx + 1} ('{line.description}') has non-integer amount '{line.amount}'.",
                )
            )
            continue

        qty = parse_jpy_int(line.quantity) if line.quantity is not None else None
        unit_price = (
            parse_jpy_int(line.unit_price) if line.unit_price is not None else None
        )

        unit = _nfkc(line.unit or "")
        if not unit:
            unit = default_unit
            defaulted_unit_count += 1

        tax_code, was_inferred = normalize_tax_code(line.tax_rate)
        if tax_code is None:
            issues.append(
                VerificationIssue(
                    code="UNKNOWN_TAX_CODE",
                    severity="error",
                    message=f"Line {idx + 1} has unsupported tax rate '{line.tax_rate}'.",
                )
            )
            tax_code = "T10"
        elif was_inferred:
            inferred_tax_count += 1

        norm_lines.append(
            NormalizedLineItem(
                description=_nfkc(line.description) or f"Item {idx + 1}",
                quantity=qty,
                unit=unit,
                unit_price=unit_price,
                amount=amount,
                tax_code=tax_code,
            )
        )

    if defaulted_unit_count:
        issues.append(
            VerificationIssue(
                code="MISSING_UNIT_DEFAULTED",
                severity="warning",
                message=f"Defaulted missing unit to '{default_unit}' on {defaulted_unit_count} line(s).",
            )
        )

    if not norm_lines:
        issues.append(
            VerificationIssue(
                code="NO_LINES",
                severity="error",
                message="Invoice has no valid line items.",
            )
        )

    subtotal = parse_jpy_int(raw.subtotal)
    tax_amount = parse_jpy_int(raw.tax_amount)
    total_amount = parse_jpy_int(raw.total_amount)

    if subtotal is None or tax_amount is None or total_amount is None:
        issues.append(
            VerificationIssue(
                code="INVALID_TOTALS",
                severity="error",
                message="Subtotal, tax_amount, or total_amount could not be parsed as integer JPY.",
            )
        )
        return None, issues

    payload = NormalizedInvoicePayload(
        partner_code=partner_code or "UNMATCHED",
        invoice_number=_nfkc(raw.invoice_number),
        issue_date=issue_date or "1970-01-01",
        due_date=due_date or "1970-01-01",
        currency="JPY",
        lines=norm_lines,
        subtotal=subtotal,
        tax_amount=tax_amount,
        total_amount=total_amount,
    )
    return payload, issues
