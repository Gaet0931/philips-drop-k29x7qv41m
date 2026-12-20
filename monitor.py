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


def fetch_products(url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return set(PRODUCT_RE.findall(r.text))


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
