"""Lightweight FastAPI Human-in-the-Loop Review UI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from src.api_client import AccountingAPIClient
from src.env_loader import load_env
from src.models import (
    InvoiceRecord,
    InvoiceStatus,
    NormalizedInvoicePayload,
    VerificationIssue,
)
from src.pipeline import load_results, register_record, save_results
from src.verifier import verify_invoice

load_env()
BASE_DIR = Path(__file__).resolve().parent.parent
RESULTS_PATH = BASE_DIR / "output" / "results" / "results.json"

app = FastAPI(title="Invoice Intake Review UI")


class ApproveRequest(BaseModel):
    payload: NormalizedInvoicePayload
    override_warnings: bool = True


def _get_records() -> list[InvoiceRecord]:
    return load_results(RESULTS_PATH)


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return HTML_PAGE


@app.get("/api/records")
def list_records() -> dict[str, Any]:
    records = _get_records()
    return {"records": [r.model_dump(mode="json") for r in records]}


@app.get("/api/partners")
def list_partners() -> dict[str, Any]:
    client = AccountingAPIClient()
    return {"partners": client.get_partners()}


@app.get("/api/image/{filename}/{page_idx}")
def get_page_image(filename: str, page_idx: int) -> FileResponse:
    records = _get_records()
    rec = next((r for r in records if r.filename == filename), None)
    if not rec or page_idx < 0 or page_idx >= len(rec.page_images):
        raise HTTPException(status_code=404, detail="Image not found")
    img_path = Path(rec.page_images[page_idx])
    if not img_path.exists():
        raise HTTPException(status_code=404, detail="Image file missing")
    return FileResponse(img_path)


@app.post("/api/records/{filename}/approve")
def approve_and_register(filename: str, body: ApproveRequest) -> dict[str, Any]:
    records = _get_records()
    idx = next((i for i, r in enumerate(records) if r.filename == filename), None)
    if idx is None:
        raise HTTPException(status_code=404, detail="Record not found")

    rec = records[idx]
    rec.normalized = body.payload

    # Re-run deterministic arithmetic/date checks against edited payload
    if rec.raw:
        # Clear previous error issues before re-checking, but keep handwriting info as warning if overridden
        rechecked = verify_invoice(rec.raw, body.payload, [])
        if body.override_warnings:
            for issue in rechecked:
                if issue.code in {"HANDWRITTEN_ANNOTATION", "LOW_CONFIDENCE"}:
                    issue.severity = "warning"
        rec.issues = rechecked
    else:
        rec.issues = []

    blocking = [i for i in rec.issues if i.severity == "error"]
    if blocking:
        rec.status = InvoiceStatus.NEEDS_REVIEW
        save_results(records, RESULTS_PATH)
        return {"record": rec.model_dump(mode="json"), "registered": False}

    client = AccountingAPIClient()
    rec = register_record(rec, client)
    records[idx] = rec
    save_results(records, RESULTS_PATH)
    return {
        "record": rec.model_dump(mode="json"),
        "registered": rec.status == InvoiceStatus.REGISTERED,
    }


HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Invoice Intake Review</title>
  <style>
    * { box-sizing: border-box; }
    body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #f6f7f9; color: #1f2937; }
    header { background: #111827; color: #fff; padding: 12px 20px; display: flex; justify-content: space-between; align-items: center; }
    .stats { display: flex; gap: 14px; font-size: 13px; }
    .stat { background: #1f2937; padding: 4px 10px; border-radius: 6px; }
    .layout { display: grid; grid-template-columns: 300px 1fr; height: calc(100vh - 52px); }
    .sidebar { background: #fff; border-right: 1px solid #e5e7eb; overflow-y: auto; }
    .item { padding: 12px 16px; border-bottom: 1px solid #f1f5f9; cursor: pointer; display: flex; justify-content: space-between; align-items: center; }
    .item:hover, .item.active { background: #eff6ff; }
    .badge { font-size: 11px; padding: 2px 8px; border-radius: 999px; font-weight: 600; text-transform: uppercase; }
    .badge.registered { background: #dcfce7; color: #166534; }
    .badge.needs_review { background: #fef3c7; color: #92400e; }
    .badge.duplicate { background: #e0e7ff; color: #3730a3; }
    .badge.failed { background: #fee2e2; color: #991b1b; }
    .badge.pending { background: #f3f4f6; color: #374151; }
    .main { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; padding: 16px; overflow: hidden; }
    .panel { background: #fff; border: 1px solid #e5e7eb; border-radius: 8px; padding: 16px; overflow-y: auto; display: flex; flex-direction: column; gap: 12px; }
    .panel img { width: 100%; border: 1px solid #e5e7eb; border-radius: 4px; margin-bottom: 8px; }
    .issue { padding: 8px 10px; border-radius: 6px; font-size: 13px; }
    .issue.error { background: #fef2f2; border: 1px solid #fecaca; color: #991b1b; }
    .issue.warning { background: #fffbeb; border: 1px solid #fde68a; color: #92400e; }
    textarea { width: 100%; min-height: 220px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; padding: 10px; border: 1px solid #d1d5db; border-radius: 6px; }
    button { background: #2563eb; color: #fff; border: none; padding: 10px 16px; border-radius: 6px; font-weight: 600; cursor: pointer; }
    button:hover:not(:disabled) { background: #1d4ed8; }
    button:disabled { background: #9ca3af; cursor: not-allowed; }
    .meta { font-size: 12px; color: #6b7280; }
    .form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
    .field { display: flex; flex-direction: column; gap: 4px; }
    .field label { font-size: 11px; font-weight: 600; color: #4b5563; text-transform: uppercase; }
    .field input { padding: 7px 9px; border: 1px solid #d1d5db; border-radius: 6px; font-size: 13px; }
    table { width: 100%; border-collapse: collapse; font-size: 12px; }
    th, td { border-bottom: 1px solid #e5e7eb; padding: 6px 4px; text-align: left; }
    th { font-size: 11px; color: #6b7280; text-transform: uppercase; }
    td input { width: 100%; padding: 4px 6px; border: 1px solid #e5e7eb; border-radius: 4px; font-size: 12px; }
    td input.num { text-align: right; }
    details { border: 1px solid #e5e7eb; border-radius: 6px; padding: 8px 10px; background: #f9fafb; }
    summary { cursor: pointer; font-size: 12px; font-weight: 600; color: #4b5563; }
  </style>
</head>
<body>
  <header>
    <div><strong>Invoice Intake Review</strong></div>
    <div class="stats" id="stats"></div>
  </header>
  <div class="layout">
    <div class="sidebar" id="sidebar"></div>
    <div class="main">
      <div class="panel" id="image-panel"><div class="meta">Select an invoice</div></div>
      <div class="panel" id="detail-panel"><div class="meta">Extracted payload &amp; verification</div></div>
    </div>
  </div>
  <script>
    let records = [];
    let selected = null;

    async function load() {
      const res = await fetch('/api/records');
      const data = await res.json();
      records = data.records || [];
      renderStats();
      renderSidebar();
      if (!selected && records.length) {
        const firstReview = records.find(r => r.status === 'needs_review') || records[0];
        selectRecord(firstReview.filename);
      } else if (selected) {
        selectRecord(selected);
      }
    }

    function renderStats() {
      const counts = {};
      records.forEach(r => counts[r.status] = (counts[r.status] || 0) + 1);
      const statsEl = document.getElementById('stats');
      statsEl.innerHTML = ['registered', 'needs_review', 'duplicate', 'failed']
        .map(s => `<div class="stat">${s}: <strong>${counts[s] || 0}</strong></div>`)
        .join('');
    }

    function renderSidebar() {
      const sb = document.getElementById('sidebar');
      sb.innerHTML = records.map(r => `
        <div class="item ${r.filename === selected ? 'active' : ''}" onclick="selectRecord('${r.filename}')">
          <div>
            <div><strong>${r.filename}</strong></div>
            <div class="meta">${r.normalized ? r.normalized.invoice_number : '—'}</div>
          </div>
          <span class="badge ${r.status}">${r.status}</span>
        </div>
      `).join('');
    }

    function esc(v) {
      return String(v ?? '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
    }

    function selectRecord(filename) {
      selected = filename;
      renderSidebar();
      const rec = records.find(r => r.filename === filename);
      if (!rec) return;

      const imgPanel = document.getElementById('image-panel');
      imgPanel.innerHTML = rec.page_images.length
        ? rec.page_images.map((_, idx) => `<img src="/api/image/${encodeURIComponent(rec.filename)}/${idx}" />`).join('')
        : '<div class="meta">No preview images</div>';

      const detailPanel = document.getElementById('detail-panel');
      const issuesHtml = (rec.issues || []).map(i =>
        `<div class="issue ${i.severity}"><strong>[${i.code}]</strong> ${i.message}</div>`
      ).join('');

      const p = rec.normalized || {
        partner_code: '', invoice_number: '', issue_date: '', due_date: '',
        currency: 'JPY', lines: [], subtotal: 0, tax_amount: 0, total_amount: 0
      };
      const linesRows = (p.lines || []).map((l, idx) => `
        <tr data-line-idx="${idx}">
          <td><input data-k="description" value="${esc(l.description)}" /></td>
          <td style="width:62px"><input class="num" data-k="quantity" value="${esc(l.quantity)}" /></td>
          <td style="width:54px"><input data-k="unit" value="${esc(l.unit)}" /></td>
          <td style="width:82px"><input class="num" data-k="unit_price" value="${esc(l.unit_price)}" /></td>
          <td style="width:88px"><input class="num" data-k="amount" value="${esc(l.amount)}" /></td>
          <td style="width:58px"><input data-k="tax_code" value="${esc(l.tax_code)}" /></td>
        </tr>
      `).join('');

      const isLocked = rec.status === 'registered' || rec.status === 'duplicate';
      detailPanel.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong>${rec.filename}</strong>
          <span class="badge ${rec.status}">${rec.status}</span>
        </div>
        ${rec.accounting_id ? `<div class="meta">Accounting ID: <strong>${rec.accounting_id}</strong></div>` : ''}
        ${issuesHtml}
        <div class="form-grid">
          <div class="field"><label>Partner Code</label><input id="f-partner" value="${esc(p.partner_code)}" /></div>
          <div class="field"><label>Invoice Number</label><input id="f-invno" value="${esc(p.invoice_number)}" /></div>
          <div class="field"><label>Issue Date</label><input id="f-issue" value="${esc(p.issue_date)}" /></div>
          <div class="field"><label>Due Date</label><input id="f-due" value="${esc(p.due_date)}" /></div>
        </div>
        <table>
          <thead><tr><th>Description</th><th>Qty</th><th>Unit</th><th>Price</th><th>Amount</th><th>Tax</th></tr></thead>
          <tbody id="lines-body">${linesRows}</tbody>
        </table>
        <div class="form-grid" style="grid-template-columns:1fr 1fr 1fr;">
          <div class="field"><label>Subtotal (JPY)</label><input id="f-sub" value="${esc(p.subtotal)}" /></div>
          <div class="field"><label>Tax (JPY)</label><input id="f-tax" value="${esc(p.tax_amount)}" /></div>
          <div class="field"><label>Total (JPY)</label><input id="f-total" value="${esc(p.total_amount)}" /></div>
        </div>
        <details>
          <summary>Advanced: Raw API JSON</summary>
          <textarea id="payload-editor" style="margin-top:8px;">${JSON.stringify(p, null, 2)}</textarea>
        </details>
        <button ${isLocked ? 'disabled' : ''} onclick="approve('${rec.filename}')">
          ${rec.status === 'registered' ? 'Already Registered' : rec.status === 'duplicate' ? 'Duplicate Invoice' : 'Verify & Register to Accounting API'}
        </button>
        <div id="action-msg" class="meta"></div>
      `;
    }

    function collectPayloadFromForm() {
      const lines = [...document.querySelectorAll('#lines-body tr')].map(tr => {
        const get = k => tr.querySelector(`[data-k="${k}"]`).value.trim();
        const optInt = v => (v === '' || v === 'null' ? null : parseInt(v, 10));
        return {
          description: get('description'),
          quantity: optInt(get('quantity')),
          unit: get('unit'),
          unit_price: optInt(get('unit_price')),
          amount: parseInt(get('amount'), 10),
          tax_code: get('tax_code'),
        };
      });
      return {
        partner_code: document.getElementById('f-partner').value.trim(),
        invoice_number: document.getElementById('f-invno').value.trim(),
        issue_date: document.getElementById('f-issue').value.trim(),
        due_date: document.getElementById('f-due').value.trim(),
        currency: 'JPY',
        lines,
        subtotal: parseInt(document.getElementById('f-sub').value, 10),
        tax_amount: parseInt(document.getElementById('f-tax').value, 10),
        total_amount: parseInt(document.getElementById('f-total').value, 10),
      };
    }

    async function approve(filename) {
      const msgEl = document.getElementById('action-msg');
      let parsed;
      try {
        parsed = collectPayloadFromForm();
      } catch (e) {
        msgEl.textContent = 'Invalid field value: ' + e.message;
        return;
      }
      msgEl.textContent = 'Submitting...';
      const res = await fetch(`/api/records/${encodeURIComponent(filename)}/approve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ payload: parsed, override_warnings: true }),
      });
      const data = await res.json();
      await load();
      msgEl.textContent = data.registered ? 'Registered successfully!' : 'Updated (still has blocking issues).';
    }

    load();
  </script>
</body>
</html>
"""
