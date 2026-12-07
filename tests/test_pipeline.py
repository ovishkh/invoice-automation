"""Tests for normalization, verification, PDF rendering, and Accounting API integration."""

from __future__ import annotations

import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

import accounting_api
from src.api_client import AccountingAPIClient
from src.models import InvoiceStatus, RawExtractedInvoice, RawLineItem
from src.normalizer import normalize_invoice, parse_japanese_date, parse_jpy_int
from src.pdf_utils import prepare_invoice_images
from src.pipeline import process_single_invoice
from src.verifier import has_blocking_issues, verify_invoice

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def live_api_url():
    server = ThreadingHTTPServer(("127.0.0.1", 0), accounting_api.Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()


def test_parse_japanese_dates():
    assert parse_japanese_date("2026年1月7日") == "2026-01-07"
    assert parse_japanese_date("2026/01/18") == "2026-01-18"
    assert parse_japanese_date("令和8年2月5日") == "2026-02-05"
    assert parse_japanese_date("令和8年3月31日") == "2026-03-31"
    assert parse_japanese_date("令和元年5月1日") == "2019-05-01"


def test_parse_jpy_int_handles_deltas_and_symbols():
    assert parse_jpy_int("¥147,000") == 147000
    assert parse_jpy_int("△ 30,000") == -30000
    assert parse_jpy_int("▲1,200") == -1200
    assert parse_jpy_int(150000) == 150000


def test_pdf_rendering_multipage_and_scanned(tmp_path: Path):
    p2 = prepare_invoice_images(ROOT / "invoices" / "invoice_02.pdf", tmp_path)
    assert len(p2) == 2
    assert all(p.exists() for p in p2)

    p9 = prepare_invoice_images(ROOT / "invoices" / "invoice_09.pdf", tmp_path)
    assert len(p9) == 1
    assert p9[0].exists()


def test_mixed_tax_and_handwriting_gate(live_api_url: str):
    client = AccountingAPIClient(base_url=live_api_url)
    partners = client.get_partners()

    raw = RawExtractedInvoice(
        supplier_name="東京フーズ株式会社",
        registration_no="T3030003000303",
        invoice_number="TF-2026-0125",
        issue_date_raw="2026年1月25日",
        due_date_raw="2026年2月25日",
        lines=[
            RawLineItem(description="冷凍食材セット", quantity=12, unit="箱", unit_price=8600, amount=103200, tax_rate="8%"),
            RawLineItem(description="保冷配送料", quantity=None, unit="式", unit_price=None, amount=6800, tax_rate="10%"),
        ],
        subtotal=110000,
        tax_amount=8936,
        total_amount=118936,
        has_handwriting=True,
        handwriting_notes="Bank account number crossed out and changed to 5",
    )
    payload, issues = normalize_invoice(raw, partners)
    assert payload is not None
    assert payload.partner_code == "P-1003"
    all_issues = verify_invoice(raw, payload, issues)
    codes = {i.code for i in all_issues}
    assert "HANDWRITTEN_ANNOTATION" in codes
    assert has_blocking_issues(all_issues)


def test_one_yen_arithmetic_error_caught_before_api(live_api_url: str):
    client = AccountingAPIClient(base_url=live_api_url)
    partners = client.get_partners()

    # Mirrors invoice_09.pdf where printed total is 147,497 instead of 147,496
    raw = RawExtractedInvoice(
        supplier_name="大阪機械工業株式会社",
        registration_no="T4040004000404",
        invoice_number="OSK-26-0128",
        issue_date_raw="2026年1月28日",
        due_date_raw="2026年2月20日",
        lines=[
            RawLineItem(description="シャフト加工", quantity=37, unit="個", unit_price=2733, amount=101121, tax_rate="10%"),
            RawLineItem(description="熱処理", quantity=37, unit="個", unit_price=891, amount=32967, tax_rate="10%"),
        ],
        subtotal=134088,
        tax_amount=13408,
        total_amount=147497,
    )
    payload, issues = normalize_invoice(raw, partners)
    assert payload is not None
    all_issues = verify_invoice(raw, payload, issues)
    assert any(i.code == "TOTAL_MISMATCH" for i in all_issues)
    assert has_blocking_issues(all_issues)


def test_end_to_end_registration_and_duplicate(live_api_url: str, tmp_path: Path):
    client = AccountingAPIClient(base_url=live_api_url)
    partners = client.get_partners()

    def fake_extractor(_images: list[Path]) -> RawExtractedInvoice:
        return RawExtractedInvoice(
            supplier_name="有限会社佐藤商店",
            registration_no="T2020002000202",
            invoice_number="SATO-260205",
            issue_date_raw="令和8年2月5日",
            due_date_raw="令和8年3月31日",
            lines=[
                RawLineItem(description="清掃用品一式", quantity=None, unit=None, unit_price=None, amount=34500, tax_rate="10%"),
                RawLineItem(description="トイレットペーパー", quantity=40, unit="箱", unit_price=1980, amount=79200, tax_rate="10%"),
            ],
            subtotal=113700,
            tax_amount=11370,
            total_amount=125070,
        )

    rec1 = process_single_invoice(
        ROOT / "invoices" / "invoice_11.jpg",
        partners=partners,
        client=client,
        cache_dir=tmp_path,
        extractor_fn=fake_extractor,
    )
    assert rec1.status == InvoiceStatus.REGISTERED
    assert rec1.accounting_id is not None
    assert rec1.normalized is not None
    assert rec1.normalized.issue_date == "2026-02-05"
    assert any(i.code == "MISSING_UNIT_DEFAULTED" for i in rec1.issues)

    # Second submission of same supplier + invoice_number -> DUPLICATE
    rec2 = process_single_invoice(
        ROOT / "invoices" / "invoice_11.jpg",
        partners=partners,
        client=client,
        cache_dir=tmp_path,
        extractor_fn=fake_extractor,
    )
    assert rec2.status == InvoiceStatus.DUPLICATE
