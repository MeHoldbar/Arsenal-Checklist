#!/usr/bin/env python3
"""Fetches Intact relic prices from warframe.market and writes relics.json.
Runs on GitHub (see .github/workflows/relics.yml). Needs no packages. How prices are made: see pricelib.py.
Relics are priced as Intact relics (that is what almost everybody trades). The relic market is too jumpy for past
sales to mean anything (nothing sells for days, then 5p, then 50p), so the price is what a buyer pays right now:
the average of the 3 cheapest asks of players who are online or in game (see from_live_asks in pricelib.py). Keys are short names, like "Axi A1"."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pricelib import Job, run

if __name__ == "__main__":
    run(Job(out=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "relics.json"),
            items=lambda n: n[:-6] if n.endswith(" Relic") else None,
            subtypes=(None, "intact"), label="relics", live=True))
