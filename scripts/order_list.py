"""Filtering, counting and paging for the administrator's Orders list.

Read-only: nothing here changes an order or any money figure. Every function takes plain order records, so the
rules can be tested without a server.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Callable

try:
    import order_money
except ModuleNotFoundError:
    from scripts import order_money

IST = timezone(timedelta(hours=5, minutes=30))
PAGE_SIZES = (25, 50, 100)
QUICK_FILTERS = ("needs_tracking", "shipped", "awaiting_payment", "payment_review", "cancel_refund", "to_confirm", "to_pack",
                 "cod_to_collect", "gst_missing", "no_supplier_bill", "today_orders", "balance_pending", "return_due")
DATE_RANGES = ("all", "today", "yesterday", "last7", "month", "custom")
FULFILLMENT = ("all", "required", "test")
# Same list as order_documents.OPEN_STATUSES (a test keeps them in step).
OPEN_STATUSES = ("placed", "confirmed", "preparing", "packed", "out_for_delivery")
# Checkouts that have not become an order: nothing to confirm, collect or classify yet.
NOT_YET_ORDERS = ("payment_pending", "payment_review_required")
PLACED_OR_LATER = (*OPEN_STATUSES, "delivered")
# History notes that repeat the current status instead of recording that it was reached.
REPEAT_NOTES = ("Customer cancellation requested", "Delivery address updated", "Cancellation request closed")
# Same list as the server's "refund_pending" guard: fulfillment cannot continue in any of these.
UNRESOLVED_REFUNDS = ("submitting", "submitted", "processing", "uncertain", "failed")
# A checkout older than this is treated as abandoned rather than awaiting payment.
AWAITING_PAYMENT_WINDOW = timedelta(hours=48)


def _first(params: dict[str, list[str]], name: str, default: str = "") -> str:
    values = params.get(name) or []
    return str(values[0]).strip() if values else default


def _day(value: str) -> date | None:
    try:
        return date.fromisoformat(value) if len(value) == 10 else None
    except ValueError:
        return None


def parse_params(params: dict[str, list[str]]) -> dict[str, Any]:
    """Unknown or malformed values fall back to "no restriction" rather than failing the page."""
    def choice(name: str, allowed: tuple[str, ...], default: str) -> str:
        value = _first(params, name, default)
        return value if value in allowed else default

    def number(name: str, default: int) -> int:
        value = _first(params, name)
        return int(value) if value.isascii() and value.isdigit() and len(value) <= 6 else default

    page_size = number("pageSize", PAGE_SIZES[0])
    return {
        "q": _first(params, "q")[:100],
        "status": _first(params, "status", "all")[:40] or "all",
        "payment": _first(params, "payment", "all")[:40] or "all",
        "fulfillment": choice("fulfillment", FULFILLMENT, "all"),
        "quick": choice("quick", QUICK_FILTERS, ""),
        "range": choice("range", DATE_RANGES, "all"),
        "from": _day(_first(params, "from")),
        "to": _day(_first(params, "to")),
        "page": max(1, number("page", 1)),
        "pageSize": page_size if page_size in PAGE_SIZES else PAGE_SIZES[0],
    }


def is_payment_test(order: dict[str, Any]) -> bool:
    return order.get("isPaymentTestOrder") is True or order.get("fulfillmentRequired") is False


def _moment(value: Any) -> datetime | None:
    """A stored timestamp; one without a zone is UTC."""
    try:
        moment = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def ist_date(order: dict[str, Any]) -> date | None:
    moment = _moment(order.get("createdAt"))
    return moment.astimezone(IST).date() if moment else None


def placed_date(order: dict[str, Any]) -> date | None:
    """The India day the order first reached Placed or later; None if it never did.

    A checkout counts on the day payment made it an order, which may be after the day it was started.
    """
    status = order.get("status")
    if status in NOT_YET_ORDERS:
        return None
    history, reached = order.get("statusHistory"), []
    for entry in history if isinstance(history, list) else []:
        if (isinstance(entry, dict) and entry.get("status") in PLACED_OR_LATER
                and not str(entry.get("note") or "").startswith(REPEAT_NOTES)):
            moment = _moment(entry.get("timestamp"))
            if moment:
                reached.append(moment)
    if reached:
        return min(reached).astimezone(IST).date()
    # Older records without that history: an order now placed or later dates from when it was created.
    return ist_date(order) if status in PLACED_OR_LATER else None


def date_bounds(query: dict[str, Any], today: date) -> tuple[date | None, date | None]:
    chosen = query["range"]
    if chosen == "today":
        return today, today
    if chosen == "yesterday":
        return today - timedelta(days=1), today - timedelta(days=1)
    if chosen == "last7":
        return today - timedelta(days=6), today
    if chosen == "month":
        return today.replace(day=1), today
    if chosen == "custom":
        return query["from"], query["to"]
    return None, None


def needs_tracking(order: dict[str, Any]) -> bool:
    """Packed or on the way by courier (outside the local area) with no tracking ID yet."""
    return (not is_payment_test(order)
            and order.get("status") in ("packed", "out_for_delivery")
            and order.get("deliveryMethod") == "outstation"
            and not str(order.get("trackingId") or "").strip())


def cod_outstanding(order: dict[str, Any]) -> Decimal | None:
    """The amount still to collect, or None. Same figure as the order card's "Collect COD Balance" button.

    An unfinished or unreviewed checkout is not money owed yet, so it is left out.
    """
    if (is_payment_test(order) or order.get("paymentMethod") != "cod" or order.get("paymentStatus") != "pending"
            or order.get("status") in ("cancelled", *NOT_YET_ORDERS)):
        return None
    try:
        return Decimal(str(order.get("codAmountDue") or order.get("grandTotal") or 0))
    except InvalidOperation:
        return Decimal(0)


def needs_resolution(order: dict[str, Any]) -> bool:
    """An open cancellation request, or a refund that is not finished (including a failed one).

    These orders are not offered "Confirm Order", so they get their own chip instead of dropping out of sight.
    """
    cancellation, refund = order.get("cancellationRequest"), order.get("refundRequest")
    if isinstance(cancellation, dict) and cancellation.get("status") == "requested" and order.get("status") != "cancelled":
        return True
    return isinstance(refund, dict) and refund.get("status") in UNRESOLVED_REFUNDS


def awaiting_confirmation(order: dict[str, Any]) -> bool:
    """A placed order the card offers "Confirm Order" for, with verified payment or valid Cash on Delivery."""
    if is_payment_test(order) or order.get("status") != "placed":
        return False
    if needs_resolution(order):
        return False
    if order.get("paymentStatus") == "paid":
        return True
    if order.get("paymentMethod") != "cod" or order.get("paymentStatus") != "pending":
        return False
    # A COD order that asks for a booking amount is valid only once that amount is paid.
    return not order.get("codAdvanceAmount") or order.get("codAdvancePaid") is True


def awaiting_payment(order: dict[str, Any], now: datetime) -> bool:
    """A checkout still waiting for payment, started in the last 48 hours (exactly 48 hours counts)."""
    if is_payment_test(order) or order.get("status") != "payment_pending":
        return False
    created = _moment(order.get("createdAt"))
    return created is not None and now - created <= AWAITING_PAYMENT_WINDOW


def bill_state(order: dict[str, Any], billed: set[str] | None) -> str | None:
    """"linked" or "missing" for the supplier bill badge; None when no bill is due or bills are unreadable.

    "Missing" only for orders Month-end Bills accepts a bill for: delivered, or paid and still on the way.
    """
    if billed is None or is_payment_test(order):
        return None
    if str(order.get("id") or "") in billed:
        return "linked"
    status = order.get("status")
    on_the_way = order.get("paymentStatus") == "paid" and status in OPEN_STATUSES
    return "missing" if status == "delivered" or on_the_way else None


def quick_match(order: dict[str, Any], name: str, gst_missing: Callable[[dict[str, Any]], bool],
                billed: set[str] | None, now: datetime, today: date) -> bool:
    """The one rule behind each chip, tile, badge and the list it opens."""
    if is_payment_test(order):
        return False
    status = order.get("status")
    if name == "today_orders":
        return placed_date(order) == today
    if name == "needs_tracking":
        return needs_tracking(order)
    if name == "shipped":
        return status == "out_for_delivery"
    if name == "awaiting_payment":
        return awaiting_payment(order, now)
    if name == "payment_review":
        return status == "payment_review_required"  # no age limit: the money may already be received
    if name == "cancel_refund":
        return needs_resolution(order)
    if name == "to_confirm":
        return awaiting_confirmation(order)
    if name == "to_pack":
        return status in ("confirmed", "preparing")
    if name == "cod_to_collect":
        return cod_outstanding(order) is not None
    if name == "balance_pending":
        return order_money.pending_paise(order) > 0
    if name == "return_due":
        return order_money.to_return_paise(order) > 0
    if name == "gst_missing":
        return status not in NOT_YET_ORDERS and gst_missing(order)
    if name == "no_supplier_bill":
        return bill_state(order, billed) == "missing"
    return False


def search_match(order: dict[str, Any], needle: str) -> bool:
    """Order reference, customer name, phone, product or tracking ID. `needle` is already casefolded."""
    address = order.get("address") if isinstance(order.get("address"), dict) else {}
    fields = [order.get("id"), address.get("name"), order.get("trackingId")]
    for item in order.get("items") or []:
        if isinstance(item, dict):
            fields += [item.get("productName"), item.get("name"), item.get("productId")]
    phones = [str(address.get("phone") or ""), str(address.get("alternatePhone") or "")]
    if any(needle in str(value).casefold() for value in fields + phones if value):
        return True
    # A phone typed with spaces or +91 still matches the digits that were stored.
    if not all(character in "0123456789+-() ." for character in needle):
        return False
    digits = "".join(character for character in needle if character.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    return len(digits) >= 4 and any(digits in "".join(c for c in phone if c.isdigit()) for phone in phones)


def select(orders: list[dict[str, Any]], query: dict[str, Any], today: date,
           gst_missing: Callable[[dict[str, Any]], bool], billed: set[str] | None = None,
           now: datetime | None = None) -> dict[str, Any]:
    """The matching orders (newest first) plus the counts shown above the list, from one pass over all orders.

    The counts cover all customer orders whatever the filters, so a count equals the list its chip opens.
    """
    now = now or datetime.now(timezone.utc)
    needle = query["q"].casefold()
    start, end = date_bounds(query, today)
    counts = {name: 0 for name in QUICK_FILTERS}
    cod_total = Decimal(0)
    statuses: set[str] = set()
    payments: set[str] = set()
    matching = []
    for order in orders:
        status = str(order.get("status") or "")
        payment = str(order.get("paymentStatus") or "")
        statuses.add(status)
        payments.add(payment)
        test = is_payment_test(order)
        created = ist_date(order)
        # Worked out at most once per order: the GST answer is the expensive one.
        missing = False if test else gst_missing(order)
        hits = {name: quick_match(order, name, lambda _order: missing, billed, now, today) for name in QUICK_FILTERS}
        if not test:
            for name, hit in hits.items():
                counts[name] += hit
            cod_total += cod_outstanding(order) or 0
        if query["status"] != "all" and status != query["status"]:
            continue
        if query["payment"] != "all" and payment != query["payment"]:
            continue
        if (query["fulfillment"] == "required" and test) or (query["fulfillment"] == "test" and not test):
            continue
        if query["quick"] and not hits[query["quick"]]:
            continue
        if (start and (created is None or created < start)) or (end and (created is None or created > end)):
            continue
        if needle and not search_match(order, needle):
            continue
        matching.append(order)
    matching.sort(key=lambda item: str(item.get("createdAt") or ""), reverse=True)
    if billed is None:
        del counts["no_supplier_bill"]  # unknown, so no chip rather than a wrong number
    return {
        "matching": matching,
        "counts": counts,
        "summary": {"today": counts["today_orders"], "codTotal": float(cod_total)},
        "facets": {"statuses": sorted(filter(None, statuses)), "paymentStatuses": sorted(filter(None, payments))},
    }


def paginate(matching: list[dict[str, Any]], page: int, page_size: int) -> tuple[list[dict[str, Any]], dict[str, int]]:
    total = len(matching)
    pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, pages)
    return (matching[(page - 1) * page_size:page * page_size],
            {"page": page, "pageSize": page_size, "total": total, "totalPages": pages})


def bulk_record(order: dict[str, Any]) -> dict[str, Any]:
    """Just what the admin page needs to decide whether an order off the current page can be moved in bulk."""
    record = {key: order.get(key) for key in (
        "id", "status", "paymentStatus", "paymentMethod", "codAdvancePaid", "isPaymentTestOrder", "fulfillmentRequired")}
    for key in ("cancellationRequest", "refundRequest"):
        value = order.get(key)
        record[key] = {"status": value.get("status")} if isinstance(value, dict) else None
    record["externalPayment"] = bool(order.get("externalPayment"))
    record["pendingPaise"] = order_money.pending_paise(order)
    return record
