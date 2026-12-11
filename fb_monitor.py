import json, os, re, sys, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

CITY = os.getenv("FB_CITY", "boise")
QUERY = os.getenv("FB_QUERY", "tailfin rack")
MAX_PRICE = os.getenv("FB_MAX_PRICE", "250")
MUST_CONTAIN = os.getenv("FB_MUST_CONTAIN", "tailfin").lower()
NTFY_TOPIC = os.environ["NTFY_TOPIC"]
SEEN_FILE = Path("seen/seen.json")

BASE = f"https://www.facebook.com/marketplace/{CITY}/search?query={QUERY.replace(' ', '%20')}&maxPrice={MAX_PRICE}&sortBy=creation_time_descend&exact=false"
URLS = [
    BASE + "&deliveryMethod=shipping",  # nationwide, shipped items
    BASE + "&radius=500",               # widest local radius
]


def notify(title, body, click=None):
    req = urllib.request.Request(
        f"https://ntfy.sh/{NTFY_TOPIC}",
        data=body.encode(),
        headers={"Title": title, **({"Click": click} if click else {})},
    )
    urllib.request.urlopen(req, timeout=15)


def main():
    seen = set(json.loads(SEEN_FILE.read_text())) if SEEN_FILE.exists() else set()
    first_run = not SEEN_FILE.exists()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(
            storage_state="state.json",
            viewport={"width": 1280, "height": 1600},
            locale="en-US",
        )
        page = ctx.new_page()
        items = []
        for url in URLS:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(6000)

            if "login" in page.url or "checkpoint" in page.url:
                notify("FB monitor: session blocked", f"Landed on {page.url}. Refresh FB_STATE secret.")
                sys.exit(1)

            for _ in range(3):  # scroll to load more
                page.mouse.wheel(0, 3000)
                page.wait_for_timeout(1500)

            items += page.eval_on_selector_all(
                "a[href*='/marketplace/item/']",
                "els => els.map(e => ({href: e.href, text: e.innerText}))",
            )
        browser.close()

    found = {}
    for it in items:
        m = re.search(r"/marketplace/item/(\d+)", it["href"])
        if m and MUST_CONTAIN in it["text"].lower():
            found[m.group(1)] = " | ".join(it["text"].split("\n")[:3])

    print(f"{len(items)} links, {len(found)} matching, {len(set(found) - seen)} new")
    if not items:
        notify("FB monitor: 0 results parsed", "Possible block or markup change.")
        sys.exit(1)

    if not first_run:
        for iid in set(found) - seen:
            notify("New Tailfin listing", found[iid], f"https://www.facebook.com/marketplace/item/{iid}/")

    SEEN_FILE.parent.mkdir(exist_ok=True)
    SEEN_FILE.write_text(json.dumps(sorted(seen | set(found))))


if __name__ == "__main__":
    main()
