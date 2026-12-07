"""Client for the Accounting System API."""

from __future__ import annotations

import os
from typing import Any

import httpx

from src.models import NormalizedInvoicePayload


class AccountingAPIClient:
    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout: float = 15.0,
    ) -> None:
        self.base_url = (base_url or os.getenv("ACCOUNTING_API_URL", "http://localhost:8080")).rstrip("/")
        self.api_key = api_key or os.getenv("ACCOUNTING_API_KEY", "demo-key-1234")
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {"X-API-Key": self.api_key}

    def health(self) -> dict[str, Any]:
        resp = httpx.get(f"{self.base_url}/health", timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def get_partners(self) -> list[dict[str, Any]]:
        resp = httpx.get(
            f"{self.base_url}/partners",
            headers=self._headers(),
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()["data"]["partners"]

    def get_tax_codes(self) -> list[dict[str, Any]]:
        resp = httpx.get(
            f"{self.base_url}/tax-codes",
            headers=self._headers(),
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()["data"]["tax_codes"]

    def list_invoices(self) -> list[dict[str, Any]]:
        resp = httpx.get(
            f"{self.base_url}/invoices",
            headers=self._headers(),
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()["data"]["invoices"]

    def register_invoice(
        self, payload: NormalizedInvoicePayload
    ) -> tuple[int, dict[str, Any]]:
        """POST /invoices and return (http_status, response_json)."""
        resp = httpx.post(
            f"{self.base_url}/invoices",
            headers=self._headers(),
            json=payload.model_dump(),
            timeout=self.timeout,
        )
        return resp.status_code, resp.json()
