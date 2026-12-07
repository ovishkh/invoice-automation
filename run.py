"""Single-command entrypoint for the invoice intake automation system."""

from __future__ import annotations

import argparse
import atexit
import csv
import subprocess
import sys
import time
from pathlib import Path

import uvicorn

from src.api_client import AccountingAPIClient
from src.env_loader import load_env
from src.models import InvoiceRecord
from src.pipeline import run_batch

BASE_DIR = Path(__file__).resolve().parent
INVOICES_DIR = BASE_DIR / "invoices"
OUTPUT_DIR = BASE_DIR / "output"
RESULTS_PATH = OUTPUT_DIR / "results" / "results.json"
CACHE_DIR = OUTPUT_DIR / "cache"
REPORT_PATH = OUTPUT_DIR / "reports" / "summary.csv"


def write_summary_csv(records: list[InvoiceRecord], report_path: Path) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with report_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["filename", "status", "partner_code", "invoice_number", "total_amount", "accounting_id", "issues"]
        )
        for r in records:
            writer.writerow([
                r.filename,
                r.status.value,
                r.normalized.partner_code if r.normalized else "",
                r.normalized.invoice_number if r.normalized else "",
                r.normalized.total_amount if r.normalized else "",
                r.accounting_id or "",
                "; ".join(f"{i.code}: {i.message}" for i in r.issues),
            ])


def ensure_accounting_api_running(client: AccountingAPIClient) -> subprocess.Popen | None:
    """Return None if API is already up, otherwise start accounting_api.py."""
    try:
        client.health()
        print("Accounting API is already running at", client.base_url)
        return None
    except Exception:
        pass

    print("Starting accounting_api.py on http://localhost:8080 ...")
    proc = subprocess.Popen(
        [sys.executable, str(BASE_DIR / "accounting_api.py")],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    atexit.register(proc.terminate)

    for _ in range(30):
        try:
            client.health()
            print("Accounting API is ready.")
            return proc
        except Exception:
            time.sleep(0.2)

    raise RuntimeError("Timed out waiting for accounting_api.py to start.")


def main() -> None:
    load_env()
    parser = argparse.ArgumentParser(description="Automate Japanese invoice intake.")
    parser.add_argument(
        "--no-ui",
        action="store_true",
        help="Run batch processing only without launching the review web UI.",
    )
    parser.add_argument(
        "--ui-only",
        action="store_true",
        help="Launch the review web UI on existing data/results.json.",
    )
    parser.add_argument("--port", type=int, default=8000, help="Review UI port.")
    args = parser.parse_args()

    client = AccountingAPIClient()
    ensure_accounting_api_running(client)

    if not args.ui_only:
        records = run_batch(
            invoices_dir=INVOICES_DIR,
            results_path=RESULTS_PATH,
            cache_dir=CACHE_DIR,
            client=client,
        )
        write_summary_csv(records, REPORT_PATH)
        print(f"\nReport saved to {REPORT_PATH}")
        print("\n=== Summary ===")
        for r in records:
            inv_no = r.normalized.invoice_number if r.normalized else "-"
            acc_id = r.accounting_id or "-"
            print(f"{r.filename:18s} | {r.status.value:12s} | {inv_no:15s} | {acc_id}")

    if not args.no_ui:
        print(f"\nLaunching Human Review UI at http://localhost:{args.port}")
        uvicorn.run("src.web_ui:app", host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
