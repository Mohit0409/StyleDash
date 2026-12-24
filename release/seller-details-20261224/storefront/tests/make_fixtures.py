"""Writes fixtures/ (the single-product and related answers as the CHANGED server sends them) with the real server function, from live data (GET only)."""
import importlib.util, json, os, sys, urllib.request
from pathlib import Path
REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "scripts"))
spec = importlib.util.spec_from_file_location("spa", REPO / "scripts/termux-spa-server.py")
m = importlib.util.module_from_spec(spec); sys.modules["spa"] = m; spec.loader.exec_module(m)
out = Path(__file__).resolve().parents[1] / "fixtures"; out.mkdir(exist_ok=True)
get = lambda u: json.load(urllib.request.urlopen(urllib.request.Request("https://vibe4you.in" + u, headers={"User-Agent": "Mozilla/5.0 (release check)", "Accept": "application/json"})))
for slug in ("casio-mrw-200h-1bv-ea10cf87be27", "dhoti-uparna-4147eccee64b", "casio-mdv-107d-3av-analog-watch-4600810e15b3"):
    d = get("/api/shop-products/published?slug=" + slug)
    json.dump(d, open(out / f"before-detail-{slug}.json", "w", encoding="utf-8"))
    d["product"] = m._public_product_without_shop(d["product"])
    json.dump(d, open(out / f"detail-{slug}.json", "w", encoding="utf-8"))
    s = get(f"/api/shop-products/similar?slug={slug}&limit=8")
    json.dump(s, open(out / f"before-similar-{slug}.json", "w", encoding="utf-8"))
    s["products"] = [m._public_product_without_shop(p) for p in s["products"]]
    json.dump(s, open(out / f"similar-{slug}.json", "w", encoding="utf-8"))
print("fixtures written")
