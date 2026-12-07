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
    textarea { width: 100%; flex: 1; min-height: 360px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; padding: 10px; border: 1px solid #d1d5db; border-radius: 6px; }
    button { background: #2563eb; color: #fff; border: none; padding: 10px 16px; border-radius: 6px; font-weight: 600; cursor: pointer; }
    button:hover { background: #1d4ed8; }
    .meta { font-size: 12px; color: #6b7280; }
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

      const payloadJson = JSON.stringify(rec.normalized || {}, null, 2);
      detailPanel.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong>${rec.filename}</strong>
          <span class="badge ${rec.status}">${rec.status}</span>
        </div>
        ${rec.accounting_id ? `<div class="meta">Accounting ID: <strong>${rec.accounting_id}</strong></div>` : ''}
        ${issuesHtml}
        <label class="meta">Normalized Accounting API Payload (editable JSON):</label>
        <textarea id="payload-editor">${payloadJson}</textarea>
        <button onclick="approve('${rec.filename}')">Verify &amp; Register to Accounting API</button>
        <div id="action-msg" class="meta"></div>
      `;
    }

    async function approve(filename) {
      const msgEl = document.getElementById('action-msg');
      let parsed;
      try {
        parsed = JSON.parse(document.getElementById('payload-editor').value);
      } catch (e) {
        msgEl.textContent = 'Invalid JSON: ' + e.message;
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
