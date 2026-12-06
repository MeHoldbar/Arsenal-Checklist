#!/usr/bin/env python3
"""One-off test: can we read warframe.market sales history? Writes probe.json for a few items."""
import json, os, time, urllib.request, urllib.error

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "probe.json")
SLUGS = ["ash_prime_chassis_blueprint", "vauban_prime_neuroptics_blueprint", "braton_prime_stock",
         "nezha_prime_chassis_blueprint", "atlas_prime_neuroptics_blueprint", "kronen_prime_blade",
         "vectis_prime_receiver", "cernos_prime_lower_limb", "orthos_prime_handle",
         "ankyros_prime_gauntlet", "dual_kamas_prime_blade", "akvasto_prime_blueprint"]
URLS = {
    "v1_stats": "https://api.warframe.market/v1/items/{s}/statistics",
    "v2_stats": "https://api.warframe.market/v2/items/{s}/statistics",
    "v2_top": "https://api.warframe.market/v2/orders/item/{s}/top",
}

def call(url):
    req = urllib.request.Request(url, headers={"Platform": "pc", "Language": "en", "Accept": "application/json",
                                               "User-Agent": "arsenal-checklist probe"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:300].decode("utf8", "replace")
    except Exception as e:
        return 0, str(e)[:300]

def trim(kind, data):
    """Keep only what the analysis needs, so the file stays small."""
    try:
        if kind == "v1_stats":
            p = data["payload"]["statistics_closed"]
            keep = lambda rows: [[r.get("datetime", "")[:10], r.get("volume"), r.get("median"), r.get("min_price"), r.get("max_price")] for r in rows]
            return {"d90": keep(p.get("90days", [])), "h48": keep(p.get("48hours", []))}
        if kind == "v2_top":
            d = data.get("data", data)
            return {"sell": [[o.get("platinum"), (o.get("user") or {}).get("status")] for o in d.get("sell", [])],
                    "buy": [[o.get("platinum"), (o.get("user") or {}).get("status")] for o in d.get("buy", [])]}
    except Exception as e:
        return {"shape_error": str(e), "raw": str(data)[:300]}
    return str(data)[:300]

res = {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "items": {}}
for s in SLUGS:
    res["items"][s] = {}
    for kind, u in URLS.items():
        code, data = call(u.format(s=s))
        res["items"][s][kind] = {"status": code, "data": trim(kind, data) if code == 200 else data}
        time.sleep(0.6)
json.dump(res, open(OUT, "w", encoding="utf8"), ensure_ascii=False, separators=(",", ":"))
print("done", {s: {k: v["status"] for k, v in d.items()} for s, d in res["items"].items()})
