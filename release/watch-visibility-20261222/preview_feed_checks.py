"""READ-ONLY preview for Tasks 3 and 4 from saved public data (products.json, feed.xml, avail.json, matched.json).

usage: python -I preview_feed_checks.py DIR out_prefix
Writes <out_prefix>-price.csv and <out_prefix>-delivery-stock.csv; prints counts.
"""
import csv, json, re, sys
from xml.etree import ElementTree as ET

d, out = sys.argv[1], sys.argv[2]
G = "{http://base.google.com/ns/1.0}"
load = lambda n: json.load(open(f"{d}/{n}", encoding="utf-8"))
prods = load("products.json"); prods = prods.get("products", prods) if isinstance(prods, dict) else prods
pid = {p["id"]: p for p in prods}
avail = {(a["productId"], a["variantId"]): a["available"] for a in load("avail.json")["availability"]}
matched = [m for m in load("matched.json") if m.get("productId")]
watch_ids = {m["productId"] for m in matched}
feed = {}
for it in ET.parse(f"{d}/feed.xml").getroot().iter("item"):
    i = it.findtext(G + "id")
    title = it.findtext(G + "structured_title/" + G + "content") or it.findtext("title") or ""
    feed[i] = {"price": float(it.findtext(G + "price").split()[0]), "avail": it.findtext(G + "availability"), "title": title}

price_rows, ds_rows = [], []
for wid in sorted(watch_ids):
    p = pid.get(wid)
    if not p:
        continue
    variants = [v for v in p.get("variants", []) if v.get("active") is not False]
    for v in variants or [{"id": wid, "price": p["price"], "stock": 0}]:
        item_id = v["id"] if len(variants) > 1 else wid
        f = feed.get(item_id)
        page_price = float(v.get("price") or p["price"])
        if f is None:
            ds_rows.append([p["name"], p["storeName"], item_id, "", "", "", "not in feed"]); continue
        if abs(f["price"] - page_price) > 0.01:
            price_rows.append([p["name"], p["storeName"], item_id, page_price, f["price"], round(f["price"] / page_price, 4)])
        site_avail = avail.get((wid, v["id"]))
        feed_in = f["avail"] == "in_stock"
        issues = []
        if site_avail is not None and site_avail != feed_in:
            issues.append(f"feed says {f['avail']} but site availability is {site_avail}")
        if p.get("outsideNeemuchDeliveryAvailable") is False:
            issues.append("local-only (would leave India-wide feed)")
        if issues:
            ds_rows.append([p["name"], p["storeName"], item_id, f["avail"], site_avail, p.get("outsideNeemuchDeliveryAvailable"), "; ".join(issues)])

for name, header, rows in (
    ("price", ["name", "shop", "feedItemId", "pagePrice", "feedPrice", "feed/page"], price_rows),
    ("delivery-stock", ["name", "shop", "feedItemId", "feedAvailability", "siteAvailable", "deliversOutside", "issue"], ds_rows),
):
    with open(f"{out}-{name}.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh); w.writerow(header); w.writerows(rows)
print("watch products matched:", len(watch_ids))
print("price differences page vs feed:", len(price_rows))
print("delivery/stock issues:", len(ds_rows),
      "| local-only:", sum("local-only" in r[-1] for r in ds_rows),
      "| stock mismatch:", sum("site availability" in r[-1] for r in ds_rows))
