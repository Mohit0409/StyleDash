"""Edit Order: swap the product on an order that has not been shipped. Synthetic data only."""
from __future__ import annotations

import copy
import importlib.util
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path
from unittest.mock import patch

import pyotp
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SECURITY = load("edit_order_security", ROOT / "scripts" / "styledash_security.py")
ADMIN = load("edit_order_admin", ROOT / "scripts" / "styledash_admin.py")
SERVER = load("edit_order_server", ROOT / "scripts" / "termux-admin-server.py")
OLD, NEW = "sd-prod-001", "sd-prod-002"
OLD_V, NEW_V = OLD + "-var-1", NEW + "-var-1"


class EditOrderProductTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.key, self.secret = Fernet.generate_key().decode(), pyotp.random_base32()
        SECURITY.SecurityStore(root / "styledash.db", self.key)
        self.store = ADMIN.AdminStore(root / "styledash.db", self.key)
        self.admin = self.store.create_admin(
            "owner@example.test", "long administrator password 123", self.secret, ["ABCDEF123456"]
        )
        self.app = SERVER.AdminApplication(
            root / "styledash.db", self.key, ROOT / "server/payment-data/catalog.json",
            ROOT / "server/payment-data/settings.json", root / "data",
        )
        self.app.payments._static_products[NEW]["outsideNeemuchDeliveryAvailable"] = True
        self.put("ORDER-1")

    def put(self, order_id: str, **fields):
        order = {
            "id": order_id, "userId": "u1", "status": "packed", "paymentStatus": "paid", "paymentMethod": "external_cash",
            "externalPayment": {"method": "cash", "amountPaise": 119600, "reference": "TESTREF1", "paymentDate": "2026-12-20"},
            "items": [{"productId": OLD, "productName": "Old watch", "variantId": OLD_V, "quantity": 1, "unitPrice": 1195,
                       "lineTotal": 1195, "reservedVariantIds": [OLD_V], "gstRate": 18, "hsnCode": "9102", "gstAmount": 182.29}],
            "address": {"name": "Test", "city": "Alote", "state": "Madhya Pradesh", "pincode": "457114"},
            "deliveryMethod": "outstation", "subtotal": 1195, "discount": 0, "walletAmount": 0, "deliveryFee": 1,
            "tryAtHomeFee": 0, "taxes": 182.44, "grandTotal": 1196, "amount": 119600, "inventoryCommitted": True,
            "trackingId": "TRACK1", "createdAt": "2026-12-20T08:40:00+00:00", "statusHistory": [],
            "gstSnapshot": {"policyId": "old"}, "taxInvoiceSnapshotStatus": "complete", **fields,
        }
        with self.app.payments.store.lock:
            state = self.app.payments.store.state
            state["orders"][order_id] = order
            state["inventory"].update({OLD_V: 4, NEW_V: 2})
            state.setdefault("linePricing", {})[order_id] = [
                {"line": 0, "productId": OLD, "variantId": OLD_V, "shopGstStatusAtOrder": "not_registered"}
            ]
            self.app.payments.store.save()

    def body(self, **changes):
        return {"line": 0, "currentVariantId": OLD_V, "productId": NEW, "variantId": NEW_V, "reason": "Model sent", **changes}

    def state(self):
        with self.app.payments.store.lock:
            return copy.deepcopy(self.app.payments.store.state)

    def refused(self, code, order_id="ORDER-1", **changes):
        before = self.state()
        with self.assertRaises(SERVER.SecurityError) as caught:
            self.app.edit_order_product(self.admin, order_id, self.body(**changes))
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(self.state(), before, "a refused change must leave everything as it was")

    def test_product_changes_and_money_payment_tracking_and_status_do_not(self):
        before = self.state()["orders"]["ORDER-1"]
        self.app.edit_order_product(self.admin, "ORDER-1", self.body())
        state = self.state()
        after, item = state["orders"]["ORDER-1"], state["orders"]["ORDER-1"]["items"][0]
        self.assertEqual((item["productId"], item["variantId"], item["reservedVariantIds"]), (NEW, NEW_V, [NEW_V]))
        self.assertEqual((item["quantity"], item["unitPrice"], item["lineTotal"]), (1, 1195, 1195))
        for key in ("status", "paymentStatus", "paymentMethod", "externalPayment", "subtotal", "deliveryFee", "grandTotal",
                    "amount", "trackingId", "address", "createdAt", "inventoryCommitted"):
            self.assertEqual(after[key], before[key], key)
        self.assertNotIn("inventoryReleasedAt", after)
        self.assertEqual((state["inventory"][OLD_V], state["inventory"][NEW_V]), (5, 1))

    def test_old_gst_and_shop_pricing_do_not_stay_on_the_new_product(self):
        self.app.edit_order_product(self.admin, "ORDER-1", self.body())
        state = self.state()
        order = state["orders"]["ORDER-1"]
        self.assertFalse({"gstRate", "hsnCode", "gstAmount"} & set(order["items"][0]))
        self.assertNotIn("gstSnapshot", order)
        self.assertEqual((order["taxes"], order["taxInvoiceSnapshotStatus"]), (0, "unavailable"))
        self.assertFalse([row for row in state["linePricing"].get("ORDER-1", []) if row["productId"] == OLD])
        entry = state["orderChangeHistory"]["ORDER-1"][-1]
        self.assertEqual((entry["type"], entry["itemFrom"]["productId"], entry["previousTaxes"]), ("product_changed", OLD, 182.44))
        self.assertEqual(entry["previousGstSnapshot"], {"policyId": "old"})
        self.assertNotIn("Model sent", json.dumps(order), "the private reason must not reach the customer's order")
        self.assertIn("order_product_changed", {row["action"] for row in self.store.audit()})

    def test_a_double_submit_moves_stock_once(self):
        self.app.edit_order_product(self.admin, "ORDER-1", self.body())
        self.refused("line_changed")

    def test_an_order_holding_no_stock_keeps_holding_none(self):
        self.put("FREE", inventoryCommitted=False)
        self.assertFalse(self.app.edit_order_product(self.admin, "FREE", self.body())["stockMoved"])
        state = self.state()
        self.assertEqual((state["inventory"][OLD_V], state["inventory"][NEW_V]), (4, 2))
        self.assertIs(state["orders"]["FREE"]["inventoryCommitted"], False)

    def test_refusals_change_nothing(self):
        self.refused("order_not_found", "MISSING")
        self.refused("product_unchanged", productId=OLD, variantId=OLD_V)
        self.refused("product_unavailable", variantId="nope")
        self.refused("outside_delivery_unavailable", productId="sd-prod-003", variantId="sd-prod-003-var-1")
        self.refused("line_changed", line=1)
        self.refused("invalid_product_change", line=True)
        self.refused("invalid_product_change", grandTotal=1)
        self.refused("reason_required", reason=" ")
        for order_id, code, fields in (
            ("SENT", "order_locked", {"status": "out_for_delivery"}),
            ("REFUNDED", "refunded_order", {"paymentStatus": "refunded"}),
            ("REFUNDING", "refund_pending", {"refundRequest": {"status": "processing"}}),
            ("ASKED", "cancellation_request_open", {"cancellationRequest": {"status": "requested"}}),
            ("EXCHANGE", "product_locked", {"exchangeRequests": [{"id": "x"}]}),
            ("TAXED", "tax_added_to_total", {"grandTotal": 1378.44}),
        ):
            self.put(order_id, **fields)
            self.refused(code, order_id)
        with self.app.payments.store.lock:
            self.app.payments.store.state["inventory"][NEW_V] = 0
            self.app.payments.store.save()
        self.refused("insufficient_stock")

    def test_an_issued_invoice_or_a_failed_save_blocks_the_change(self):
        with patch.object(self.app.order_changes, "_issued_invoice", return_value={"number": "1"}):
            self.refused("tax_invoice_issued")
        before = self.state()
        with patch.object(self.app.payments.store, "save", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.app.edit_order_product(self.admin, "ORDER-1", self.body())
        self.assertEqual(self.state(), before)

    def test_the_linked_delivery_request_follows_the_order(self):
        self.put("LINKED", deliveryRequestId="req1")
        with self.app.payments.store.lock:
            self.app.payments.store.state["deliveryRequests"]["req1"] = {
                "id": "req1", "orderId": "LINKED", "productId": OLD, "variantId": OLD_V, "status": "paid",
                "quote": {"grandTotal": 1196},
            }
            self.app.payments.store.save()
        self.app.edit_order_product(self.admin, "LINKED", self.body())
        request = self.state()["deliveryRequests"]["req1"]
        self.assertEqual((request["productId"], request["variantId"], request["quote"]), (NEW, NEW_V, {"grandTotal": 1196}))

    def test_the_route_needs_an_admin_session_and_csrf(self):
        root = Path(self.temporary.name)
        server = SERVER.create_admin_server(
            "127.0.0.1", 0, root / "styledash.db", self.key, ROOT / "server/payment-data/catalog.json",
            ROOT / "server/payment-data/settings.json", root / "data", ROOT / "server/admin", root / "backups",
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        client = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(CookieJar())
        )

        def call(method, path, body, **headers):
            request = urllib.request.Request(
                f"http://127.0.0.1:{server.server_address[1]}{path}", method=method, data=json.dumps(body).encode(),
                headers={"Host": "127.0.0.1:8081", "Origin": "http://127.0.0.1:8081",
                         "Content-Type": "application/json", **headers},
            )
            try:
                with client.open(request) as response:
                    return response.status, json.loads(response.read())
            except urllib.error.HTTPError as error:
                with error:
                    return error.code, json.loads(error.read())

        path, change = "/api/admin/orders/ORDER-1/product", self.body(productId=OLD, variantId=OLD + "-var-2")
        self.put("ORDER-1", deliveryMethod="standard")
        before = self.state()
        self.assertEqual(call("PATCH", path, change)[0], 401)
        call("POST", "/api/admin/login", {"username": "owner@example.test", "password": "long administrator password 123"})
        status, login = call("POST", "/api/admin/totp", {"code": pyotp.TOTP(self.secret).now()})
        self.assertEqual(status, 200)
        self.assertEqual(call("PATCH", path, change)[0], 403)
        self.assertEqual(self.state(), before)
        # The page uses Edit now (test_edit_form_money); this old call is retired because it kept the old price.
        status, result = call("PATCH", path, change, **{"X-CSRF-Token": login["csrfToken"]})
        self.assertEqual((status, result["code"]), (410, "edit_order_product_retired"))
        self.assertEqual(self.state(), before)


if __name__ == "__main__":
    unittest.main()
