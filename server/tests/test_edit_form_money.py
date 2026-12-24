"""One Edit (product / price / address) and the pending balance it can leave. Synthetic data only."""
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
from datetime import datetime, timedelta, timezone
from http.cookiejar import CookieJar
from pathlib import Path
from unittest.mock import MagicMock, patch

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


SECURITY = load("edit_form_security", ROOT / "scripts" / "styledash_security.py")
ADMIN = load("edit_form_admin", ROOT / "scripts" / "styledash_admin.py")
SERVER = load("edit_form_server", ROOT / "scripts" / "termux-admin-server.py")
import order_money  # noqa: E402  (scripts is on the path)

OLD, NEW, THIRD = "sd-prod-001", "sd-prod-002", "sd-prod-003"
OLD_V, NEW_V, THIRD_V = OLD + "-var-1", NEW + "-var-1", THIRD + "-var-1"
TODAY = datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()
ADDRESS = {"name": "Test", "city": "Alote", "state": "Madhya Pradesh", "pincode": "457114",
           "street": "12 Test Road", "phone": "9876543210"}


def pay(**changes):
    return {"method": "upi", "amount": 100, "paymentDate": TODAY, "reference": "UPI-BAL-0001", "bankCreditVerified": True, **changes}


def give_back(**changes):
    return {"method": "upi", "amount": 195, "returnDate": TODAY, "reference": "UPI-RET-0001", "moneySent": True, **changes}


class EditFormTests(unittest.TestCase):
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
        statics = self.app.payments._static_products
        statics[NEW]["outsideNeemuchDeliveryAvailable"] = True
        statics[THIRD]["outsideNeemuchDeliveryAvailable"] = True
        self.price(OLD, 1295)  # the old product is now listed at Rs 1295
        self.price(NEW, 1295)
        self.price(THIRD, 1000)
        self.put("ORDER-1")

    def price(self, product_id: str, rupees: int):
        product = self.app.payments._static_products[product_id]
        product["price"] = rupees
        for variant in product["variants"]:
            variant["price"] = rupees
        with self.app.payments._products_lock:
            self.app.payments._products_catalog_version = None

    def put(self, order_id: str, **fields):
        order = {
            "id": order_id, "userId": "u1", "status": "packed", "paymentStatus": "paid", "paymentMethod": "external_cash",
            "externalPayment": {"method": "cash", "amountPaise": 119600, "reference": "TESTREF1", "paymentDate": "2026-12-20"},
            "items": [{"productId": OLD, "productName": "Old watch", "variantId": OLD_V, "quantity": 1, "unitPrice": 1195,
                       "lineTotal": 1195, "reservedVariantIds": [OLD_V], "gstRate": 18, "hsnCode": "9102", "gstAmount": 182.29}],
            "address": dict(ADDRESS), "deliveryMethod": "outstation", "subtotal": 1195, "discount": 0, "walletAmount": 0,
            "deliveryFee": 1, "tryAtHomeFee": 0, "taxes": 182.44, "grandTotal": 1196, "amount": 119600,
            "inventoryCommitted": True, "trackingId": "TRACK1", "createdAt": "2026-12-20T08:40:00+00:00", "statusHistory": [],
            "gstSnapshot": {"policyId": "old"}, "taxInvoiceSnapshotStatus": "complete", **fields,
        }
        with self.app.payments.store.lock:
            state = self.app.payments.store.state
            state["orders"][order_id] = order
            state["externalPayments"]["TESTREF1"] = order_id
            state["inventory"].update({OLD_V: 4, NEW_V: 2, THIRD_V: 3})
            state.setdefault("linePricing", {})[order_id] = [
                {"line": 0, "productId": OLD, "variantId": OLD_V, "shopGstStatusAtOrder": "not_registered"}
            ]
            self.app.payments.store.save()

    def state(self):
        with self.app.payments.store.lock:
            return copy.deepcopy(self.app.payments.store.state)

    def order(self, order_id="ORDER-1"):
        return self.state()["orders"][order_id]

    def change(self, variant=NEW_V, product=NEW, **extra):
        return {"line": 0, "currentVariantId": OLD_V, "productId": product, "variantId": variant, "mode": "change", **extra}

    def body(self, product=None, expected=None, **rest):
        body = {"reason": "Model sent", **rest}
        if product is not False:
            body["product"] = product or self.change()
        if expected is not None:
            body["expectedTotalPaise"] = expected
        return body

    def save(self, order_id="ORDER-1", **kwargs):
        body = self.body(**kwargs)
        if "product" in body and "expectedTotalPaise" not in body:
            body["expectedTotalPaise"] = self.app.edit_order_preview(order_id, {k: v for k, v in body.items() if k != "reason"})["money"]["newTotalPaise"]
        return self.app.edit_order(self.admin, order_id, body)

    def refused(self, code, order_id="ORDER-1", fn=None, *args):
        before = self.state()
        with self.assertRaises(SERVER.SecurityError) as caught:
            (fn or self.save)(*args) if fn else self.save(order_id)
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(self.state(), before, "a refused change must leave everything as it was")

    # ------------------------------------------------------------------ price
    def test_higher_price_leaves_a_pending_balance_and_never_touches_the_first_payment(self):
        before = self.order()
        preview = self.app.edit_order_preview("ORDER-1", {"product": self.change()})["money"]
        self.assertEqual((preview["oldTotalPaise"], preview["newTotalPaise"], preview["paidPaise"], preview["differencePaise"],
                          preview["pendingPaise"]), (119600, 129600, 119600, 10000, 10000))
        self.assertEqual(self.order(), before, "a preview writes nothing")
        result = self.save()
        order, state = self.order(), self.state()
        item = order["items"][0]
        self.assertEqual((item["productId"], item["unitPrice"], item["lineTotal"], order["subtotal"], order["grandTotal"]),
                         (NEW, 1295, 1295, 1295, 1296))
        for key in ("externalPayment", "amount", "paymentStatus", "paymentMethod", "trackingId", "status", "deliveryFee"):
            self.assertEqual(order[key], before[key], key + " must not change")
        self.assertEqual((order["taxes"], order["taxInvoiceSnapshotStatus"]), (0, "unavailable"))
        self.assertNotIn("gstSnapshot", order)
        self.assertEqual((state["inventory"][OLD_V], state["inventory"][NEW_V]), (5, 1))
        summary = result["order"]["paymentSummary"]
        self.assertEqual((summary["totalPaise"], summary["paidPaise"], summary["pendingPaise"], summary["toReturnPaise"]),
                         (129600, 119600, 10000, 0))
        entry = state["orderChangeHistory"]["ORDER-1"][-1]
        self.assertEqual((entry["type"], entry["previousGrandTotal"], entry["newGrandTotal"]), ("product_changed", 1196, 1296))
        self.assertIn("Order total updated", json.dumps(order["statusHistory"]))
        self.assertNotIn("Model sent", json.dumps(order))
        self.assertFalse([row for row in state["linePricing"].get("ORDER-1", []) if row["productId"] == OLD])

    def test_same_price_changes_the_product_only(self):
        self.price(NEW, 1195)
        self.save()
        order = self.order()
        self.assertEqual((order["grandTotal"], order["subtotal"], order.get("moneyAdjusted")), (1196, 1195, None))
        self.assertIsNone(order_money.summary(order))

    def test_lower_price_shows_money_to_return_and_nothing_is_sent_automatically(self):
        self.price(NEW, 1000)
        result = self.save()
        order = self.order()
        self.assertEqual((order["grandTotal"], order["amount"], order["paymentStatus"]), (1001, 119600, "paid"))
        self.assertEqual(result["order"]["paymentSummary"]["toReturnPaise"], 19500)
        self.assertEqual(result["order"]["paymentSummary"]["pendingPaise"], 0)
        self.assertNotIn("externalRefund", order)
        self.assertNotIn("customerReturns", order)

    def test_update_to_current_price_moves_no_stock_and_keeps_the_product(self):
        before = self.state()
        preview = self.app.edit_order_preview("ORDER-1", {"product": {"mode": "reprice", "line": 0, "currentVariantId": OLD_V}})
        self.assertEqual((preview["money"]["newTotalPaise"], preview["money"]["pendingPaise"], preview["stockMoves"]), (129600, 10000, False))
        self.save(product={"mode": "reprice", "line": 0, "currentVariantId": OLD_V})
        state = self.state()
        order = state["orders"]["ORDER-1"]
        self.assertEqual((order["items"][0]["variantId"], order["items"][0]["unitPrice"], order["grandTotal"]), (OLD_V, 1295, 1296))
        self.assertEqual(state["inventory"], before["inventory"], "no stock moved")
        self.assertEqual(state["orderChangeHistory"]["ORDER-1"][-1]["type"], "price_updated")
        self.refused("price_current", fn=lambda *_: self.save(product={"mode": "reprice", "line": 0, "currentVariantId": OLD_V}))

    def test_the_total_must_be_the_one_the_administrator_saw(self):
        before = self.state()
        with self.assertRaises(SERVER.SecurityError) as caught:
            self.app.edit_order(self.admin, "ORDER-1", self.body(expected=129500))
        self.assertEqual(caught.exception.code, "total_changed")
        with self.assertRaises(SERVER.SecurityError) as caught:
            self.app.edit_order(self.admin, "ORDER-1", self.body())
        self.assertEqual(caught.exception.code, "total_review_required")
        self.assertEqual(self.state(), before)

    def test_other_lines_discount_and_delivery_stay(self):
        second = {"productId": THIRD, "productName": "Other", "variantId": THIRD_V, "quantity": 2, "unitPrice": 100,
                  "lineTotal": 200, "reservedVariantIds": [THIRD_V]}
        order = self.order()
        self.put("MULTI", items=[order["items"][0], second], subtotal=1395, discount=50, deliveryFee=20, grandTotal=1365,
                 amount=136500, externalPayment={"method": "upi", "amountPaise": 136500, "reference": "MULTIREF1", "paymentDate": "2026-12-20"})
        preview = self.app.edit_order_preview("MULTI", {"product": self.change()})["money"]
        self.assertEqual((preview["newTotalPaise"], preview["discount"], preview["deliveryFee"]), (146500, 50, 20))
        self.save("MULTI")
        saved = self.order("MULTI")
        self.assertEqual((saved["subtotal"], saved["discount"], saved["deliveryFee"], saved["grandTotal"], saved["items"][1]), (1495, 50, 20, 1465, second))

    # ------------------------------------------------------------------ one write
    def test_product_and_address_save_together(self):
        new_address = {**ADDRESS, "street": "99 New Road", "city": "Nimach"}
        self.save(address=new_address)
        order = self.order()
        self.assertEqual((order["items"][0]["productId"], order["address"]["street"], order["address"]["city"]), (NEW, "99 New Road", "Nimach"))
        types = [row["type"] for row in self.state()["orderChangeHistory"]["ORDER-1"]]
        self.assertEqual(types, ["product_changed", "address_changed"])

    def test_address_only_works_and_an_unchanged_address_is_refused(self):
        self.app.edit_order(self.admin, "ORDER-1", {"reason": "Moved house", "address": {**ADDRESS, "street": "1 Other Street"}})
        order = self.order()
        self.assertEqual((order["address"]["street"], order["grandTotal"], order["items"][0]["variantId"]), ("1 Other Street", 1196, OLD_V))
        same = {key: value for key, value in order["address"].items() if key != "id"}
        with self.assertRaises(SERVER.SecurityError) as caught:
            self.app.edit_order(self.admin, "ORDER-1", {"reason": "Again", "address": same})
        self.assertEqual(caught.exception.code, "address_unchanged")

    def test_a_failure_part_way_changes_nothing(self):
        before = self.state()
        with patch.object(self.app.payments.store, "save", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.save(address={**ADDRESS, "street": "99 New Road"})
        self.assertEqual(self.state(), before)
        with self.assertRaises(SERVER.SecurityError) as caught:  # a bad address part stops the product part too
            self.save(address={**ADDRESS, "pincode": "12"})
        self.assertEqual(caught.exception.code, "invalid_address")
        self.assertEqual(self.state(), before)
        with patch.object(self.app.payments, "_try_decrement_inventory", return_value=False), self.assertRaises(SERVER.SecurityError):
            self.save(address={**ADDRESS, "street": "99 New Road"})
        self.assertEqual(self.state(), before)

    def test_the_address_rules_still_apply(self):
        self.put("LOCAL", deliveryMethod="standard", status="placed", externalPayment={"method": "cash", "amountPaise": 119600, "reference": "LOCALREF1", "paymentDate": "2026-12-20"})
        before = self.state()
        with self.assertRaises(SERVER.SecurityError) as caught:  # a local order must be in Madhya Pradesh
            self.app.edit_order(self.admin, "LOCAL", {"reason": "Moved", "address": {**ADDRESS, "state": "Kerala"}})
        self.assertEqual(caught.exception.code, "invalid_state")
        with self.assertRaises(SERVER.SecurityError) as caught:
            self.app.edit_order(self.admin, "LOCAL", {"reason": "Moved", "address": {**ADDRESS, "pincode": "1234567"}})
        self.assertEqual(caught.exception.code, "invalid_address")
        self.assertEqual(self.state(), before)
        # an outside order may change state; the checkout GST is dropped for the new place of supply
        self.put("GSTSTATE", gstSnapshot={"placeOfSupplyStateCode": "23"})
        self.app.edit_order(self.admin, "GSTSTATE", {"reason": "Moved to Kerala", "address": {**ADDRESS, "state": "Kerala", "street": "1 Beach Road"}})
        saved = self.order("GSTSTATE")
        self.assertNotIn("gstSnapshot", saved)
        self.assertEqual(self.state()["orderChangeHistory"]["GSTSTATE"][-1]["previousGstSnapshot"], {"placeOfSupplyStateCode": "23"})

    def test_withdrawing_a_cancellation_request_works_with_an_address_change_only(self):
        self.put("ASKED", cancellationRequest={"status": "requested", "requestedAt": "x"})
        self.refused("cancellation_request_open", "ASKED", fn=lambda *_: self.save("ASKED"))
        self.app.edit_order(self.admin, "ASKED", {"reason": "Only the address", "address": {**ADDRESS, "street": "5 Other Lane"},
                                                  "withdrawCancellationRequest": True})
        order = self.order("ASKED")
        self.assertNotIn("cancellationRequest", order)
        self.assertEqual(self.state()["orderChangeHistory"]["ASKED"][-1]["withdrawnCancellationRequest"]["status"], "withdrawn")

    def test_the_linked_delivery_request_and_its_quote_follow(self):
        self.put("LINKED", deliveryRequestId="req1")
        with self.app.payments.store.lock:
            self.app.payments.store.state["deliveryRequests"]["req1"] = {
                "id": "req1", "orderId": "LINKED", "productId": OLD, "variantId": OLD_V, "unitPrice": 1195, "productSubtotal": 1195,
                "status": "paid", "address": {"id": "addr-outstation"},
                "quote": {"unitPrice": 1195, "productSubtotal": 1195, "deliveryFee": 1, "grandTotal": 1196},
            }
            self.app.payments.store.save()
        self.save("LINKED", address={**ADDRESS, "street": "7 Link Road"})
        request = self.state()["deliveryRequests"]["req1"]
        self.assertEqual((request["variantId"], request["unitPrice"], request["productSubtotal"]), (NEW_V, 1295, 1295))
        self.assertEqual(request["quote"], {"unitPrice": 1295, "productSubtotal": 1295, "deliveryFee": 1, "grandTotal": 1296})
        self.assertEqual(request["address"]["street"], "7 Link Road")

    # ------------------------------------------------------------------ balance payments
    def test_pay_now_records_a_separate_payment_in_the_same_save(self):
        self.save(balancePayment=pay())
        order = self.order()
        self.assertEqual(order["externalPayment"]["amountPaise"], 119600)
        self.assertEqual(len(order["balancePayments"]), 1)
        self.assertEqual((order["balancePayments"][0]["amountPaise"], order["balancePayments"][0]["method"]), (10000, "upi"))
        self.assertEqual(order_money.pending_paise(order), 0)
        self.assertEqual(self.state()["externalPayments"]["UPI-BAL-0001"], "ORDER-1")

    def test_record_pending_payment_later_once_only(self):
        self.save()
        first = self.app.record_order_balance_payment(self.admin, "ORDER-1", pay(amount=40))
        self.assertEqual((first["idempotent"], first["pendingPaise"]), (False, 6000))
        again = self.app.record_order_balance_payment(self.admin, "ORDER-1", pay(amount=40))  # a double click
        self.assertEqual((again["idempotent"], again["pendingPaise"]), (True, 6000))
        self.assertEqual(len(self.order()["balancePayments"]), 1)
        rest = self.app.record_order_balance_payment(self.admin, "ORDER-1", pay(amount=60, reference="UPI-BAL-0002", method="cash"))
        self.assertEqual(rest["pendingPaise"], 0)
        self.assertEqual(len(self.order()["balancePayments"]), 2)

    def test_balance_payment_refusals(self):
        self.save()
        before = self.state()
        for code, body in (
            ("payment_exceeds_balance", pay(amount=101)),
            ("duplicate_external_payment", pay(reference="TESTREF1")),  # the first payment's reference
            ("payment_verification_required", pay(bankCreditVerified=False)),
            ("invalid_external_payment", pay(method="card")),
            ("invalid_external_amount", pay(amount=0)),
            ("invalid_payment_date", pay(paymentDate="2999-01-01")),
            ("invalid_external_reference", pay(reference="12")),
            ("invalid_external_payment", {**pay(), "extra": 1}),
        ):
            with self.assertRaises(SERVER.SecurityError, msg=code) as caught:
                self.app.record_order_balance_payment(self.admin, "ORDER-1", body)
            self.assertEqual(caught.exception.code, code)
        self.assertEqual(self.state(), before)
        self.app.record_order_balance_payment(self.admin, "ORDER-1", pay(amount=10))
        with self.assertRaises(SERVER.SecurityError) as caught:  # same reference, different amount: not a repeat click
            self.app.record_order_balance_payment(self.admin, "ORDER-1", pay(amount=20))
        self.assertEqual(caught.exception.code, "duplicate_external_payment")
        self.put("OTHER")
        with self.assertRaises(SERVER.SecurityError) as caught:  # another order cannot reuse the reference
            self.app.record_order_balance_payment(self.admin, "OTHER", pay(amount=10))
        self.assertIn(caught.exception.code, {"duplicate_external_payment", "no_pending_balance"})

    def test_an_order_with_no_balance_takes_no_payment(self):
        with self.assertRaises(SERVER.SecurityError) as caught:
            self.app.record_order_balance_payment(self.admin, "ORDER-1", pay())
        self.assertEqual(caught.exception.code, "no_pending_balance")

    def test_a_payment_with_a_price_change_needs_a_balance(self):
        self.price(NEW, 1000)
        before = self.state()
        with self.assertRaises(SERVER.SecurityError) as caught:
            self.save(balancePayment=pay())
        self.assertEqual(caught.exception.code, "no_pending_balance")
        self.assertEqual(self.state(), before)

    # ------------------------------------------------------------------ returns
    def test_return_to_the_customer_is_recorded_by_hand_and_blocks_another_product_change(self):
        self.price(NEW, 1000)
        self.save()
        self.refused("return_pending", fn=lambda *_: self.app.edit_order(
            self.admin, "ORDER-1", {"reason": "Again", "product": {"mode": "reprice", "line": 0, "currentVariantId": NEW_V}, "expectedTotalPaise": 100100}))
        self.app.edit_order(self.admin, "ORDER-1", {"reason": "Address only", "address": {**ADDRESS, "street": "3 Calm Street"}})
        first = self.app.record_order_customer_return(self.admin, "ORDER-1", give_back(amount=100))
        self.assertEqual(first["toReturnPaise"], 9500)
        self.assertTrue(self.app.record_order_customer_return(self.admin, "ORDER-1", give_back(amount=100))["idempotent"])
        self.assertEqual(len(self.order()["customerReturns"]), 1)
        done = self.app.record_order_customer_return(self.admin, "ORDER-1", give_back(amount=95, reference="UPI-RET-0002"))
        self.assertEqual(done["toReturnPaise"], 0)
        self.assertEqual(self.order()["externalPayment"]["amountPaise"], 119600)
        with self.assertRaises(SERVER.SecurityError) as caught:
            self.app.record_order_customer_return(self.admin, "ORDER-1", give_back(amount=1, reference="UPI-RET-0003"))
        self.assertEqual(caught.exception.code, "nothing_to_return")

    def test_return_refusals(self):
        self.price(NEW, 1000)
        self.save()
        before = self.state()
        for code, body in (
            ("return_exceeds_balance", give_back(amount=196)),
            ("return_confirmation_required", give_back(moneySent=False)),
            ("invalid_customer_return", give_back(method="card")),
            ("duplicate_external_reference", give_back(reference="TESTREF1")),
            ("invalid_payment_date", give_back(returnDate="2999-01-01")),
        ):
            with self.assertRaises(SERVER.SecurityError, msg=code) as caught:
                self.app.record_order_customer_return(self.admin, "ORDER-1", body)
            self.assertEqual(caught.exception.code, code)
        self.assertEqual(self.state(), before)

    # ------------------------------------------------------------------ refusals that existed before still hold
    def test_blocks_that_existed_before_still_hold(self):
        for order_id, code, fields in (
            ("SENT", "order_locked", {"status": "out_for_delivery"}),
            ("DONE", "order_locked", {"status": "delivered"}),
            ("GONE", "order_locked", {"status": "cancelled"}),
            ("REFUNDED", "refunded_order", {"paymentStatus": "refunded"}),
            ("REFUNDING", "refund_pending", {"refundRequest": {"status": "processing"}}),
            ("ASKED", "cancellation_request_open", {"cancellationRequest": {"status": "requested"}}),
            ("EXCHANGE", "product_locked", {"exchangeRequests": [{"id": "x"}]}),
            ("TRY", "product_locked", {"items": [{"productId": OLD, "variantId": OLD_V, "quantity": 1, "unitPrice": 1195,
                                                  "lineTotal": 1195, "tryAtHome": {"status": "reserved"}}]}),
            ("TAXED", "tax_added_to_total", {"grandTotal": 1378.44}),
            ("UNPAID", "payment_not_confirmed", {"paymentStatus": "pending"}),
        ):
            self.put(order_id, **fields)
            self.refused(code, order_id, fn=lambda *_, o=order_id: self.save(o))
        with patch.object(self.app.order_changes, "_issued_invoice", return_value={"number": "1"}):
            self.refused("tax_invoice_issued")
        with self.app.payments.store.lock:
            self.app.payments.store.state["inventory"][NEW_V] = 0
            self.app.payments.store.save()
        self.refused("insufficient_stock")

    def test_a_double_submit_changes_stock_once(self):
        self.save()
        stock = self.state()["inventory"]
        self.refused("line_changed")
        self.assertEqual(self.state()["inventory"], stock)

    # ------------------------------------------------------------------ orders paid later (COD)
    def test_cash_on_delivery_only_changes_the_amount_to_collect(self):
        self.put("COD", paymentMethod="cod", paymentStatus="pending", status="placed", externalPayment=None, amount=9900,
                 codAdvanceAmount=99, codAdvancePaid=True, codAmountDue=1097, grandTotal=1196)
        with self.app.payments.store.lock:
            self.app.payments.store.state["orders"]["COD"].pop("externalPayment")
            self.app.payments.store.save()
        preview = self.app.edit_order_preview("COD", {"product": self.change()})["money"]
        self.assertEqual((preview["kind"], preview["oldCodDue"], preview["newCodDue"], preview["pendingPaise"]), ("cod", 1097, 1197, 0))
        self.save("COD")
        order = self.order("COD")
        self.assertEqual((order["grandTotal"], order["codAmountDue"], order["amount"], order["codAdvanceAmount"]), (1296, 1197, 9900, 99))
        self.assertIsNone(order_money.summary(order), "Cash on Delivery has no pending balance")

    # ------------------------------------------------------------------ refunds, status, reports, readers
    def test_full_refund_and_cancel_returns_everything_received_including_the_balance(self):
        self.save(balancePayment=pay())
        order = self.order()
        self.assertEqual(order_money.net_paid_paise(order), 129600)
        notifier = MagicMock()
        with patch.object(SERVER, "owner_notifier", return_value=notifier):
            refund = {"method": "upi", "amount": 1196, "refundDate": TODAY, "reference": "RFND-0001", "reason": "Customer left", "refundSent": True}
            with self.assertRaises(SERVER.SecurityError) as caught:  # the first payment alone is no longer the full amount
                self.app.refund_external_payment_and_cancel("admin-1", "ORDER-1", refund)
            self.assertEqual(caught.exception.code, "external_refund_amount_mismatch")
            result = self.app.refund_external_payment_and_cancel("admin-1", "ORDER-1", {**refund, "amount": 1296})
        saved = self.order()
        self.assertEqual((saved["status"], saved["paymentStatus"], saved["externalRefund"]["amountPaise"]), ("cancelled", "refunded", 129600))
        self.assertFalse(result["idempotent"])
        self.assertEqual(saved["externalPayment"]["amountPaise"], 119600)

    def test_gateway_refunds_are_blocked_while_money_is_recorded_outside_the_gateway(self):
        self.put("CF", paymentMethod="cashfree", cashfreePaymentId="cfpay1", externalPayment=None)
        with self.app.payments.store.lock:
            self.app.payments.store.state["orders"]["CF"].pop("externalPayment")
            self.app.payments.store.save()
        self.save("CF", balancePayment=pay(reference="CF-BAL-0001"))
        before = self.state()
        with patch.object(self.app, "_cashfree_refund_via_public_service") as gateway:
            with self.assertRaises(SERVER.SecurityError) as caught:
                self.app.cashfree_refund("admin-1", "CF", {"action": "initiate", "reason": "Cancelled"})
            self.assertEqual(caught.exception.code, "gateway_refund_blocked")
            gateway.assert_not_called()
        with self.assertRaises(SERVER.SecurityError) as caught:
            self.app.refund_and_cancel_order("admin-1", "CF", "Cancelled")
        self.assertEqual(caught.exception.code, "gateway_refund_blocked")
        self.assertEqual(self.state(), before)
        # an order nobody repriced is untouched by the guard
        self.assertIsNone(order_money.gateway_refund_block(self.order("ORDER-1")))
        self.assertEqual(self.order("CF")["amount"], 119600, "the gateway amount stays the amount that was charged")

    def test_a_gateway_order_is_settled_by_giving_the_balance_back_and_then_refunded_by_the_gateway(self):
        self.put("CF", paymentMethod="cashfree", cashfreePaymentId="cfpay1", externalPayment=None)
        with self.app.payments.store.lock:
            self.app.payments.store.state["orders"]["CF"].pop("externalPayment")
            self.app.payments.store.save()
        self.save("CF", balancePayment=pay(reference="CF-BAL-0001"))
        self.assertEqual(order_money.summary(self.order("CF"))["returnablePaise"], 10000)
        self.assertIsNotNone(order_money.gateway_refund_block(self.order("CF")))
        self.app.record_order_customer_return(self.admin, "CF", give_back(amount=100, reference="UPI-RET-CF01"))
        self.assertIsNone(order_money.gateway_refund_block(self.order("CF")), "the gateway may refund what it charged now")
        self.assertEqual(self.order("CF")["amount"], 119600)
        with self.assertRaises(SERVER.SecurityError) as caught:
            self.app.record_order_customer_return(self.admin, "CF", give_back(amount=1, reference="UPI-RET-CF02"))
        self.assertEqual(caught.exception.code, "nothing_to_return")

    def test_the_cashfree_refund_itself_refuses_while_money_is_held_outside_the_gateway(self):
        import cashfree_payments
        self.put("CF", paymentMethod="cashfree", cashfreePaymentId="cfpay1", currency="INR")
        with self.app.payments.store.lock:
            self.app.payments.store.state["orders"]["CF"].pop("externalPayment")
            self.app.payments.store.save()
        self.save("CF", balancePayment=pay(reference="CF-BAL-0001"))
        transport = MagicMock(return_value={})
        gateway = cashfree_payments.CashfreePayments(self.app.payments, transport=transport)
        gateway._configured = lambda: True  # no real key is read or used: the refusal comes before any request
        before = self.state()
        with self.assertRaises(cashfree_payments.CashfreeError) as caught:
            gateway.initiate_refund("CF", "Customer cancelled the order")
        self.assertEqual(caught.exception.code, "gateway_refund_blocked")
        self.assertEqual(self.state(), before, "nothing is recorded when the refund is refused")
        transport.assert_not_called()

    def test_nothing_is_recorded_while_a_refund_is_on_its_way_or_after_the_order_is_closed(self):
        self.save()
        for status in ("submitting", "processing", "uncertain", "processed"):
            with self.app.payments.store.lock:
                self.app.payments.store.state["orders"]["ORDER-1"]["refundRequest"] = {"status": status}
                self.app.payments.store.save()
            before = self.state()
            with self.assertRaises(SERVER.SecurityError) as caught:
                self.app.record_order_balance_payment(self.admin, "ORDER-1", pay())
            self.assertEqual(caught.exception.code, "order_closed", status)
            with self.assertRaises(SERVER.SecurityError) as caught:
                self.app.record_order_customer_return(self.admin, "ORDER-1", give_back())
            self.assertEqual(caught.exception.code, "order_closed", status)
            self.assertEqual(self.state(), before)

    def test_money_cannot_be_dated_before_the_order_or_in_the_future(self):
        self.save()
        for day in ("2026-12-19", "2000-01-01"):
            with self.assertRaises(SERVER.SecurityError) as caught:
                self.app.record_order_balance_payment(self.admin, "ORDER-1", pay(paymentDate=day))
            self.assertEqual(caught.exception.code, "invalid_payment_date", day)
        self.assertEqual(self.order()["balancePayments"] if "balancePayments" in self.order() else [], [])
        # the day the order was placed (IST) is allowed
        self.app.record_order_balance_payment(self.admin, "ORDER-1", pay(paymentDate="2026-12-20"))
        self.put("LOW")
        self.save("LOW", product=self.change(variant=THIRD_V, product=THIRD))
        with self.assertRaises(SERVER.SecurityError) as caught:
            self.app.record_order_customer_return(self.admin, "LOW", give_back(returnDate="2026-12-19"))
        self.assertEqual(caught.exception.code, "invalid_payment_date")
        # the same rule when the payment is entered inside the Edit form
        self.put("PAYNOW")
        before = self.state()
        with self.assertRaises(SERVER.SecurityError) as caught:
            self.save("PAYNOW", balancePayment=pay(paymentDate="2026-12-01", reference="UPI-OLD-0001"))
        self.assertEqual(caught.exception.code, "invalid_payment_date")
        self.assertEqual(self.state(), before)

    def test_the_same_return_reference_is_not_used_twice_on_one_order_even_for_cash(self):
        self.put("LOW")
        self.save("LOW", product=self.change(variant=THIRD_V, product=THIRD))
        self.app.record_order_customer_return(self.admin, "LOW", give_back(method="cash", amount=100, reference="CASH-RET-01"))
        before = self.state()
        with self.assertRaises(SERVER.SecurityError) as caught:
            self.app.record_order_customer_return(self.admin, "LOW", give_back(method="cash", amount=95, reference="CASH-RET-01"))
        self.assertEqual(caught.exception.code, "duplicate_external_reference")
        self.assertEqual(self.state(), before)

    def test_one_transfer_cannot_be_both_a_return_and_a_payment(self):
        self.put("LOW")
        self.save("LOW", product=self.change(variant=THIRD_V, product=THIRD))
        self.app.record_order_customer_return(self.admin, "LOW", give_back(reference="UPI-MIRROR-1"))
        self.save()
        before = self.state()
        with self.assertRaises(SERVER.SecurityError) as caught:
            self.app.record_order_balance_payment(self.admin, "ORDER-1", pay(reference="upi-mirror-1"))
        self.assertEqual(caught.exception.code, "duplicate_external_payment")
        self.assertEqual(self.state(), before)

    def test_month_end_keeps_the_payment_reference_and_gateway_ids_of_every_kind_of_order(self):
        import order_profit
        kinds = (
            ({"paymentMethod": "external_upi", "externalPayment": {"reference": "UTR1234567", "amountPaise": 119600, "paymentDate": "2026-12-20"}},
             ("UTR1234567", None)),
            ({"paymentMethod": "cashfree", "cashfreeOrderId": "CF-ORD-1", "cashfreePaymentId": "CFPAY1"}, ("CF-ORD-1", "CFPAY1")),
            ({"paymentMethod": "upi", "razorpayOrderId": "order_1", "razorpayPaymentId": "pay_1"}, ("order_1", "pay_1")),
        )
        for fields, (reference, payment_id) in kinds:
            for adjusted in (False, True):
                order = {"amount": 119600, "paymentVerifiedAt": "2026-12-20T09:00:00+00:00", **fields,
                         **({"moneyAdjusted": True} if adjusted else {})}
                shown = order_profit._online_payment(order, 129600 if adjusted else 119600)
                self.assertEqual((shown["reference"], shown["paymentId"]), (reference, payment_id), (fields["paymentMethod"], adjusted))

    def test_a_pending_balance_warns_before_out_for_delivery_and_delivered_but_lets_the_administrator_go_on(self):
        self.save()
        admin_id = self.admin["id"]
        with self.assertRaises(SERVER.SecurityError) as caught:
            self.app.update_order_status(admin_id, "ORDER-1", "out_for_delivery")
        self.assertEqual(caught.exception.code, "pending_balance")
        self.assertEqual(self.order()["status"], "packed")
        self.app.update_order_status(admin_id, "ORDER-1", "out_for_delivery", None, True)
        self.assertEqual(self.order()["status"], "out_for_delivery")
        with self.assertRaises(SERVER.SecurityError) as caught:
            self.app.update_order_status(admin_id, "ORDER-1", "delivered")
        self.assertEqual(caught.exception.code, "pending_balance")
        self.app.update_order_status(admin_id, "ORDER-1", "delivered", None, True)
        self.assertEqual(self.order()["status"], "delivered")
        self.app.record_order_balance_payment(self.admin, "ORDER-1", pay())  # paid at delivery
        self.assertEqual(order_money.pending_paise(self.order()), 0)

    def test_the_payment_report_counts_a_balance_payment_in_the_month_it_arrived(self):
        self.save()
        self.app.record_order_balance_payment(self.admin, "ORDER-1", pay(paymentDate=TODAY))
        month = TODAY[:7]
        report = self.app.external_payment_report(month)
        kinds = {(row["orderId"], row.get("kind")) for row in report["payments"]}
        self.assertIn(("ORDER-1", "balance"), kinds)
        self.assertEqual(sum(row["amountPaise"] for row in report["payments"] if row.get("kind") == "balance"), 10000)
        december = self.app.external_payment_report("2026-12")
        first = [row for row in december["payments"] if row["orderId"] == "ORDER-1" and row.get("kind") != "balance"]
        self.assertEqual([row["amountPaise"] for row in first], [119600])
        if month != "2026-12":
            self.assertFalse([row for row in december["payments"] if row.get("kind") == "balance"])

    def test_the_customer_sees_three_figures_and_never_the_payment_details_or_the_reason(self):
        self.save(balancePayment=pay(amount=40))
        customer = self.app.payments.order_for_customer(self.order())
        self.assertEqual(customer["paymentSummary"], {"totalPaise": 129600, "paidPaise": 123600,
                                                      "pendingPaise": 6000, "toReturnPaise": 0})
        text = json.dumps(customer)
        for secret in ("balancePayments", "customerReturns", "UPI-BAL-0001", "externalPayment", "Model sent", "moneyAdjusted"):
            self.assertNotIn(secret, text)
        admin_view = self.app.get_order("ORDER-1")
        self.assertEqual(len(admin_view["paymentSummary"]["balancePayments"]), 1)

    def test_an_order_nobody_repriced_is_unchanged_everywhere(self):
        order = self.order()
        self.assertIsNone(order_money.summary(order))
        self.assertNotIn("paymentSummary", self.app.payments.order_for_customer(order))
        self.assertNotIn("paymentSummary", self.app.get_order("ORDER-1"))
        self.assertEqual(order_money.pending_paise(order), 0)

    def test_the_order_list_filters_and_counts_pending_and_return(self):
        self.save()
        self.price(THIRD, 1000)
        self.put("LOW")
        self.save("LOW", product=self.change(THIRD_V, THIRD))
        counts = self.app.order_page({}, every=False)["counts"]
        self.assertEqual((counts["balance_pending"], counts["return_due"]), (1, 1))
        pending = self.app.order_page({"quick": ["balance_pending"]}, every=False)["orders"]
        self.assertEqual([row["id"] for row in pending], ["ORDER-1"])
        self.assertEqual(pending[0]["paymentSummary"]["pendingPaise"], 10000)

    def test_a_repriced_order_cannot_be_replaced_without_a_refund(self):
        self.put("CF", paymentMethod="cashfree", cashfreePaymentId="cfpay2", cashfreeOrderId="cfo1")
        with self.app.payments.store.lock:
            self.app.payments.store.state["orders"]["CF"].pop("externalPayment")
            self.app.payments.store.save()
        self.save("CF")
        before = self.state()
        with self.assertRaises(SERVER.SecurityError) as caught:
            self.app.cancel_and_replace_order(self.admin, "CF", {"address": ADDRESS, "reason": "Moved", "confirmation": "CF"})
        self.assertEqual(caught.exception.code, "price_changed_after_payment")
        self.assertEqual(self.state(), before)

    def test_receipt_and_month_end_use_what_was_really_received(self):
        import receipt_pdf
        import order_profit
        self.put("UPI", paymentMethod="external_upi", externalPayment={"method": "upi", "amountPaise": 119600, "reference": "UPIREF-001", "paymentDate": "2026-12-20"})
        self.save("UPI")
        order = self.app.payments.order_for_display(self.order("UPI"))
        self.assertEqual(receipt_pdf._payment_labels(order)[0], "Part paid")
        online = order_profit._online_payment(self.order("UPI"), 129600)
        self.assertEqual(online["paid"], 119600, "the online money received is the first payment, not the new total")
        self.app.record_order_balance_payment(self.admin, "UPI", pay(amount=30, method="cash", reference="CASH-RCPT-1"))
        self.assertEqual(order_profit._online_payment(self.order("UPI"), 129600)["paid"], 119600, "cash is not online money")
        self.app.record_order_balance_payment(self.admin, "UPI", pay(amount=70, reference="UPI-BAL-7001"))
        self.assertEqual(order_profit._online_payment(self.order("UPI"), 129600)["paid"], 126600, "online balance counts")
        self.assertEqual(receipt_pdf._payment_labels(self.app.payments.order_for_display(self.order("UPI")))[0], "Paid")

    # ------------------------------------------------------------------ HTTP
    def test_the_routes_need_an_admin_session_and_csrf_and_the_old_product_route_is_retired(self):
        root = Path(self.temporary.name)
        server = SERVER.create_admin_server(
            "127.0.0.1", 0, root / "styledash.db", self.key, ROOT / "server/payment-data/catalog.json",
            ROOT / "server/payment-data/settings.json", root / "data", ROOT / "server/admin", root / "backups",
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        client = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(CookieJar()))

        def call(method, path, body, **headers):
            request = urllib.request.Request(
                f"http://127.0.0.1:{server.server_address[1]}{path}", method=method, data=json.dumps(body).encode(),
                headers={"Host": "127.0.0.1:8081", "Origin": "http://127.0.0.1:8081", "Content-Type": "application/json", **headers},
            )
            try:
                with client.open(request) as response:
                    return response.status, json.loads(response.read())
            except urllib.error.HTTPError as error:
                with error:
                    return error.code, json.loads(error.read())

        # this server has its own catalogue: the other size of the same product costs Rs 473, and it is a local order
        self.put("ORDER-1", deliveryMethod="standard")
        other_size = self.change(OLD + "-var-2", OLD)
        routes = (("POST", "/api/admin/orders/ORDER-1/edit-preview", {"product": other_size}),
                  ("PATCH", "/api/admin/orders/ORDER-1/edit", self.body(product=other_size, expected=47400)),
                  ("POST", "/api/admin/orders/ORDER-1/balance-payments", pay()),
                  ("POST", "/api/admin/orders/ORDER-1/customer-returns", give_back(amount=722)))
        before = self.state()
        for method, path, body in routes:
            self.assertEqual(call(method, path, body)[0], 401, path)
        call("POST", "/api/admin/login", {"username": "owner@example.test", "password": "long administrator password 123"})
        status, login = call("POST", "/api/admin/totp", {"code": pyotp.TOTP(self.secret).now()})
        self.assertEqual(status, 200)
        for method, path, body in routes:
            self.assertEqual(call(method, path, body)[0], 403, path)
        self.assertEqual(self.state(), before)
        csrf = {"X-CSRF-Token": login["csrfToken"]}
        status, preview = call("POST", routes[0][1], routes[0][2], **csrf)
        self.assertEqual(status, 200, preview)
        self.assertEqual((preview["money"]["newTotalPaise"], preview["money"]["toReturnPaise"]), (47400, 72200))
        status, result = call("PATCH", routes[1][1], routes[1][2], **csrf)
        self.assertEqual((status, result["order"]["paymentSummary"]["toReturnPaise"]), (200, 72200))
        self.assertEqual(call("POST", routes[2][1], pay(amount=100), **csrf)[1]["code"], "no_pending_balance")
        status, result = call("POST", routes[3][1], routes[3][2], **csrf)
        self.assertEqual((status, result["toReturnPaise"]), (201, 0))
        self.assertEqual(call("PATCH", "/api/admin/orders/ORDER-1/product", {"line": 0}, **csrf)[0], 410)


if __name__ == "__main__":
    unittest.main()
