"""Axis credit cards. Every run lists all credit cards in the CARDS menu, so a
new card is found with no config change. The card details are not read yet:
for now each card's pages are saved (output/debug/, private) so the reader can
be built from real selectors. Never stops the run: failures are logged."""
import re
from contextlib import suppress
from datetime import date

from playwright.sync_api import Page

from . import config, popups
from .guard import atomic_write_json, dump, log_note, read_json_list

CARDS_NAV = "#navList5"
DEPOSITS_NAV = "#navList2"  # FDRD: fixed and recurring deposits
CARD_TILE = "app-cards-flyout .dbcard-container"
CARD_OPEN = "[id$='CC_CCLANDP']"
KNOWN_FILE = "axis_cards.json"
_NUMBER_RE = re.compile(r"\b\d{4}-X{4}-X{4}-(\d{4})\b")
_TAB_RE = re.compile(r"transactions|statement|unbilled|billed", re.I)


def open_menu(page: Page) -> None:
    """Opens the CARDS flyout. The nav item toggles, so it is not clicked when the
    flyout is already open (a second click closed it and blocked the card click)."""
    popups.dismiss(page)
    flyout = page.locator("app-cards-flyout").first
    with suppress(Exception):
        if flyout.is_visible() and page.locator(CARD_OPEN).first.is_visible():
            return
    page.locator(CARDS_NAV).click(timeout=15000)
    flyout.wait_for(state="visible", timeout=20000)


def open_card(page: Page, index: int, last4: str) -> Page | None:
    """Opens one card from the flyout and returns the page that shows it.
    The card can open in a new tab (Axis asks for pop-ups to be allowed), so a
    new tab is caught. Returns None when the click opens nothing: the main page
    then still shows the savings account, which must not be saved as the card."""
    open_menu(page)
    # Found by the card number, never by position: the Debit Cards box ("Apply")
    # has the same tile class and comes first, so nth(index) opened the debit side.
    number = page.locator("app-cards-flyout").get_by_text(re.compile(rf"X{{4}}-{last4}\b")).first
    row = page.locator(CARD_OPEN).filter(has_text=last4).first
    targets = [number, row]
    ctx = page.context
    for target in targets:
        before_url, before_pages = page.url, len(ctx.pages)
        with suppress(Exception):
            target.scroll_into_view_if_needed(timeout=5000)
            target.click(timeout=8000)
        for _ in range(20):  # up to 10 s for a new tab or a page change
            if len(ctx.pages) > before_pages:
                new = ctx.pages[-1]
                with suppress(Exception):
                    new.wait_for_load_state("domcontentloaded", timeout=30000)
                log_note("CARDS", f"card {index} opened in a new tab: {new.url[:120]}")
                return new
            flyout_open = page.locator("app-cards-flyout").first.is_visible()
            if page.url != before_url or not flyout_open:
                page.wait_for_timeout(4000)
                if page.locator("body").inner_text().count(last4) > 0:
                    log_note("CARDS", f"card {index} opened here: {page.url[:120]}")
                    return page
                break
            page.wait_for_timeout(500)
        open_menu(page)
    log_note("CARDS", f"card {index}: no click opened a card page")
    print("card flyout saved:", dump(page, config.OUTPUT_DIR, f"card-{index}-flyout"), flush=True)
    return None


def parse_cards(tiles: list[str]) -> list[dict]:
    """[{last4, name}] from the text of each credit card tile. Only the last 4 digits are kept."""
    out, seen = [], set()
    for text in tiles:
        m = _NUMBER_RE.search(text)
        if not m or m.group(1) in seen:
            continue
        seen.add(m.group(1))
        lines = [l.strip() for l in text.splitlines() if l.strip() and not _NUMBER_RE.search(l)]
        name = next((l for l in lines if "card" in l.lower()), lines[0] if lines else "")
        out.append({"last4": m.group(1), "name": name})
    return out


def list_cards(page: Page) -> list[dict]:
    open_menu(page)
    tiles = page.locator(CARD_TILE)
    return parse_cards([tiles.nth(i).inner_text() for i in range(tiles.count())])


def note_new(cards: list[dict]) -> list[str]:
    """Adds unseen cards to output/axis_cards.json; returns the last4 of the new ones."""
    path = config.OUTPUT_DIR / KNOWN_FILE
    known = read_json_list(path)
    have = {c.get("last4") for c in known}
    new = [c for c in cards if c["last4"] not in have]
    if new:
        today = date.today().isoformat()
        known += [{**c, "first_seen": today} for c in new]
        atomic_write_json(path, known)
        for c in new:
            print(f"New Axis credit card found: ****{c['last4']} ({c['name']})", flush=True)
    return [c["last4"] for c in new]


def _save_card_pages(page: Page, index: int, last4: str) -> None:
    card_page = open_card(page, index, last4)
    if card_page is None:
        return
    try:
        _save_tabs(card_page, last4)
    finally:
        if card_page is not page:
            with suppress(Exception):
                card_page.close()
            page.bring_to_front()


def _save_tabs(page: Page, last4: str) -> None:
    page.wait_for_timeout(8000)
    popups.dismiss(page)
    print("card page saved:", dump(page, config.OUTPUT_DIR, f"card-{last4}"), flush=True)
    tabs = page.locator("[role=tab], a, button").filter(has_text=_TAB_RE)
    labels = []
    for i in range(min(tabs.count(), 8)):
        with suppress(Exception):
            if tabs.nth(i).is_visible():
                labels.append((i, tabs.nth(i).inner_text().strip()[:40]))
    log_note("CARDS", f"****{last4} tabs: {[l for _, l in labels]}")
    for i, label in labels:
        with suppress(Exception):
            tabs.nth(i).click(timeout=8000)
            page.wait_for_timeout(6000)
            popups.dismiss(page)
            print("card page saved:", dump(page, config.OUTPUT_DIR, f"card-{last4}-{label}"), flush=True)


def snapshot_deposits(page: Page) -> None:
    """Saves the FDRD menu and each deposit it links to (for the FD reader)."""
    try:
        popups.dismiss(page)
        page.locator(DEPOSITS_NAV).click(timeout=15000)
        page.wait_for_timeout(6000)
        popups.dismiss(page)
        print("deposit page saved:", dump(page, config.OUTPUT_DIR, "fd-menu"), flush=True)
        items = page.locator("[id$='CLANDP'], .dbcard-container").filter(has_text=re.compile(r"deposit|FD|RD", re.I))
        for i in range(min(items.count(), 8)):
            with suppress(Exception):
                page.locator(DEPOSITS_NAV).click(timeout=10000)
                page.wait_for_timeout(4000)
                items.nth(i).click(timeout=8000)
                page.wait_for_timeout(6000)
                popups.dismiss(page)
                print("deposit page saved:", dump(page, config.OUTPUT_DIR, f"fd-{i}"), flush=True)
    except Exception as exc:
        log_note("FD", f"snapshot skipped: {exc!r}"[:200])


def run(page: Page) -> str:
    """Lists the cards, notes new ones and saves each card's pages. Returns a note for the summary line."""
    try:
        cards = list_cards(page)
    except Exception as exc:
        log_note("CARDS", f"card list not read: {exc!r}"[:200])
        return " (cards not read)"
    new = []
    try:
        new = note_new(cards)
    except Exception as exc:
        log_note("CARDS", f"axis_cards.json not updated: {exc!r}"[:200])
    for i, c in enumerate(cards):
        try:
            _save_card_pages(page, i, c["last4"])
        except Exception as exc:
            log_note("CARDS", f"****{c['last4']} skipped: {exc!r}"[:1000])
    snapshot_deposits(page)
    note = f" ({len(cards)} credit card{'s' if len(cards) != 1 else ''}"
    note += f", new: {', '.join('****' + n for n in new)})" if new else ")"
    return note
