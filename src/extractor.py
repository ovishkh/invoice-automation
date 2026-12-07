"""Multimodal LLM invoice extractor supporting Gemini, OpenAI, and Anthropic."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Optional

import httpx

from src.models import RawExtractedInvoice
from src.pdf_utils import encode_image_base64

SYSTEM_PROMPT = """You are a precise Japanese accounting invoice extraction engine.
Given one or more page images of a single invoice, extract all fields into strict JSON matching this schema:
{
  "supplier_name": "string (issuer/vendor company name, NOT 株式会社サンプル商事 which is the recipient)",
  "registration_no": "string or null (Qualified Invoice System number starting with T, e.g. T1010001000101)",
  "invoice_number": "string",
  "issue_date_raw": "string (verbatim date as printed, e.g. 2026年1月7日 or 令和8年2月5日)",
  "due_date_raw": "string (verbatim due date as printed)",
  "currency": "JPY",
  "lines": [
    {
      "description": "string",
      "quantity": integer or null,
      "unit": "string or null (verbatim unit such as 個, 箱, 式, 時間, 本, セット; null if blank)",
      "unit_price": integer or null,
      "amount": integer (use negative integer if prefixed with △, ▲, or -),
      "tax_rate": "string or null (e.g. '10%' or '8%'; infer from summary tax section if not shown per line)"
    }
  ],
  "subtotal": integer,
  "tax_amount": integer,
  "total_amount": integer,
  "bank_details": "string or null",
  "has_handwriting": boolean (true if there are handwritten corrections, crossed-out text, or handwritten notes on financial/bank/date fields; ignore simple printed/rubber date-received stamps like 受領 unless they alter invoice data),
  "handwriting_notes": "string or null (describe any handwritten edits or anomalies)",
  "confidence": number between 0.0 and 1.0
}

Rules:
- Read ALL pages if multiple images are provided and combine all line items in order.
- Return ONLY valid JSON, no markdown fences or extra commentary.
- Never invent or silently fix arithmetic errors; transcribe the printed numbers faithfully.
"""


def _strip_json_fences(text: str) -> str:
    text = text.strip()
    m = re.match(r"^```(?:json)?\s*\n(.*?)\n```$", text, flags=re.DOTALL)
    return m.group(1).strip() if m else text


def detect_provider() -> tuple[str, str, str]:
    """Return (provider, api_key, model) from environment variables."""
    forced = os.getenv("LLM_PROVIDER", "").strip().lower()

    gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    openai_key = os.getenv("OPENAI_API_KEY")
    anthropic_key = os.getenv("ANTHROPIC_API_KEY")

    if forced == "gemini" or (not forced and gemini_key):
        if not gemini_key:
            raise RuntimeError("LLM_PROVIDER=gemini but GEMINI_API_KEY is not set.")
        return (
            "gemini",
            gemini_key,
            os.getenv("LLM_MODEL", "gemini-2.5-flash"),
        )

    if forced == "openai" or (not forced and openai_key):
        if not openai_key:
            raise RuntimeError("LLM_PROVIDER=openai but OPENAI_API_KEY is not set.")
        return (
            "openai",
            openai_key,
            os.getenv("LLM_MODEL", "gpt-4o-mini"),
        )

    if forced == "anthropic" or (not forced and anthropic_key):
        if not anthropic_key:
            raise RuntimeError("LLM_PROVIDER=anthropic but ANTHROPIC_API_KEY is not set.")
        return (
            "anthropic",
            anthropic_key,
            os.getenv("LLM_MODEL", "claude-sonnet-4-20250514"),
        )

    raise RuntimeError(
        "No LLM API key found. Set GEMINI_API_KEY, OPENAI_API_KEY, or ANTHROPIC_API_KEY."
    )


def _call_gemini(image_paths: list[Path], api_key: str, model: str) -> str:
    parts: list[dict] = [{"text": SYSTEM_PROMPT + "\n\nExtract the invoice from these page(s):"}]
    for p in image_paths:
        mime, b64 = encode_image_base64(p)
        parts.append({"inline_data": {"mime_type": mime, "data": b64}})

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
        },
    }
    resp = httpx.post(url, params={"key": api_key}, json=payload, timeout=90.0)
    resp.raise_for_status()
    data = resp.json()
    return data["candidates"][0]["content"]["parts"][0]["text"]


def _call_openai(image_paths: list[Path], api_key: str, model: str) -> str:
    content: list[dict] = [{"type": "text", "text": "Extract the invoice from these page(s) as JSON."}]
    for p in image_paths:
        mime, b64 = encode_image_base64(p)
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:{mime};base64,{b64}", "detail": "high"},
            }
        )

    base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    payload = {
        "model": model,
        "temperature": 0.0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": content},
        ],
    }
    resp = httpx.post(
        f"{base_url}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json=payload,
        timeout=90.0,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def _call_anthropic(image_paths: list[Path], api_key: str, model: str) -> str:
    content: list[dict] = []
    for p in image_paths:
        mime, b64 = encode_image_base64(p)
        content.append(
            {
                "type": "image",
                "source": {"type": "base64", "media_type": mime, "data": b64},
            }
        )
    content.append({"type": "text", "text": "Extract the invoice from these page(s) as JSON."})

    payload = {
        "model": model,
        "max_tokens": 4096,
        "temperature": 0.0,
        "system": SYSTEM_PROMPT,
        "messages": [{"role": "user", "content": content}],
    }
    resp = httpx.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
        json=payload,
        timeout=90.0,
    )
    resp.raise_for_status()
    return resp.json()["content"][0]["text"]


def extract_invoice(
    image_paths: list[Path],
    provider: Optional[str] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
) -> RawExtractedInvoice:
    """Extract structured invoice fields from page images using a multimodal LLM."""
    if not (provider and api_key and model):
        provider, api_key, model = detect_provider()

    if provider == "gemini":
        raw_text = _call_gemini(image_paths, api_key, model)
    elif provider == "openai":
        raw_text = _call_openai(image_paths, api_key, model)
    elif provider == "anthropic":
        raw_text = _call_anthropic(image_paths, api_key, model)
    else:
        raise ValueError(f"Unsupported LLM provider: {provider}")

    parsed = json.loads(_strip_json_fences(raw_text))
    return RawExtractedInvoice.model_validate(parsed)
