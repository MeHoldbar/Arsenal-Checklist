#!/usr/bin/env python3
"""Fetches relic platinum prices from warframe.market and writes relics.json.

Runs on GitHub (see .github/workflows/relics.yml). Needs no packages.
Relics are priced as Intact relics (that is what almost everybody trades), from what they really sold for:
the volume-weighted median of the daily sale medians.
Prices that rest on thin or scattered sales are listed under "u" so the site can mark them with "~".
Only sales of the last 7 days count. With too few recent sales, it uses the cheapest Intact sell order that is online
or in game (also marked "~").
Keys are the short relic names, like "Axi A1".
"""
import json, os, statistics, sys, time, urllib.request, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_prices import wmedian, get, DELAY, RETRIES, sells

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "relics.json")
V1 = "https://api.warframe.market/v1/items/%s/statistics"

def history(slug):
    """Daily Intact closed-sale rows [(date, volume, median)], oldest first."""
    req = urllib.request.Request(V1 % slug, headers={
        "Platform": "pc", "Language": "en", "Accept": "application/json",
        "User-Agent": "arsenal-checklist price job (github pages)"})
    last = None
    for i in range(RETRIES):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                rows = json.load(r)["payload"]["statistics_closed"]["90days"]
            rows = [x for x in rows if x.get("subtype") in (None, "intact")]
            return [(x["datetime"][:10], x.get("volume") or 0, x.get("median")) for x in rows if x.get("median")]
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return []
            last = e
        except Exception as e:
            last = e
        time.sleep(2 ** (i + 1))
    raise last

def intact_sells(payload):
    d = payload.get("data", payload)
    orders = d.get("sell", []) if isinstance(d, dict) else [o for o in d if o.get("type") == "sell"]
    keep = [o for o in orders if o.get("subtype") in (None, "intact")]
    return sells({"data": {"sell": keep}})

def relic_price(rows, today=None):
    """(price, uncertain) from the Intact sales of the last 7 days, or None when too few relics sold lately.
    Counted from today, not from the last sale, so old sales never pass as current. A single day counts for at most
    10 relics, so a bulk dump at 1 platinum cannot set the price on its own."""
    today = today or time.strftime("%Y-%m-%d", time.gmtime())
    t0 = time.mktime(time.strptime(today, "%Y-%m-%d"))
    win = [(d, min(v, 10), m) for d, v, m in rows if 0 <= t0 - time.mktime(time.strptime(d, "%Y-%m-%d")) < 7 * 86400]
    vol = sum(w for _, w, _ in win)
    if vol < 10:
        return None
    p = wmedian([(m, w) for _, w, m in win])
    meds = [m for _, _, m in win]
    spread = (max(meds) - min(meds)) / p if p else 0
    return round(p, 1), vol < 20 or (spread > 0.5 and p >= 4)

def short(name):
    return name[:-6] if name.endswith(" Relic") else name

def main():
    items = get("/items")["data"]
    todo = []
    for it in items:
        name = (it.get("i18n", {}).get("en", {}) or {}).get("name") or it.get("name") or ""
        if name.endswith(" Relic") and it.get("slug"):
            todo.append((short(name), it["slug"]))
    print(f"{len(todo)} relics to price", flush=True)
    old, oldu = {}, {}
    try:
        j = json.load(open(OUT, encoding="utf8"))
        old, oldu = j.get("p", {}), j.get("u", {})
    except Exception:
        pass
    new, unsure, failed = {}, {}, 0
    for name, slug in todo:
        try:
            sp = None
            try:
                sp = relic_price(history(slug))
            except Exception as e:
                print("no history:", name, e, file=sys.stderr)
            time.sleep(DELAY)
            if sp:
                new[name] = sp[0]
                if sp[1]:
                    unsure[name] = 1
            else:
                low = intact_sells(get(f"/orders/item/{slug}/top"))
                if low:                          # too few recent sales: the cheapest offer a buyer can take right now
                    new[name] = low[0]
                    unsure[name] = 1
                elif name in old:
                    new[name] = old[name]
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
        sys.exit("more than half of the requests failed, keeping the old relics.json")
    json.dump({"updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "p": new, "u": unsure},
              open(OUT, "w", encoding="utf8"), ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    print(f"wrote {len(new)} prices ({len(unsure)} unsure), {failed} failed")

if __name__ == "__main__":
    main()
