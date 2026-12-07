"""End-to-end invoice intake pipeline."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Optional

from src.api_client import AccountingAPIClient
from src.extractor import extract_invoice
from src.models import (
    InvoiceRecord,
    InvoiceStatus,
    NormalizedInvoicePayload,
    RawExtractedInvoice,
    VerificationIssue,
)
from src.normalizer import normalize_invoice
from src.pdf_utils import prepare_invoice_images
from src.verifier import has_blocking_issues, verify_invoice

SUPPORTED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}


def register_record(
    record: InvoiceRecord,
    client: AccountingAPIClient,
) -> InvoiceRecord:
    """Attempt to register a verified normalized invoice via POST /invoices."""
    if not record.normalized:
        record.status = InvoiceStatus.NEEDS_REVIEW
        return record

    status_code, body = client.register_invoice(record.normalized)
    record.accounting_response = body

    if status_code == 201 and body.get("success"):
        record.status = InvoiceStatus.REGISTERED
        record.accounting_id = body["data"]["accounting_id"]
    elif status_code == 409:
        record.status = InvoiceStatus.DUPLICATE
        err = body.get("error") or {}
        record.issues.append(
            VerificationIssue(
                code="DUPLICATE_INVOICE",
                severity="warning",
                message=err.get("message", "Duplicate invoice already registered."),
                details=err.get("details"),
            )
        )
    else:
        record.status = InvoiceStatus.NEEDS_REVIEW
        err = body.get("error") or {}
        record.issues.append(
            VerificationIssue(
                code=err.get("code", f"HTTP_{status_code}"),
                severity="error",
                message=err.get("message", f"API returned HTTP {status_code}."),
                details=err.get("details"),
            )
        )
    return record


def process_single_invoice(
    invoice_path: Path,
    partners: list[dict],
    client: AccountingAPIClient,
    cache_dir: Path,
    extractor_fn: Optional[Callable[[list[Path]], RawExtractedInvoice]] = None,
) -> InvoiceRecord:
    """Run image prep -> extraction -> normalization -> verification -> registration."""
    page_images = prepare_invoice_images(invoice_path, cache_dir=cache_dir)
    record = InvoiceRecord(
        filename=invoice_path.name,
        file_path=str(invoice_path),
        page_images=[str(p) for p in page_images],
    )

    try:
        extract = extractor_fn or extract_invoice
        raw = extract(page_images)
        record.raw = raw
    except Exception as exc:
        record.status = InvoiceStatus.FAILED
        record.issues.append(
            VerificationIssue(
                code="EXTRACTION_ERROR",
                severity="error",
                message=str(exc),
            )
        )
        return record

    payload, norm_issues = normalize_invoice(raw, partners=partners)
    if payload is None:
        record.issues = norm_issues
        record.status = InvoiceStatus.NEEDS_REVIEW
        return record

    all_issues = verify_invoice(raw, payload, norm_issues)
    record.normalized = payload
    record.issues = all_issues

    if has_blocking_issues(all_issues):
        record.status = InvoiceStatus.NEEDS_REVIEW
        return record

    return register_record(record, client)


def run_batch(
    invoices_dir: Path,
    results_path: Path,
    cache_dir: Path,
    client: Optional[AccountingAPIClient] = None,
    extractor_fn: Optional[Callable[[list[Path]], RawExtractedInvoice]] = None,
) -> list[InvoiceRecord]:
    """Process all invoices in invoices_dir and persist results to results_path."""
    api = client or AccountingAPIClient()
    partners = api.get_partners()

    files = sorted(
        p for p in invoices_dir.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    )

    records: list[InvoiceRecord] = []
    for f in files:
        print(f"Processing {f.name} ...")
        rec = process_single_invoice(
            invoice_path=f,
            partners=partners,
            client=api,
            cache_dir=cache_dir,
            extractor_fn=extractor_fn,
        )
        print(f"  -> {rec.status.value} ({len(rec.issues)} issue(s))")
        records.append(rec)

    save_results(records, results_path)
    return records


def save_results(records: list[InvoiceRecord], results_path: Path) -> None:
    results_path.parent.mkdir(parents=True, exist_ok=True)
    data = [r.model_dump(mode="json") for r in records]
    results_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_results(results_path: Path) -> list[InvoiceRecord]:
    if not results_path.exists():
        return []
    raw_list = json.loads(results_path.read_text(encoding="utf-8"))
    return [InvoiceRecord.model_validate(item) for item in raw_list]
