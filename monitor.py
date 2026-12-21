"""Alert when new products appear on Philips pages. Sends a push via ntfy.sh."""
import json
import os
import re
import sys
from pathlib import Path

import requests

# Pages to watch. Add more (e.g. a refurbished / "reconditionné" page) here.
URLS = [
    "https://www.home-appliances.philips/fr/fr/search/5500",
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
    found = extract(r.text)
    if not found:
        print("[plain] body start:", r.text[:300].replace("\n", " "))
    return found


def fetch_browser(url):
    """Fallback: load the page in headless Chromium so JavaScript runs."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(
            user_agent=HEADERS["User-Agent"], locale="fr-FR"
        )
        page = ctx.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_selector('a[href*="/fr/fr/p/"]', timeout=25000)
        except Exception:
            print("[browser] no product links appeared within 25s")
        html = page.content()
        print(f"[browser] title={page.title()[:80]!r} bytes={len(html)}")
        browser.close()
    return extract(html)


def fetch_products(url):
    try:
        found = fetch_plain(url)
        if found:
            return found
    except Exception as e:
        print(f"[plain] failed: {e}")
    print("[info] plain request found nothing, trying headless browser")
    return fetch_browser(url)


def main():
    first_run = not STATE_FILE.exists()
    seen = {} if first_run else json.loads(STATE_FILE.read_text())
    changed = False

    for url in URLS:
        try:
            current = fetch_products(url)
        except Exception as e:
            print(f"[warn] could not fetch {url}: {e}")
            continue

        if not current:
            # Don't overwrite state if the page came back empty / blocked.
            print(f"[warn] no products found on {url} (blocked or page changed?)")
            continue

        previous = set(seen.get(url, []))
        new = sorted(current - previous)
        print(f"{url}: {len(current)} products, {len(new)} new")

        if previous and new:
            for code in new:
                link = f"https://www.home-appliances.philips/fr/fr/p/{code}"
                notify("New Philips product!", f"{code}\n{link}", click=link)
        elif not previous:
            notify(
                "Philips monitor started",
                f"Watching {len(current)} products on {url}",
                click=url,
            )

        seen[url] = sorted(current | previous)
        changed = True

    if changed:
        STATE_FILE.write_text(json.dumps(seen, indent=2))


if __name__ == "__main__":
    sys.exit(main())
