#!/usr/bin/env python3
"""
Fetches current US retail prices for X93's 11 auto-tracked items in x93/prices.json
via SerpApi Google Shopping and appends a dated snapshot without overwriting history.
Skips multi-pack fans and the bundled iCUE hub (autoFetch: false).
Multiplies RAM single-kit price by multiplier: 2 for X93's 64GB (2x 32GB kits).
"""
import datetime
import json
import os
import re
import time
import urllib.parse
import urllib.request

DATA_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "x93", "prices.json")
API_KEY = os.environ.get("SERPAPI_KEY", "").strip()

PREFERRED_STORES = (
    "best buy", "newegg", "walmart", "target", "amazon", "b&h",
    "micro center", "corsair", "msi", "hyperx", "glorious", "samsung", "pny"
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
    req = urllib.request.Request(url, headers={"User-Agent": "X93Vault-Updater/1.0"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    results = data.get("shopping_results") or []
    candidates = []
    for item in results:
        price = parse_price(item.get("extracted_price") or item.get("price"))
        if not price or price < 15:
            continue
        source = str(item.get("source") or "").strip()
        title = str(item.get("title") or "").strip()
        low_t = title.lower()
        if any(bad in low_t for bad in ("refurb", "used", "open box", "open-box", "pre-owned", "cable", "bracket", "stand only")):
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
        print("SERPAPI_KEY is not set. Skipping live X93 price fetch.")
        return

    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    today = datetime.date.today().isoformat()
    now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    now_ms = int(time.time() * 1000)
    updated_count = 0

    for idx, part in enumerate(data.get("parts", [])):
        if not part.get("autoFetch", True):
            print(f"[SKIP] {part['id']}: autoFetch disabled (bundle/manual item)")
            continue
        query = part.get("searchQuery") or part.get("model")
        if not query:
            continue
        try:
            hit = fetch_shopping_price(query)
        except Exception as exc:
            print(f"[WARN] {part['id']} failed: {exc}")
            continue

        if not hit:
            print(f"[SKIP] {part['id']}: no clean retail match found")
            continue

        unit_price, source, title = hit
        mult = int(part.get("multiplier", 1) or 1)
        price = round(unit_price * mult, 2)
        snap_id = f"ph-x93-auto-{today}-{part['id']}"
        hist = part.setdefault("priceHistory", [])
        if any(h.get("id") == snap_id for h in hist):
            print(f"[OK] {part['id']}: snapshot for {today} already exists")
            continue

        mult_note = f" ({mult}x ${unit_price:,.2f}/kit)" if mult > 1 else ""
        hist.append({
            "id": snap_id,
            "date": today,
            "retailPrice": price,
            "usedPrice": None,
            "source": source or "Google Shopping",
            "condition": "New (auto-fetched)",
            "note": f"Auto-fetched via SerpApi{mult_note}: {title[:80]}",
            "timestamp": now_ms + idx,
        })
        part["retailPrice"] = price
        updated_count += 1
        print(f"[UPDATED] {part['id']}: ${price:,.2f} ({source}){mult_note}")
        time.sleep(0.5)

    if updated_count > 0:
        data["lastAutoUpdated"] = now_iso
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        print(f"Saved {updated_count} new X93 snapshot(s) to x93/prices.json")
    else:
        print("No new X93 snapshots added.")

if __name__ == "__main__":
    main()
