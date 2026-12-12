"""Axis credit cards. Every run lists all credit cards in the CARDS menu, so a
new card is found with no config change. The card details are not read yet:
for now each card's pages are saved (output/debug/, private) so the reader can
be built from real selectors. Never stops the run: failures are logged."""
import re
from contextlib import suppress
from datetime import date

from playwright.sync_api import Page

from . import config, popups
from .guard import atomic_write_json, card_tab_allowed, dump, log_note, read_json_list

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


def _watch(tab: Page) -> None:
    """Logs what the card site does in its tab. Only listens: no clicks, no reloads.
    The one-time ssoId in the link is masked in every log line."""
    def short(url: str) -> str:
        return re.sub(r"ssoId=[^&]+", "ssoId=***", url)[:160]
    tab.on("response", lambda r: log_note("CARDRESP", f"{r.status} {r.request.method} {short(r.url)}")
           if "axis" in r.url else None)
    tab.on("console", lambda m: log_note("CARDCON", f"{m.type}: {m.text[:200]}")
           if m.type in ("error", "warning") else None)
    tab.on("pageerror", lambda e: log_note("CARDERR", str(e)[:300]))
    tab.on("framenavigated", lambda f: log_note("CARDNAV", short(f.url)) if f == tab.main_frame else None)
    log_note("CARDTAB", f"url at once: {short(tab.url)}")
    with suppress(Exception):
        info = tab.evaluate("() => ({opener: !!window.opener, webdriver: navigator.webdriver, ua: navigator.userAgent})")
        log_note("CARDTAB", f"opener={info['opener']} webdriver={info['webdriver']} ua={info['ua'][:60]}")


def _wait_new_tab(page: Page, seen: list, before: int, seconds: int = 90) -> Page | None:
    """The card site opens in a new tab, often well over 25 s after the click.
    `seen` is filled by a context "page" listener, so a late tab is never missed."""
    for _ in range(seconds * 2):
        if len(seen) > before:
            new = seen[-1]
            _watch(new)
            with suppress(Exception):
                new.wait_for_load_state("domcontentloaded", timeout=60000)
            with suppress(Exception):
                new.wait_for_load_state("networkidle", timeout=30000)
            log_note("CARDTAB", f"url after load: {re.sub(r'ssoId=[^&]+', 'ssoId=***', new.url)[:160]}")
            return new
        page.wait_for_timeout(500)
    return None


def open_card(page: Page, index: int, last4: str) -> Page | None:
    """Opens one credit card and returns the new tab that shows it (Axis opens
    the card site in a new tab with its own UI). Tries the card in the CARDS
    menu first, then the dashboard's CREDIT CARDS tab. Returns None when no
    click opens a tab: the main page then still shows the savings account,
    which must never be saved as the card."""
    ctx = page.context
    seen: list = []
    ctx.on("page", lambda p: seen.append(p))  # a plain function: Playwright cannot wrap list.append
    # Found by the card number, never by position: the Debit Cards box ("Apply")
    # has the same tile class and comes first, so nth(index) opened the debit side.
    flyout = lambda: page.locator("app-cards-flyout")
    targets = [
        ("number", lambda: flyout().get_by_text(re.compile(rf"X{{4}}-{last4}\b")).first),
        ("name", lambda: page.locator(CARD_OPEN).filter(has_text=last4).locator(".card-type").first),
        ("row", lambda: page.locator(CARD_OPEN).filter(has_text=last4).first),
        ("tile", lambda: page.locator(CARD_TILE).filter(has_text=last4).first),
        ("image", lambda: page.locator(CARD_TILE).filter(has_text=last4).locator("app-mx-img").first),
    ]
    for name, target in targets:
        if seen:  # a tab from an earlier click came late: use it, do not click again
            log_note("CARDS", f"****{last4} card tab came late: {masked(seen[-1].url)}")
            return _wait_new_tab(page, seen, 0, 5)
        with suppress(Exception):
            open_menu(page)
        before = len(seen)
        try:
            t = target()
            t.scroll_into_view_if_needed(timeout=5000)
            t.click(timeout=8000)
        except Exception as exc:
            log_note("CARDS", f"****{last4} {name} click failed: {exc!r}"[:300])
            continue
        new = _wait_new_tab(page, seen, before)
        if new is not None:
            log_note("CARDS", f"****{last4} opened in a new tab by the {name} click: {masked(new.url)}")
            return new
        log_note("CARDS", f"****{last4} {name} click opened no tab")
    # Fallback: the dashboard's CREDIT CARDS tab, then the card listed there.
    with suppress(Exception):
        popups.dismiss(page)
        page.locator("#navList0, [id^='navList']").filter(has_text=re.compile("dashboard", re.I)).first.click(timeout=10000)
        page.wait_for_timeout(5000)
        page.get_by_text(re.compile(r"^\s*CREDIT CARDS\s*$", re.I)).first.click(timeout=10000)
        page.wait_for_timeout(4000)
        before = len(seen)
        page.get_by_text(re.compile(last4)).first.click(timeout=10000)
        new = _wait_new_tab(page, seen, before)
        if new is not None:
            log_note("CARDS", f"****{last4} opened in a new tab from the dashboard: {masked(new.url)}")
            return new
    log_note("CARDS", f"****{last4}: no click opened the card tab")
    print("card page saved:", dump(page, config.OUTPUT_DIR, f"card-{last4}-not-opened"), flush=True)
    return None


_OLIVE = re.compile(r"https://olive\.axis\.bank\.in/.*")


def masked(url: str) -> str:
    """A URL for the log: the query string (it holds the one-time ssoId) is removed."""
    return re.sub(r"[?#].*$", "", url or "")[:120]

def card_click(page: Page, index: int, last4: str) -> str | None:
    page.locator(f"text=/{last4}/").first.click()  # or your existing selector

def card_link(page: Page, index: int, last4: str) -> str | None:
    """The card's one-time link, for the default browser. No card tab is opened
    here: the page's window.open call is recorded instead, so the card is never
    loaded (and never closed mid-load) in the automated window. The one-time
    link is then opened once, in plain Chrome. Returns None when no link was
    seen. The link is never logged."""
    context = page.context
    captured: list[str] = []

    def stop(route):  # the card site is never loaded in this window: every request is aborted
        if not captured:
            captured.append(route.request.url)  # the first link is the one kept
        route.abort()

    context.route(_OLIVE, stop)  # stays on for the rest of the run (no unroute): a later navigation is aborted too
    try:
        open_menu(page)
        page.evaluate("() => { window.__axisOpened = []; window.open = (u) => { window.__axisOpened.push(String(u)); return null; }; }")
        flyout = page.locator("app-cards-flyout")
        target = flyout.get_by_text(re.compile(rf"X{{4}}-{last4}\b")).first
        target.scroll_into_view_if_needed(timeout=5000)
        target.click(timeout=8000)
        for _ in range(40):  # up to 20 s for the page's call
            opened = page.evaluate("() => window.__axisOpened || []")
            if opened:
                captured.append(str(opened[-1]))
                break
            page.wait_for_timeout(500)
    except Exception as exc:
        log_note("CARDS", f"****{last4} link not read: {exc!r}"[:200])
    return captured[0] if captured else None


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
    # The card tab must stay open while it is read: the page guard closes other new tabs.
    with card_tab_allowed():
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


def _save_text(page: Page, name: str) -> None:
    """The page's visible text next to its dump, private (for the card reader)."""
    with suppress(Exception):
        path = config.OUTPUT_DIR / "debug" / f"{date.today():%Y%m%d}-{name}.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(page.url + "\n\n" + page.locator("body").inner_text(), encoding="utf-8")
        path.chmod(0o600)


def _save_tabs(page: Page, last4: str) -> None:
    page.wait_for_timeout(8000)
    popups.dismiss(page)
    print("card page saved:", dump(page, config.OUTPUT_DIR, f"card-{last4}"), flush=True)
    _save_text(page, f"card-{last4}")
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
            _save_text(page, f"card-{last4}-{re.sub(r'[^a-z0-9]+', '-', label.lower())}")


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
