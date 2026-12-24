"""Adds the brief's finished watch titles to watch_seo_titles.json (guarded entries). Offline; no database.

usage: python -I build_title_entries.py products.json watches.json matched.json titles.json before_after.csv
Keeps every existing entry. Skips F-91, unfinished titles ([brackets]), placeholder words,
products that already have a reviewed title, brands equal to the shop name, and titles that would repeat another watch's title.
"""
import csv, hashlib, json, re, sys

clean = lambda v: " ".join(str(v or "").split())
F91 = re.compile(r"\bf[\W_]*91(?!\d)", re.I)
PLACEHOLDER = re.compile(r"\b(free|default|one size|standard|as (pictured|shown)|not specified)\b|\bM\b|[\[\]]", re.I)

prods_raw = json.load(open(sys.argv[1], encoding="utf-8"))
prods = {p["id"]: p for p in (prods_raw.get("products", prods_raw) if isinstance(prods_raw, dict) else prods_raw)}
watches = json.load(open(sys.argv[2], encoding="utf-8"))
matched = {m["no"]: m for m in json.load(open(sys.argv[3], encoding="utf-8"))}
titles = json.load(open(sys.argv[4], encoding="utf-8"))
used = {clean(e["title"]).casefold() for e in titles.values()}
report, added = [], 0
for w in watches:
    m = matched.get(w["no"], {})
    pid, p = m.get("productId"), prods.get(m.get("productId"))
    title = clean(w.get("newTitle"))
    reason = ""
    if not p: reason = "no unique live product"
    elif not w.get("titleReady"): reason = "title unfinished in brief"
    elif F91.search(clean(p["name"])): reason = "F-91 excluded"
    elif PLACEHOLDER.search(title): reason = "placeholder word or bracket"
    elif len(title) > 150: reason = "over 150 characters"
    elif pid in titles: reason = "already has a reviewed title"
    elif clean(p.get("brand")).casefold() == clean(p.get("storeName")).casefold(): reason = "brand is the shop name"
    elif title.casefold() in used: reason = "same title as another watch"
    if not reason:
        titles[pid] = {
            "name": clean(p["name"]), "brand": clean(p["brand"]),
            "description_sha256": hashlib.sha256(clean(p["description"]).encode("utf-8")).hexdigest(),
            "title": title,
            "colors": sorted({clean(v.get("colourName")) for v in p["variants"] if isinstance(v, dict)}),
        }
        used.add(title.casefold()); added += 1
    report.append([w["no"], pid or "", clean(p["name"]) if p else w["watch"], title, "ADDED" if not reason else "skipped: " + reason])
json.dump(titles, open(sys.argv[4], "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1, sort_keys=True)
with open(sys.argv[5], "w", encoding="utf-8-sig", newline="") as fh:
    out = csv.writer(fh); out.writerow(["no", "productId", "currentName", "proposedTitle", "result"]); out.writerows(report)
print("added", added, "| skipped", len(report) - added)
for r in sorted({x[-1] for x in report}): print(" ", r, sum(1 for x in report if x[-1] == r))
