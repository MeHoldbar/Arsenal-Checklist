#!/usr/bin/env python3
"""Fetches platinum prices from warframe.market and writes prices.json.

Runs on GitHub (see .github/workflows/prices.yml). Needs no packages.
To price more things later (relics, mods, arcanes, ...), add a line to GROUPS.
Price = median of the lowest 5 sell orders from players who are online (PC).
"""
import json, os, re, statistics, sys, time, urllib.request, urllib.error

BASE = "https://api.warframe.market/v2"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "prices.json")
DELAY = 0.5      # seconds between requests (the API limit is not published, so stay gentle)
RETRIES = 4

# group name -> function that says whether an item belongs to it (name is the English item name)
GROUPS = {
    "prime":  lambda n: " Prime" in n,        # prime parts, prime blueprints and prime sets
    # "relic": lambda n: n.endswith(" Relic"),
    # "arcane": lambda n: n.startswith("Arcane "),
}
ENABLED = ["prime"]

def get(path):
    last = None
    for i in range(RETRIES):
        req = urllib.request.Request(BASE + path, headers={
            "Platform": "pc", "Language": "en", "Accept": "application/json",
            "User-Agent": "arsenal-checklist price job (github pages)"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(2 ** (i + 1))
                continue
            raise
        except Exception as e:  # network hiccup
            last = e
            time.sleep(2 ** (i + 1))
    raise last

def sells(payload):
    """Platinum prices of online sell orders, lowest first. Accepts the shapes the API may return."""
    d = payload.get("data", payload)
    orders = d.get("sell", []) if isinstance(d, dict) else [o for o in d if o.get("type") == "sell"]
    out = []
    for o in orders:
        u = o.get("user") or {}
        if o.get("visible", True) and u.get("status", "ingame") in ("ingame", "online") and isinstance(o.get("platinum"), (int, float)):
            out.append(o["platinum"])
    return sorted(out)

def price(prices):
    low = prices[:5]
    return round(statistics.median(low), 1) if low else None

def main():
    items = get("/items")["data"]
    todo = []
    for it in items:
        name = (it.get("i18n", {}).get("en", {}) or {}).get("name") or it.get("name")
        if name and it.get("slug") and any(GROUPS[g](name) for g in ENABLED):
            todo.append((name, it["slug"]))
    print(f"{len(todo)} items to price", flush=True)
    old = {}
    try:
        old = json.load(open(OUT, encoding="utf8")).get("p", {})
    except Exception:
        pass
    new, failed = {}, 0
    for name, slug in todo:
        try:
            p = price(sells(get(f"/orders/item/{slug}/top")))
            if p is not None:
                new[name] = p
            elif name in old:
                new[name] = old[name]          # nobody selling right now: keep the last known price
        except Exception as e:
            failed += 1
            if name in old:
                new[name] = old[name]
            print("failed:", name, e, file=sys.stderr)
        time.sleep(DELAY)
    if failed > len(todo) * 0.5:
        sys.exit("more than half of the requests failed, keeping the old prices.json")
    json.dump({"updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "p": new},
              open(OUT, "w", encoding="utf8"), ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    print(f"wrote {len(new)} prices, {failed} failed")

if __name__ == "__main__":
    main()
