"""Saves Axis data into the shared transactions database (see src/store.py
and omarchy-transactions/txdb), and writes the progress file the widget
shows while a fetch runs."""
import hashlib
import re
from datetime import datetime

from playwright.sync_api import Page

from . import config
from . import store
from .guard import FetchError, atomic_write_json
from .transactions import Txn

STATUS_FILE = "axis-fetch-status.json"

BALANCE_SELECTOR = ".currBalVal"
_BALANCE_RE = re.compile(r"Current balance\s*₹\s*(-?[\d,]+\.\d{2})")
_AMOUNT_RE = re.compile(r"(-)?\s*₹?\s*([\d,]+\.\d{2})")
_ACCOUNT_RE = re.compile(r"(\d{10,})\s*(?:Savings|Current) Account")


def account_last4(page: Page) -> str:
    """Last four digits of the account, read from the accounts page. The full
    number is never stored. Stops the run if there is none, or more than one
    (the statement could then belong to a different account)."""
    text = page.locator("body").inner_text().replace("\xa0", " ")
    numbers = sorted({m[-4:] for m in _ACCOUNT_RE.findall(text)})
    if config.AXIS_ACCOUNT_LAST4:
        if config.AXIS_ACCOUNT_LAST4 not in numbers:
            raise FetchError(f"Account ending {config.AXIS_ACCOUNT_LAST4} (AXIS_ACCOUNT_LAST4) is not on the Accounts page.")
        return config.AXIS_ACCOUNT_LAST4
    if not numbers:
        raise FetchError("Couldn't read the Axis account number on the Accounts page.")
    if len(numbers) > 1:
        raise FetchError("More than one Axis account found; set AXIS_ACCOUNT_LAST4 in .env to choose one.")
    return numbers[0]


def current_balance(page: Page) -> float | None:
    """The balance as shown on the accounts page; None when it can't be read
    (the saved balance is then left as it was)."""
    tile = page.locator(BALANCE_SELECTOR)
    if tile.count():
        match = _AMOUNT_RE.search(tile.first.inner_text().replace("\xa0", " "))
        if match:
            value = float(match.group(2).replace(",", ""))
            return -value if match.group(1) else value
    match = _BALANCE_RE.search(page.locator("body").inner_text().replace("\xa0", " "))
    return float(match.group(1).replace(",", "")) if match else None


# The Accounts page lists the last ten transactions as Axis shows them now. The Detailed statement lists a
# payment only once Axis has posted it, so a payment made minutes ago is on the website (its balance and
# this list) but not in the statement (2026-11-30: a second ₹3,000 was missing). Each row has
# Date / Description / Amount cells (class hideForWeb), the description in #last_ten<n>toolMob.
_RECENT_JS = """() => [...document.querySelectorAll('[id^="last_ten"][id$="toolMob"]')].map(d => {
  const row = d.closest('mat-row') || d.parentElement;
  const cell = {};
  for (const b of row.querySelectorAll('.hideForWeb')) {
    const label = (b.querySelector('.tableData') || {}).innerText || '';
    const pre = b.querySelector('pre');
    if (pre) cell[label.trim()] = pre.innerText;
  }
  return { date: cell['Date'] || '', description: d.innerText || cell['Description'] || '', amount: cell['Amount'] || '' };
})"""


def recent_rows(page: Page) -> list[dict] | None:
    """The last-ten list on the Accounts page: [{iso_date, description, amount}], newest first as shown.
    None when the list is not there or a row cannot be read (then nothing is added from it)."""
    from .transactions import _clean, _iso, _money
    try:
        items = page.evaluate(_RECENT_JS)
    except Exception:
        return None
    out = []
    for it in items or []:
        iso, amount = _iso(it.get("date", "")), _money(it.get("amount", ""))
        if iso is None or amount is None:
            return None
        out.append({"iso_date": iso, "description": _clean(it.get("description", "")), "amount": amount})
    return out


def missing_from_statement(recent: list[dict], txns: list[Txn]) -> list[dict]:
    """The recent rows the statement does not have yet. Matched by date and amount, counted (two equal
    payments on one day stay two): first the rows whose description is the same on both pages, then the
    rest by date and amount alone, so a small text difference between the two pages never makes a copy."""
    pool: dict[tuple, list[str]] = {}
    for t in txns:
        pool.setdefault((t.iso_date, round(t.amount * 100)), []).append(t.description)
    key = lambda r: (r["iso_date"], round(r["amount"] * 100))
    left = []
    for r in recent:                      # pass 1: the same description
        have = pool.get(key(r)) or []
        if r["description"] in have:
            have.remove(r["description"])
        else:
            left.append(r)
    out = []
    for r in left:                        # pass 2: date and amount only
        have = pool.get(key(r)) or []
        if have:
            have.pop(0)
        else:
            out.append(r)
    return out


def to_pending_rows(missing: list[dict], last4: str) -> list[dict]:
    """Rows for the payments the website shows but the statement does not list yet: saved as pending
    (status unsettled) and replaced on every fetch, until the statement lists them."""
    seen: dict[str, int] = {}
    rows = []
    for r in missing:
        key = f"{r['iso_date']}|{r['description']}|{r['amount']:.2f}|{last4}"
        n = seen.get(key, 0)
        seen[key] = n + 1
        rid = "axis-p-" + hashlib.sha256(f"{key}|{n}".encode("utf-8")).hexdigest()[:16]
        rows.append({"id": rid, "date": r["iso_date"], "merchant": r["description"], "amount": r["amount"],
                     "currency": "INR", "bank": "AXIS", "accountType": "checking", "last4": last4,
                     "source": "bank-recent", "rawStatementRowId": rid, "status": "unsettled"})
    return rows


def write_pending(rows: list[dict], last4: str, since: str) -> None:
    """The pending snapshot for the account: replaces the last one (txdb replace_unsettled moves a review,
    bill or split to the posted row once the statement lists it)."""
    conn = store.conn()
    aid = store.ingest.ensure_account(conn, "AXIS", "checking", last4)
    store.ingest.replace_unsettled(conn, aid, rows, since=since)


def to_widget_rows(txns: list[Txn], last4: str) -> list[dict]:
    """Widget rows, oldest first. The id hashes date, description, amount and
    account; the n-th identical row on the same day gets "|n" added, so two
    real identical transactions are both kept while every id saved before
    this change (always a first occurrence) stays the same."""
    seen: dict[str, int] = {}
    rows = []
    for seq, t in enumerate(txns):
        iso = t.iso_date
        key = f"{iso}|{t.description}|{t.raw_amount}|{last4}"
        n = seen.get(key, 0)
        seen[key] = n + 1
        rows.append({
            "id": "axis-" + hashlib.sha256((key if n == 0 else f"{key}|{n}").encode("utf-8")).hexdigest()[:16],
            "date": iso,
            "merchant": t.description,
            "amount": t.amount,
            "currency": "INR",
            "bank": "AXIS",
            "accountType": "checking",
            "last4": last4,
            "source": "bank-scrape",
            "rawStatementRowId": f"{iso}|{t.raw_amount}|{t.raw_balance}",
            "balance": t.balance,
            "seq": seq,
            "raw": {"date_text": t.date, "description": t.description, "amount_text": t.raw_amount,
                    "balance_text": t.raw_balance, "occurrence": n},
        })
    return rows


def write_transactions(new_rows: list[dict], last4: str, start: str, end: str) -> tuple[int, int]:
    """Replaces this account's saved rows inside [start, end] with the rows
    just read (a complete, checked read of that window) and keeps everything
    else. Returns (rows added that weren't saved before, total saved)."""
    conn = store.conn()
    aid = store.ingest.ensure_account(conn, "AXIS", "checking", last4)
    for row in new_rows:
        row["raw"].update(window_start=start, window_end=end)
    added = store.ingest.replace_window(conn, aid, new_rows, start, end)
    return added, store.ingest.count(conn, "AXIS")


def last_saved(last4: str) -> "date | None":
    """Date of the newest settled row saved for this account, or None."""
    from datetime import date
    conn = store.conn()
    aid = store.ingest.account_id("AXIS", "checking", last4)
    row = conn.execute("SELECT MAX(date) FROM transactions WHERE account_id = ? AND status = 'settled'", (aid,)).fetchone()
    return date.fromisoformat(row[0][:10]) if row and row[0] else None


def mark_full_history(last4: str) -> "str | None":
    conn = store.conn()
    return store.ingest.mark_full_history(conn, store.ingest.account_id("AXIS", "checking", last4))


def balance_off(last4: str) -> bool:
    """True when the website's balance and the saved rows still disagree (txdb reconcile, "current")."""
    conn = store.conn()
    aid = store.ingest.account_id("AXIS", "checking", last4)
    return any(p["kind"] == "current" and p["account"] == aid for p in store.queries.reconcile(conn, "AXIS"))


def write_balance(last4: str, balance: float | None) -> None:
    """Leaves the saved balance alone when the new one couldn't be read."""
    conn = store.conn()
    store.ingest.set_balance(conn, store.ingest.ensure_account(conn, "AXIS", "checking", last4), balance)


def write_status(stage: str, message: str = "", digits: int | None = None, auto: bool = False) -> None:
    status = {"stage": stage, "message": message, "qr": "", "card": "", "step": "",
              "updated": datetime.now().isoformat(timespec="milliseconds")}
    if digits is not None:
        status["digits"] = digits  # how many OTP boxes the widget should show
    if auto:
        status["auto"] = True  # the code comes from the SMS (clipboard); the widget waits before showing boxes
    atomic_write_json(config.OUTPUT_DIR / STATUS_FILE, status, mode=0o644)
