#!/usr/bin/env python3
"""Shared price engine for every warframe.market price job (parts, relics, and whatever comes next).

To price a new kind of item, write a small script like fetch_relics.py: make a Job(...) and call run(job).
Nothing else needs to change: the site reads every price file the same way.

What a price file contains (all keys are item names):
  p : the price in platinum (the weighted median of what the item really sold for)
  u : how much to trust it. Missing = fine. 1 = unsure (orange !), 2 = very unsure (red !, the site shows no price)
  r : [low, high] range: the middle half of the daily sale prices. Given when the price is unsure (level 1),
      and also for a narrow range (3 platinum or less) that is not unsure at all. Plain when level is missing.

How a price is made (estimate):
  1. Sales first. Windows count back from TODAY (never from the last sale): 7 days with at least 10 sales,
     else 30 days with at least 20, else 90 days with at least 20. A single day counts for at most `cap` sales.
     Level 1 when the window is longer than 7 days, has fewer than 20 sales, or the daily prices are scattered,
     except that in a 7 day window a range of 3 platinum or less is shown plain (no level).
     A window whose newest sale is older than 30 days is not used.
  2. No usable sales: the cheapest sell orders of players who are online or in game.
     Level 2 when fewer than 5 sales happened in 90 days, or the asking price is under a third of past sales.
     Otherwise level 1. An asking price above median * 1.5 + 3 platinum is ignored (nobody buys at that price: 1p -> 4p is fine, 30p -> 90p is not): the price
     comes from the past sales instead (level 1, or 2 when they are older than 30 days).
     The price never goes above the highest price the item really sold for in 90 days.
  3. Nobody is selling either: the old price is kept, and it becomes level 2 when the last sale is older than 30 days.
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

def from_sales(rows, today=None, windows=PART_WINDOWS, cap=None):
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
        spread = (max(r[2] for r in win) - min(r[2] for r in win)) / p if p else 0
        lo, hi = wquantile(pairs, .25), wquantile(pairs, .75)
        shaky = days > 7 or vol < 20 or (spread > 0.5 and p >= 4)
        if shaky and days <= 7 and (round(hi - lo, 1) <= NARROW or hi - lo <= p * NARROW_PCT):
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

# ---------- the job ----------
@dataclass
class Job:
    out: str                                   # output json path
    items: Callable[[str], str | None]         # item name -> key to store under, or None to skip the item
    windows: tuple = PART_WINDOWS
    cap: int | None = None                     # most sales one day may count for
    subtypes: tuple | None = None              # keep only these order/sale subtypes (e.g. (None, "intact"))
    label: str = "items"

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
            try:
                rows = history(slug, job.subtypes)
            except Exception as e:
                print("no history:", key, e, file=sys.stderr)
            time.sleep(DELAY)
            r = from_sales(rows, windows=job.windows, cap=job.cap)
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
