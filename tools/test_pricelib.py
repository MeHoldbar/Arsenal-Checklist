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
r = from_sales([(d(1), 15, 20.0), (d(2), 15, 22.0), (d(3), 15, 26.0)], T)
check("healthy price has no range", ("range" in r, r["level"]), (False, 0))
r = from_sales([(d(1), 4, 100.0), (d(2), 4, 104.0), (d(3), 4, 110.0)], T)
check("104-110 is just one number", (r["level"], "range" in r), (0, False))
r = from_sales([(d(1), 6, 5.0), (d(2), 4, 6.0)], T, windows=((7, 10),), cap=10, solid=10)
check("relic with 10 sales is solid", (r["level"], "range" in r), (0, False))
check("few sales and wide: unsure", from_sales([(d(1), 6, 5.0), (d(2), 4, 12.0)], T, windows=((7, 10),), cap=10)["level"], 1)
check("steady", from_sales([(d(1), 12, 5.0), (d(2), 10, 5.0)], T), {"p": 5.0, "level": 0})
# scattered daily prices: unsure with a range
r = from_sales([(d(1), 12, 3.0), (d(2), 10, 9.0), (d(3), 12, 6.0)], T)
check("scattered level", r["level"], 1); check("scattered range", r["range"][0] < r["p"] <= r["range"][1], True)
# 12 sales only: unsure
check("thin but exact", from_sales([(d(1), 12, 5.0)], T), {"p": 5.0, "level": 0})
r = from_sales([(d(1), 6, 9.0), (d(2), 6, 11.0)], T)
check("narrow range plain", (r["level"], r["range"]), (0, [9.0, 11.0]))
r = from_sales([(d(1), 6, 5.0), (d(2), 6, 20.0)], T)
check("wide range unsure", r["level"], 1)
# old sales never count as current
check("old only", from_sales([(d(80), 30, 5.0)], T), None)
# 30-day window gives level 1
check("30d wide", from_sales([(d(20), 12, 5.0), (d(21), 13, 20.0)], T)["level"], 1)
check("30d steady", from_sales([(d(20), 12, 3.0), (d(21), 13, 4.0)], T)["level"], 0)
# relic cap: one dump of 100 at 1 plat does not set the price
r = from_sales([(d(1), 100, 1.0), (d(2), 6, 10.0), (d(3), 6, 10.0)], T, windows=((7, 10),), cap=10)
check("cap", r["p"], 10.0)
# asks: few sales -> red
check("asks few sales", from_asks([(d(10), 2, 5.0)], 6.0, T)["level"], 2)
check("asks none sold", from_asks([], 6.0, T)["level"], 2)
# asks 3x away from sales -> red; close -> orange with a range
rows = [(d(10), 8, 1.2)]
r = from_asks(rows, 10.0, T)
check("asks far above uses sales", (r["p"], r["level"]), (1.2, 1))
check("asks far above, sales stale", from_asks([(d(50), 8, 1.2)], 10.0, T), {"p": 1.2, "level": 2})
r = from_asks([(d(5), 4, 40.0), (d(9), 4, 50.0)], 100.0, T)
check("never above the top sale", r["p"] <= 50.0, True)
check("cheap ask stays red", from_asks([(d(5), 8, 30.0)], 5.0, T)["level"], 2)
check("1p item may jump to 4p", from_asks([(d(5), 8, 1.0)], 4.0, T)["level"], 1)
check("1p item at 5p is not believed", from_asks([(d(5), 8, 1.0)], 5.0, T)["p"], 1.0)
check("30p item at 90p is not believed", from_asks([(d(5), 8, 30.0)], 90.0, T)["p"], 30.0)
check("30p item at 45p is believed", from_asks([(d(5), 8, 30.0), (d(6), 8, 40.0)], 45.0, T)["p"], 40.0)
r = from_asks([(d(5), 4, 40.0), (d(9), 4, 50.0)], 60.0, T)
check("near ask capped at top sale", r["p"], 50.0)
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
# live asks (relics)
from pricelib import from_live_asks
check("live avg of 3", from_live_asks([4, 5, 6, 20, 30]), {"p": 5.0, "level": 0})
check("live bait skipped", from_live_asks([1, 9, 10, 11, 12]), {"p": 10.0, "level": 0})
check("live cheap but real", from_live_asks([4, 5, 6, 7]), {"p": 5.0, "level": 0})
check("live two sellers", from_live_asks([10, 12]), {"p": 11.0, "level": 1})
check("live none", from_live_asks([]), {"p": None, "level": 2})
check("live only three kept", from_live_asks([1, 9, 10]), {"p": 6.7, "level": 0})
# adaptive window (parts)
from pricelib import from_sales_adaptive, agrees
r = from_sales_adaptive([(d(20), 12, 3.0), (d(21), 6, 4.0)], T)
check("steady slow item is clear", (r["level"], r["thin"], 3.0 <= r["p"] <= 4.0), (0, False, True))
r = from_sales_adaptive([(d(1), 20, 10.0)], T)
check("busy item uses a short window", (r["p"], r["days"] <= 5), (10.0, True))
r = from_sales_adaptive([(d(1), 8, 4.0), (d(2), 8, 4.0), (d(3), 1, 40.0)], T)
check("spike ignored", r["p"], 4.0)
r = from_sales_adaptive([(d(5), 3, 20.0), (d(60), 3, 40.0)], T)
check("thin is flagged", r["thin"], True)
check("newer days count more", from_sales_adaptive([(d(1), 10, 10.0), (d(40), 10, 20.0)], T)["p"] < 15, True)
check("too few sales", from_sales_adaptive([(d(10), 2, 5.0)], T), None)
check("only old sales", from_sales_adaptive([(d(45), 30, 5.0)], T), None)
check("agrees", (agrees(10, 12), agrees(10, 20), agrees(4, 6)), (True, False, True))
print(ok, "checks passed")
