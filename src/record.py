"""Writes Axis data in the same shape the Transactions widget reads (the HDFC
output format), plus the progress file the widget shows."""
import hashlib
import json
import re
from datetime import datetime

from playwright.sync_api import Page

from . import config
from .transactions import Txn

TRANSACTIONS_FILE = "axis_transactions.json"
BALANCES_FILE = "axis_account_balances.json"
STATUS_FILE = "axis-fetch-status.json"

_BALANCE_RE = re.compile(r"Current balance\s*₹\s*([\d,]+\.\d{2})")
_ACCOUNT_RE = re.compile(r"(\d{10,})\s*Savings Account")


def account_last4(page: Page) -> str:
    """Last four digits of the savings account, read from the accounts page.
    The full number is never stored."""
    text = page.locator("body").inner_text()
    match = _ACCOUNT_RE.search(text.replace("\xa0", " "))
    return match.group(1)[-4:] if match else ""


def current_balance(page: Page) -> float | None:
    text = page.locator("body").inner_text().replace("\xa0", " ")
    match = _BALANCE_RE.search(text)
    return float(match.group(1).replace(",", "")) if match else None


def to_widget_row(t: Txn, last4: str) -> dict:
    iso = datetime.strptime(t.date, "%d %b %Y").strftime("%Y-%m-%d")
    key = f"{iso}|{t.description}|{t.raw_amount}|{last4}"
    return {
        "id": "axis-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:16],
        "date": iso,
        "merchant": t.description,
        "amount": t.amount,
        "currency": "INR",
        "bank": "AXIS",
        "accountType": "checking",
        "last4": last4,
        "source": "bank-scrape",
        "rawStatementRowId": t.raw_amount,
        "tracked": False,
    }


def _read(name: str) -> list:
    path = config.OUTPUT_DIR / name
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def known_ids() -> set[str]:
    return {r["id"] for r in _read(TRANSACTIONS_FILE)}


def write_transactions(rows: list[dict]) -> list[dict]:
    """Merges new rows into the saved list (by id) and writes it newest first."""
    config.OUTPUT_DIR.mkdir(exist_ok=True)
    merged = {r["id"]: r for r in _read(TRANSACTIONS_FILE)}
    for row in rows:
        merged[row["id"]] = row
    out = sorted(merged.values(), key=lambda r: r["date"], reverse=True)
    (config.OUTPUT_DIR / TRANSACTIONS_FILE).write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


def write_balance(last4: str, balance: float | None) -> None:
    config.OUTPUT_DIR.mkdir(exist_ok=True)
    rows = [] if balance is None else [{
        "bank": "AXIS", "accountType": "checking", "last4": last4,
        "balance": balance, "currency": "INR",
    }]
    (config.OUTPUT_DIR / BALANCES_FILE).write_text(json.dumps(rows, indent=2), encoding="utf-8")


def write_status(stage: str, message: str = "", digits: int | None = None) -> None:
    config.OUTPUT_DIR.mkdir(exist_ok=True)
    status = {"stage": stage, "message": message, "qr": "", "card": "", "step": "",
              "updated": datetime.now().isoformat(timespec="seconds")}
    if digits is not None:
        status["digits"] = digits  # how many OTP boxes the widget should show
    (config.OUTPUT_DIR / STATUS_FILE).write_text(json.dumps(status, indent=2), encoding="utf-8")
