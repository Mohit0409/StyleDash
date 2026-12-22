"""DRY RUN ONLY: which watches would get an mpn from the brief's data. Writes a CSV; touches no database.

usage: python -I dry_run_mpn.py watches.json matched.json out.csv
"""
import csv, json, re, sys

MPN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ./_-]{0,69}")

watches = json.load(open(sys.argv[1], encoding="utf-8"))
matched = {m["no"]: m for m in json.load(open(sys.argv[2], encoding="utf-8"))}
rows, seen = [], {}
for w in watches:
    m = matched.get(w["no"], {})
    if not w.get("mpnComplete"):
        continue
    mpn = " ".join(str(w.get("mpn") or "").split())
    status = m.get("status", "not found")
    problem = ""
    if status != "matched":
        problem = "no unique live product: " + status
    elif not MPN_RE.fullmatch(mpn):
        problem = "mpn fails format check"
    rows.append({"no": w["no"], "watch": w["watch"], "shop": w["shop"], "productId": m.get("productId") or "",
                 "proposedMpn": mpn, "ready": "no" if problem else "yes", "problem": problem})
    if m.get("productId"):
        seen.setdefault(m["productId"], []).append(w["no"])
for r in rows:
    if r["productId"] and len(seen[r["productId"]]) > 1:
        r["ready"], r["problem"] = "no", "two rows point at the same product"
with open(sys.argv[3], "w", encoding="utf-8-sig", newline="") as fh:
    out = csv.DictWriter(fh, fieldnames=list(rows[0]))
    out.writeheader(); out.writerows(rows)
ready = sum(r["ready"] == "yes" for r in rows)
print(f"{len(rows)} rows with a complete mpn; {ready} ready, {len(rows) - ready} need a look")
