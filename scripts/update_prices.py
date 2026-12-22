#!/usr/bin/env python3
"""
Fetches current US retail prices for each component in prices.json via SerpApi
Google Shopping and appends a new dated snapshot without overwriting history.
Requires only Python 3 standard library + SERPAPI_KEY env var.
"""
import datetime
import json
import os
import re
import time
import urllib.parse
import urllib.request

DATA_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "prices.json")
API_KEY = os.environ.get("SERPAPI_KEY", "").strip()

PREFERRED_STORES = (
    "best buy", "newegg", "walmart", "target", "amazon", "b&h",
    "micro center", "nzxt", "corsair", "hp", "dell", "asus", "gigabyte"
)

def parse_price(raw):
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return round(float(raw), 2) if raw > 0 else None
    m = re.search(r"([0-9][0-9,]*(?:\.[0-9]{1,2})?)", str(raw))
    if not m:
        return None
    val = float(m.group(1).replace(",", ""))
    return round(val, 2) if val > 0 else None

def fetch_shopping_price(query):
    params = urllib.parse.urlencode({
        "engine": "google_shopping",
        "q": query,
        "gl": "us",
        "hl": "en",
        "api_key": API_KEY,
    })
    url = f"https://serpapi.com/search.json?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "BuildVault-Updater/1.0"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    results = data.get("shopping_results") or []
    candidates = []
    for item in results:
        price = parse_price(item.get("extracted_price") or item.get("price"))
        if not price or price < 10:
            continue
        source = str(item.get("source") or "").strip()
        title = str(item.get("title") or "").strip()
        # Skip obvious accessories/cables/refurbished/used when looking for retail
        low_t = title.lower()
        if any(bad in low_t for bad in ("refurb", "used", "open box", "open-box", "pre-owned", "cable", "bracket", "screw", "stand only")):
            continue
        is_pref = any(s in source.lower() for s in PREFERRED_STORES)
        candidates.append((0 if is_pref else 1, price, source, title))

    if not candidates:
        return None
    candidates.sort(key=lambda x: (x[0], x[1]))
    _, price, source, title = candidates[0]
    return price, source, title

def main():
    if not API_KEY:
        print("SERPAPI_KEY is not set. Skipping live price fetch.")
        return

    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    today = datetime.date.today().isoformat()
    now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    now_ms = int(time.time() * 1000)
    updated_count = 0

    for idx, part in enumerate(data.get("parts", [])):
        query = part.get("searchQuery") or part.get("model")
        try:
            hit = fetch_shopping_price(query)
        except Exception as exc:
            print(f"[WARN] {part['id']} failed: {exc}")
            continue

        if not hit:
            print(f"[SKIP] {part['id']}: no clean retail match found")
            continue

        price, source, title = hit
        snap_id = f"ph-auto-{today}-{part['id']}"
        hist = part.setdefault("priceHistory", [])
        # Avoid duplicate auto snapshots on the same date
        if any(h.get("id") == snap_id for h in hist):
            print(f"[OK] {part['id']}: snapshot for {today} already exists")
            continue

        hist.append({
            "id": snap_id,
            "date": today,
            "retailPrice": price,
            "usedPrice": None,
            "source": source or "Google Shopping",
            "condition": "New (auto-fetched)",
            "note": f"Auto-fetched via SerpApi: {title[:90]}",
            "timestamp": now_ms + idx,
        })
        part["retailPrice"] = price
        updated_count += 1
        print(f"[UPDATED] {part['id']}: ${price:,.2f} ({source})")
        time.sleep(0.5)

    if updated_count > 0:
        data["lastAutoUpdated"] = now_iso
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        print(f"Saved {updated_count} new snapshot(s) to prices.json")
    else:
        print("No new snapshots added.")

if __name__ == "__main__":
    main()
