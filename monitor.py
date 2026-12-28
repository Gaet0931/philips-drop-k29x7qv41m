"""Alert when new products appear on Philips pages. Sends a push via ntfy.sh."""
import json
import os
import re
import sys
import time
from pathlib import Path

import requests

# Pages to watch. Add more here.
URLS = [
    "https://www.home-appliances.philips/fr/fr/search/5500",
    "https://www.home-appliances.philips/fr/fr/search/reconditionn%C3%A9",
]

STATE_FILE = Path("seen.json")
COUNTS_KEY = "__counts__"  # last "N résultats" seen per URL
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "").strip()
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "fr-FR,fr;q=0.9",
}
PRODUCT_RE = re.compile(r'/fr/fr/p/([A-Za-z0-9_\-]+)')
COUNT_RE = re.compile(r"(\d+)\s+r[ée]sultat", re.I)
BLOCKED_WORDS = ("access denied", "forbidden", "captcha", "just a moment", "robot")
LINK_SEL = 'a[href*="/fr/fr/p/"]'


def notify(title, message, click=None):
    if not NTFY_TOPIC:
        print("NTFY_TOPIC not set, skipping notification:", title, message)
        return
    headers = {"Title": title.encode("utf-8"), "Priority": "high", "Tags": "bell"}
    if click:
        headers["Click"] = click
    requests.post(
        f"https://ntfy.sh/{NTFY_TOPIC}",
        data=message.encode("utf-8"),
        headers=headers,
        timeout=15,
    )


def extract(html):
    return set(PRODUCT_RE.findall(html))


def expected_count(title):
    m = COUNT_RE.search(title or "")
    return int(m.group(1)) if m else None


def fetch_plain(url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    t = re.search(r"<title>(.*?)</title>", r.text, re.S)
    title = t.group(1).strip() if t else ""
    print(f"[plain] status={r.status_code} bytes={len(r.text)} title={title[:80]}")
    return extract(r.text), expected_count(title)


def page_codes(page):
    hrefs = page.eval_on_selector_all(
        LINK_SEL, "els => els.map(e => e.getAttribute('href'))"
    )
    return set(PRODUCT_RE.findall(" ".join(h for h in hrefs if h)))


def settle(page):
    page.wait_for_timeout(1500)
    try:
        page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:
        pass


def click_page_number(page, n):
    """Click the numbered pagination control for page n. True if clicked."""
    pattern = re.compile(rf"^\s*(page\s*)?{n}\s*$", re.I)
    for role in ("link", "button"):
        try:
            loc = page.get_by_role(role, name=pattern)
            if loc.count() and loc.first.is_visible():
                loc.first.click(timeout=4000)
                return True
        except Exception:
            pass
    return False


def load_all(page, url, expected):
    """Walk through the numbered result pages, collecting products from each."""
    collected = page_codes(page)
    for n in range(2, 11):
        if expected and len(collected) >= expected:
            break
        before = len(collected)

        # Strategy 1: click the page number at the bottom of the list.
        if click_page_number(page, n):
            settle(page)
            collected |= page_codes(page)

        # Strategy 2: open the page directly (?currentPage=N, 0-based).
        if len(collected) == before:
            sep = "&" if "?" in url else "?"
            try:
                page.goto(f"{url}{sep}currentPage={n - 1}",
                          wait_until="domcontentloaded", timeout=60000)
                page.wait_for_selector(LINK_SEL, timeout=15000)
                settle(page)
                collected |= page_codes(page)
            except Exception:
                pass

        print(f"[browser] after page {n}: {len(collected)} products")
        if len(collected) == before:
            break
    return collected


def fetch_browser(url):
    """Returns (products, ok, expected_count)."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(user_agent=HEADERS["User-Agent"], locale="fr-FR")
        page = ctx.new_page()
        resp = page.goto(url, wait_until="domcontentloaded", timeout=60000)
        status = resp.status if resp else None
        try:
            page.wait_for_selector(LINK_SEL, timeout=25000)
        except Exception:
            print("[browser] no product links appeared within 25s")
        title = page.title()
        expected = expected_count(title)
        found = load_all(page, url, expected)
        html_start = page.content()[:2000]
        browser.close()

    print(
        f"[browser] status={status} title={title[:80]!r} "
        f"expected={expected} found={len(found)}"
    )
    low = (title + " " + html_start).lower()
    ok = status == 200 and not any(w in low for w in BLOCKED_WORDS)
    return found, ok, expected


def fetch_products(url):
    """Returns (products, ok, expected_count)."""
    try:
        found, expected = fetch_plain(url)
        if found:
            return found, True, expected
    except Exception as e:
        print(f"[plain] failed: {e}")
    print("[info] plain request found nothing, trying headless browser")
    try:
        return fetch_browser(url)
    except Exception as e:
        print(f"[browser] failed: {e}")
        return set(), False, None


def main():
    seen = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}
    counts = seen.setdefault(COUNTS_KEY, {})
    changed = False

    for url in URLS:
        current, ok, expected = fetch_products(url)
        if not ok:
            print(f"[warn] could not load {url} reliably, keeping previous state")
            continue

        known = url in seen
        previous = set(seen.get(url, []))
        new = sorted(current - previous)
        print(f"{url}: {len(current)} products, {len(new)} new")
        if expected and len(current) < expected:
            print(f"[warn] page says {expected} results but only {len(current)} loaded")

        if not known:
            msg = f"Watching {len(current)} products on {url}"
            if expected and expected != len(current):
                msg += f" (page says {expected} results)"
            notify("Philips monitor started", msg, click=url)
        else:
            for code in new:
                link = f"https://www.home-appliances.philips/fr/fr/p/{code}"
                notify("New Philips product!", f"{code}\n{link}", click=link)
            # Safety net: result count went up but we could not see the new item.
            old_count = counts.get(url)
            if expected and old_count and expected > old_count and not new:
                notify(
                    "Philips: more results",
                    f"Result count went from {old_count} to {expected} on {url}",
                    click=url,
                )

        if expected:
            counts[url] = expected
        seen[url] = sorted(current | previous)
        changed = True

    if changed:
        STATE_FILE.write_text(json.dumps(seen, indent=2))


if __name__ == "__main__":
    sys.exit(main())
