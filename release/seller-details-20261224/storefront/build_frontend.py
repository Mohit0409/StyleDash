"""V4Y-SELLER-20261224 storefront patch: no shop name, address or phone on the product page.

Reads the pinned live files in base/ (the trust-r1 chunks and the deals overlay), applies exact one-match edits, writes the same file
names into out/.  The deploy package later gives every changed file a new name; this script only produces and proves the content."""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
PAGE = "ProductDetail-CvQ_LhJ--v4y-trust-r1.js"
CARD = "ProductCard-qnCHrzMh-v4y-trust-r1.js"
DEALS = "v4y-deals-20261129.js"
MAIN = "index-MMTPd8z_-v4y-trust-r1.js"
PINS = {  # sha256 prefix of the live bytes
    PAGE: "a004e86c4e5b27403c4a", CARD: "349d3f3facbaa488b7c3", DEALS: "46542e100a09062e1565", MAIN: "a092bacdd90636611990",
}


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def once(text: str, old: str, new: str, label: str) -> str:
    n = text.count(old)
    if n != 1:
        sys.exit(f"STOP: '{label}' matches {n} times (expected exactly 1).")
    return text.replace(old, new)


def eol(text: str, s: str) -> str:
    return s.replace("\n", "\r\n") if "\r\n" in text else s


def build_page(t: str, scrub: str) -> str:
    # 1. a stronger display-time scrub replaces the one-sentence version
    i = t.index("const __v4yNoShop=")
    j = t.index("\n", i)
    t = t[:i] + scrub.rstrip("\n") + t[j:]
    # 2. no Seller details link, panel, fetch or state
    t = once(t, "const[pay,setPay]=a.useState(null),[sOpen,setSOpen]=a.useState(!1),[seller,setSeller]=a.useState(null),[sErr,setSErr]=a.useState(!1);",
             "const[pay,setPay]=a.useState(null);", "seller state")
    i = t.index("  const toggleSeller=")
    j = t.index("\n", i) + 1
    t = t[:i] + t[j:]
    i = t.index(",\n      p.sellerDetailsAvailable===!0&&e.jsx(\"button\"")
    j = t.index('children:"Seller details"})', i) + len('children:"Seller details"})')
    t = t[:i] + t[j:]
    i = t.index(",\n    sOpen&&e.jsx(\"div\",{id:\"v4y-seller-panel\"")
    mark = 'e.jsx("span",{children:"Loading\\u2026"})})'
    j = t.index(mark, i) + len(mark)
    t = t[:i] + t[j:]
    t = once(t, '".v4y-tb-seller{margin-top:8px;padding:10px 12px;border-radius:12px;background:rgba(0,0,0,.05);display:grid;gap:4px;font-weight:600}",\n', "", "seller css 1")
    t = once(t, '"html.dark .v4y-tb-seller{background:rgba(255,255,255,.07)}",\n', "", "seller css 2")
    # 3. trust box: "Sold and supported by Vibe4You, Neemuch" (not for the products in __V4Y_SHOP_BILLED)
    t = once(t, "const rows=[];\n  const brand=__v4yB(p);",
             'const rows=[];\n  if(!__V4Y_SHOP_BILLED.includes(p.slug))rows.push(["sold","Sold and supported by Vibe4You, Neemuch"]);\n  const brand=__v4yB(p);', "sold row")
    # 4. no "Local Shop" badge on the main photo
    t = once(t, 't.badge&&e.jsx("span",{className:"absolute top-4 left-4 bg-neutral-950 text-white dark:bg-lime-400 dark:text-neutral-950 text-xs font-black px-3 py-1 rounded-full shadow",children:t.badge}),__v4yPL(t,b,"hero")',
             '__v4yPL(t,b,"hero")', "main photo badge")
    # 5. structured data: the seller is Vibe4You
    t = once(t, 'offers:{"@type":"Offer",priceCurrency:"INR",price:t.price,availability:oe}',
             'offers:{"@type":"Offer",priceCurrency:"INR",price:t.price,availability:oe,seller:{"@type":"Organization",name:"Vibe4You",url:"https://vibe4you.in"}}', "json-ld seller")
    return t


def main() -> None:
    OUT.mkdir(exist_ok=True)
    raw = {n: (HERE / "base" / n).read_bytes() for n in PINS}
    for n, pin in PINS.items():
        if not sha(raw[n]).startswith(pin):
            sys.exit(f"STOP: base {n} differs from the pinned live copy.")
    scrub = (HERE / "scrub_block.js").read_text(encoding="utf-8")
    page = build_page(raw[PAGE].decode("utf-8"), scrub)
    card_t = raw[CARD].decode("utf-8")
    card = once(card_t, 'e.badge&&a.jsx("span",{className:"bg-neutral-950 text-white dark:bg-lime-400 dark:text-neutral-950 text-[10px] font-black px-2.5 py-1 rounded-full shadow",children:e.badge}),', "", "card badge")
    # a brand typed as the shop's own name is not a brand: the card must not print it (551 products carry it today)
    card = once(card, 'e.brand&&a.jsx("span",{className:"font-bold text-neutral-800 dark:text-neutral-200 uppercase tracking-wider",children:e.brand})',
                'e.brand&&String(e.brand).replace(/\\s+/g," ").trim().toLowerCase()!==String(e.storeName||"").replace(/\\s+/g," ").trim().toLowerCase()&&a.jsx("span",{className:"font-bold text-neutral-800 dark:text-neutral-200 uppercase tracking-wider",children:e.brand})', "card brand")
    d_t = raw[DEALS].decode("utf-8")
    deals = once(d_t, '    if (item.storeName) info.appendChild(node("span", "v4y-store", String(item.storeName)));',
                 "    /* a shop is never named in an offer */", "deals shop name")
    # the data layer fills a missing shop with "Urban Style Boutique (Main Store)".  The single-product and related answers now carry no
    # shop, so those two calls keep the fields as they came (absent) instead of inventing a wrong shop.
    main_t = raw[MAIN].decode("utf-8")
    keep = "({...Tn(x),vendorId:x.vendorId,storeName:x.storeName,storeSlug:x.storeSlug})"
    main = once(main_t, "const t=Tn(await wr.detail(e)),[n]=await gl([t]);return n}",
                "const t=(x=>" + keep + ")(await wr.detail(e)),[n]=await gl([t]);return n}", "detail normaliser")
    main = once(main, "const n=(await wr.similar(e.slug,t)).map(Tn);return gl(n)",
                "const n=(await wr.similar(e.slug,t)).map(x=>" + keep + ");return gl(n)", "similar normaliser")
    for n, v in ((PAGE, page), (CARD, card), (DEALS, deals), (MAIN, main)):
        (OUT / n).write_bytes(v.encode("utf-8"))
        print(f"{n}  {len(raw[n])} -> {len(v.encode('utf-8'))} bytes  sha256 {sha(v.encode('utf-8'))[:16]}")


if __name__ == "__main__":
    main()
