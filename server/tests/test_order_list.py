"""The administrator Orders list: filtering, search, counts and paging."""
from __future__ import annotations

import contextlib
import io
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for folder in (str(ROOT / "scripts"), str(ROOT)):
    if folder not in sys.path:
        sys.path.insert(0, folder)

import order_documents  # noqa: E402
import order_list  # noqa: E402
from server.tests import test_admin as admin_fixture  # noqa: E402

TODAY = date(2026, 12, 18)
NOW = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)


def order(oid, status="placed", pay="pending", method="cod", created="2026-12-18T08:00:00+00:00", **extra):
    row = {"id": oid, "status": status, "paymentStatus": pay, "paymentMethod": method, "createdAt": created,
           "grandTotal": 649, "items": [{"productId": "p1", "productName": "Cotton Kurta"}],
           "address": {"name": "Asha Verma", "phone": "98765 43210"}}
    row.update(extra)
    return row


def run(orders, missing=(), **params):
    query = order_list.parse_params({key: [str(value)] for key, value in params.items()})
    found = order_list.select(orders, query, TODAY, lambda row: row["id"] in missing, now=NOW)
    found["ids"] = [row["id"] for row in found["matching"]]
    return found


class Rules(unittest.TestCase):
    def test_bad_parameters_fall_back_instead_of_failing(self):
        query = order_list.parse_params({"page": ["-3"], "pageSize": ["9999"], "quick": ["nonsense"],
                                         "range": ["x"], "from": ["18/12/2026"], "fulfillment": ["?"]})
        self.assertEqual((query["page"], query["pageSize"], query["quick"], query["range"], query["from"],
                          query["fulfillment"]), (1, 25, "", "all", None, "all"))
        self.assertEqual(order_list.parse_params({"page": ["²"]})["page"], 1)

    def test_paging_reaches_every_order_with_no_250_limit(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        orders = [order(f"SD-{n:04d}", created=(start + timedelta(hours=n)).isoformat()) for n in range(620)]
        found = run(orders)
        self.assertEqual(len(found["matching"]), 620)
        seen = []
        for page in range(1, 8):
            rows, info = order_list.paginate(found["matching"], page, 100)
            seen += [row["id"] for row in rows]
        self.assertEqual((info["totalPages"], info["total"]), (7, 620))
        self.assertEqual(seen, [f"SD-{n:04d}" for n in range(619, -1, -1)], "newest first, none twice")
        self.assertEqual(order_list.paginate(found["matching"], 99, 25)[1]["page"], 25, "past the end: last page")
        self.assertEqual(order_list.paginate([], 3, 25)[1], {"page": 1, "pageSize": 25, "total": 0, "totalPages": 1})

    def test_search_covers_reference_name_phone_product_and_tracking(self):
        orders = [order("SD-ONE", trackingId="D998877"),
                  order("SD-TWO", items=[{"productName": "Silk Saree"}],
                        address={"name": "Ravi", "phone": "9000011111"})]
        for needle, expected in (("sd-two", ["SD-TWO"]), ("asha", ["SD-ONE"]), ("+91 98765-43210", ["SD-ONE"]),
                                 ("9000011111", ["SD-TWO"]), ("saree", ["SD-TWO"]), ("d998877", ["SD-ONE"]),
                                 ("nobody", [])):
            self.assertEqual(run(orders, q=needle)["ids"], expected, needle)

    def test_quick_filters_and_their_counts_agree(self):
        orders = [
            order("PLACED"), order("AWAIT", "payment_pending", method="upi"),
            order("CONF", "confirmed", "paid", "cashfree"), order("PREP", "preparing", "paid", "upi"),
            order("NEEDS", "packed", "paid", "upi", deliveryMethod="outstation"),
            order("LOCAL", "packed", "paid", "upi", deliveryMethod="standard"),
            order("TRACKED", "out_for_delivery", "paid", "upi", deliveryMethod="outstation", trackingId="D1"),
            order("CODDONE", "delivered", "paid"), order("CODDUE", "delivered", codAmountDue=599),
            order("GONE", "cancelled"),
            order("TEST", "packed", deliveryMethod="outstation", isPaymentTestOrder=True),
        ]
        expected = {
            "needs_tracking": {"NEEDS"}, "shipped": {"TRACKED"}, "to_confirm": {"PLACED"},
            "awaiting_payment": {"AWAIT"},
            "to_pack": {"CONF", "PREP"}, "cod_to_collect": {"PLACED", "CODDUE"}, "gst_missing": {"CONF"},
        }
        counts = run(orders, missing={"CONF", "TEST"})["counts"]
        for name, ids in expected.items():
            found = run(orders, missing={"CONF", "TEST"}, quick=name, fulfillment="required")
            self.assertEqual(set(found["ids"]), ids, name)
            self.assertEqual(counts[name], len(ids), name)
        # GONE never reached Placed (no history, cancelled); AWAIT is still only a checkout.
        self.assertEqual(run(orders)["summary"], {"today": 8, "codTotal": 649 + 599})

    def test_to_confirm_is_only_placed_orders_that_can_be_confirmed(self):
        yes = [order("COD"), order("PAID", pay="paid", method="cashfree"),
               order("ADVANCE-PAID", codAdvanceAmount=50, codAdvancePaid=True),
               order("REQUEST-CLOSED", cancellationRequest={"status": "rejected"}),
               order("REFUND-DONE", pay="paid", method="upi", refundRequest={"status": "processed"})]
        no = [order("CHECKOUT", "payment_pending", method="upi"),
              order("REVIEW", "payment_review_required", "paid", "cashfree"),
              order("UNPAID-ONLINE", method="upi"), order("ADVANCE-DUE", codAdvanceAmount=50, codAdvancePaid=False),
              order("REFUNDED", pay="refunded", method="cashfree"),
              order("ASKED", cancellationRequest={"status": "requested"}),
              order("TEST", pay="paid", method="upi", isPaymentTestOrder=True),
              order("CONFIRMED", "confirmed", "paid", "upi")]
        no += [order(f"REFUND-{state}", pay="paid", method="upi", refundRequest={"status": state})
               for state in order_list.UNRESOLVED_REFUNDS]
        found = run(yes + no, quick="to_confirm")
        self.assertEqual(set(found["ids"]), {row["id"] for row in yes})
        self.assertEqual(found["counts"]["to_confirm"], len(yes))

    def test_cancel_refund_chip_lists_what_to_confirm_leaves_out(self):
        yes = [order("ASKED", cancellationRequest={"status": "requested"}),
               order("ASKED-PAID", "confirmed", "paid", "upi", cancellationRequest={"status": "requested"})]
        yes += [order(f"REFUND-{state}", pay="paid", method="upi", refundRequest={"status": state})
                for state in order_list.UNRESOLVED_REFUNDS]
        # A failed refund on an already cancelled order still needs the owner.
        yes.append(order("CANCELLED-FAILED", "cancelled", "paid", "upi", refundRequest={"status": "failed"}))
        no = [order("PLAIN"), order("CLOSED", cancellationRequest={"status": "rejected"}),
              order("DONE", pay="refunded", method="upi", refundRequest={"status": "processed"}),
              order("CANCELLED-ASKED", "cancelled", "paid", "upi", cancellationRequest={"status": "requested"}),
              order("TEST", pay="paid", method="upi", isPaymentTestOrder=True,
                    refundRequest={"status": "failed"})]
        found = run(yes + no, quick="cancel_refund")
        self.assertEqual(set(found["ids"]), {row["id"] for row in yes})
        self.assertEqual(found["counts"]["cancel_refund"], len(yes))
        # Nothing is in both lists: an order is either offered Confirm or waiting on the owner's decision.
        both = run(yes + no, quick="to_confirm")
        self.assertFalse(set(both["ids"]) & set(found["ids"]))

    def test_awaiting_payment_stops_after_48_hours(self):
        def pending(oid, age):
            return order(oid, "payment_pending", method="cashfree", created=(NOW - age).isoformat())
        orders = [pending("NEW", timedelta(minutes=1)), pending("CUTOFF", timedelta(hours=48)),
                  pending("STALE", timedelta(hours=48, seconds=1)),
                  order("UNDATED", "payment_pending", method="upi", created=""),
                  order("TEST", "payment_pending", method="upi", isPaymentTestOrder=True)]
        found = run(orders, quick="awaiting_payment")
        self.assertEqual(set(found["ids"]), {"NEW", "CUTOFF"})
        self.assertEqual(found["counts"]["awaiting_payment"], 2)

    def test_payment_review_has_no_age_limit(self):
        orders = [order("OLD", "payment_review_required", "paid", "cashfree", created="2026-09-01T00:00:00+00:00"),
                  order("UNPAID", "payment_review_required", method="upi"), order("PLACED"),
                  order("TEST", "payment_review_required", isPaymentTestOrder=True)]
        found = run(orders, quick="payment_review")
        self.assertEqual(set(found["ids"]), {"OLD", "UNPAID"})
        self.assertEqual(found["counts"]["payment_review"], 2)

    def test_unfinished_checkouts_owe_no_cod_and_raise_no_gst_work(self):
        orders = [order("PLACED"), order("CHECKOUT", "payment_pending"), order("REVIEW", "payment_review_required")]
        found = run(orders, missing={"PLACED", "CHECKOUT", "REVIEW"})
        self.assertEqual((found["counts"]["cod_to_collect"], found["counts"]["gst_missing"]), (1, 1))
        self.assertEqual(found["summary"]["codTotal"], 649)

    def test_todays_orders_counts_the_day_an_order_was_placed(self):
        yesterday, today = "2026-12-17T10:00:00+00:00", "2026-12-18T02:00:00+00:00"

        def history(*steps):
            return [{"status": status, "timestamp": at, "note": note} for status, at, note in steps]

        orders = [
            # Checkout yesterday, payment verified today.
            order("PAID-TODAY", pay="paid", method="cashfree", created=yesterday, statusHistory=history(
                ("payment_pending", yesterday, ""), ("placed", today, "Cashfree payment verified"))),
            # Placed yesterday, moved on today.
            order("PLACED-BEFORE", "confirmed", created=yesterday, statusHistory=history(
                ("placed", yesterday, ""), ("confirmed", today, ""))),
            order("LATE-NIGHT", created="2026-12-17T19:00:00+00:00"),  # 12:30 am on the 18th, no history
            order("OLD-ADDRESS-EDIT", created=yesterday, statusHistory=history(
                ("placed", today, "Delivery address updated by Vibe4You"))),
            order("CANCELLED-AFTER", "cancelled", statusHistory=history(("placed", today, ""), ("cancelled", today, ""))),
            order("NEVER-PLACED", "cancelled", statusHistory=history(
                ("payment_pending", today, ""), ("cancelled", today, ""))),
            order("CHECKOUT", "payment_pending", method="upi"),
            order("REVIEW", "payment_review_required", "paid", "cashfree"),
            order("TEST", isPaymentTestOrder=True),
            order("DAMAGED", "cancelled", statusHistory=17),
        ]
        found = run(orders, quick="today_orders")
        self.assertEqual(set(found["ids"]), {"PAID-TODAY", "LATE-NIGHT", "CANCELLED-AFTER"})
        self.assertEqual((found["summary"]["today"], found["counts"]["today_orders"]), (3, 3))

    def test_date_ranges_use_the_india_day(self):
        orders = [order("LATE", created="2026-12-17T19:00:00+00:00"),  # 12:30 am on the 18th in India
                  order("YDAY", created="2026-12-17T10:00:00+00:00"),
                  order("WEEK", created="2026-12-12T10:00:00+00:00"),
                  order("MONTH", created="2026-12-01T00:00:00+00:00"),
                  order("OLD", created="2026-11-30T10:00:00+00:00")]
        self.assertEqual(run(orders, range="today")["ids"], ["LATE"])
        self.assertEqual(run(orders, range="yesterday")["ids"], ["YDAY"])
        self.assertEqual(run(orders, range="last7")["ids"], ["LATE", "YDAY", "WEEK"])
        self.assertEqual(run(orders, range="month")["ids"], ["LATE", "YDAY", "WEEK", "MONTH"])
        self.assertEqual(run(orders, range="custom", **{"from": "2026-11-30", "to": "2026-12-01"})["ids"],
                         ["MONTH", "OLD"])
        self.assertEqual(run(orders, range="custom", to="2026-11-30")["ids"], ["OLD"])

    def test_status_payment_and_fulfillment_filters_and_facets(self):
        orders = [order("A"), order("B", "delivered", "paid"), order("T", isPaymentTestOrder=True)]
        found = run(orders, status="delivered", payment="paid")
        self.assertEqual(found["ids"], ["B"])
        self.assertEqual(found["facets"], {"statuses": ["delivered", "placed"], "paymentStatuses": ["paid", "pending"]})
        self.assertEqual(run(orders, fulfillment="test")["ids"], ["T"])
        self.assertEqual(set(run(orders, fulfillment="required")["ids"]), {"A", "B"})

    def test_supplier_bill_is_missing_only_where_month_end_accepts_one(self):
        self.assertEqual(order_list.OPEN_STATUSES, tuple(order_documents.OPEN_STATUSES))
        documents = order_documents.OrderDocuments(Path("unused.db"), lambda: by_id, None, None)
        orders = [order(f"{status}-{pay}", status, pay, method="upi")
                  for status in (*order_list.OPEN_STATUSES, "delivered", "cancelled", "payment_pending",
                                 "payment_review_required")
                  for pay in ("paid", "pending", "refunded")]
        orders.append(order("TEST", "delivered", "paid", isPaymentTestOrder=True))
        by_id = {row["id"]: row for row in orders}
        for row in orders:
            try:
                documents._successful_order(row["id"])
                accepted = True
            except order_documents.OrderDocumentError:
                accepted = False
            self.assertEqual(order_list.bill_state(row, set()) == "missing", accepted, row["id"])
        self.assertEqual(order_list.bill_state(by_id["delivered-paid"], {"delivered-paid"}), "linked")

    def test_supplier_bill_filter_and_unreadable_bills(self):
        orders = [order("DONE", "delivered", "paid"), order("LACKS", "delivered", "paid"), order("NEW")]
        query = order_list.parse_params({"quick": ["no_supplier_bill"]})
        found = order_list.select(orders, query, TODAY, lambda row: False, {"DONE"})
        self.assertEqual(([row["id"] for row in found["matching"]], found["counts"]["no_supplier_bill"]), (["LACKS"], 1))
        found = order_list.select(orders, order_list.parse_params({}), TODAY, lambda row: False, None)
        self.assertNotIn("no_supplier_bill", found["counts"], "unknown is not zero")
        self.assertIsNone(order_list.bill_state(orders[1], None))

    def test_bulk_records_carry_no_customer_details(self):
        record = order_list.bulk_record(order("A", cancellationRequest={"status": "requested", "reason": "x"},
                                              externalPayment={"reference": "UTR1"}))
        self.assertEqual(record["cancellationRequest"], {"status": "requested"})
        self.assertIs(record["externalPayment"], True)
        self.assertNotIn("address", record)


class Endpoint(unittest.TestCase):
    """GET /api/admin/orders over HTTP on a throwaway service."""

    def setUp(self):
        self.case = admin_fixture.AdminHttpTests("setUp")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.case.setUp()
        self.addCleanup(self.case.tearDown)
        self.app = self.case.server.RequestHandlerClass.application
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        with self.app.payments.store.lock:
            for n in range(300):
                row = order(f"SD-{n:04d}", created=(start + timedelta(hours=n)).isoformat(), userId="u1",
                            subtotal=649, deliveryFee=0, taxes=0, discount=0, walletAmount=0)
                self.app.payments.store.state["orders"][row["id"]] = row
            self.app.payments.store.save()

    def get(self, query=""):
        status, body, _headers = self.case.request("/api/admin/orders" + query)
        return status, body

    def test_signed_out_requests_are_refused(self):
        self.assertEqual(self.get()[0], 401)
        self.assertEqual(self.get("?idsOnly=1")[0], 401)

    def test_pages_counts_and_every_matching_reference(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.case.request("/api/admin/login",
                              {"username": "local-owner", "password": "long administrator password 123"}, method="POST")
            self.case.request("/api/admin/totp", {"code": admin_fixture.pyotp.TOTP(self.case.secret).now()},
                              method="POST")
        status, body = self.get()
        self.assertEqual(status, 200)
        self.assertEqual(len(body["orders"]), 25)
        self.assertEqual(body["pagination"], {"page": 1, "pageSize": 25, "total": 300, "totalPages": 12})
        self.assertEqual(body["orders"][0]["id"], "SD-0299")
        self.assertEqual((body["counts"]["to_confirm"], body["counts"]["cod_to_collect"]), (300, 300))
        self.assertEqual(body["summary"]["codTotal"], 300 * 649)
        self.assertIn("needsTracking", body["orders"][0])
        self.assertNotIn("supplierBills", body["orders"][0])
        self.assertEqual((body["orders"][0]["supplierBill"], body["counts"]["no_supplier_bill"]), (None, 0))
        status, body = self.get("?page=12&pageSize=25")
        self.assertEqual(body["orders"][-1]["id"], "SD-0000", "the oldest order, past the old 250 limit")
        status, body = self.get("?idsOnly=1")
        self.assertEqual(len(body["records"]), 300)
        self.assertEqual(len(self.app.list_orders("SD-0007")), 1)


if __name__ == "__main__":
    unittest.main()
