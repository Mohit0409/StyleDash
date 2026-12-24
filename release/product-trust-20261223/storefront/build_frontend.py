#!/usr/bin/env python3
"""Build ``out/`` of V4Y-TRUST-20261223 (phases 1-5): product-page trust box, reviews, product facts, whole-rupee prices.

    <python> -I -B release/product-trust-20261223/storefront/build_frontend.py

``base/`` holds the two live files this starts from (the product page file and index.html, read from vibe4you.in on
23 Dec 2026).  Their hashes are pinned below.  Every replacement must match exactly once or nothing is written.
No server, price, cart, checkout, order or database code is touched.  The output keeps the live file name so the tests
can serve it in place; the deploy package gives every file a new name (Cloudflare caches a missing name for a year).
"""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
PAGE = "ProductDetail-CvQ_LhJ--v4y-outpol-r1.js"
BASE_PAGE_SHA256 = "bc13c6b4ec5d95be0710"          # first 20 hex digits, enough to catch a changed base
BASE_INDEX_SHA256 = "314f684359ff550d559a"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def replace_once(text: str, old: str, new: str, label: str) -> str:
    if text.count(old) != 1:
        sys.exit(f"STOP: '{label}' matches {text.count(old)} times in the base (expected exactly 1).")
    return text.replace(old, new)


def build_page(base: str, block: str) -> str:
    t = base
    # 1. helpers go straight after the first import line (imports are hoisted, the helpers run only at render time)
    first_line_end = t.index("\n") + 1
    t = t[:first_line_end] + block.rstrip("\n") + "\n" + t[first_line_end:]

    # 2. size picker: a product with ONE size (for the chosen colour) has nothing to choose.  The size stays selected by the
    #    page's own code; the picker and the size guide are hidden.  A real size such as "M" or "100ml" is still shown as text.
    t = replace_once(
        t,
        'e.jsxs("div",{children:[e.jsxs("div",{className:"flex items-center justify-between mb-2"',
        'j.length!==1&&e.jsxs("div",{children:[e.jsxs("div",{className:"flex items-center justify-between mb-2"',
        "size picker start",
    )
    t = replace_once(
        t,
        '})})]})]})},De=',
        '})})]}),j.length===1&&!__v4yGen.test(String(j[0]).trim())&&e.jsxs("p",{"data-testid":"single-size",className:"text-xs font-bold text-neutral-700 dark:text-neutral-300",children:["Size: ",j[0]]})]})},De=',
        "size picker end",
    )

    # 3. specifications: no "Material: Not specified", no empty care line
    t = replace_once(
        t,
        'e.jsxs("p",{children:[e.jsx("strong",{children:"Material:"})," ",t.material]})',
        '__v4yReal(t.material)&&e.jsxs("p",{children:[e.jsx("strong",{children:"Material:"})," ",t.material]})',
        "material line",
    )
    t = replace_once(t, 't.fit&&e.jsxs("p"', '__v4yReal(t.fit)&&e.jsxs("p"', "fit line")
    t = replace_once(
        t,
        'e.jsxs("p",{children:[e.jsx("strong",{children:"Care Instructions:"})," ",t.careInstructions.join(", ")]})',
        'Array.isArray(t.careInstructions)&&t.careInstructions.filter(__v4yReal).length>0&&e.jsxs("p",{children:[e.jsx("strong",{children:"Care Instructions:"})," ",t.careInstructions.filter(__v4yReal).join(", ")]})',
        "care line",
    )

    # 4. trust box directly under the Add to Cart / Buy Now row
    t = replace_once(
        t,
        't.outsideNeemuchDeliveryAvailable&&e.jsxs("section"',
        'e.jsx(__v4yTB,{product:t}),t.outsideNeemuchDeliveryAvailable&&e.jsxs("section"',
        "trust box position",
    )

    # 5. delivery sentence: the real rule (same day in 458441, weekend express), no time of day
    t = replace_once(
        t,
        "Same Day Delivery is available to pincode 458441. Weekend Express is available at checkout on Saturday and Sunday.",
        "Same-day delivery in Neemuch (458441). Weekend Express is available at checkout on Saturday and Sunday.",
        "delivery sentence",
    )

    # 6. the section above Customer Reviews, and the page flag that moves the floating buttons
    t = replace_once(
        t,
        "e.jsx(Ie,{productId:t.id,onSummaryChange:ie})",
        "e.jsx(__v4yFlag,{}),e.jsx(__v4ySA,{}),e.jsx(Ie,{productId:t.id,onSummaryChange:ie})",
        "section above reviews",
    )

    # 7. phase 2: no shop name on the page
    t = replace_once(
        t,
        "Dispatched from Neemuch Partner Boutique",
        "Dispatched from Neemuch by Vibe4You",
        "dispatch badge",
    )
    t = replace_once(t, 'e.jsx(te,{title:`${t.name}${t.brand?` - ${t.brand}`:""} | Vibe4You`,description:t.shortDescription,image:t.images[0]',
                    'e.jsx(te,{title:`${t.name}${__v4yB(t)?` - ${__v4yB(t)}`:""} | Vibe4You`,description:__v4yNoShop(t.shortDescription,t),image:t.images[0]', "page title and description")
    t = replace_once(t, 'description:t.shortDescription,image:t.images.map(s=>new URL(s,"https://vibe4you.in").href),sku:t.id,brand:t.brand?{"@type":"Brand",name:t.brand}:void 0',
                    'description:__v4yNoShop(t.shortDescription,t),image:t.images.map(s=>new URL(s,"https://vibe4you.in").href),sku:t.id,brand:__v4yB(t)?{"@type":"Brand",name:__v4yB(t)}:void 0', "structured data")
    t = replace_once(t, 't.brand&&e.jsx("span",{className:"text-xs font-black uppercase tracking-widest text-lime-600 dark:text-lime-400",children:t.brand})',
                    '__v4yB(t)&&e.jsx("span",{className:"text-xs font-black uppercase tracking-widest text-lime-600 dark:text-lime-400",children:__v4yB(t)})', "brand label")
    t = replace_once(t, 'e.jsx("p",{className:"text-xs text-neutral-500 mt-2",children:t.shortDescription})',
                    'e.jsx("p",{className:"text-xs text-neutral-500 mt-2",children:__v4yNoShop(t.shortDescription,t)})', "short description")

    # 8. phase 3: optional product information lines (box contents, watch facts), then photo labels on the big photo and the thumbnails
    t = replace_once(
        t,
        'e.jsxs("p",{children:[e.jsx("strong",{children:"Exchange:"})',
        'e.jsx(__v4yInfo,{product:t}),e.jsxs("p",{children:[e.jsx("strong",{children:"Exchange:"})',
        "product information lines",
    )
    t = replace_once(
        t,
        'children:t.badge})]}),e.jsx("div",{className:"flex gap-3 overflow-x-auto no-scrollbar"',
        'children:t.badge}),__v4yPL(t,b,"hero")]}),e.jsx("div",{className:"flex gap-3 overflow-x-auto no-scrollbar"',
        "label on the big photo",
    )
    t = replace_once(
        t,
        'className:`w-20 aspect-[3/4] rounded-xl overflow-hidden border-2 transition-all ${b===s?"border-lime-500 scale-105 shadow-md":"border-transparent opacity-70"}`,children:e.jsx("img",{src:s,alt:`${t.name} ${h+1}`,loading:"lazy",decoding:"async",className:"h-full w-full object-contain object-center p-1"})}',
        'className:`v4y-pl-host w-20 aspect-[3/4] rounded-xl overflow-hidden border-2 transition-all ${b===s?"border-lime-500 scale-105 shadow-md":"border-transparent opacity-70"}`,children:e.jsxs(a.Fragment,{children:[e.jsx("img",{src:s,alt:`${t.name} ${h+1}`,loading:"lazy",decoding:"async",className:"h-full w-full object-contain object-center p-1"}),__v4yPL(t,s,"thumb")]})}',
        "labels on the thumbnails",
    )

    # 9. phase 4: reviews.  Only a customer with a delivered order can write one (the server enforces it; this is what the page shows).
    #    The form is hidden behind "Write a review", the rating starts at zero stars, "No purchase necessary" is gone, and the
    #    "Verified buyer" line appears only on a review linked to a delivered order.
    t = replace_once(t, '[E,R]=a.useState(5),', '[E,R]=a.useState(0),', "rating starts at zero")
    t = replace_once(t, '(R(5),P(""),D(""))', '(R(0),P(""),D(""))', "rating resets to zero")
    t = replace_once(t, '[v,D]=a.useState(""),z=a.useCallback', '[v,D]=a.useState(""),[__wr,__sw]=a.useState(!1),z=a.useCallback', "form open state")
    t = replace_once(t, 'if(r.preventDefault(),!(m!=null&&m.eligible))return;', 'if(r.preventDefault(),!(m!=null&&m.eligible)||E<1)return;', "a rating is required")
    t = replace_once(
        t,
        '(await Y.create(n,d),o("Thanks! Your verified review is live.","success")),await z()}catch(A)',
        '(await Y.create(n,d),o("Thanks! Your review was sent. It will appear after approval.","success")),await z(),__sw(!1)}catch(A)',
        "review sent message",
    )
    t = replace_once(
        t,
        'm!=null&&m.eligible?e.jsxs("form",{onSubmit:M,',
        'm!=null&&m.eligible?!__wr?e.jsx("button",{type:"button","data-testid":"write-review",onClick:()=>__sw(!0),className:"px-5 py-3 rounded-xl border-2 border-neutral-950 dark:border-lime-400 text-xs font-black",children:m.existingReview?"Edit your review":"Write a review"}):e.jsxs("form",{onSubmit:M,',
        "collapsed form",
    )
    t = replace_once(
        t,
        'children:m.existingReview?"Edit your review":"Review your purchase"}),e.jsxs("p",{className:"text-[11px] text-neutral-500 mt-1 flex items-center gap-1",children:[e.jsx(B,{className:"w-3.5 h-3.5 text-emerald-500"})," Verified delivered purchase"]})',
        'children:m.existingReview?"Edit your review":"Write a review"}),e.jsx("p",{className:"text-[11px] text-neutral-500 mt-1",children:"Shown after admin approval."})',
        "form heading and note",
    )
    t = replace_once(
        t,
        'e.jsx("legend",{className:"text-xs font-bold mb-2",children:"Your rating"})',
        'e.jsxs("legend",{className:"text-xs font-bold mb-2",children:["Your rating",E<1&&e.jsx("span",{className:"font-normal text-neutral-500","data-testid":"choose-rating",children:" (tap a star to choose)"})]})',
        "rating hint",
    )
    t = replace_once(t, 'disabled:b||v.trim().length<3,className:"px-5 py-2.5', 'disabled:b||E<1||v.trim().length<3,className:"px-5 py-2.5', "send button needs a rating")
    t = replace_once(
        t,
        'm.existingReview?"Update Review":"Publish Review"})]}):',
        'm.existingReview?"Update Review":"Publish Review"}),e.jsx("button",{type:"button",onClick:()=>__sw(!1),className:"ml-4 px-2 py-2.5 text-xs font-bold underline",children:"Cancel"})]}):',
        "cancel button",
    )
    t = replace_once(t, 'children:"Reviews are available after this product has been delivered to you."', 'children:"Only customers who have received this product can review it."', "not eligible text")
    t = replace_once(t, '" to review a delivered purchase."', '" to review a product you have received."', "guest text")
    t = replace_once(t, '" verified review"', '" approved review"', "summary wording")
    t = replace_once(
        t,
        'className:"text-[11px] text-emerald-600 dark:text-emerald-400 font-bold flex items-center gap-1 mt-0.5",children:[e.jsx(B,{className:"w-3.5 h-3.5"})," Verified Purchase"]}',
        'className:r.verifiedPurchase===!0?"text-[11px] text-emerald-600 dark:text-emerald-400 font-bold flex items-center gap-1 mt-0.5":"text-[11px] text-neutral-500 font-bold flex items-center gap-1 mt-0.5","data-testid":r.verifiedPurchase===!0?"verified-buyer":"customer-review",children:[r.verifiedPurchase===!0&&e.jsx(B,{className:"w-3.5 h-3.5"}),r.verifiedPurchase===!0?" Verified buyer":" Customer Review"]}',
        "verified buyer label",
    )

    # 10. phase 5: whole-rupee prices with Indian commas.  The server now sends whole-rupee prices; this only formats them.
    #     (__v4yR rounds like the order step does, so what is shown is what is charged; __v4yN keeps an MRP's paise.)
    t = replace_once(t, 'children:["\u20b9",(w==null?void 0:w.price)??t.price]})', 'children:["\u20b9",__v4yR((w==null?void 0:w.price)??t.price)]})', "page price")
    t = replace_once(t, 'children:["\u20b9",t.originalPrice]})', 'children:["\u20b9",__v4yN(t.originalPrice)]})', "page MRP")
    t = replace_once(
        t,
        '"Product subtotal: \u20b9",Math.round((u.price??n.price)*__q*100)/100,',
        '"Product subtotal: \u20b9",__v4yR((u.price??n.price)*__q),',
        "delivery request subtotal",
    )
    return t


PRICE_HELPERS = (
    'const __v4yR=v=>{const n=Number(v);return Number.isFinite(n)?Math.round(n).toLocaleString("en-IN"):String(v??"")};'
    'const __v4yN=v=>{const n=Number(v);return Number.isFinite(n)?n.toLocaleString("en-IN",{maximumFractionDigits:2}):String(v??"")};'
)

# file -> (first 20 hex of the pinned base sha256, [(old, new, label)])
PRICE_FILES = {
    "CartDrawer-C-5Jk24c-v4y-outpol-r1.js": ("f6d57874a7519d9d834e", [
        ('children:["\u20b9",t.unitPrice*t.quantity,__gf(t)>0', 'children:["\u20b9",__v4yR(t.unitPrice*t.quantity),__gf(t)>0', "cart line total"),
        ('children:["\u20b9",c]})]}),__g>0', 'children:["\u20b9",__v4yR(c)]})]}),__g>0', "cart subtotal"),
    ]),
    "Checkout-DmmfmeKk-v4y-outpol-r1.js": ("43780162034034e3f056", [
        ('"Order placed! Pay \u20b9"+n.grandTotal+" on delivery."', '"Order placed! Pay \u20b9"+__v4yR(n.grandTotal)+" on delivery."', "cod toast"),
        ('children:["\u20b9",t.unitPrice*t.quantity]})]},t.lineId)', 'children:["\u20b9",__v4yR(t.unitPrice*t.quantity)]})]},t.lineId)', "checkout line total"),
        ('e.jsx("span",{children:"Subtotal"}),e.jsxs("span",{children:["\u20b9",d]})', 'e.jsx("span",{children:"Subtotal"}),e.jsxs("span",{children:["\u20b9",__v4yR(d)]})', "checkout subtotal"),
        ('className:"text-lime-600 dark:text-lime-400",children:["\u20b9",i]})', 'className:"text-lime-600 dark:text-lime-400",children:["\u20b9",__v4yR(i)]})', "checkout total"),
        ('{children:"Pay on delivery (cash or UPI)"}),e.jsxs("span",{children:["\u20b9",i]})', '{children:"Pay on delivery (cash or UPI)"}),e.jsxs("span",{children:["\u20b9",__v4yR(i)]})', "cod amount"),
        ('`Pay \u20b9${i}`', '`Pay \u20b9${__v4yR(i)}`', "pay button"),
    ]),
    "OrderSuccess-DuVYT0jB-v4y-outpol-r1.js": ("c54cd66367d7302b753b", [
        ('e.jsxs("strong",{children:["\u20b9",r.lineTotal]})', 'e.jsxs("strong",{children:["\u20b9",__v4yR(r.lineTotal)]})', "success line total"),
        ('e.jsxs("span",{children:["\u20b9",n.grandTotal]})', 'e.jsxs("span",{children:["\u20b9",__v4yR(n.grandTotal)]})', "success total"),
    ]),
    "OrderTracking-D7tSHMZQ-v4y-outpol-r1.js": ("417cf472d8a02417b082", [
        ('c=l=>`\u20b9${Number(l||0).toFixed(0)}`', 'c=l=>`\u20b9${__v4yR(l||0)}`', "tracking amounts"),
    ]),
    "Orders-Cn6lwD6k-v4y-outpol-r1.js": ("772c2e9948fabeee96e0", [
        ('children:["\u20b9",a.grandTotal]', 'children:["\u20b9",__v4yR(a.grandTotal)]', "orders total"),
        ('children:["\u20b9",s.lineTotal]', 'children:["\u20b9",__v4yR(s.lineTotal)]', "orders line total"),
    ]),
    "OutsideDeliveryRequests-ClStqVLS-v4y-outpol-r1.js": ("4b093cd6c778ce0012b0", [
        ('`Place this COD order for \u20b9${t.quote.codGrandTotal}?', '`Place this COD order for \u20b9${__v4yR(t.quote.codGrandTotal)}?', "cod confirm"),
    ]),
    "ProductCard-qnCHrzMh-v4y-outpol-r1.js": ("8c7ea76f11d4de32c5c3", [
        ('children:["\u20b9",e.price]}),e.originalPrice>e.price', 'children:["\u20b9",__v4yR(e.price)]}),e.originalPrice>e.price', "card price"),
        ('children:["\u20b9",e.originalPrice]', 'children:["\u20b9",__v4yN(e.originalPrice)]', "card MRP"),
    ]),
}


IMPORT_STATEMENT = re.compile(r'\s*import\s*(?:[^;"\']*?\s*from\s*)?["\'][^"\']+["\'];?')


def build_price_file(name: str, base: bytes, edits: list) -> str:
    text = base.decode("utf-8")
    for old, new, label in edits:
        text = replace_once(text, old, new, label)
    # straight after the leading import statements (a first line can end inside a /** comment, so "after line 1" is not safe)
    position = 0
    while True:
        match = IMPORT_STATEMENT.match(text, position)
        if not match:
            break
        position = match.end()
    return text[:position] + PRICE_HELPERS + text[position:]


def build_index(base: str) -> str:
    """The four-icon row (an overlay) is merged into the trust box, so index.html stops loading it."""
    t = base
    css = '    <link rel="stylesheet" href="/assets/product-assurances-4b20f50e1398c7cf.css" />\n'
    js = '    <script defer src="/assets/product-assurances-cfc8756faf11bb03.js"></script>\n'
    for chunk, label in ((css, "assurance css"), (js, "assurance script")):
        if t.count(chunk) != 1:
            # the live file may use CRLF
            chunk = chunk.replace("\n", "\r\n")
        t = replace_once(t, chunk, "", label)
    return t


def main() -> None:
    page_bytes = (HERE / "base" / PAGE).read_bytes()
    index_bytes = (HERE / "base" / "index.html").read_bytes()
    if not sha(page_bytes).startswith(BASE_PAGE_SHA256) or not sha(index_bytes).startswith(BASE_INDEX_SHA256):
        sys.exit("STOP: a base file differs from the pinned live copy.")
    block = (HERE / "trust_block.js").read_text(encoding="utf-8")
    OUT.mkdir(exist_ok=True)
    page = build_page(page_bytes.decode("utf-8"), block)
    index = build_index(index_bytes.decode("utf-8"))
    (OUT / PAGE).write_bytes(page.encode("utf-8"))
    (OUT / "index.html").write_bytes(index.encode("utf-8"))
    print(f"page  {PAGE}  {len(page_bytes)} -> {len(page.encode('utf-8'))} bytes  sha256 {sha(page.encode('utf-8'))[:16]}")
    print(f"index.html  {len(index_bytes)} -> {len(index.encode('utf-8'))} bytes")
    for name, (pin, edits) in PRICE_FILES.items():
        raw = (HERE / "base" / name).read_bytes()
        if not sha(raw).startswith(pin):
            sys.exit(f"STOP: base file {name} differs from the pinned live copy.")
        built = build_price_file(name, raw, edits)
        (OUT / name).write_bytes(built.encode("utf-8"))
        print(f"price file  {name}  {len(raw)} -> {len(built.encode('utf-8'))} bytes")


if __name__ == "__main__":
    main()
