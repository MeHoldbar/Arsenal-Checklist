#!/usr/bin/env python3
"""Fetches platinum prices of Prime parts from warframe.market and writes prices.json.
Runs on GitHub (see .github/workflows/prices.yml). Needs no packages. How prices are made: see pricelib.py.
To price more kinds of items (mods, arcanes, ...), add a line to GROUPS.
Everything else in the checklist (Aeolak barrel, Kuva weapons, ...) is priced when its name is in names.json."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pricelib import Job, run
import json

# every name the checklist could sell: items, their blueprints, sets and parts (names.json is made from the site's item list).
# Names the market does not have are simply never matched. The key written to prices.json is OUR spelling of the name.
CAN = {n.lower(): n for n in json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "names.json"), encoding="utf8"))}

# group name -> function that says whether an item belongs to it (name is the English item name)
GROUPS = {
    "prime":  lambda n: " Prime" in n,        # prime parts, prime blueprints and prime sets
    # "arcane": lambda n: n.startswith("Arcane "),
}
ENABLED = ["prime"]
def key(n):
    """The key to store a market item under, or None to skip it: every Prime item, plus anything the checklist knows by name."""
    if any(GROUPS[g](n) for g in ENABLED):
        return n
    return CAN.get(n.lower())

if __name__ == "__main__":
    run(Job(out=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "prices.json"),
            items=key, label="items"))
