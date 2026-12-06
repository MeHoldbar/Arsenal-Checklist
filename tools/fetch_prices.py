#!/usr/bin/env python3
"""Fetches platinum prices from warframe.market and writes prices.json.

Runs on GitHub (see .github/workflows/prices.yml). Needs no packages.
To price more things later (relics, mods, arcanes, ...), add a line to GROUPS.
Price = what the item really sold for: the volume-weighted median of the daily sale medians
over the last 7 days (30, then 90 days when there are too few sales). Prices that rest on thin or
scattered sales are listed under "u" so the site can mark them with "~". If sales history is not
available, it falls back to the median of the lowest 5 sell orders (also marked "~").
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

def history(slug):
    """Daily closed-sale rows [(date, volume, median)], oldest first. Uses the v1 statistics endpoint."""
    req = urllib.request.Request("https://api.warframe.market/v1/items/%s/statistics" % slug, headers={
        "Platform": "pc", "Language": "en", "Accept": "application/json",
        "User-Agent": "arsenal-checklist price job (github pages)"})
    last = None
    for i in range(RETRIES):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                rows = json.load(r)["payload"]["statistics_closed"]["90days"]
            return [(x["datetime"][:10], x.get("volume") or 0, x.get("median")) for x in rows if x.get("median")]
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return []
            last = e
        except Exception as e:
            last = e
        time.sleep(2 ** (i + 1))
    raise last

def wmedian(pairs):
    """Weighted median of (value, weight) pairs."""
    pairs = sorted(pairs)
    half = sum(w for _, w in pairs) / 2
    acc = 0
    for v, w in pairs:
        acc += w
        if acc >= half:
            return v

# window days -> minimum sales needed to trust it
WINDOWS = ((7, 10), (30, 20), (90, 20))

def sold_price(rows):
    """Returns (price, uncertain) from daily rows, or None when there is no usable history."""
    if not rows:
        return None
    end = time.mktime(time.strptime(rows[-1][0], "%Y-%m-%d"))
    for days, need in WINDOWS:
        win = [r for r in rows if end - time.mktime(time.strptime(r[0], "%Y-%m-%d")) < days * 86400]
        vol = sum(r[1] for r in win)
        if vol >= need:
            p = wmedian([(r[2], r[1]) for r in win])
            meds = [r[2] for r in win]
            spread = (max(meds) - min(meds)) / p if p else 0
            unsure = days > 7 or vol < 20 or (spread > 0.5 and p >= 4)
            return round(p, 1), unsure
    return None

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
    new, unsure, failed = {}, {}, 0
    oldu = {}
    try:
        oldu = json.load(open(OUT, encoding="utf8")).get("u", {})
    except Exception:
        pass
    for name, slug in todo:
        try:
            sp = None
            try:
                sp = sold_price(history(slug))
            except Exception as e:
                print("no history:", name, e, file=sys.stderr)
            time.sleep(DELAY)
            if sp:
                new[name] = sp[0]
                if sp[1]:
                    unsure[name] = 1
            else:                              # no sales history: use the asking prices, marked as unsure
                p = price(sells(get(f"/orders/item/{slug}/top")))
                if p is not None:
                    new[name] = p
                    unsure[name] = 1
                elif name in old:
                    new[name] = old[name]      # nobody selling right now: keep the last known price
                    if name in oldu:
                        unsure[name] = 1
        except Exception as e:
            failed += 1
            if name in old:
                new[name] = old[name]
                if name in oldu:
                    unsure[name] = 1
            print("failed:", name, e, file=sys.stderr)
        time.sleep(DELAY)
    if failed > len(todo) * 0.5:
        sys.exit("more than half of the requests failed, keeping the old prices.json")
    json.dump({"updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "p": new, "u": unsure},
              open(OUT, "w", encoding="utf8"), ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    print(f"wrote {len(new)} prices ({len(unsure)} unsure), {failed} failed")

if __name__ == "__main__":
    main()
