"""What was paid on an order whose price was changed after payment, and what is still owed either way.

The ORIGINAL payment is never touched: ``externalPayment`` and the gateway fields (Cashfree / Razorpay ids and ``amount``)
keep saying what was charged there.  Money that arrives later (a balance payment) or goes back to the customer by hand
(a return) is kept as separate entries on the order, and everything shown (paid, pending, to return) is worked out
from those entries and the order total.  Nothing here writes anything: it only reads an order.

Only an order whose price this feature changed (``moneyAdjusted``), or that already has a balance payment or return,
gets a summary.  Every other order is exactly as before: its total is what was paid.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

BALANCE_KEY = "balancePayments"
RETURN_KEY = "customerReturns"
ADJUSTED_KEY = "moneyAdjusted"
BALANCE_METHODS = ("cash", "upi", "bank_transfer")
METHOD_LABELS = {"cash": "cash", "upi": "UPI", "bank_transfer": "bank transfer"}


def paise(value: Any) -> int | None:
    """Rupees (a whole number, a decimal or text) as whole paise; None when it cannot be read."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        amount = Decimal(str(value))
    except Exception:
        return None
    if not amount.is_finite():
        return None
    return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _entries(order: dict[str, Any], key: str) -> list[dict[str, Any]]:
    rows = order.get(key)
    if not isinstance(rows, list):
        return []
    return [
        row for row in rows
        if isinstance(row, dict) and isinstance(row.get("amountPaise"), int)
        and not isinstance(row.get("amountPaise"), bool) and row["amountPaise"] > 0
    ]


def has_ledger(order: Any) -> bool:
    """True when money beyond the original payment was recorded on this order."""
    return isinstance(order, dict) and bool(_entries(order, BALANCE_KEY) or _entries(order, RETURN_KEY))


def charged_paise(order: dict[str, Any]) -> int | None:
    """What the ORIGINAL payment was for, read from the payment record that was written when it arrived."""
    external = order.get("externalPayment")
    if isinstance(external, dict):
        value = external.get("amountPaise")
    else:
        value = order.get("amount")
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def summary(order: Any) -> dict[str, int] | None:
    """Total, paid, still owed by the customer, and still owed to the customer, in paise; None when it does not apply.

    It does not apply to an order nobody changed, to Cash on Delivery (its amount to collect is ``codAmountDue``), to an
    order that is not paid, or to one that is cancelled or refunded.
    """
    if not isinstance(order, dict):
        return None
    if not (order.get(ADJUSTED_KEY) is True or has_ledger(order)):
        return None
    if order.get("paymentMethod") == "cod" or order.get("paymentStatus") != "paid" or order.get("status") == "cancelled":
        return None
    total = paise(order.get("grandTotal"))
    charged = charged_paise(order)
    if total is None or total <= 0 or charged is None:
        return None
    received_later = sum(row["amountPaise"] for row in _entries(order, BALANCE_KEY))
    returned = sum(row["amountPaise"] for row in _entries(order, RETURN_KEY))
    paid = charged + received_later - returned
    return {
        "totalPaise": total, "chargedPaise": charged, "balanceReceivedPaise": received_later,
        "returnedPaise": returned, "paidPaise": paid,
        "pendingPaise": max(0, total - paid), "toReturnPaise": max(0, paid - total),
        # What the owner may record as sent back by hand: the amount owed after a price drop, or a balance payment that has
        # to be given back before a cancelled gateway order can be refunded.
        "returnablePaise": max(0, paid - total, received_later - returned),
    }


def net_paid_paise(order: dict[str, Any]) -> int | None:
    """Everything held for the customer: the original payment plus balance payments, minus returns already made.

    This is what a full cancellation has to send back.  It does not depend on the payment status.
    """
    base = charged_paise(order)
    if base is None:
        return None
    return base + sum(row["amountPaise"] for row in _entries(order, BALANCE_KEY)) - sum(
        row["amountPaise"] for row in _entries(order, RETURN_KEY)
    )


def pending_paise(order: Any) -> int:
    result = summary(order)
    return result["pendingPaise"] if result else 0


def to_return_paise(order: Any) -> int:
    result = summary(order)
    return result["toReturnPaise"] if result else 0


def online_received_paise(order: dict[str, Any]) -> int | None:
    """Money received by UPI, bank or gateway (not cash) for the CA pack: the original payment plus online balances."""
    base = charged_paise(order)
    if base is None:
        return None
    return base + sum(row["amountPaise"] for row in _entries(order, BALANCE_KEY) if row.get("method") != "cash")


def gateway_refund_block(order: Any) -> str | None:
    """Why a Cashfree / Razorpay refund must not run now, or None.

    The gateway refunds exactly what it charged.  Money recorded outside it (a balance payment, or a return already made)
    would then be refunded twice or left out, so the owner settles that by hand first.
    """
    if not has_ledger(order):
        return None
    received = sum(row["amountPaise"] for row in _entries(order, BALANCE_KEY))
    returned = sum(row["amountPaise"] for row in _entries(order, RETURN_KEY))
    if received and received - returned > 0:
        return (
            f"A balance payment of Rs {received // 100} was recorded outside the payment gateway. "
            "Press Record return on the order to record giving it back to the customer first, then refund the gateway payment."
        )
    if returned > received:
        return (
            "Part of this payment was already returned to the customer by hand, so the gateway cannot refund it in full. "
            "Settle the rest outside the gateway."
        )
    return None


def rupees(value_paise: int) -> str:
    """Whole rupees without a trailing .00 (for messages)."""
    whole, rest = divmod(int(value_paise), 100)
    return str(whole) if rest == 0 else f"{whole}.{rest:02d}"


def customer_view(order: dict[str, Any]) -> dict[str, int] | None:
    """What the customer's own order page may show: three figures, no method, date or reference."""
    result = summary(order)
    if result is None:
        return None
    return {key: result[key] for key in ("totalPaise", "paidPaise", "pendingPaise", "toReturnPaise")}


def admin_view(order: dict[str, Any]) -> dict[str, Any] | None:
    """The summary plus the saved entries (administrator only)."""
    result = summary(order)
    if result is None:
        return None
    return {
        **result,
        "balancePayments": [dict(row) for row in _entries(order, BALANCE_KEY)],
        "customerReturns": [dict(row) for row in _entries(order, RETURN_KEY)],
    }
