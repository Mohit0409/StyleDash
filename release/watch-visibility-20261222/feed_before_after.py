"""Rebuilds the feed offline from saved public data with this branch's code and compares it with the live feed.xml.
usage: python -I feed_before_after.py REPO_ROOT DIR out.csv   (DIR holds products.json and feed.xml)"""
import csv, importlib.util, json, sys
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

root, d, out = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
sys.path.insert(0, str(root / "scripts"))
spec = importlib.util.spec_from_file_location("srv", root / "scripts" / "termux-spa-server.py")
srv = importlib.util.module_from_spec(spec); spec.loader.exec_module(srv)
raw = json.load(open(f"{d}/products.json", encoding="utf-8"))
products = raw.get("products", raw) if isinstance(raw, dict) else raw
fake = SimpleNamespace(_seo_origin=lambda: "https://vibe4you.in", _with_live_inventory=lambda x: x,
                       _shops=lambda: SimpleNamespace(list_published_products=lambda: products), _seo_redirects=lambda: {})
G = "{http://base.google.com/ns/1.0}"
def items(xml):
    return {i.findtext(G + "id"): i for i in ET.fromstring(xml).iter("item")}
new = items(srv.StyleDashRequestHandler._merchant_feed_body(fake))
old = items(open(f"{d}/feed.xml", "rb").read())
title = lambda i: i.findtext(G + "structured_title/" + G + "content") or i.findtext("title") or ""
rows = []
for k in sorted(set(new) & set(old)):
    a, b = title(old[k]), title(new[k])
    if a != b or old[k].findtext("description") != new[k].findtext("description"):
        rows.append([k, a, b])
with open(out, "w", encoding="utf-8-sig", newline="") as fh:
    w = csv.writer(fh); w.writerow(["feedId", "titleNow(live)", "titleWithThisBranch"]); w.writerows(rows)
print("items live", len(old), "| rebuilt", len(new), "| only live", len(set(old) - set(new)), "| only rebuilt", len(set(new) - set(old)))
print("titles changed:", sum(1 for r in rows if r[1] != r[2]))
import re
PH = re.compile(r"\b(default|one size|as shown|as pictured|standard|free|not specified)\b|\s-\sM$|[\[\]]", re.I)
isw = lambda t: re.search(r"\bwatch(es)?\b", t, re.I)
bad = lambda feed: [title(i) for i in feed.values() if isw(title(i)) and PH.search(title(i))]
print("watch titles with a placeholder word or bracket: live", len(bad(old)), "-> branch", len(bad(new)))
for t in bad(new)[:8]: print("   still:", t)
for r in rows[:10]: print(" ", r[1], "=>", r[2])
