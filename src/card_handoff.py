"""Logs into Axis, then triggers the card handoff exactly once by clicking
the credit card on the logged-in cards page, and watches the resulting
olive.axis.bank.in/?ssoId=... tab for the anti-automation guard
(/link-broken?code=...) and for stalls -- without ever navigating the
single-use handoff URL directly."""
import os
import sys
import time

from patchright.sync_api import sync_playwright  # drop-in for playwright.sync_api

from . import browser, cards, config, login, popups
from .guard import RunLog, read_line

NON_INTERACTIVE = os.environ.get("AXIS_NON_INTERACTIVE", "").strip().lower() in {"1", "true", "yes"}

WATCH_SECONDS = 30


def _is_guard(url: str) -> bool:
    return "/link-broken" in url


def _watch_tabs(context, last4: str) -> None:
    """Snapshot all open tabs every few seconds for WATCH_SECONDS.

    Uses only polling of context.pages -- no console listeners, no route
    interception, no expose_function, no add_init_script anywhere in this
    flow (those reintroduce the CDP leaks Patchright exists to fix).
    """
    deadline = time.monotonic() + WATCH_SECONDS
    while time.monotonic() < deadline:
        snap = " | ".join(f"tab[{i}]={p.url}" for i, p in enumerate(context.pages))
        print(f"****{last4}: {snap}", flush=True)
        time.sleep(5)


def run() -> int:
    runlog = RunLog.start("AXIS-CARD", config.OUTPUT_DIR)
    code = 1
    try:
        with sync_playwright() as p:
            context, page = browser.open_chrome(p)

            # ---- 1. Login flow (must precede anything card-related) ----
            login.open_login_page(page)

            # Cheap pre-flight on the Axis page itself: no olive navigation,
            # no token burn. Confirms Patchright is hiding automation signals
            # before we spend a single-use ssoId.
            if page.evaluate("navigator.webdriver") is True:
                print("Pre-flight FAILED: navigator.webdriver is exposed.", flush=True)
                return 1
            print("Pre-flight OK: webdriver hidden.", flush=True)

            login.login(page)
            popups.dismiss(page)

            # ---- 2. Cards list (only reachable while logged in) ----
            found = cards.list_cards(page)
            cards.note_new(found)
            print(
                f"{len(found)} credit card(s): "
                + ", ".join(f"****{c['last4']}" for c in found),
                flush=True,
            )
            if not found:
                print("No credit card is listed on the Axis site.", flush=True)
                return 1

            # ---- 3. Card handoff: ONE click, ONE attempt ----
            last4 = found[0]["last4"]
            print(f"****{last4}: clicking card (one attempt, no retries)...", flush=True)

            handoff_new_tab = True  # set False if the handoff navigates in-place
            if handoff_new_tab:
                with context.expect_page(timeout=30_000) as pop_info:
                    cards.card_click(page, 0, last4)
                olive = pop_info.value
            else:
                with page.expect_navigation(timeout=30_000):
                    cards.card_click(page, 0, last4)
                olive = page

            # ---- 4. Observe the handoff tab ----
            olive.bring_to_front()
            olive.on(
                "framenavigated",
                lambda f: print(f"****{last4}: nav -> {f.url}", flush=True)
                if f.url.startswith("http") else None,
            )

            olive.wait_for_load_state("domcontentloaded", timeout=60_000)
            page.wait_for_timeout(15_000)  # let delayed guard probes run

            if _is_guard(olive.url):
                print(f"****{last4}: GUARD FIRED -> {olive.url}", flush=True)
            elif "dashboard" in olive.url:
                print(f"****{last4}: handoff reached dashboard OK -> {olive.url}", flush=True)
            else:
                print(f"****{last4}: handoff paused at -> {olive.url}", flush=True)
                print(
                    "    (ssoId is single-use: this attempt is spent; "
                    "mint a fresh token for the next run.)",
                    flush=True,
                )

            _watch_tabs(context, last4)

            if not NON_INTERACTIVE:
                read_line(
                    "Check the browser tab, then press Enter to exit: ",
                    hidden=False,
                    timeout=3600,
                )

        code = 0
        return 0
    finally:
        runlog.finish("done" if code == 0 else "error", "axis-card run ended", code)


if __name__ == "__main__":
    sys.exit(run())