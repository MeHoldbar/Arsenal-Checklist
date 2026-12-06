#!/usr/bin/env python3
"""Run: python tools/test_pricelib.py   (no network)"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pricelib import from_sales, from_asks, sells, PART_WINDOWS
T = "2026-12-07"
def d(n):  # n days before T
    import time
    return time.strftime("%Y-%m-%d", time.gmtime(time.mktime(time.strptime(T, "%Y-%m-%d")) - n * 86400))
ok = 0
def check(name, got, want):
    global ok
    if got != want:
        print("FAIL", name, got, "!=", want); sys.exit(1)
    ok += 1
# steady sales: fine, no level
check("steady", from_sales([(d(1), 12, 5.0), (d(2), 10, 5.0)], T), {"p": 5.0, "level": 0})
# scattered daily prices: unsure with a range
r = from_sales([(d(1), 12, 3.0), (d(2), 10, 9.0), (d(3), 12, 6.0)], T)
check("scattered level", r["level"], 1); check("scattered range", r["range"][0] < r["p"] <= r["range"][1], True)
# 12 sales only: unsure
check("thin", from_sales([(d(1), 12, 5.0)], T)["level"], 1)
# old sales never count as current
check("old only", from_sales([(d(80), 30, 5.0)], T), None)
# 30-day window gives level 1
check("30d", from_sales([(d(20), 25, 5.0)], T)["level"], 1)
# relic cap: one dump of 100 at 1 plat does not set the price
r = from_sales([(d(1), 100, 1.0), (d(2), 6, 10.0), (d(3), 6, 10.0)], T, windows=((7, 10),), cap=10)
check("cap", r["p"], 10.0)
# asks: few sales -> red
check("asks few sales", from_asks([(d(10), 2, 5.0)], 6.0, T)["level"], 2)
check("asks none sold", from_asks([], 6.0, T)["level"], 2)
# asks 3x away from sales -> red; close -> orange with a range
rows = [(d(10), 8, 1.2)]
check("asks far", from_asks(rows, 10.0, T)["level"], 2)
r = from_asks([(d(10), 8, 5.0)], 6.0, T)
check("asks near", r["level"], 1)
# nobody selling
check("no ask recent", from_asks([(d(10), 8, 5.0)], None, T), {"p": None, "level": 1})
check("no ask stale", from_asks([(d(50), 8, 5.0)], None, T), {"p": None, "level": 2})
check("no ask no sales", from_asks([], None, T), {"p": None, "level": 2})
# sells() filter
pl = {"data": {"sell": [{"platinum": 9, "subtype": "radiant", "user": {"status": "ingame"}},
                        {"platinum": 7, "subtype": "intact", "user": {"status": "offline"}},
                        {"platinum": 10, "subtype": "intact", "user": {"status": "online"}}]}}
check("sells", sells(pl, (None, "intact")), [10])
print(ok, "checks passed")
