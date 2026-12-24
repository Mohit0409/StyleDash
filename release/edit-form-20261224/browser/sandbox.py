"""A sandbox admin server with synthetic orders, for the browser check. Never touches production data.

    python -X utf8 -B sandbox.py TREE        prints SANDBOX <port> <totp-secret>, stops when a line arrives on stdin
"""
import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import threading
from pathlib import Path

tree = Path(sys.argv[1]).resolve()
for key in list(os.environ):
    if key.startswith(("STYLEDASH_", "V4Y_", "RAZORPAY_", "CASHFREE_", "SMTP_", "FIREBASE_", "NTFY_")):
        del os.environ[key]
sys.path[:0] = [str(tree), str(tree / "scripts")]
import pyotp  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


noise = io.StringIO()
with contextlib.redirect_stdout(noise), contextlib.redirect_stderr(noise):
    security = load("sb_security", tree / "scripts/styledash_security.py")
    admin = load("sb_admin", tree / "scripts/styledash_admin.py")
    server = load("sb_server", tree / "scripts/termux-admin-server.py")
    root = Path(tempfile.mkdtemp(prefix="v4y-sandbox-"))
    key, secret = Fernet.generate_key().decode(), pyotp.random_base32()
    import json
    catalogue = json.loads((tree / "server/payment-data/catalog.json").read_text(encoding="utf-8"))
    for entry in catalogue["products"] if isinstance(catalogue, dict) else catalogue:
        listing = {"sd-prod-001": ("CASIO F-91WM-1B", 1195), "sd-prod-002": ("CASIO F-91W-1", 1295),
                   "sd-prod-003": ("CASIO MRW-200H-1BV", 1000), "sd-prod-004": ("Polo T-Shirt", 584)}.get(entry["id"])
        if listing:
            entry["name"], entry["price"] = listing
            entry["outsideNeemuchDeliveryAvailable"] = True
            for variant in entry["variants"]:
                variant["price"] = listing[1]
    catalogue_path = root / "catalog.json"
    catalogue_path.write_text(json.dumps(catalogue), encoding="utf-8")
    security.SecurityStore(root / "styledash.db", key)
    store = admin.AdminStore(root / "styledash.db", key)
    owner = store.create_admin("owner@example.test", "long administrator password 123", secret, ["ABCDEF123456"])
    app = server.AdminApplication(root / "styledash.db", key, catalogue_path,
                                  tree / "server/payment-data/settings.json", root / "data")

    OLD, NEW, THIRD, SHIRT = "sd-prod-001", "sd-prod-002", "sd-prod-003", "sd-prod-004"
    for pid, name, price in ((OLD, "CASIO F-91WM-1B", 1195), (NEW, "CASIO F-91W-1", 1295), (THIRD, "CASIO MRW-200H-1BV", 1000), (SHIRT, "Polo T-Shirt", 584)):
        product = app.payments._static_products[pid]
        product["name"], product["price"] = name, price
        product["outsideNeemuchDeliveryAvailable"] = True
        for variant in product["variants"]:
            variant["price"] = price
    with app.payments._products_lock:
        app.payments._products_catalog_version = None

    import copy

    def copy_of(value):
        return copy.deepcopy(value)

    def order(order_id, **fields):
        base = {
            "id": order_id, "userId": "u1", "status": "packed", "paymentStatus": "paid", "paymentMethod": "external_cash",
            "externalPayment": {"method": "cash", "amountPaise": 119600, "reference": "CASH-" + order_id[-6:], "paymentDate": "2026-12-20"},
            "items": [{"productId": OLD, "productName": "CASIO F-91WM-1B", "variantId": OLD + "-var-1", "quantity": 1, "unitPrice": 1195,
                       "lineTotal": 1195, "reservedVariantIds": [OLD + "-var-1"], "sku": "F91WM", "size": "S", "colourName": "Black"}],
            "address": {"name": "Ravi Test", "phone": "9876543210", "street": "12 Main Road", "city": "Alote", "state": "Madhya Pradesh",
                        "pincode": "457114", "id": "addr-outstation"},
            "deliveryMethod": "outstation", "subtotal": 1195, "discount": 0, "walletAmount": 0, "deliveryFee": 1, "tryAtHomeFee": 0,
            "taxes": 0, "grandTotal": 1196, "amount": 119600, "currency": "INR", "inventoryCommitted": True,
            "createdAt": "2026-12-20T08:40:00+00:00", "statusHistory": [{"status": "placed", "timestamp": "2026-12-20T08:40:00+00:00", "note": "Order placed"}],
            "taxInvoiceSnapshotStatus": "unavailable", **fields,
        }
        with app.payments.store.lock:
            state = app.payments.store.state
            state["orders"][order_id] = base
            if base.get("externalPayment"):
                state["externalPayments"][base["externalPayment"]["reference"]] = order_id
            else:
                base.pop("externalPayment", None)
            state["inventory"].update({OLD + "-var-1": 4, NEW + "-var-1": 3, THIRD + "-var-1": 5, SHIRT + "-var-1": 6})
            app.payments.store.save()

    # the real case: the product is already CASIO F-91W-1, but it was kept at the old price (Rs 1195)
    new_item = [{"productId": NEW, "productName": "CASIO F-91W-1", "variantId": NEW + "-var-1", "quantity": 1, "unitPrice": 1195,
                 "lineTotal": 1195, "reservedVariantIds": [NEW + "-var-1"], "sku": "F91W", "size": "S", "colourName": "Black"}]
    order("SD-20261220-DA9620", items=new_item)       # paid Rs 1196; at today's price it is Rs 1296
    order("SD-20261220-AAAAAA", status="placed")      # ordinary order to edit
    order("SD-20261220-BBBBBB", items=copy_of(new_item))  # will have a pending balance
    order("SD-20261220-CCCCCC")                       # will be owed money back
    order("SD-20261220-DDDDDD", paymentMethod="cod", paymentStatus="pending", status="placed", amount=9900, codAdvanceAmount=99,
          codAdvancePaid=True, codAmountDue=1097, externalPayment=None)
    app.edit_order(owner, "SD-20261220-BBBBBB", {"reason": "Model sent", "product": {"mode": "reprice", "line": 0, "currentVariantId": NEW + "-var-1"},
                                                  "expectedTotalPaise": 119600 + (1295 - 1195) * 100})
    for variant in app.payments._static_products[NEW]["variants"]:
        variant["price"] = 1000
    app.payments._static_products[NEW]["price"] = 1000
    with app.payments._products_lock:
        app.payments._products_catalog_version = None
    app.edit_order(owner, "SD-20261220-CCCCCC", {"reason": "Cheaper model sent", "product": {"mode": "change", "line": 0, "currentVariantId": OLD + "-var-1",
                                                  "productId": NEW, "variantId": NEW + "-var-1"}, "expectedTotalPaise": 119600 - 19500})
    for variant in app.payments._static_products[NEW]["variants"]:
        variant["price"] = 1295
    app.payments._static_products[NEW]["price"] = 1295
    with app.payments._products_lock:
        app.payments._products_catalog_version = None

    httpd = server.create_admin_server("127.0.0.1", 0, root / "styledash.db", key, catalogue_path,
                                       tree / "server/payment-data/settings.json", root / "data", tree / "server/admin", root / "backups")
    port = httpd.server_address[1]
    server.ALLOWED_HOSTS.add(f"127.0.0.1:{port}")
    server.ALLOWED_ORIGINS.add(f"http://127.0.0.1:{port}")
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
print(f"SANDBOX {port} {secret}", flush=True)
sys.stdin.readline()
