#!/usr/bin/env python3
"""Fetches platinum prices of Prime parts from warframe.market and writes prices.json.
Runs on GitHub (see .github/workflows/prices.yml). Needs no packages. How prices are made: see pricelib.py.
To price more kinds of items (mods, arcanes, ...), add a line to GROUPS."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pricelib import Job, run

# group name -> function that says whether an item belongs to it (name is the English item name)
GROUPS = {
    "prime":  lambda n: " Prime" in n,        # prime parts, prime blueprints and prime sets
    # "arcane": lambda n: n.startswith("Arcane "),
}
ENABLED = ["prime"]

if __name__ == "__main__":
    run(Job(out=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "prices.json"),
            items=lambda n: n if any(GROUPS[g](n) for g in ENABLED) else None, label="items"))
