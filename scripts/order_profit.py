"""Admin-only order profitability worksheet layered on R-OD1; not a GST return.

Seller amounts are explicitly entered in INR and are GST-INCLUSIVE. Nothing is
inferred from a photograph of a seller bill, and no order, invoice, price or
seller bill is modified. A separate additive SQLite table preserves the input.
"""
from __future__ import annotations
import csv
import hashlib
import io
import json
import re
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

try:
    from receipt_pdf import order_gst_snapshot, order_gst_view
except ModuleNotFoundError:
    from scripts.receipt_pdf import order_gst_snapshot, order_gst_view

try:
    import gst_engine
except ModuleNotFoundError:
    from scripts import gst_engine

try:
    import order_money
except ModuleNotFoundError:
    from scripts import order_money

try:
    from order_documents import validate_month, validate_show, OrderDocumentError, INDIA_TZ, _parse_instant
except ModuleNotFoundError:
    from scripts.order_documents import validate_month, validate_show, OrderDocumentError, INDIA_TZ, _parse_instant

NOTE_TABLE = "order_month_notes"
NOTE_MAX = 500
PAYMENT_LABELS = {
    "cashfree": "Online (Cashfree)", "upi": "Online (UPI)", "card": "Online (Card)",
    "external_upi": "Outside website (UPI)", "external_bank_transfer": "Outside website (Bank transfer)",
    "external_cash": "Outside website (Cash)",
}
# Our own order numbers and gateway ids cannot be mistaken for a number or a date by a spreadsheet.
OWN_REFERENCE = re.compile(r"(?:SD-[0-9]{8}-[0-9A-Z]+|(?:pay|order)_[0-9A-Za-z]+)\Z")
# Money that reached the business electronically. Cash (on delivery or outside the website) is not listed.
CA_ONLINE_METHODS = {
    "cashfree": "Online (Cashfree)", "upi": "Online (UPI)", "card": "Online (Card)",
    "external_upi": "Outside website (UPI)", "external_bank_transfer": "Outside website (Bank transfer)",
}
CA_COLUMNS = (
    "order_id", "order_date_ist", "delivered_date_ist", "customer", "customer_state", "payment_method",
    "payment_reference", "gateway_payment_id", "payment_date_ist", "payment_status", "paid_online_inr",
    "order_total_inr", "delivery_charge_inr", "taxable_value_inr", "cgst_inr", "sgst_inr", "igst_inr",
    "total_gst_inr", "gst_status", "tax_invoice_number", "delivery_status",
)
CA_MONEY_COLUMNS = CA_COLUMNS[10:18]
TABLE = "order_profit_entries"
SUPPORT_TABLE = "order_input_gst_support"
INPUT_KEYS = {"sellerTotal", "sellerGst", "deliveryCost", "supplierGstin", "supplierInvoiceNo", "supplierInvoiceDate"}
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
INVOICE_NO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9/-]{0,15}$")
_GSTIN_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
FORMULAS = (
    "Delivered orders are grouped by order date in IST (Asia/Kolkata), not delivery date.",
    "Profit before GST = (customer total - customer GST) - (seller total - seller GST) - delivery cost paid by Vibe4You",
    "Output GST = verified GST included in the customer total",
    "Input GST = seller GST, counted only with a seller bill plus supplier GSTIN and invoice details",
    "Net GST = Output GST - eligible Input GST",
    "Profit after GST = (customer total - seller total - delivery cost) - Net GST",
)
MONEY_RE = re.compile(r"^(?:0|[1-9][0-9]{0,7})(?:\.[0-9]{1,2})?$")
_LOCK = threading.Lock()


class OrderProfitError(ValueError):
    def __init__(self, message, code="invalid_profit_amount", status=400):
        super().__init__(message)
        self.message, self.code, self.status = message, code, status


def _paise(value, label, *, user_input=False):
    if user_input and (not isinstance(value, str) or not MONEY_RE.fullmatch(value)):
        raise OrderProfitError(f"{label} must be an amount in rupees with up to two decimals.")
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or amount < 0 or amount > Decimal("99999999.99"):
            return None
        paise = amount * 100
        if paise != paise.to_integral_value():
            return None
        return int(paise)
    except (InvalidOperation, ValueError, TypeError):
        return None


def _rupees(value):
    if value is None:
        return None
    return format((Decimal(value) / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), ".2f")


def _safe_csv(value):
    s = "" if value is None else str(value)
    if re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]{1,2})?", s):
        return s
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def _issued_invoice_total(invoice):
    """Amount the customer paid according to an issued invoice.

    The invoice ledger stores it as ``gross_total``.  (``customer_paid_total``
    is only an input of the invoice calculation and is not stored; it is
    accepted here for snapshots written by other tools.)
    """
    key = "gross_total" if "gross_total" in invoice else "customer_paid_total"
    return _paise(invoice.get(key), "issued invoice total")


def _issued_invoice(invoice_path, order_id, order_total):
    """Read immutable issued-invoice tax from SQLite without creating/updating anything.

    Returns (gst_paise, source, invoice) where invoice is the verified snapshot or None.
    """
    if not invoice_path.is_file():
        return None, None, None
    try:
        con = sqlite3.connect(invoice_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
        try:
            row = con.execute(
                "SELECT snapshot_json, sha256 FROM documents "
                "WHERE kind='TAX_INVOICE' AND order_id=?", (order_id,)
            ).fetchone()
        finally:
            con.close()
    except (sqlite3.Error, OSError, ValueError):
        return None, "invoice_ledger_unreadable", None
    if row is None:
        return None, None, None
    raw, digest = row
    if not isinstance(raw, str) or hashlib.sha256(raw.encode("utf-8")).hexdigest() != digest:
        return None, "issued_invoice_integrity_error", None
    try:
        invoice = json.loads(raw)
    except (TypeError, ValueError):
        return None, "issued_invoice_integrity_error", None
    if not isinstance(invoice, dict) or invoice.get("document_kind") != "TAX_INVOICE" or invoice.get("status") != "ISSUED":
        return None, "issued_invoice_inconsistent", None
    gst = _paise(invoice.get("gst_total"), "issued invoice GST")
    invoice_total = _issued_invoice_total(invoice)
    if gst is None or invoice_total is None or invoice_total != order_total or gst > invoice_total:
        return None, "issued_invoice_inconsistent", None
    return gst, "issued_tax_invoice", invoice


def _issued_invoice_gst(invoice_path, order_id, order_total):
    gst, source, _invoice = _issued_invoice(invoice_path, order_id, order_total)
    return gst, source


def _issued_split(invoice):
    """CGST/SGST/IGST of an issued invoice, as the admin order screen shows them."""
    interstate = invoice.get("interstate") is True
    return {
        "taxType": "IGST" if interstate else "CGST_SGST", "taxable": invoice.get("taxable_total"),
        "cgst": invoice.get("cgst"), "sgst": invoice.get("sgst"), "igst": invoice.get("igst"),
        "lines": [], "services": [],
    }


def gstin_valid(value):
    """15-character GSTIN: pattern and mod-36 check character."""
    if not isinstance(value, str) or not GSTIN_RE.fullmatch(value):
        return False
    total = 0
    for index, char in enumerate(value[:14]):
        product = _GSTIN_CHARS.index(char) * (1 if index % 2 == 0 else 2)
        total += product // 36 + product % 36
    return _GSTIN_CHARS[(36 - total % 36) % 36] == value[14]


def _customer_delivery(order, *, order_id, order_total, invoice_path):
    """Prefer immutable issued customer invoice; otherwise receipt checkout fee.

    Do not silently fall back to checkout values if an issued invoice exists
    but its SHA-256, identity, status, total or delivery line is inconsistent.
    """
    fallback=_paise(order.get("deliveryFee",0),"customer delivery charge")
    if not invoice_path.is_file():
        return fallback
    try:
        with closing(sqlite3.connect(invoice_path.resolve().as_uri()+"?mode=ro",uri=True,timeout=3)) as con:
            row=con.execute(
                "SELECT snapshot_json, sha256 FROM documents "
                "WHERE kind='TAX_INVOICE' AND order_id=?", (order_id,)
            ).fetchone()
    except (sqlite3.Error,OSError,ValueError):
        return None
    if row is None:
        return fallback
    raw,digest=row
    if not isinstance(raw,str) or hashlib.sha256(raw.encode("utf-8")).hexdigest()!=digest:
        return None
    try:
        invoice=json.loads(raw)
    except (TypeError,ValueError):
        return None
    if (not isinstance(invoice,dict) or invoice.get("document_kind")!="TAX_INVOICE"
            or invoice.get("status")!="ISSUED"
            or _issued_invoice_total(invoice)!=order_total):
        return None
    items=invoice.get("items")
    if not isinstance(items,list):
        return None
    lines=[item for item in items if isinstance(item,dict)
           and item.get("product_name")=="Delivery / shipping"
           and item.get("unit")=="SERVICE"]
    if not lines:
        return 0 if fallback==0 else None
    if len(lines)!=1:
        return None
    amount=_paise(lines[0].get("gross"),"issued invoice delivery")
    return amount if amount is not None and order_total is not None and amount<=order_total else None


def customer_gst(order, *, order_id, total, invoice_path, registry_path, service_policy_path, book=None):
    """GST included in what the customer paid, from the single GST source.

    Order of authority: an issued tax invoice (never recomputed), the GST
    snapshot captured at checkout, then the classifications that were in force
    on the order date.  Anything unverifiable is ``verification_required`` and
    is never reported as zero.
    """
    issued_gst, issued_source, issued = _issued_invoice(invoice_path, order_id, total)
    if issued_source:
        ok = issued_gst is not None
        return {"gst": issued_gst, "source": issued_source, "reasons": [] if ok else [issued_source],
                "goodsGst": None, **({"detail": _issued_split(issued)} if ok else {})}
    snapshot = order.get("gstSnapshot")
    if (isinstance(snapshot, dict) and "version" not in snapshot and "includedTaxTotal" in snapshot
            and snapshot.get("policyId") and snapshot.get("taxAlreadyIncludedInGrandTotal") is True):
        amount = _paise(snapshot["includedTaxTotal"], "customer GST")  # earlier Phase 1 snapshot format
        if amount is None or (total is not None and amount > total):
            return {"gst": None, "source": "invalid_checkout_snapshot",
                    "reasons": ["invalid_checkout_snapshot"], "goodsGst": None}
        return {"gst": amount, "source": "checkout_snapshot", "reasons": [], "goodsGst": None}
    try:
        view = order_gst_view(order, registry_path=registry_path, service_policy_path=service_policy_path, book=book)
    except (ValueError, TypeError, KeyError, ArithmeticError):
        view = {"status": "verification_required", "reasons": ["gst_view_failed"], "gst": None}
    if view["status"] == "verified":
        amount = _paise(view["gst"], "verified GST")
        if amount is not None and (total is None or amount <= total):
            return {"gst": amount, "source": view["source"], "reasons": [], "goodsGst": None, "detail": view}
        return {"gst": None, "source": "inconsistent", "reasons": ["gst_exceeds_order_total"], "goodsGst": None}
    # Orders placed before this release stored product GST in ``taxes`` only.
    # That figure is the whole order's GST only when no delivery or service
    # charge was made; a zero is never accepted as "no GST".
    legacy = _paise(order.get("taxes"), "legacy GST")
    no_fees = (_paise(order.get("deliveryFee") or 0, "delivery") == 0
               and _paise(order.get("tryAtHomeFee") or 0, "try at home") == 0)
    if (not isinstance(snapshot, dict) and no_fees
            and order.get("taxInvoiceSnapshotStatus") == "complete" and legacy is not None and legacy > 0
            and (total is None or legacy <= total)):
        return {"gst": legacy, "source": "legacy_order_field", "reasons": [], "goodsGst": None}
    return {"gst": None, "source": "verification_required", "reasons": list(view.get("reasons") or []),
            "goodsGst": _paise(view.get("goodsGstVerified"), "goods GST"), "detail": view}


GST_SOURCE_LABELS = {
    "issued_tax_invoice": "Issued tax invoice",
    "checkout_snapshot": "Checkout snapshot",
    "reconstructed": "Rebuilt from approved GST in force on the order date",
    "legacy_order_field": "Earlier order value (whole rupees)",
}
VERIFICATION_LABEL = "GST Verification Required"
NOT_IN_TOTALS = "Not in totals (not delivered)"
INPUT_STATUS = {
    "eligible": "Eligible: seller bill and supplier details recorded",
    "no_gst": "No seller GST",
    "missing_bill": "Not claimed: no seller bill uploaded",
    "missing_supplier_details": "Not claimed: supplier GSTIN and invoice details missing",
}


def _sum_known(values):
    known = [v for v in values if v is not None]
    return sum(known), len(known)


def _ist_date(value):
    parsed = _parse_instant(value)
    return parsed.astimezone(INDIA_TZ).strftime("%Y-%m-%d") if parsed else ""


def _id_text(value):
    """A reference a spreadsheet could turn into a number or a date is labelled as text."""
    text = str(value or "").strip()
    return text if not text or OWN_REFERENCE.match(text) else "ID " + text


def _note_cell(note):
    """A note that is only a number stays text in a spreadsheet (a long id must not be rounded)."""
    return "'" + note if re.fullmatch(r"[-+]?[0-9][0-9.,]*(?:[eE][-+]?[0-9]+)?", note) else note


def _cod_parts(order):
    """(online booking advance in paise or None, how the balance was collected or None)."""
    advance = _paise(order.get("codAdvanceAmount"), "COD advance") if order.get("codAdvancePaid") is True else None
    collected = order.get("paymentStatus") in ("paid", "refunded")
    return advance or None, (order.get("paymentCollectionMethod") if collected else None)


def _payment_label(order):
    """How the customer paid, as shown on Month-end Bills. Cashfree orders do not record UPI/card/net banking."""
    method = str(order.get("paymentMethod") or "")
    status = str(order.get("paymentStatus") or "")
    if method == "cod":
        advance, collection = _cod_parts(order)
        if collection == "upi_at_delivery":
            label = ("Cash on Delivery (advance online, balance by UPI)" if advance
                     else "Cash on Delivery (paid by UPI at delivery)")
        elif collection == "cash":
            label = ("Cash on Delivery (advance online, balance in cash)" if advance
                     else "Cash on Delivery (paid in cash)")
        elif advance:
            label = "Cash on Delivery (booking advance paid online)"
        elif status == "pending":
            label = "Cash on Delivery (not marked paid)"
        else:
            label = "Cash on Delivery"
    else:
        label = PAYMENT_LABELS.get(method) or (method if method not in ("", "online") else "Not recorded")
    return label + " - REFUNDED" if status == "refunded" else label


def _online_payment(order, order_total_paise):
    """What of this order was paid online, or None when nothing was."""
    method = str(order.get("paymentMethod") or "")
    if method == "cod":
        advance, collection = _cod_parts(order)
        references = {"reference": order.get("razorpayOrderId") if advance else None,
                      "paymentId": order.get("razorpayPaymentId") if advance else None}
        if collection == "upi_at_delivery":
            paid = order_total_paise
            balance = _paise(order.get("codAmountCollected"), "COD balance")
            if advance and balance is not None and paid is not None:
                paid = min(paid, advance + balance)
            return {"label": ("Cash on Delivery (advance online, balance by UPI)" if advance
                              else "Cash on Delivery (paid by UPI at delivery)"),
                    "paid": paid, "date": _ist_date(order.get("paymentCollectedAt")), **references}
        if not advance:
            return None
        return {"label": "Cash on Delivery (booking advance paid online)", "paid": advance,
                "date": _ist_date(order.get("codAdvancePaidAt") or order.get("paymentVerifiedAt")), **references}
    if method not in CA_ONLINE_METHODS:
        return None
    result = {"label": CA_ONLINE_METHODS[method], "paid": order_total_paise,
              "date": _ist_date(order.get("paymentVerifiedAt"))}
    if method.startswith("external_"):
        external = order.get("externalPayment") if isinstance(order.get("externalPayment"), dict) else {}
        amount = external.get("amountPaise")
        result.update({"reference": external.get("reference"), "paymentId": None,
                       "date": str(external.get("paymentDate") or "") or result["date"],
                       "paid": amount if isinstance(amount, int) else order_total_paise})
    elif method == "cashfree":
        result.update({"reference": order.get("cashfreeOrderId"), "paymentId": order.get("cashfreePaymentId")})
    else:
        result.update({"reference": order.get("razorpayOrderId"), "paymentId": order.get("razorpayPaymentId")})
    if order.get("moneyAdjusted") is True or order.get("balancePayments") or order.get("customerReturns"):
        # The price was changed after payment: the online money received is the first payment plus balance payments
        # by UPI or bank (cash is not online), not the new order total.
        online = order_money.online_received_paise(order)
        if online is not None:
            result["paid"] = online
    return result


class OrderProfitLedger:
    def __init__(self, database, order_documents, orders, record_action, clock=None, *, tax_data_dir=None):
        self.database = Path(database)
        self.order_documents = order_documents
        self.orders = orders
        self.record_action = record_action
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        data_dir = Path(tax_data_dir) if tax_data_dir is not None else self.database.parent
        self.invoice_path = data_dir / "gst-invoice-ledger.sqlite3"
        self.registry_path = data_dir / "vibe4you-tax-classifications.sqlite3"
        self.service_policy_path = data_dir / "vibe4you-receipt-service-tax-policy.json"

    def _open(self):
        con = sqlite3.connect(str(self.database), isolation_level=None, timeout=20)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=20000")
        return con

    def _has_table(self, con):
        exists = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)
        ).fetchone()
        if not exists:
            return None
        columns = tuple(r["name"] for r in con.execute(f"PRAGMA table_info({TABLE})"))
        legacy = ("order_id", "seller_total_paise", "seller_gst_paise", "updated_at", "updated_by")
        if columns not in (legacy, legacy + ("delivery_cost_paise",)):
            raise OrderProfitError("Profit entry storage layout changed.", "profit_storage_error", 500)
        return "delivery_cost_paise" in columns

    def _values(self, order_ids):
        if not self.database.is_file() or not order_ids:
            return {}
        con = self._open()
        try:
            has_delivery_cost = self._has_table(con)
            if has_delivery_cost is None:
                return {}
            # bounded, no arbitrary SQL from order IDs; no BLOBs loaded
            delivery_column = "delivery_cost_paise" if has_delivery_cost else "NULL AS delivery_cost_paise"
            return {r["order_id"]: dict(r) for r in con.execute(
                f"SELECT order_id,seller_total_paise,seller_gst_paise,{delivery_column},updated_at,updated_by FROM {TABLE}"
            ) if r["order_id"] in order_ids}
        finally:
            con.close()

    def _support(self, order_ids):
        """Supplier details that make seller GST claimable (read-only, never creates)."""
        if not self.database.is_file() or not order_ids:
            return {}
        con = self._open()
        try:
            if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (SUPPORT_TABLE,)).fetchone():
                return {}
            return {r["order_id"]: dict(r) for r in con.execute(
                f"SELECT order_id,supplier_gstin,supplier_invoice_no,supplier_invoice_date FROM {SUPPORT_TABLE}"
            ) if r["order_id"] in order_ids}
        finally:
            con.close()

    @staticmethod
    def _support_input(payload):
        """None = leave unchanged, False = clear, dict = save (all three required)."""
        names = ("supplierGstin", "supplierInvoiceNo", "supplierInvoiceDate")
        if not any(name in payload for name in names):
            return None
        values = {name: str(payload.get(name) or "").strip() for name in names}
        if not any(values.values()):
            return False
        gstin = values["supplierGstin"].upper()
        number = values["supplierInvoiceNo"]
        invoice_date = values["supplierInvoiceDate"]
        if not gstin_valid(gstin):
            raise OrderProfitError("Enter a valid 15-character supplier GSTIN (checksum is verified).", "invalid_supplier_gstin")
        if not INVOICE_NO_RE.fullmatch(number):
            raise OrderProfitError("Enter the supplier invoice number (letters, digits, / and -, up to 16).", "invalid_supplier_invoice")
        try:
            parsed = datetime.strptime(invoice_date, "%Y-%m-%d").date()
        except ValueError:
            raise OrderProfitError("Enter the supplier invoice date as YYYY-MM-DD.", "invalid_supplier_invoice") from None
        if parsed > datetime.now(timezone.utc).date() + timedelta(days=1):
            raise OrderProfitError("The supplier invoice date cannot be in the future.", "invalid_supplier_invoice")
        return {"supplier_gstin": gstin, "supplier_invoice_no": number, "supplier_invoice_date": invoice_date}

    def save(self, admin_id, order_id, payload):
        if not admin_id:
            raise OrderProfitError("Administrator required.", "admin_authentication_required", 403)
        if not isinstance(payload, dict) or not {"sellerTotal", "sellerGst"} <= set(payload) or set(payload) - INPUT_KEYS:
            raise OrderProfitError("Enter both seller total and seller GST.")
        self.order_documents._successful_order(order_id)  # identical Month-end order gate as seller bill upload
        total = _paise(payload["sellerTotal"], "Seller total", user_input=True)
        gst = _paise(payload["sellerGst"], "Seller GST", user_input=True)
        delivery_input = payload.get("deliveryCost")
        delivery_cost = None if delivery_input in (None, "") else _paise(delivery_input, "Delivery cost", user_input=True)
        if total is None or gst is None or gst > total:
            raise OrderProfitError("Seller GST must not exceed the seller total.")
        if delivery_input not in (None, "") and delivery_cost is None:
            raise OrderProfitError("Delivery cost must be an amount in rupees with up to two decimals.")
        support = self._support_input(payload)
        now = self.clock().isoformat()
        with _LOCK:
            con = self._open()
            try:
                con.execute("BEGIN IMMEDIATE")
                try:
                    con.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE} (
                        order_id TEXT PRIMARY KEY,
                        seller_total_paise INTEGER NOT NULL CHECK(seller_total_paise >= 0),
                        seller_gst_paise INTEGER NOT NULL CHECK(seller_gst_paise >= 0 AND seller_gst_paise <= seller_total_paise),
                        updated_at TEXT NOT NULL,
                        updated_by TEXT NOT NULL,
                        delivery_cost_paise INTEGER CHECK(delivery_cost_paise >= 0))""")
                    if not self._has_table(con):
                        con.execute(f"ALTER TABLE {TABLE} ADD COLUMN delivery_cost_paise INTEGER CHECK(delivery_cost_paise >= 0)")
                    previous = con.execute(f"SELECT seller_total_paise,seller_gst_paise,delivery_cost_paise FROM {TABLE} WHERE order_id=?",
                                           (order_id,)).fetchone()
                    if "deliveryCost" not in payload and previous:
                        delivery_cost = previous[2]
                    con.execute(f"""INSERT INTO {TABLE} (order_id,seller_total_paise,seller_gst_paise,updated_at,updated_by,delivery_cost_paise)
                        VALUES(?,?,?,?,?,?) ON CONFLICT(order_id) DO UPDATE SET
                        seller_total_paise=excluded.seller_total_paise,
                        seller_gst_paise=excluded.seller_gst_paise,
                        updated_at=excluded.updated_at,updated_by=excluded.updated_by,
                        delivery_cost_paise=excluded.delivery_cost_paise""",
                        (order_id,total,gst,now,admin_id,delivery_cost))
                    if support is not None:
                        con.execute(f"""CREATE TABLE IF NOT EXISTS {SUPPORT_TABLE} (
                            order_id TEXT PRIMARY KEY,
                            supplier_gstin TEXT NOT NULL,
                            supplier_invoice_no TEXT NOT NULL,
                            supplier_invoice_date TEXT NOT NULL,
                            updated_at TEXT NOT NULL,
                            updated_by TEXT NOT NULL)""")
                        if support is False:
                            con.execute(f"DELETE FROM {SUPPORT_TABLE} WHERE order_id=?", (order_id,))
                        else:
                            con.execute(f"""INSERT INTO {SUPPORT_TABLE}
                                (order_id,supplier_gstin,supplier_invoice_no,supplier_invoice_date,updated_at,updated_by)
                                VALUES(?,?,?,?,?,?) ON CONFLICT(order_id) DO UPDATE SET
                                supplier_gstin=excluded.supplier_gstin,
                                supplier_invoice_no=excluded.supplier_invoice_no,
                                supplier_invoice_date=excluded.supplier_invoice_date,
                                updated_at=excluded.updated_at,updated_by=excluded.updated_by""",
                                (order_id, support["supplier_gstin"], support["supplier_invoice_no"],
                                 support["supplier_invoice_date"], now, admin_id))
                    con.execute("COMMIT")
                except BaseException:
                    con.execute("ROLLBACK")
                    raise
            finally:
                con.close()
        details = {
            "sellerTotal": _rupees(total), "sellerGst": _rupees(gst), "deliveryCost": _rupees(delivery_cost),
            "previousSellerTotal": _rupees(previous[0]) if previous else None,
            "previousSellerGst": _rupees(previous[1]) if previous else None,
            "previousDeliveryCost": _rupees(previous[2]) if previous else None,
        }
        if support is not None:
            details["supplierDetails"] = "cleared" if support is False else "saved"
            if support:
                details["supplierGstin"] = support["supplier_gstin"]
        self.record_action(admin_id, "order_profit_updated", "order", order_id, "success", details)
        return {"orderId": order_id, "sellerTotal": _rupees(total), "sellerGst": _rupees(gst),
                "deliveryCost": _rupees(delivery_cost), "updatedAt": now}

    def customer_gst_for(self, order, *, order_id, total, book=None):
        return customer_gst(
            order, order_id=order_id, total=total, invoice_path=self.invoice_path,
            registry_path=self.registry_path, service_policy_path=self.service_policy_path, book=book,
        )

    def with_verified_gst_lines(self, order):
        """Fill missing line GST rates on a COPY of an order, for invoice issuance.

        Orders placed before GST was captured at checkout carry no rate on
        their lines.  The rate comes from the classification that was in force
        on the order date; if any line cannot be verified nothing is filled
        and issuance fails closed exactly as before.  A rate already frozen
        on a line at checkout is never replaced.
        """
        items = order.get("items")
        if not isinstance(items, list) or not items or not all(isinstance(i, dict) for i in items):
            return order
        if all(i.get("gstRate") not in (None, "") for i in items):
            return order
        try:
            snapshot = order_gst_snapshot(
                order, registry_path=self.registry_path, service_policy_path=self.service_policy_path)
        except (ValueError, TypeError, KeyError, ArithmeticError):
            return order
        lines = snapshot.get("lines") or []
        if len(lines) != len(items) or any(line.get("status") != "verified" for line in lines):
            return order
        for item, line in zip(items, lines):
            if item.get("gstRate") in (None, ""):
                item["gstRate"] = line["gstRate"]
                if not item.get("hsnCode") and line.get("hsnCode"):
                    item["hsnCode"] = line["hsnCode"]
        return order

    def order_gst_summary(self, order, *, book=None):
        """The same GST answer month-end uses, shaped for the admin order screen."""
        order_id = str(order.get("id") or "")
        if (order.get("isPaymentTestOrder") is True or order.get("fulfillmentRequired") is False
                or str(order.get("status") or "").lower() in ("cancelled", "payment_pending", "failed")):
            return {"status": "not_applicable", "label": "No GST document for this order", "source": None,
                    "gst": None, "goodsGstVerified": None, "reasons": [], "lines": [], "services": []}
        found = self.customer_gst_for(
            order, order_id=order_id, total=_paise(order.get("grandTotal"), "customer total"), book=book)
        detail = found.get("detail") or {}
        unverified = found["gst"] is None
        return {
            "status": "verification_required" if unverified else "verified",
            "label": VERIFICATION_LABEL if unverified else GST_SOURCE_LABELS.get(found["source"], found["source"]),
            "source": found["source"], "gst": _rupees(found["gst"]),
            "goodsGstVerified": _rupees(found["goodsGst"]), "reasons": found["reasons"],
            "taxType": detail.get("taxType"), "cgst": detail.get("cgst"), "sgst": detail.get("sgst"),
            "igst": detail.get("igst"), "lines": detail.get("lines") or [], "services": detail.get("services") or [],
        }

    def overview(self, month):
        """Month-end rows and totals.  Every total is the exact sum of the DELIVERED rows."""
        base = self.order_documents.month_overview(month)
        rows = base["orders"]
        ids = {r["orderId"] for r in rows}
        saved = self._values(ids)
        support = self._support(ids)
        notes = self._notes(ids)
        snapshots = self.orders()
        book = gst_engine.ClassificationBook(self.registry_path)
        figures = []  # per-row integer paise: the single basis for rows, summary and CSV
        for row in rows:
            order_id = row["orderId"]
            order = snapshots.get(order_id, {})
            c_total = _paise(row["orderTotal"], "customer total")
            customer_delivery = _customer_delivery(
                order, order_id=order_id, order_total=c_total, invoice_path=self.invoice_path
            )
            if customer_delivery is not None and c_total is not None and customer_delivery > c_total:
                customer_delivery = None
            found = self.customer_gst_for(order, order_id=order_id, total=c_total, book=book)
            c_gst = found["gst"]
            rec = saved.get(order_id)
            sup = support.get(order_id)
            s_total, s_gst = (rec["seller_total_paise"], rec["seller_gst_paise"]) if rec else (None, None)
            d_cost = rec["delivery_cost_paise"] if rec else None
            # Seller GST is claimable input credit only with a seller bill on
            # file AND the supplier's GSTIN / invoice details.
            if s_total is None:
                input_status, input_gst = None, None
            elif s_gst == 0:
                input_status, input_gst = "no_gst", 0
            elif not row["bills"]:
                input_status, input_gst = "missing_bill", 0
            elif not sup:
                input_status, input_gst = "missing_supplier_details", 0
            else:
                input_status, input_gst = "eligible", s_gst
            cash = (c_total - s_total - d_cost) if None not in (c_total, s_total, d_cost) else None
            before = ((c_total - c_gst) - (s_total - s_gst) - d_cost
                      if None not in (c_total, c_gst, s_total, d_cost) else None)
            net = (c_gst - input_gst) if c_gst is not None and input_gst is not None else None
            after = (cash - net) if cash is not None and net is not None else None
            unverified = c_gst is None
            row.update({
                "customerGst": _rupees(c_gst), "customerGstSource": found["source"],
                "customerGstStatus": "verification_required" if unverified else "verified",
                "customerGstLabel": VERIFICATION_LABEL if unverified else GST_SOURCE_LABELS.get(found["source"], found["source"]),
                "customerGstReasons": found["reasons"],
                "goodsGstVerified": _rupees(found["goodsGst"]),
                "sellerTotal": _rupees(s_total), "sellerGst": _rupees(s_gst),
                "supplierGstin": sup["supplier_gstin"] if sup else None,
                "supplierInvoiceNo": sup["supplier_invoice_no"] if sup else None,
                "supplierInvoiceDate": sup["supplier_invoice_date"] if sup else None,
                "inputGstEligible": _rupees(input_gst), "inputGstStatus": input_status,
                "inputGstLabel": INPUT_STATUS.get(input_status) if input_status else None,
                "outputGst": _rupees(c_gst), "netGst": _rupees(net),
                "customerDeliveryCharge": _rupees(customer_delivery),
                "deliveryCost": _rupees(d_cost),
                "profitBeforeGst": _rupees(before), "profitWithGst": _rupees(cash),
                "profitAfterGst": _rupees(after),
                "profitUpdatedAt": rec["updated_at"] if rec else None,
                "note": notes.get(order_id, ""),
                "paymentLabel": _payment_label(order),
            })
            if not row["delivered"]:
                continue  # listed, but in no count or total until it is delivered
            figures.append({
                "c_gst": c_gst, "input": input_gst,
                "not_claimed": (s_gst - input_gst) if input_gst is not None else None,
                "s_total": s_total, "s_gst": s_gst, "net": net, "before": before, "cash": cash, "after": after,
            })
        n = len(figures)

        def total_of(key):
            amount, count = _sum_known(f[key] for f in figures)
            return (_rupees(amount) if count else None), count

        out_gst, out_count = total_of("c_gst")
        in_gst, _ = total_of("input")
        not_claimed, _ = total_of("not_claimed")
        net_gst, net_count = total_of("net")
        before_total, before_count = total_of("before")
        cash_total, cash_count = total_of("cash")
        after_total, after_count = total_of("after")
        seller_total, seller_count = total_of("s_total")
        seller_gst, _ = total_of("s_gst")
        base["summary"].update({
            "customerGstTotal": out_gst, "outputGst": out_gst, "customerGstVerifiedOrders": out_count,
            "gstVerificationRequiredOrders": n - out_count,
            "sellerTotal": seller_total, "sellerGst": seller_gst,
            "inputGstEligible": in_gst, "inputGstNotClaimed": not_claimed,
            "netGst": net_gst, "netGstOrders": net_count,
            "monthProfitBeforeGst": before_total, "profitBeforeGstOrdersComplete": before_count,
            "monthProfitWithGst": cash_total,
            "monthProfitAfterGst": after_total,
            "sellerTotalsEntered": seller_count,
            "deliveryCostsEntered": sum(r["deliveryCost"] is not None for r in rows if r["delivered"]),
            "profitRowsComplete": cash_count,
            "afterGstOrdersComplete": after_count,
            "customerGstAvailable": out_count,
            "profitOrdersTotal": n,
            "profitWithGstComplete": cash_count == n and bool(figures),
            "profitAfterGstComplete": after_count == n and bool(figures),
            "profitBeforeGstComplete": before_count == n and bool(figures),
            "formulas": list(FORMULAS),
        })
        return base

    def _notes(self, order_ids):
        """Team notes shown on Month-end Bills (read-only, never creates)."""
        if not self.database.is_file() or not order_ids:
            return {}
        con = self._open()
        try:
            if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (NOTE_TABLE,)).fetchone():
                return {}
            return {r["order_id"]: r["note"] for r in con.execute(f"SELECT order_id,note FROM {NOTE_TABLE}")
                    if r["order_id"] in order_ids}
        finally:
            con.close()

    def save_note(self, admin_id, order_id, payload):
        """Save or clear (empty text) the note of one Month-end order. Touches nothing else."""
        if not admin_id:
            raise OrderProfitError("Administrator required.", "admin_authentication_required", 403)
        if (not isinstance(payload, dict) or set(payload) != {"note", "previous"}
                or not all(isinstance(value, str) for value in payload.values())):
            raise OrderProfitError("Send the note as text.", "invalid_note")
        note = payload["note"].replace("\r\n", "\n").strip()
        previous = payload["previous"].replace("\r\n", "\n").strip()
        if len(note) > NOTE_MAX:
            raise OrderProfitError(f"Keep the note within {NOTE_MAX} characters.", "invalid_note")
        if any((ord(c) < 32 and c not in "\n\t") or 0xD800 <= ord(c) <= 0xDFFF for c in note):
            raise OrderProfitError("The note has characters that cannot be saved.", "invalid_note")
        self.order_documents._successful_order(order_id)
        now = self.clock().isoformat()
        with _LOCK:
            con = self._open()
            try:
                con.execute("BEGIN IMMEDIATE")
                try:
                    con.execute(f"""CREATE TABLE IF NOT EXISTS {NOTE_TABLE} (
                        order_id TEXT PRIMARY KEY,
                        note TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        updated_by TEXT NOT NULL)""")
                    found = con.execute(f"SELECT note FROM {NOTE_TABLE} WHERE order_id=?", (order_id,)).fetchone()
                    if (found["note"] if found else "") not in (previous, note):
                        raise OrderProfitError("This note was changed somewhere else. Check the saved note, then press "
                                               "Save note again to replace it.", "note_changed", 409)
                    if note:
                        con.execute(f"""INSERT INTO {NOTE_TABLE} (order_id,note,updated_at,updated_by) VALUES(?,?,?,?)
                            ON CONFLICT(order_id) DO UPDATE SET note=excluded.note,
                            updated_at=excluded.updated_at,updated_by=excluded.updated_by""",
                            (order_id, note, now, admin_id))
                    else:
                        con.execute(f"DELETE FROM {NOTE_TABLE} WHERE order_id=?", (order_id,))
                    con.execute("COMMIT")
                except BaseException:
                    con.execute("ROLLBACK")
                    raise
            finally:
                con.close()
        self.record_action(admin_id, "order_note_updated", "order", order_id, "success",
                           {"length": len(note), "cleared": not note})
        return {"orderId": order_id, "note": note, "updatedAt": now}

    def export_ca_csv(self, month):
        """Online payments of the month's delivered orders, for the accountant.

        Same orders and same GST answer as the Month-end Bills page. No seller cost, profit or note is included.
        """
        data = self.overview(validate_month(month))
        snapshots = self.orders()
        book = gst_engine.ClassificationBook(self.registry_path)
        out = io.StringIO(newline="")
        writer = csv.writer(out)
        writer.writerow(CA_COLUMNS)
        totals = dict.fromkeys(CA_MONEY_COLUMNS)  # stays blank, never 0.00, when no row has the figure
        listed = unverified = refunded = 0
        delivered = [row for row in data["orders"] if row["delivered"]]  # undelivered orders are not for the CA file
        for row in delivered:
            order_id = row["orderId"]
            order = snapshots.get(order_id, {})
            total = _paise(row["orderTotal"], "customer total")
            payment = _online_payment(order, total)
            if payment is None:
                continue
            listed += 1
            found = self.customer_gst_for(order, order_id=order_id, total=total, book=book)
            gst = found["gst"]
            detail = found.get("detail") or {}
            split = {key: _paise(detail.get(key), key) if gst is not None else None
                     for key in ("taxable", "cgst", "sgst", "igst")}
            if gst is None:
                unverified += 1
            elif split["taxable"] is None:
                split["taxable"] = total - gst if total is not None else None
            money = {
                "paid_online_inr": payment["paid"], "order_total_inr": total,
                "delivery_charge_inr": _paise(row["customerDeliveryCharge"], "delivery charge"),
                "taxable_value_inr": split["taxable"], "cgst_inr": split["cgst"], "sgst_inr": split["sgst"],
                "igst_inr": split["igst"], "total_gst_inr": gst,
            }
            if order.get("paymentStatus") == "refunded":
                refunded += 1  # listed so the accountant sees it, never added to the totals
            else:
                for key, value in money.items():
                    if value is not None:
                        totals[key] = (totals[key] or 0) + value
            _gst, _source, invoice = _issued_invoice(self.invoice_path, order_id, total)
            address = order.get("address") if isinstance(order.get("address"), dict) else {}
            values = {
                "order_id": order_id, "order_date_ist": row["orderedDate"], "delivered_date_ist": row["deliveredDate"],
                "customer": row["customerName"], "customer_state": " ".join(str(address.get("state") or "").split())[:80],
                "payment_method": payment["label"], "payment_reference": _id_text(payment["reference"]),
                "gateway_payment_id": _id_text(payment["paymentId"]), "payment_date_ist": payment["date"],
                "payment_status": str(order.get("paymentStatus") or ""),
                "gst_status": "Verified" if gst is not None else VERIFICATION_LABEL,
                "tax_invoice_number": (invoice or {}).get("invoice_number"),
                "delivery_status": row["deliveryStatus"],
                **{key: _rupees(value) for key, value in money.items()},
            }
            writer.writerow([_safe_csv(values[column]) for column in CA_COLUMNS])
        writer.writerow([])
        footer = {"order_id": f"TOTAL ({listed - refunded} orders)", **{key: _rupees(value) for key, value in totals.items()}}
        writer.writerow([footer.get(column, "") for column in CA_COLUMNS])
        writer.writerow([f"Month {data['month']}: delivered orders placed in this month (IST) that were paid online, "
                         "including UPI collected at delivery (no payment reference is recorded for it). "
                         f"{len(delivered) - listed} other delivered order(s) were paid in cash, are not marked paid "
                         "or have no recorded payment type, and are not listed."])
        writer.writerow([f"{refunded} order(s) marked refunded are listed but left out of the TOTAL line. REFUNDS MADE IN "
                         "THE CASHFREE DASHBOARD AFTER DELIVERY ARE NOT SHOWN IN THIS FILE: check the dashboard before "
                         "relying on these figures."])
        writer.writerow([f"{unverified} order(s) need GST verification; their tax columns are blank and are not in the "
                         "tax totals. A blank CGST/SGST/IGST on a verified order means only the total GST was recorded. "
                         "Orders not yet delivered, cancellation and exchange fees, and late try-at-home fees collected after "
                         "delivery, are not included (a try-at-home fee charged at checkout is part of the order total). "
                         "Not a GST return."])
        return b"\xef\xbb\xbf" + out.getvalue().encode("utf-8"), listed

    def export_csv(self, month, show="all"):
        show = validate_show(show)
        data = self.overview(validate_month(month))
        out = io.StringIO(newline="")
        writer = csv.writer(out)
        writer.writerow(("order_id", "ordered_date", "delivered_date", "customer", "stores",
                         "customer_total_inr", "customer_gst_inr", "customer_gst_status", "gst_source",
                         "seller_total_inr", "seller_gst_inr", "input_gst_eligible_inr", "input_gst_status",
                         "customer_delivery_charge_inr", "delivery_cost_inr",
                         "profit_before_gst_inr", "profit_with_gst_inr", "net_gst_inr", "profit_after_gst_inr",
                         "seller_bill_count", "note", "no_gst_shop", "order_status", "delivery_status"))
        rows = [row for row in data["orders"]
                if show == "all" or row["delivered"] == (show == "delivered")]
        for row in rows:
            counted = row["delivered"]

            def figure(key):  # GST and profit of an undelivered order are in no total, so none is written
                return row[key] if counted else None

            if not counted:
                gst_status = NOT_IN_TOTALS
            else:
                gst_status = row["customerGstLabel"] if row["customerGst"] is None else "Verified"
            writer.writerow([_safe_csv(v) for v in (
                row["orderId"], row["orderedDate"], row["deliveredDate"], row["customerName"],
                "; ".join(store["storeName"] for store in row["stores"]),
                row["orderTotal"], figure("customerGst"),
                gst_status,
                figure("customerGstSource"),
                row["sellerTotal"], row["sellerGst"], figure("inputGstEligible"), figure("inputGstLabel"),
                row["customerDeliveryCharge"], row["deliveryCost"],
                figure("profitBeforeGst"), figure("profitWithGst"), figure("netGst"), figure("profitAfterGst"),
                len(row["bills"]), _note_cell(row["note"]),
                "; ".join(row.get("noGstShopStores") or []),
                row["orderStatus"], row["deliveryStatus"])])
        s = data["summary"]
        total_orders = str(s["profitOrdersTotal"])
        writer.writerow([])
        if show == "not-delivered":  # the month totals are of delivered orders, none of which are in this file
            writer.writerow(["NOTICE: These orders are paid but not delivered yet. They are in no month total, so this "
                             "file has no total lines. Not a GST return."])
            return b"\xef\xbb\xbf" + out.getvalue().encode("utf-8")
        if any(not row["delivered"] for row in rows):
            writer.writerow(["Rows marked Not delivered are listed only: the totals below are of delivered orders."])
        writer.writerow(["MONTH TOTAL (known entries only)", "", "", "", "", s["orderTotal"],
                         s["customerGstTotal"], str(s["gstVerificationRequiredOrders"]) + " order(s) need GST verification", "",
                         s["sellerTotal"], s["sellerGst"], s["inputGstEligible"], "",
                         "", "", s["monthProfitBeforeGst"], s["monthProfitWithGst"], s["netGst"],
                         s["monthProfitAfterGst"], "", ""])
        writer.writerow(["Completed orders", "", "", "", "", "", str(s["customerGstVerifiedOrders"]) + "/" + total_orders, "", "",
                         str(s["sellerTotalsEntered"]) + "/" + total_orders, "", "", "", "",
                         str(s["deliveryCostsEntered"]) + "/" + total_orders,
                         str(s["profitBeforeGstOrdersComplete"]) + "/" + total_orders,
                         str(s["profitRowsComplete"]) + "/" + total_orders,
                         str(s["netGstOrders"]) + "/" + total_orders,
                         str(s["afterGstOrdersComplete"]) + "/" + total_orders, "", ""])
        writer.writerow(["FORMULAS: " + " | ".join(FORMULAS)])
        writer.writerow(["NOTICE: Customer delivery charge is included in customer total and is not added again. Totals include only orders that have every figure they need; orders marked GST Verification Required are never counted as zero GST. Input GST counts only with a seller bill plus supplier GSTIN and invoice details; final credit eligibility is for your tax adviser. Not a GST return."])
        return b"\xef\xbb\xbf" + out.getvalue().encode("utf-8")
