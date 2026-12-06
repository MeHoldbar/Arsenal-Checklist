#!/usr/bin/env python3
"""One-off test: how does warframe.market list and sell relics? Writes probe_relics.json."""
import json, os, time, urllib.request, urllib.error

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "probe_relics.json")
H = {"Platform": "pc", "Language": "en", "Accept": "application/json", "User-Agent": "arsenal-checklist probe"}

def call(url):
    req = urllib.request.Request(url, headers=H)
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:300].decode("utf8", "replace")
    except Exception as e:
        return 0, str(e)[:300]

res = {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
code, data = call("https://api.warframe.market/v2/items")
res["items_status"] = code
items = data.get("data", []) if code == 200 else []
relics = []
for it in items:
    name = (it.get("i18n", {}).get("en", {}) or {}).get("name") or it.get("name") or ""
    if "Relic" in name:
        relics.append((name, it))
res["relic_count"] = len(relics)
res["relic_names_sample"] = [n for n, _ in relics[:12]] + [n for n, _ in relics[-12:]]
res["relic_raw_sample"] = [it for _, it in relics[:3]]
res["non_standard"] = [n for n, _ in relics if len(n.split()) != 3][:40]
# a few of every era, old (vaulted) and new
want = ["Lith A1", "Lith C1", "Meso B1", "Neo A1", "Axi A1", "Axi S1", "Lith T10", "Meso V1", "Neo N1", "Axi A2"]
res["stats"] = {}
bySlug = {(it.get("i18n", {}).get("en", {}) or {}).get("name"): it.get("slug") for _, it in relics}
for w in want:
    name = w + " Relic"
    slug = bySlug.get(name)
    entry = {"slug": slug}
    if slug:
        c1, d1 = call("https://api.warframe.market/v1/items/%s/statistics" % slug)
        entry["v1_status"] = c1
        if c1 == 200:
            p = d1["payload"]["statistics_closed"]
            rows = p.get("90days", [])
            entry["row_keys"] = sorted(rows[0].keys()) if rows else []
            entry["subtypes"] = sorted({str(r.get("subtype")) for r in rows})
            entry["d90"] = [[r.get("datetime", "")[:10], r.get("volume"), r.get("median"), r.get("subtype")] for r in rows[-40:]]
        else:
            entry["v1_error"] = d1
        time.sleep(0.6)
        c2, d2 = call("https://api.warframe.market/v2/orders/item/%s/top" % slug)
        entry["top_status"] = c2
        if c2 == 200:
            d = d2.get("data", d2)
            entry["top_sell"] = [[o.get("platinum"), o.get("subtype"), (o.get("user") or {}).get("status")] for o in d.get("sell", [])]
        time.sleep(0.6)
    res["stats"][name] = entry
json.dump(res, open(OUT, "w", encoding="utf8"), ensure_ascii=False, separators=(",", ":"))
print("done", res["relic_count"], {k: v.get("v1_status") for k, v in res["stats"].items()})
