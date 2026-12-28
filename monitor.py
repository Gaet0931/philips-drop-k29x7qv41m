"""Alert when new products appear on Philips pages. Sends a push via ntfy.sh."""
import json
import os
import re
import sys
from pathlib import Path

import requests

# Pages to watch. Add more here.
URLS = [
    "https://www.home-appliances.philips/fr/fr/search/5500",
    "https://www.home-appliances.philips/fr/fr/search/reconditionn%C3%A9",
]

STATE_FILE = Path("seen.json")
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "").strip()
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "fr-FR,fr;q=0.9",
}
PRODUCT_RE = re.compile(r'/fr/fr/p/([A-Za-z0-9_\-]+)')
BLOCKED_WORDS = ("access denied", "forbidden", "captcha", "just a moment", "robot")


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


def fetch_plain(url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    title = re.search(r"<title>(.*?)</title>", r.text, re.S)
    print(
        f"[plain] status={r.status_code} bytes={len(r.text)} "
        f"title={title.group(1).strip()[:80] if title else None}"
    )
    return extract(r.text)


def fetch_browser(url):
    """Load the page in headless Chromium so JavaScript runs.

    Returns (products, page_loaded_ok). An empty set with page_loaded_ok=True
    means the page really has no products right now.
    """
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(user_agent=HEADERS["User-Agent"], locale="fr-FR")
        page = ctx.new_page()
        resp = page.goto(url, wait_until="domcontentloaded", timeout=60000)
        status = resp.status if resp else None
        try:
            page.wait_for_selector('a[href*="/fr/fr/p/"]', timeout=25000)
        except Exception:
            print("[browser] no product links appeared within 25s")
        html = page.content()
        title = page.title()
        browser.close()

    print(f"[browser] status={status} title={title[:80]!r} bytes={len(html)}")
    found = extract(html)
    low = (title + " " + html[:2000]).lower()
    ok = status == 200 and not any(w in low for w in BLOCKED_WORDS)
    return found, ok


def fetch_products(url):
    """Returns (products, ok). ok=False means we could not trust the result."""
    try:
        found = fetch_plain(url)
        if found:
            return found, True
    except Exception as e:
        print(f"[plain] failed: {e}")
    print("[info] plain request found nothing, trying headless browser")
    try:
        return fetch_browser(url)
    except Exception as e:
        print(f"[browser] failed: {e}")
        return set(), False


def main():
    seen = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}
    changed = False

    for url in URLS:
        current, ok = fetch_products(url)
        if not ok:
            print(f"[warn] could not load {url} reliably, keeping previous state")
            continue

        known = url in seen
        previous = set(seen.get(url, []))
        new = sorted(current - previous)
        print(f"{url}: {len(current)} products, {len(new)} new")

        if not known:
            notify(
                "Philips monitor started",
                f"Watching {len(current)} products on {url}",
                click=url,
            )
        else:
            for code in new:
                link = f"https://www.home-appliances.philips/fr/fr/p/{code}"
                notify("New Philips product!", f"{code}\n{link}", click=link)

        seen[url] = sorted(current | previous)
        changed = True

    if changed:
        STATE_FILE.write_text(json.dumps(seen, indent=2))


if __name__ == "__main__":
    sys.exit(main())
