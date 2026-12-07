#!/usr/bin/env python3
"""Shared price engine for every warframe.market price job (parts, relics, and whatever comes next).

To price a new kind of item, write a small script like fetch_relics.py: make a Job(...) and call run(job).
Nothing else needs to change: the site reads every price file the same way.

What a price file contains (all keys are item names):
  p : the price in platinum
  u : how much to trust it. Missing = fine (almost every price). 1 = unsure (orange !), 2 = very unsure (red ?, the site shows no price)

How a part price is made (from_sales_adaptive, then the checks below):
  1. Sales first. The window starts at 3 days and grows day by day until 15 sales are inside (never more than 90 days).
     A busy item is simply "the price now"; a slow item looks back as far as it must. Windows count back from TODAY.
  2. Daily prices more than 50% (plus 3 platinum) away from the middle are dropped; the rest are averaged and newer
     days count more (a sale 14 days old counts half). One odd sale cannot move the price.
  3. Colour is rare. Clear (no colour) whenever 15 sales were found. Fewer than 15 sales even in 90 days: the
     cheapest live asks are checked: they agree (within 50% or 3 platinum) = clear, they disagree or nobody is
     selling = orange (1).
  4. Fewer than 5 sales in 90 days, or the newest sale older than 30 days: the cheapest live asks of players who are
     online or in game decide (from_asks): level 1 or, with almost no history, 2 (red, no price shown).
     An asking price above median * 1.5 + 3 platinum is ignored (1p -> 4p is fine, 30p -> 90p is not).
  5. Nobody is selling either: the old price is kept, as unsure as it was (level 2 once the last sale is old).
Relics use from_live_asks instead: the average of the 3 cheapest live asks (see fetch_relics.py).
"""
import json, os, sys, time, urllib.request, urllib.error
from dataclasses import dataclass, field
from typing import Callable

BASE = "https://api.warframe.market/v2"
V1 = "https://api.warframe.market/v1/items/%s/statistics"
HEAD = {"Platform": "pc", "Language": "en", "Accept": "application/json",
        "User-Agent": "arsenal-checklist price job (github pages)"}
DELAY = 0.5      # seconds between requests (the API limit is not published, so stay gentle)
RETRIES = 4
PART_WINDOWS = ((7, 10), (30, 20), (90, 20))   # (days, minimum sales)
ASK_RATIO, ASK_SLACK = 1.5, 3.0   # an ask above med * 1.5 + 3 platinum is not believable
def ask_ceiling(med):
    """The highest asking price we still believe. Cheap items may jump by a few platinum (1p -> 4p is fine),
    but the bigger the price the smaller the jump we accept (30p -> 90p is not; the limit is 48p)."""
    return med * ASK_RATIO + ASK_SLACK
NARROW = 3.0   # a range this narrow (platinum) is shown plain, not as unsure
NARROW_PCT = 0.10   # a range within 10% of the price is not worth showing at all (104-110 is just ~107)

# ---------- network ----------
def _open(url):
    last = None
    for i in range(RETRIES):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEAD), timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            last = e
            if e.code not in (429, 500, 502, 503, 504):
                raise
        except Exception as e:
            last = e
        time.sleep(2 ** (i + 1))
    raise last

def get(path):
    return _open(BASE + path)

def history(slug, subtypes=None):
    """Daily closed-sale rows [(date, volume, median)], oldest first. subtypes: e.g. (None, "intact") to keep only those."""
    j = _open(V1 % slug)
    if j is None:
        return []
    rows = j["payload"]["statistics_closed"]["90days"]
    if subtypes is not None:
        rows = [x for x in rows if x.get("subtype") in subtypes]
    return [(x["datetime"][:10], x.get("volume") or 0, x.get("median")) for x in rows if x.get("median")]

def sells(payload, subtypes=None):
    """Prices of online sell orders, lowest first. Accepts the shapes the API may return."""
    d = payload.get("data", payload) if payload else {}
    orders = d.get("sell", []) if isinstance(d, dict) else [o for o in d if o.get("type") == "sell"]
    out = []
    for o in orders:
        u = o.get("user") or {}
        if subtypes is not None and o.get("subtype") not in subtypes:
            continue
        if o.get("visible", True) and u.get("status", "ingame") in ("ingame", "online") and isinstance(o.get("platinum"), (int, float)):
            out.append(o["platinum"])
    return sorted(out)

# ---------- maths ----------
def wquantile(pairs, q):
    """Weighted quantile of (value, weight) pairs, q between 0 and 1."""
    pairs = sorted(pairs)
    cut = sum(w for _, w in pairs) * q
    acc = 0
    for v, w in pairs:
        acc += w
        if acc >= cut:
            return v
    return pairs[-1][0]

def wmedian(pairs):
    return wquantile(pairs, 0.5)

def _day(s):
    return time.mktime(time.strptime(s, "%Y-%m-%d"))

def _today(today):
    return _day(today or time.strftime("%Y-%m-%d", time.gmtime()))

def _out(p, level, lo=None, hi=None):
    """level 1 and level 0 may both carry a range: level 1 shows it orange, level 0 shows it plain (a narrow range)."""
    r = {"p": round(p, 1), "level": level}
    if level < 2 and lo is not None and hi is not None and round(hi, 1) > round(lo, 1):
        r["range"] = [round(lo, 1), round(hi, 1)]
    return r

def from_sales(rows, today=None, windows=PART_WINDOWS, cap=None, solid=20):
    """Price from sales alone: {"p", "level", "range"?} or None when the sales are not enough."""
    t0 = _today(today)
    age = lambda d: (t0 - _day(d)) / 86400
    use = [(d, min(v, cap) if cap else v, m) for d, v, m in rows if 0 <= age(d) < 90]
    for days, need in windows:
        win = [r for r in use if age(r[0]) < days]
        vol = sum(r[1] for r in win)
        if vol < need or min(age(r[0]) for r in win) > 30:
            continue
        pairs = [(r[2], r[1]) for r in win]
        p = wmedian(pairs)
        lo, hi = wquantile(pairs, .25), wquantile(pairs, .75)
        spread = (hi - lo) / p if p else 0     # the middle half of the sales, so one odd sale cannot make a price look doubtful
        shaky = days > 7 or vol < solid or (spread > 0.6 and p >= 4)
        if shaky and days <= 30 and (round(hi - lo, 1) <= NARROW or hi - lo <= p * NARROW_PCT):
            if hi - lo <= p * NARROW_PCT:
                return _out(p, 0)      # 104-110: the spread means nothing next to the price, show one number
            # a range of a few platinum is still a clear answer: show it, but do not make it look doubtful
            return _out(p, 0, lo, hi) if hi > lo else _out(p, 0)
        if not shaky:
            return _out(p, 0)          # a healthy price is one number, no range
        return _out(p, 1, lo, hi)
    return None

def from_asks(rows, ask, today=None, cap=None):
    """Price when sales are not enough. ask = the cheapest online sell order, or None when nobody sells.
    Returns {"p", "level", "range"?}; p is None only when there is no ask at all."""
    t0 = _today(today)
    age = lambda d: (t0 - _day(d)) / 86400
    win = [(d, min(v, cap) if cap else v, m) for d, v, m in rows if 0 <= age(d) < 90]
    sold = sum(r[1] for r in win)
    recent = any(age(r[0]) <= 30 for r in win)
    if ask is None:
        return {"p": None, "level": 1 if recent and sold >= 5 else 2}
    if sold < 5:
        return _out(ask, 2)
    pairs = [(r[2], r[1]) for r in win]
    med = wmedian(pairs)
    q25, q75, top = wquantile(pairs, .25), wquantile(pairs, .75), max(r[2] for r in win)
    if med and ask > ask_ceiling(med):
        # Sellers want far more than it ever sold for, so nobody buys at that price: trust the past sales instead.
        return _out(med, 1 if recent else 2, q25, q75) if recent else _out(med, 2)
    if med and ask < med / 3:
        return _out(ask, 2)
    p = min(ask, top)                      # never above the highest price it really sold for
    return _out(p, 1, min(p, q25), min(max(p, q75), top))

# ---------- adaptive window (parts) ----------
NEED = 15          # sales that make a price solid
MAX_DAYS = 90      # never look further back than this
MIN_DAYS = 3       # the shortest window: when a market is busy the price is simply "now"
HALF_LIFE = 14     # a sale this many days old counts half as much as one today
TRIM = 0.5         # a daily price further than 50% (plus TRIM_ABS platinum) from the middle is not a real price
TRIM_ABS = 3.0
THIN = 5           # fewer sales than this in MAX_DAYS: not enough for a sales price at all
def from_sales_adaptive(rows, today=None, need=NEED, cap=None):
    """Price from sales with a window that grows day by day until `need` sales are inside (at most MAX_DAYS).
    Daily prices far from the middle are dropped; the rest are averaged, newer days counting more.
    Returns {"p", "level": 0, "thin": bool, "days": window} or None (fewer than THIN sales in MAX_DAYS, or the newest
    sale is older than 30 days: the caller then asks the sellers). `thin` = fewer than `need` sales even in MAX_DAYS."""
    t0 = _today(today)
    age = lambda d: (t0 - _day(d)) / 86400
    use = sorted(((age(d), min(v, cap) if cap else v, m) for d, v, m in rows if 0 <= age(d) < MAX_DAYS))
    if not use or sum(r[1] for r in use) < THIN or use[0][0] > 30:
        return None
    days = MIN_DAYS
    while days < MAX_DAYS and sum(r[1] for r in use if r[0] < days) < need:
        days += 1
    win = [r for r in use if r[0] < days]
    thin = sum(r[1] for r in win) < need
    pairs = [(r[2], r[1]) for r in win]
    mid = wmedian(pairs)
    keep = [r for r in win if mid * (1 - TRIM) - TRIM_ABS <= r[2] <= mid * (1 + TRIM) + TRIM_ABS] or win
    wt = [(r[2], r[1] * 0.5 ** (r[0] / HALF_LIFE)) for r in keep]
    p = sum(v * w for v, w in wt) / sum(w for _, w in wt)
    return {"p": round(p, 1), "level": 0, "thin": thin, "days": days}

def agrees(p, ask):
    """Do the sales price and the live asking price tell the same story? (within 50% or 3 platinum)"""
    return abs(ask - p) <= max(TRIM_ABS, p * TRIM)

# ---------- live asks (for markets where past sales say nothing, like relics) ----------
LIVE_N = 3         # the price is the average of the cheapest LIVE_N asks
BAIT = 0.5         # an ask below half of the next one (and 3 platinum or more under it) is bait, not a real price
def from_live_asks(asks, n=LIVE_N):
    """Price = average of the cheapest n asks of players who are online or in game: what a buyer pays right now.
    A lone very cheap ask (bait or a mistake) is skipped. Returns {"p", "level"}: 3 or more asks = clear (level 0),
    1 or 2 asks = few sellers (level 1), none = {"p": None, "level": 2}."""
    a = sorted(asks)
    while len(a) > n and a[0] < a[1] * BAIT and a[1] - a[0] >= 3:
        a.pop(0)
    if not a:
        return {"p": None, "level": 2}
    top = a[:n]
    return {"p": round(sum(top) / len(top), 1), "level": 0 if len(top) >= n else 1}

# ---------- the job ----------
@dataclass
class Job:
    out: str                                   # output json path
    items: Callable[[str], str | None]         # item name -> key to store under, or None to skip the item
    windows: tuple = PART_WINDOWS
    cap: int | None = None                     # most sales one day may count for
    solid: int = 20                            # sales needed in the window before the price counts as solid
    subtypes: tuple | None = None              # keep only these order/sale subtypes (e.g. (None, "intact"))
    label: str = "items"
    live: bool = False                         # price from the cheapest live asks only (no sales history)

def run(job):
    todo = []
    for it in get("/items")["data"]:
        name = (it.get("i18n", {}).get("en", {}) or {}).get("name") or it.get("name") or ""
        key = job.items(name) if name else None
        if key and it.get("slug"):
            todo.append((key, it["slug"]))
    print(f"{len(todo)} {job.label} to price", flush=True)
    old, oldu = {}, {}
    try:
        j = json.load(open(job.out, encoding="utf8"))
        old, oldu = j.get("p", {}), j.get("u", {})
    except Exception:
        pass
    P, U, R, failed = {}, {}, {}, 0

    def put(key, r):
        P[key] = r["p"]
        if r["level"]:
            U[key] = r["level"]
        if r.get("range"):
            R[key] = r["range"]

    for key, slug in todo:
        try:
            rows = []
            if job.live:
                a = sells(get(f"/orders/item/{slug}/top"), job.subtypes)
                r = from_live_asks(a)
                if r["p"] is None:
                    r = {"p": old[key], "level": 2} if key in old else None
                if r:
                    put(key, r)
                time.sleep(DELAY)
                continue
            try:
                rows = history(slug, job.subtypes)
            except Exception as e:
                print("no history:", key, e, file=sys.stderr)
            time.sleep(DELAY)
            r = from_sales_adaptive(rows, cap=job.cap)
            if r and r["thin"]:
                # few sales even over 90 days: the live asks decide whether the number can be trusted
                a = sells(get(f"/orders/item/{slug}/top"), job.subtypes)
                if a:
                    ask = sum(a[:LIVE_N]) / len(a[:LIVE_N])
                    r = {"p": r["p"], "level": 0 if agrees(r["p"], ask) else 1}
                else:
                    r = {"p": r["p"], "level": 1}
            if r is None:
                a = sells(get(f"/orders/item/{slug}/top"), job.subtypes)
                r = from_asks(rows, a[0] if a else None, cap=job.cap)
                if r["p"] is None:
                    if key in old:                       # nobody sells: keep the last price, as unsure as it was
                        r = {"p": old[key], "level": max(r["level"], oldu.get(key, 0))}
                    else:
                        r = None
            if r:
                put(key, r)
        except Exception as e:
            failed += 1
            if key in old:
                put(key, {"p": old[key], "level": oldu.get(key, 0)})
            print("failed:", key, e, file=sys.stderr)
        time.sleep(DELAY)
    if failed > len(todo) * 0.5:
        sys.exit(f"more than half of the requests failed, keeping the old {os.path.basename(job.out)}")
    json.dump({"updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "p": P, "u": U, "r": R},
              open(job.out, "w", encoding="utf8"), ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    print(f"wrote {len(P)} prices ({len(U)} unsure, {sum(1 for v in U.values() if v == 2)} very unsure), {failed} failed")
