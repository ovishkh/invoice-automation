"""Single-command entrypoint for the invoice intake automation system."""

from __future__ import annotations

import argparse
import atexit
import subprocess
import sys
import time
from pathlib import Path

import uvicorn

from src.api_client import AccountingAPIClient
from src.pipeline import run_batch

BASE_DIR = Path(__file__).resolve().parent
INVOICES_DIR = BASE_DIR / "invoices"
RESULTS_PATH = BASE_DIR / "data" / "results.json"
CACHE_DIR = BASE_DIR / "data" / "cache"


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
