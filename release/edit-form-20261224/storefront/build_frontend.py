"""V4Y-EDITFORM-20261224 storefront patch: the customer's order pages show the new total, what was paid and what is pending.

Reads the pinned live chunks in base/, applies exact one-match edits and writes the same file names into out/.  The deploy
package later gives every changed file a new name; this script only produces and proves the content.
The figures come from `order.paymentSummary` (paise), which the server only sends for orders whose price was changed."""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
ORDERS = "Orders-Cn6lwD6k-v4y-seller-r1.js"
TRACKING = "OrderTracking-D7tSHMZQ-v4y-seller-r1.js"
PINS = {ORDERS: "80c1eb46c220be3c", TRACKING: "3a3c41cf3c261a05"}  # sha256 prefix of the live bytes

# Shared helper, placed just before the module imports (only uses the helpers the chunk already has).
HELPER = (
    'const __v4yMoney=m=>{if(!m||typeof m!=="object")return null;const f=p=>"₹"+__v4yN(Number(p||0)/100);'
    'const rows=[["Paid so far",f(m.paidPaise)]];'
    'if(m.pendingPaise>0)rows.push(["Still to pay",f(m.pendingPaise)]);'
    'else if(m.toReturnPaise>0)rows.push(["Will be returned to you",f(m.toReturnPaise)]);'
    'return rows};'
)


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def once(text: str, old: str, new: str, label: str) -> str:
    n = text.count(old)
    if n != 1:
        sys.exit(f"STOP: '{label}' matches {n} times (expected exactly 1).")
    return text.replace(old, new)


def build_orders(t: str) -> str:
    t = once(t, "const f=l=>l.split(", HELPER + "const f=l=>l.split(", "helper")
    old = 'e.jsxs("strong",{className:"block mt-2",children:["₹",__v4yR(a.grandTotal)]})]})'
    new = ('e.jsxs("strong",{className:"block mt-2",children:["₹",__v4yR(a.grandTotal)]}),'
           '(a.paymentSummary&&__v4yMoney(a.paymentSummary).map(([k,v])=>e.jsxs("small",{"data-v4y-money":"1",'
           'className:"block mt-1 font-bold "+(k==="Still to pay"?"text-amber-700 dark:text-amber-300":"text-neutral-500"),'
           'children:[k,": ",v]},k)))]})')
    return once(t, old, new, "orders total")


def build_tracking(t: str) -> str:
    t = once(t, "import{C as __v4yCT}", HELPER + "import{C as __v4yCT}", "helper")
    old = 'e.jsx("dt",{children:"Total"}),e.jsx("dd",{children:c(s.grandTotal)})]})]})'
    new = ('e.jsx("dt",{children:"Total"}),e.jsx("dd",{children:c(s.grandTotal)})]}),'
           '...(s.paymentSummary?__v4yMoney(s.paymentSummary):[]).map(([k,v])=>e.jsxs("div",{"data-v4y-money":"1",'
           'className:"flex justify-between pt-2 text-sm font-bold "+(k==="Still to pay"?"text-amber-700 dark:text-amber-300":"text-neutral-500"),'
           'children:[e.jsx("dt",{children:k}),e.jsx("dd",{children:v})]},k))]})')
    return once(t, old, new, "tracking total")


def main() -> None:
    OUT.mkdir(exist_ok=True)
    raw = {n: (HERE / "base" / n).read_bytes() for n in PINS}
    for n, pin in PINS.items():
        if not sha(raw[n]).startswith(pin):
            sys.exit(f"STOP: base {n} differs from the pinned live copy.")
    built = {ORDERS: build_orders(raw[ORDERS].decode("utf-8")), TRACKING: build_tracking(raw[TRACKING].decode("utf-8"))}
    for n, v in built.items():
        (OUT / n).write_bytes(v.encode("utf-8"))
        print(f"{n}  {len(raw[n])} -> {len(v.encode('utf-8'))} bytes  sha256 {sha(v.encode('utf-8'))[:16]}")


if __name__ == "__main__":
    main()
