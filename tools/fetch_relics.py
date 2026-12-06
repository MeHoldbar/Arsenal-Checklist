#!/usr/bin/env python3
"""Fetches Intact relic prices from warframe.market and writes relics.json.
Runs on GitHub (see .github/workflows/relics.yml). Needs no packages. How prices are made: see pricelib.py.
Relics are priced as Intact relics (that is what almost everybody trades). Only sales of the last 7 days count,
and one day counts for at most 10 sales, so a bulk dump at 1 platinum cannot set the price. Keys are short names, like "Axi A1"."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pricelib import Job, run

if __name__ == "__main__":
    run(Job(out=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "relics.json"),
            items=lambda n: n[:-6] if n.endswith(" Relic") else None,
            windows=((7, 10),), cap=10, subtypes=(None, "intact"), label="relics"))
