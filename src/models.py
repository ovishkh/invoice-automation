"""Data models for invoice extraction, verification, and accounting registration."""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class InvoiceStatus(str, Enum):
    REGISTERED = "registered"
    NEEDS_REVIEW = "needs_review"
    DUPLICATE = "duplicate"
    FAILED = "failed"
    PENDING = "pending"


class RawLineItem(BaseModel):
    description: str
    quantity: Optional[int | float | str] = None
    unit: Optional[str] = None
    unit_price: Optional[int | float | str] = None
    amount: int | float | str
    tax_rate: Optional[str | int | float] = None


class RawExtractedInvoice(BaseModel):
    supplier_name: str = ""
    registration_no: Optional[str] = None
    invoice_number: str = ""
    issue_date_raw: str = ""
    due_date_raw: str = ""
    currency: str = "JPY"
    lines: list[RawLineItem] = Field(default_factory=list)
    subtotal: int | float | str = 0
    tax_amount: int | float | str = 0
    total_amount: int | float | str = 0
    bank_details: Optional[str] = None
    has_handwriting: bool = False
    handwriting_notes: Optional[str] = None
    confidence: float = 1.0


class NormalizedLineItem(BaseModel):
    description: str
    quantity: Optional[int] = None
    unit: str
    unit_price: Optional[int] = None
    amount: int
    tax_code: str


class NormalizedInvoicePayload(BaseModel):
    partner_code: str
    invoice_number: str
    issue_date: str
    due_date: str
    currency: str = "JPY"
    lines: list[NormalizedLineItem]
    subtotal: int
    tax_amount: int
    total_amount: int


class VerificationIssue(BaseModel):
    code: str
    severity: str  # "error" | "warning"
    message: str
    details: Optional[dict[str, Any]] = None


class InvoiceRecord(BaseModel):
    filename: str
    file_path: str
    page_images: list[str] = Field(default_factory=list)
    raw: Optional[RawExtractedInvoice] = None
    normalized: Optional[NormalizedInvoicePayload] = None
    status: InvoiceStatus = InvoiceStatus.PENDING
    issues: list[VerificationIssue] = Field(default_factory=list)
    accounting_response: Optional[dict[str, Any]] = None
    accounting_id: Optional[str] = None
