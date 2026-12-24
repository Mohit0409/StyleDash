"""Single GST engine for Vibe4You: SET GST ONCE, APPLY EVERYWHERE.

Every GST figure shown to a customer or administrator (checkout, receipt,
admin order details, month-end bills, reconciliation reports) comes from this
module, so the figures cannot disagree.

Source of truth
    The private tax classification registry
    (``vibe4you-tax-classifications.sqlite3``).  One row per product holds the
    current classification; its append-only ``classification_audit`` table holds
    every earlier version.  Nothing here writes to either table.

Rules
    * Prices are GST-inclusive.  GST is carved out of the amount actually paid
      after discounts; it is never added to a price.
    * All arithmetic is exact integer paise; ties round half up.
    * A classification applies to an order only if its effective date is on or
      before the order date (India time).  The version in force on the order
      date is used, so changing a rate today never rewrites yesterday's order.
    * Delivery uses the highest verified product GST rate (GST-inclusive).
      Try-at-home uses an approved service rate or proportional goods rates.
    * Anything that cannot be verified is reported as
      ``verification_required``; it is never silently treated as zero.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable

IST = timezone(timedelta(hours=5, minutes=30))
SNAPSHOT_VERSION = 2
SUPPLY_TYPES = ("taxable", "exempt", "nil_rated", "zero_rated")

STATUS_COMPLETE = "complete"
STATUS_PARTIAL = "partial"
STATUS_UNAVAILABLE = "unavailable"

VERIFIED = "verified"
VERIFICATION_REQUIRED = "verification_required"
VERIFICATION_LABEL = "GST Verification Required"

HOME_STATE = "madhya pradesh"
HOME_STATE_CODE = "23"

KNOWN_STATES = frozenset({
    "madhya pradesh", "rajasthan", "maharashtra", "gujarat", "delhi",
    "uttar pradesh", "bihar", "kerala", "karnataka", "tamil nadu",
    "telangana", "andhra pradesh", "punjab", "haryana", "west bengal",
    "chhattisgarh", "odisha", "assam", "goa", "uttarakhand",
    "himachal pradesh", "jharkhand", "tripura", "manipur", "mizoram",
    "nagaland", "meghalaya", "sikkim", "arunachal pradesh",
    "jammu and kashmir", "ladakh", "puducherry", "chandigarh",
    "andaman and nicobar islands", "lakshadweep",
    "dadra and nagar haveli and daman and diu",
})

Classifier = Callable[[dict, str], "dict | None"]
ServiceRate = Callable[[str, "list[Decimal]"], "Decimal | None"]


# --------------------------------------------------------------------- money
def to_paise(value: Any) -> int | None:
    """Exact rupees -> integer paise, or None when not a clean 2-decimal amount."""
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not amount.is_finite() or amount < 0:
        return None
    paise = amount * 100
    if paise != paise.to_integral_value():
        return None
    return int(paise)


def fmt(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    paise = abs(int(paise))
    return f"{sign}{paise // 100}.{paise % 100:02d}"


def _round_half_up(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def tax_in_gross(gross_paise: int, rate: Decimal) -> int:
    """GST contained in a GST-inclusive amount, in paise (half-up)."""
    if rate == 0 or gross_paise == 0:
        return 0
    return _round_half_up(Decimal(gross_paise) * rate / (Decimal(100) + rate))


def allocate_discount(gross_paise: list[int], discount_paise: int) -> list[int] | None:
    """Spread a discount across lines exactly, largest remainder first."""
    total = sum(gross_paise)
    if not gross_paise or total <= 0 or discount_paise < 0 or discount_paise > total:
        return None
    whole: list[int] = []
    fractions: list[Decimal] = []
    for value in gross_paise:
        share = Decimal(value) * discount_paise / total
        floor = int(share)
        whole.append(floor)
        fractions.append(share - floor)
    residual = discount_paise - sum(whole)
    for index in sorted(range(len(gross_paise)), key=lambda i: (-fractions[i], i))[:residual]:
        whole[index] += 1
    if sum(whole) != discount_paise or any(n > v for n, v in zip(whole, gross_paise)):
        return None
    return whole


def allocate_proportional(weights: list[int], amount: int) -> list[int] | None:
    """Spread ``amount`` over ``weights`` exactly, largest remainder first."""
    total = sum(weights)
    if not weights or total <= 0 or amount < 0 or any(w < 0 for w in weights):
        return None
    whole = [int(Decimal(w) * amount / total) for w in weights]
    fractions = [Decimal(w) * amount / total - whole[i] for i, w in enumerate(weights)]
    residual = amount - sum(whole)
    for index in sorted(range(len(weights)), key=lambda i: (-fractions[i], i))[:residual]:
        whole[index] += 1
    return whole if sum(whole) == amount else None


def split_even(tax_paise: int) -> tuple[int, int]:
    """CGST/SGST halves; an odd paisa goes to CGST so the halves always add up."""
    cgst = (tax_paise + 1) // 2
    return cgst, tax_paise - cgst


# ------------------------------------------------------------ dates / places
def order_date_ist(created_at: Any) -> str | None:
    """Order date in India time (ISO yyyy-mm-dd); naive timestamps are UTC."""
    try:
        parsed = datetime.fromisoformat(str(created_at or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(IST).date().isoformat()


def today_ist() -> str:
    return datetime.now(IST).date().isoformat()


def normalize_state(value: Any) -> str | None:
    place = str(value or "").strip().casefold()
    if place == "madhyapradesh":  # one historical order was saved without a space
        place = "madhya pradesh"
    return place if place in KNOWN_STATES else None


# ------------------------------------------------------ classification book
def _clean_version(raw: dict, seq: int) -> dict | None:
    try:
        supply = str(raw.get("supply_type") or "")
        rate = Decimal(str(raw.get("gst_rate")))
        effective = date.fromisoformat(str(raw.get("effective_from"))).isoformat()
    except (InvalidOperation, ValueError, TypeError):
        return None
    evidence = str(raw.get("evidence") or "").strip()
    if supply not in SUPPLY_TYPES or not rate.is_finite() or not evidence:
        return None
    if rate < 0 or rate > 100:
        return None
    if (supply == "taxable") != (rate > 0):
        return None
    return {
        "productId": str(raw.get("product_id") or ""),
        "hsnCode": str(raw.get("hsn_code") or ""),
        "gstRate": rate,
        "supplyType": supply,
        "effectiveFrom": effective,
        "evidence": evidence,
        "approvedBy": str(raw.get("approved_by") or ""),
        "approvedAt": str(raw.get("approved_at") or ""),
        "seq": seq,
    }


class ClassificationBook:
    """Read-only, effective-date-aware view of the classification registry.

    Create one per request or operation: it reads the registry when asked, so a
    classification saved a moment ago is used by the very next checkout,
    receipt or report with no restart, flag or sync step.
    """

    def __init__(self, registry_path: Path | str | None):
        self.path = Path(registry_path) if registry_path else None
        self._versions: dict[str, list[dict]] | None = None
        self.readable = True

    def _load(self) -> dict[str, list[dict]]:
        if self._versions is not None:
            return self._versions
        versions: dict[str, list[dict]] = {}
        self._versions = versions
        if self.path is None:
            return versions
        try:
            if not self.path.is_file():
                return versions
            uri = self.path.resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=3)) as con:
                con.row_factory = sqlite3.Row
                tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "classification_audit" in tables:
                    for row in con.execute(
                        "SELECT audit_id, product_id, after_json FROM classification_audit ORDER BY audit_id"
                    ):
                        try:
                            after = json.loads(row["after_json"])
                        except (TypeError, ValueError):
                            continue
                        if isinstance(after, dict):
                            after.setdefault("product_id", row["product_id"])
                            version = _clean_version(after, int(row["audit_id"]))
                            if version and version["productId"] == str(row["product_id"]):
                                versions.setdefault(version["productId"], []).append(version)
                if "tax_classifications" in tables:
                    for row in con.execute("SELECT * FROM tax_classifications"):
                        version = _clean_version(dict(row), 10 ** 12)
                        if version and version["productId"]:
                            versions.setdefault(version["productId"], []).append(version)
        except (sqlite3.Error, OSError, ValueError):
            self.readable = False
            versions.clear()
        return versions

    def lookup(self, product_id: Any, on_date: str) -> dict | None:
        """Classification in force for the product on ``on_date`` (or None)."""
        candidates = [v for v in self._load().get(str(product_id or ""), []) if v["effectiveFrom"] <= on_date]
        if not candidates:
            return None
        best = max(candidates, key=lambda v: (v["effectiveFrom"], v["seq"]))
        return {**best, "source": "registry"}

    def current_status(self, product_id: Any, today: str | None = None) -> dict:
        """What the admin product list shows for one product."""
        today = today or today_ist()
        pid = str(product_id or "")
        active = self.lookup(pid, today)
        if active:
            return {"status": "set", "gstRate": rate_text(active["gstRate"]),
                    "hsnCode": active["hsnCode"], "supplyType": active["supplyType"],
                    "effectiveFrom": active["effectiveFrom"], "approvedBy": active["approvedBy"]}
        future = [v for v in self._load().get(pid, []) if v["effectiveFrom"] > today]
        if future:
            nxt = min(future, key=lambda v: (v["effectiveFrom"], v["seq"]))
            return {"status": "scheduled", "gstRate": rate_text(nxt["gstRate"]),
                    "hsnCode": nxt["hsnCode"], "supplyType": nxt["supplyType"],
                    "effectiveFrom": nxt["effectiveFrom"], "approvedBy": nxt["approvedBy"]}
        return {"status": "missing", "gstRate": None, "hsnCode": "", "supplyType": None,
                "effectiveFrom": None, "approvedBy": ""}


# ------------------------------------------------------------ snapshot build
def _component_from_classification(classification: dict) -> dict:
    return {
        "hsnCode": classification.get("hsnCode") or "",
        "gstRate": classification["gstRate"],
        "supplyType": classification.get("supplyType") or "taxable",
        "effectiveFrom": classification.get("effectiveFrom") or "",
        "source": classification.get("source") or "registry",
    }


def build_snapshot(
    *,
    items: list[dict],
    discount: Any,
    delivery_fee: Any,
    try_at_home_fee: Any,
    grand_total: Any,
    state: Any,
    on_date: str,
    classify: Classifier,
    service_rate: ServiceRate,
) -> dict:
    """Compute the GST breakdown of an order from verified classifications.

    Returns a JSON-safe dict.  ``status`` is ``complete`` only when every
    product line and every charge has a verified treatment and the figures
    reconcile exactly to the amount paid.
    """
    snap: dict[str, Any] = {
        "version": SNAPSHOT_VERSION, "priceTreatment": "GST_INCLUSIVE",
        "taxAlreadyIncludedInGrandTotal": True, "status": STATUS_UNAVAILABLE,
        "asOf": on_date, "lines": [], "services": [], "pending": [],
    }

    def fail(reason: str, **extra: Any) -> dict:
        snap["pending"].append({"reason": reason, **extra})
        return snap

    if not isinstance(items, list) or not items or not all(isinstance(i, dict) for i in items):
        return fail("order_items_missing")
    line_paise = [to_paise(i.get("lineTotal")) for i in items]
    discount_paise = to_paise(discount if discount not in (None, "") else 0)
    delivery_paise = to_paise(delivery_fee if delivery_fee not in (None, "") else 0)
    try_paise = to_paise(try_at_home_fee if try_at_home_fee not in (None, "") else 0)
    total_paise = to_paise(grand_total)
    if None in line_paise or None in (discount_paise, delivery_paise, try_paise, total_paise):
        return fail("order_amounts_invalid")
    if total_paise <= 0 or sum(line_paise) - discount_paise + delivery_paise + try_paise != total_paise:
        return fail("order_total_does_not_reconcile")
    allocations = allocate_discount(line_paise, discount_paise)
    if allocations is None:
        return fail("discount_cannot_be_allocated")
    place = normalize_state(state)
    if place is None:
        return fail("place_of_supply_unverified")
    intrastate = place == HOME_STATE
    snap.update({
        "placeOfSupplyState": place.title(),
        "placeOfSupplyStateCode": HOME_STATE_CODE if intrastate else None,
        "taxType": "CGST_SGST" if intrastate else "IGST",
        "discountAppliedForTax": fmt(discount_paise),
    })

    rows: list[dict] = []
    product_rates: list[Decimal] = []
    goods_ok = True
    for item, gross, share in zip(items, line_paise, allocations):
        classification = classify(item, on_date)
        net = gross - share
        row = {
            "kind": "goods", "productId": str(item.get("productId") or ""),
            "description": str(item.get("productName") or "Product"),
            "gross": fmt(net),
        }
        if classification is None:
            goods_ok = False
            snap["pending"].append({"reason": "classification_missing", "component": row["productId"]})
            rows.append({**row, "status": VERIFICATION_REQUIRED})
            continue
        comp = _component_from_classification(classification)
        tax = tax_in_gross(net, comp["gstRate"]) if comp["supplyType"] == "taxable" else 0
        product_rates.append(comp["gstRate"])
        rows.append({
            **row, "status": VERIFIED, "hsnCode": comp["hsnCode"],
            "gstRate": rate_text(comp["gstRate"]),
            "supplyType": comp["supplyType"], "effectiveFrom": comp["effectiveFrom"],
            "source": comp["source"], "_net": net, "_tax": tax,
        })
    services_ok = True
    service_rows: list[dict] = []
    # Owner decision (2026-11-20): delivery uses the highest product GST
    # rate in the basket; no proportional delivery-tax split.
    # Try-at-home retains its existing approved-service/default rule.
    goods_basis = [(Decimal(r["gstRate"]), r["_net"]) for r in rows if r["status"] == VERIFIED] if goods_ok else []
    for kind, fee in (("delivery", delivery_paise), ("try_at_home", try_paise)):
        if fee == 0:
            continue
        label = "Delivery charge" if kind == "delivery" else "Try at home charge"
        parts: list[tuple[Decimal, int, str]] | None = None
        if goods_ok and product_rates:
            if kind == "delivery":
                parts = [(max(product_rates), fee, "highest_goods_rate")]
            else:
                explicit = service_rate(kind, product_rates)
                if explicit is not None:
                    parts = [(explicit, fee, "service_policy")]
                else:
                    shares = allocate_proportional([net for _rate, net in goods_basis], fee)
                    if shares is not None:
                        grouped: dict[Decimal, int] = {}
                        for (rate, _net), share in zip(goods_basis, shares):
                            grouped[rate] = grouped.get(rate, 0) + share
                        parts = [(rate, paise, "follows_goods") for rate, paise in grouped.items() if paise]
        if not parts:
            services_ok = False
            snap["pending"].append({"reason": "service_treatment_unverified", "component": kind})
            service_rows.append({"kind": kind, "description": label, "gross": fmt(fee), "status": VERIFICATION_REQUIRED})
            continue
        for rate, paise, source in parts:
            service_rows.append({
                "kind": kind, "status": VERIFIED, "hsnCode": "", "gross": fmt(paise),
                "description": label + (f" ({rate_text(rate)}% goods)" if len(parts) > 1 else ""),
                "gstRate": rate_text(rate), "supplyType": "taxable" if rate > 0 else "nil_rated",
                "source": source, "_net": paise, "_tax": tax_in_gross(paise, rate),
            })

    verified = [r for r in rows + service_rows if r["status"] == VERIFIED]
    goods_verified = [r for r in rows if r["status"] == VERIFIED]
    snap["goodsGstVerified"] = fmt(sum(r["_tax"] for r in goods_verified)) if goods_verified else None
    if not goods_ok:
        snap["lines"] = [_public_row(r, intrastate) for r in rows]
        snap["services"] = [_public_row(r, intrastate) for r in service_rows]
        snap["goodsGstVerified"] = None
        return snap

    # Aggregate halves first, then fit each component to them so the table and
    # the totals always agree to the paisa.
    total_tax = sum(r["_tax"] for r in verified)
    if intrastate:
        cgst_total, sgst_total = split_even(total_tax)
        halves = [split_even(r["_tax"])[0] for r in verified]
        diff = cgst_total - sum(halves)
        for index in range(abs(diff)):
            halves[index % len(halves)] += 1 if diff > 0 else -1
        for r, cgst in zip(verified, halves):
            r["_cgst"], r["_sgst"], r["_igst"] = cgst, r["_tax"] - cgst, 0
    else:
        cgst_total = sgst_total = 0
        for r in verified:
            r["_cgst"], r["_sgst"], r["_igst"] = 0, 0, r["_tax"]
    snap["lines"] = [_public_row(r, intrastate) for r in rows]
    snap["services"] = [_public_row(r, intrastate) for r in service_rows]
    goods_tax = sum(r["_tax"] for r in goods_verified)
    snap["goodsGstVerified"] = fmt(goods_tax)
    if not services_ok:
        snap["status"] = STATUS_PARTIAL
        return snap
    taxable = sum(r["_net"] - r["_tax"] for r in verified)
    if taxable + total_tax != total_paise:  # defensive: cannot happen after reconcile check
        return fail("snapshot_does_not_reconcile")
    snap.update({
        "status": STATUS_COMPLETE,
        "includedTaxTotal": fmt(total_tax),
        "taxableTotal": fmt(taxable),
        "cgstTotal": fmt(cgst_total), "sgstTotal": fmt(sgst_total),
        "igstTotal": fmt(total_tax if not intrastate else 0),
        "customerPaidTotal": fmt(total_paise),
    })
    return snap


def _public_row(row: dict, intrastate: bool) -> dict:
    out = {k: v for k, v in row.items() if not k.startswith("_")}
    if row["status"] == VERIFIED:
        out["taxableValue"] = fmt(row["_net"] - row["_tax"])
        out["gst"] = fmt(row["_tax"])
        if "_cgst" in row:  # split is only fixed once every charge is verified
            out.update({"cgst": fmt(row["_cgst"]), "sgst": fmt(row["_sgst"]), "igst": fmt(row["_igst"])})
    return out


def rate_text(rate: Decimal) -> str:
    """18, 5, 2.5, 0 -- never scientific notation."""
    return format(rate.normalize(), "f") if rate != 0 else "0"


# ---------------------------------------------------------- snapshot checks
def reconcile_rounding(order: dict) -> tuple[list[int], int] | None:
    """Line amounts and discount, in paise, that add up to what was charged.

    Checkout adds the exact prices and then rounds every figure to whole rupees
    on its own: each line total, the subtotal, the coupon discount and the amount
    charged. With prices that end in paise they can miss each other by a rupee.
    Returns None when the figures miss by more than that rounding explains.
    """
    items = order.get("items")
    if not isinstance(items, list) or not items or not all(isinstance(i, dict) for i in items):
        return None
    lines = [to_paise(i.get("lineTotal")) for i in items]
    figures = [to_paise(order.get("subtotal")), to_paise(order.get("discount") or 0),
               to_paise(order.get("deliveryFee") or 0), to_paise(order.get("tryAtHomeFee") or 0),
               to_paise(order.get("grandTotal"))]
    if None in lines or None in figures:
        return None
    subtotal, discount, delivery, extra, paid = figures
    goods = sum(lines)
    if goods == subtotal and subtotal - discount + delivery + extra == paid:
        return lines, discount
    if any(value % 100 for value in (*lines, *figures)):
        return None  # only whole-rupee orders are rounded this way
    effective = subtotal + delivery + extra - paid
    if (2 * abs(subtotal - goods) > 100 * len(lines)
            or not 0 <= effective <= subtotal
            or abs(effective - discount) > (100 if discount else 0)):
        return None
    applied = goods + delivery + extra - paid
    if applied < 0:
        # More was charged than the rounded lines add up to: a rupee each on the largest lines.
        for index in sorted(range(len(lines)), key=lambda i: (-lines[i], i))[:-applied // 100]:
            lines[index] += 100
        applied = 0
    return lines, applied


def validate_snapshot(order: dict, snap: Any) -> bool:
    """True only for a complete v2 snapshot that still reconciles to the order.

    Re-derives every line's tax from the stored rate and paid amount, so an
    edited or corrupted snapshot is rejected instead of trusted.
    """
    try:
        if not isinstance(snap, dict) or snap.get("version") != SNAPSHOT_VERSION:
            return False
        if snap.get("status") != STATUS_COMPLETE:
            return False
        rows = [*snap["lines"], *snap["services"]]
        if not rows or any(r.get("status") != VERIFIED for r in rows):
            return False
        paid = to_paise(order.get("grandTotal"))
        if paid is None or paid <= 0 or to_paise(snap.get("customerPaidTotal")) != paid:
            return False
        subtotal = to_paise(order.get("subtotal"))
        delivery = to_paise(order.get("deliveryFee") or 0)
        extra = to_paise(order.get("tryAtHomeFee") or 0)
        applied = to_paise(snap.get("discountAppliedForTax"))
        # Checkout builds the snapshot from the rounded line totals, which can be a rupee off the subtotal.
        line_totals = [to_paise(i.get("lineTotal")) for i in order.get("items") or [] if isinstance(i, dict)]
        if (subtotal is not None and line_totals and None not in line_totals
                and 2 * abs(subtotal - sum(line_totals)) <= 100 * len(line_totals)):
            subtotal = sum(line_totals)
        if None in (subtotal, delivery, extra, applied) or subtotal - applied + delivery + extra != paid:
            return False
        goods_gross = sum(to_paise(r["gross"]) for r in snap["lines"])
        service_gross = sum(to_paise(r["gross"]) for r in snap["services"])
        if goods_gross != subtotal - applied or service_gross != delivery + extra:
            return False
        if len(snap["lines"]) != len(order.get("items") or []):
            return False
        total_tax = taxable = 0
        for r in rows:
            gross, gst = to_paise(r["gross"]), to_paise(r["gst"])
            rate = Decimal(str(r["gstRate"]))
            expected = tax_in_gross(gross, rate) if r.get("supplyType", "taxable") == "taxable" else 0
            if gst != expected or to_paise(r["taxableValue"]) != gross - gst:
                return False
            if to_paise(r["cgst"]) + to_paise(r["sgst"]) + to_paise(r["igst"]) != gst:
                return False
            total_tax += gst
            taxable += gross - gst
        if to_paise(snap.get("includedTaxTotal")) != total_tax or taxable + total_tax != paid:
            return False
        if to_paise(snap["cgstTotal"]) + to_paise(snap["sgstTotal"]) + to_paise(snap["igstTotal"]) != total_tax:
            return False
        return True
    except (KeyError, TypeError, ValueError, InvalidOperation, ArithmeticError):
        return False


def order_snapshot(
    order: dict, *, classify: Classifier, service_rate: ServiceRate,
) -> dict:
    """The authoritative snapshot for an order: its own, or rebuilt from history.

    A checkout-time snapshot is used when it still reconciles.  Otherwise the
    figures are rebuilt from the classifications that were in force on the
    order date (never today's), tagged ``source = reconstructed``.
    """
    stored = order.get("gstSnapshot")
    if validate_snapshot(order, stored):
        return {**stored, "origin": "checkout_snapshot"}
    on_date = order_date_ist(order.get("createdAt"))
    address = order.get("address") if isinstance(order.get("address"), dict) else {}
    if on_date is None:
        snap = {"version": SNAPSHOT_VERSION, "status": STATUS_UNAVAILABLE, "lines": [], "services": [],
                "pending": [{"reason": "order_date_invalid"}], "origin": "reconstructed"}
        return snap
    def rebuild(items: list, discount: Any) -> dict:
        return build_snapshot(
            items=items, discount=discount,
            delivery_fee=order.get("deliveryFee") or 0, try_at_home_fee=order.get("tryAtHomeFee") or 0,
            grand_total=order.get("grandTotal"), state=address.get("state"),
            on_date=on_date, classify=classify, service_rate=service_rate,
        )

    snap = rebuild(order.get("items") or [], order.get("discount") or 0)
    if any(p.get("reason") == "order_total_does_not_reconcile" for p in snap.get("pending") or []):
        reconciled = reconcile_rounding(order)
        if reconciled is not None:
            lines, applied = reconciled
            snap = rebuild([{**item, "lineTotal": str(Decimal(value) / 100)}
                            for item, value in zip(order["items"], lines)], str(Decimal(applied) / 100))
    snap["origin"] = "reconstructed"
    return snap


def gst_view(order: dict, *, classify: Classifier, service_rate: ServiceRate) -> dict:
    """One answer for 'what GST did this order include?' used by every screen."""
    if order.get("isPaymentTestOrder") is True or order.get("fulfillmentRequired") is False:
        return {"status": VERIFICATION_REQUIRED, "source": "not_applicable", "gst": None,
                "label": "No GST (payment validation order)", "reasons": ["payment_test_order"]}
    snap = order_snapshot(order, classify=classify, service_rate=service_rate)
    if snap.get("status") == STATUS_COMPLETE:
        return {
            "status": VERIFIED, "source": snap.get("origin", "reconstructed"),
            "gst": snap["includedTaxTotal"], "taxable": snap["taxableTotal"],
            "cgst": snap["cgstTotal"], "sgst": snap["sgstTotal"], "igst": snap["igstTotal"],
            "taxType": snap["taxType"], "lines": snap["lines"], "services": snap["services"],
            "label": "Verified", "reasons": [],
        }
    reasons = [p.get("reason") if not p.get("component") else f"{p['reason']}:{p['component']}"
               for p in snap.get("pending", [])]
    return {
        "status": VERIFICATION_REQUIRED, "source": snap.get("origin", "reconstructed"), "gst": None,
        "goodsGstVerified": snap.get("goodsGstVerified"), "lines": snap.get("lines", []),
        "services": snap.get("services", []), "label": VERIFICATION_LABEL, "reasons": reasons,
    }


def to_receipt_breakdown(snap: dict) -> dict | None:
    """Shape of the existing receipt renderer's GST table, from a complete snapshot."""
    if snap.get("status") != STATUS_COMPLETE:
        return None
    q = Decimal("0.01")

    def dec(value: str) -> Decimal:
        return Decimal(value).quantize(q)

    components = []
    rates: list[Decimal] = []
    for r in [*snap["lines"], *snap["services"]]:
        rate = Decimal(str(r["gstRate"]))
        rates.append(rate)
        component = {
            "description": r["description"], "tax_code": r.get("hsnCode") or "",
            "gross": dec(r["gross"]), "taxable": dec(r["taxableValue"]),
            "rate": rate, "gst": dec(r["gst"]),
        }
        if snap["taxType"] == "CGST_SGST":
            component["cgst"], component["sgst"] = dec(r["cgst"]), dec(r["sgst"])
        else:
            component["igst"] = dec(r["igst"])
        components.append(component)
    unique = set(rates)
    label = (rate_text(next(iter(unique))) + "%") if len(unique) == 1 else "mixed verified rates"
    if snap["taxType"] == "CGST_SGST":
        return {
            "rate_label": label, "taxable": dec(snap["taxableTotal"]), "gst": dec(snap["includedTaxTotal"]),
            "cgst": dec(snap["cgstTotal"]), "sgst": dec(snap["sgstTotal"]), "type": "intrastate",
            "half_rate_label": (rate_text(next(iter(unique)) / 2) + "%") if len(unique) == 1 else "",
            "components": components,
        }
    return {
        "rate_label": label, "taxable": dec(snap["taxableTotal"]), "gst": dec(snap["includedTaxTotal"]),
        "igst": dec(snap["includedTaxTotal"]), "type": "interstate", "components": components,
    }
