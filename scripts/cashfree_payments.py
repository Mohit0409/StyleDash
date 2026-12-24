"""Cashfree PG integration for StyleDash's server-priced JSON order store.

No payment secrets or browser-supplied totals are accepted as payment authority.
New checkouts are disabled unless PAYMENTS_ONLINE_ENABLED=true; status checks and
webhooks keep working while it is off so earlier payments can still be reconciled.

Verified against Cashfree's published API (version 2026-01-01):
* Create Order  POST {base}/orders           duplicate order_id -> HTTP 409 order_already_exists
* Get Order     GET  {base}/orders/{id}      missing order      -> HTTP 404 order_not_found
* Webhook       signature = base64(HMAC-SHA256(secret, x-webhook-timestamp + RAW body)); Cashfree expects
                HTTP 200 for every event and retries non-200 (default: 3 more tries at 2/10/30 minutes).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import unicodedata
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from http import HTTPStatus
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

try:
    import order_money
except ModuleNotFoundError:  # run from the repository root
    from scripts import order_money

ORDER_ID_PATTERN = re.compile(r"SD-[0-9]{8}-[A-F0-9]{6}")   # ASCII digits only: \d would also accept other scripts' digits
# Outside-Neemuch delivery request ids are "delreq_" + secrets.token_hex(12).
DELIVERY_REQUEST_ID_PATTERN = re.compile(r"delreq_[0-9a-f]{24}")
PAYMENT_EVENTS = {"PAYMENT_SUCCESS_WEBHOOK", "PAYMENT_FAILED_WEBHOOK", "PAYMENT_USER_DROPPED_WEBHOOK"}
# An unpaid Cashfree order stops accepting payment after this long (server-side, set at creation).
UNPAID_WINDOW_MINUTES = 60
# Quote payments (outside-Neemuch delivery requests). An open attempt's stored payment session is handed out again
# without asking Cashfree only while at least 10 minutes of its payment window are left; after that Cashfree is asked.
QUOTE_SESSION_REUSE_SECONDS = (UNPAID_WINDOW_MINUTES - 10) * 60
# An attempt whose order never reached Cashfree (lost reply) is created there late only within QUOTE_LATE_CREATE_SECONDS
# of the local order (its expiry is fixed from that moment). It is closed and replaced only once it is older than
# QUOTE_CLOSE_UNCREATED_SECONDS. The gap between the two means a slow late creation can never overlap a close; in the
# gap the customer is asked to try again shortly.
QUOTE_LATE_CREATE_SECONDS = 15 * 60
QUOTE_CLOSE_UNCREATED_SECONDS = 20 * 60
QUOTE_ORDER_LABEL = "Outside Neemuch delivery request"
# A payment attempt in one of these states is over and did not succeed. Anything else (PENDING, NOT_ATTEMPTED, even
# SUCCESS that Get Order has not caught up with yet) means the customer must not be invited to pay again.
FINAL_FAILURE_STATES = {"FAILED", "USER_DROPPED", "CANCELLED", "VOID"}
# The return page clears the customer's cart on the customer's FIRST return view of a verified payment (however late the
# customer comes back, for example after approving a UPI request in another app) and on repeats within this many seconds
# (a quick reload before the cart had finished loading). A later visit to an old return link (the Back button) clears
# nothing, so it never wipes a cart the customer has built since.
RETURN_REPEAT_SECONDS = 120
# Zero-width, soft-hyphen, bidirectional-control and byte-order characters: invisible, so they never count as a reason.
INVISIBLE_CHARACTERS = re.compile("[\u00ad\u034f\u115f\u1160\u180e\u200b-\u200f\u2028-\u202e\u2060-\u206f\u2800\u3164\ufeff\uffa0]")
# Refunds. The order-level ``refundRequest`` record and its statuses are the same ones the Razorpay refund path
# uses, so the existing administrator guards (no fulfilment while a refund is unresolved) apply unchanged.
REFUND_IN_FLIGHT = {"submitting", "submitted", "processing", "uncertain"}
REFUND_STATUS_MAP = {
    "SUCCESS": "processed",
    "PENDING": "processing", "PENDING_APPROVAL": "processing", "ONHOLD": "processing",
    "CANCELLED": "failed", "REJECTED": "failed",
}
# Open alerts that a completed refund settles (the Razorpay path resolves its own equivalents the same way).
REFUND_RESOLVES_ALERTS = {
    "inventory_shortfall_after_capture", "cashfree_paid_after_cancel", "cashfree_refund_failed", "cashfree_refund_uncertain",
    "cashfree_quote_request_conflict",
}
REFUNDABLE_ORDER_STATUSES = {
    "payment_review_required", "placed", "confirmed", "preparing", "packed", "out_for_delivery",
    "cancelled",  # paid after the order was cancelled: the customer's money must still go back
}


class CashfreeError(Exception):
    def __init__(self, status: int, message: str, code: str) -> None:
        super().__init__(message)
        self.status, self.message, self.code = status, message, code


class CashfreePayments:
    BASE_URLS = {
        "sandbox": "https://sandbox.cashfree.com/pg",
        "production": "https://api.cashfree.com/pg",
    }

    def __init__(
        self,
        service: Any,
        *,
        transport: Callable[[str, str, dict[str, Any] | None], dict[str, Any]] | None = None,
        notify_payment: Callable[[dict[str, Any]], Any] | None = None,
        notify_inventory: Callable[[list[dict[str, Any]]], Any] | None = None,
        notify_refund: Callable[[dict[str, Any]], Any] | None = None,
    ) -> None:
        self.service = service
        self.env = os.environ.get("CASHFREE_ENV", "sandbox").strip().lower()
        self.enabled = os.environ.get("PAYMENTS_ONLINE_ENABLED", "false").strip().lower() == "true"
        self.app_id = os.environ.get("CASHFREE_APP_ID", "").strip()
        self.secret = os.environ.get("CASHFREE_SECRET_KEY", "").strip()
        self.version = os.environ.get("CASHFREE_API_VERSION", "2026-01-01").strip()
        self.site_url = os.environ.get("PUBLIC_SITE_URL", "https://vibe4you.in").rstrip("/")
        self.transport = transport or self._request
        self.notify_payment = notify_payment
        self.notify_inventory = notify_inventory
        self.notify_refund = notify_refund

    def _configured(self) -> bool:
        return (
            self.env in self.BASE_URLS
            and bool(self.app_id and self.secret)
            and bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", self.version))
            and self.site_url.startswith("https://")
        )

    def config(self) -> dict[str, Any]:
        return {"enabled": self.enabled and self._configured(),
                "mode": self.env if self.env in self.BASE_URLS else "sandbox"}

    def _require_configured(self) -> None:
        if not self._configured():
            raise CashfreeError(HTTPStatus.SERVICE_UNAVAILABLE, "Payment verification is temporarily unavailable.", "cashfree_not_configured")

    def _require_enabled(self) -> None:
        if not self.enabled or not self._configured():
            raise CashfreeError(HTTPStatus.SERVICE_UNAVAILABLE, "Online payments are temporarily unavailable. You can select Cash on Delivery.", "online_payment_unavailable")
        self.service._require_ordering_enabled()

    def _request(self, method: str, path: str, payload: dict[str, Any] | None) -> dict[str, Any]:
        headers = {
            "x-client-id": self.app_id,
            "x-client-secret": self.secret,
            "x-api-version": self.version,
            "Content-Type": "application/json",
        }
        data = json.dumps(payload, separators=(",", ":")).encode("utf-8") if payload is not None else None
        request = Request(self.BASE_URLS[self.env] + path, data=data, headers=headers, method=method)
        try:
            with urlopen(request, timeout=12) as response:
                result = json.loads(response.read(65536).decode("utf-8"))
            # Every call answers with a JSON object, except the list of an order's payment attempts (a JSON array).
            if not isinstance(result, list if path.endswith("/payments") else dict):
                raise ValueError("Unexpected JSON shape")
            return result
        except HTTPError as exc:
            # Never log response bodies or headers: providers may include account or transaction data.
            print(f"Cashfree API {method} failed (HTTP {exc.code})", flush=True)
            if exc.code == 404:
                raise CashfreeError(HTTPStatus.NOT_FOUND, "Payment order not found with Cashfree.", "cashfree_order_missing") from None
            if exc.code == 409:
                raise CashfreeError(HTTPStatus.CONFLICT, "The payment order already exists.", "cashfree_order_exists") from None
            raise CashfreeError(HTTPStatus.BAD_GATEWAY, "The payment service could not complete the request. You can choose Cash on Delivery.", "cashfree_provider_error") from None
        except (URLError, OSError, ValueError, json.JSONDecodeError):
            print(f"Cashfree API {method} was unavailable", flush=True)
            raise CashfreeError(HTTPStatus.BAD_GATEWAY, "The payment service is temporarily unavailable. You can choose Cash on Delivery.", "cashfree_provider_unavailable") from None

    @staticmethod
    def _rupees(paise: int) -> float:
        return float((Decimal(paise) / 100).quantize(Decimal("0.01")))

    @staticmethod
    def _remote_id(order: dict[str, Any]) -> str:
        """The id Cashfree knows this payment by. Only a replacement order (payment moved from a cancelled order)
        differs from its own id."""
        if order.get("paymentTransferredFrom"):
            return order.get("cashfreeOrderId") or order["id"]
        return order["id"]

    @staticmethod
    def _payment_holder(orders: dict[str, Any], order_id: str) -> str:
        """Follow a moved payment to the order that holds it now (the same id when it was never moved)."""
        seen: set[str] = set()
        while order_id not in seen:
            seen.add(order_id)
            order = orders.get(order_id)
            if not isinstance(order, dict) or order.get("paymentStatus") != "transferred":
                break
            replacement = order.get("replacedBy")
            if not isinstance(replacement, str) or not isinstance(orders.get(replacement), dict):
                break
            order_id = replacement
        return order_id

    @staticmethod
    def _matches_amount(remote: dict[str, Any], order: dict[str, Any]) -> bool:
        try:
            return (
                Decimal(str(remote.get("order_amount"))) == Decimal(order["amount"]) / 100
                and remote.get("order_currency") == "INR"
                and remote.get("order_id") == CashfreePayments._remote_id(order)
            )
        except (TypeError, ValueError, KeyError, InvalidOperation):
            return False

    def _remote_order(self, order_id: str) -> dict[str, Any]:
        return self.transport("GET", "/orders/" + quote(order_id, safe=""), None)

    @staticmethod
    def _customer_id(user_id: str) -> str:
        # Cashfree accepts 3-50 alphanumeric characters only; a stable hash is always valid and unique.
        return "u" + hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:32]

    def create_order(self, payload: dict[str, Any], user: dict[str, Any], idempotency_value: str | None) -> dict[str, str]:
        self._require_enabled()
        if payload.get("paymentMethod") != "cashfree":
            raise CashfreeError(HTTPStatus.UNPROCESSABLE_ENTITY, "Invalid payment method.", "invalid_payment_method")
        user_id = str(user.get("id") or "")
        if not user_id or str(payload.get("userId")) != user_id:
            raise CashfreeError(HTTPStatus.FORBIDDEN, "Please sign in again before paying.", "authentication_required")
        email = str(user.get("email") or "").strip()
        key = self.service._idempotency_key(idempotency_value)
        if not key:
            raise CashfreeError(HTTPStatus.BAD_REQUEST, "Checkout retry key is required.", "missing_idempotency_key")
        scoped_key = f"cashfree:{user_id}:{key}"

        # Step 1 (store lock, no network): find or record the local order BEFORE contacting Cashfree, so a
        # timeout after Cashfree creates the order can never produce a second chargeable order.
        with self.service.store.lock:
            state = self.service.store.state
            existing_id = state["idempotency"].get(scoped_key)
            order = state["orders"].get(existing_id) if existing_id else None
            if existing_id and not order:
                raise CashfreeError(HTTPStatus.CONFLICT, "Checkout state needs review. Please contact support.", "missing_local_order")
            if order:
                if order.get("userId") != user_id or order.get("paymentMethod") != "cashfree":
                    raise CashfreeError(HTTPStatus.CONFLICT, "This checkout retry key cannot be reused.", "idempotency_conflict")
                if order.get("paymentStatus") in ("paid", "transferred"):
                    raise CashfreeError(HTTPStatus.CONFLICT, "This order is already paid. Please check Your Orders.", "already_paid")
                if order.get("status") == "cancelled":
                    raise CashfreeError(HTTPStatus.CONFLICT, "This order was cancelled. Please start a new checkout.", "order_cancelled")
            else:
                calculated = self.service.calculate_order(payload)
                if calculated["currency"] != "INR":
                    raise CashfreeError(HTTPStatus.UNPROCESSABLE_ENTITY, "Only INR payments are supported.", "invalid_currency")
                phone = re.sub(r"\D", "", str(calculated["address"].get("phone") or ""))
                if len(phone) == 12 and phone.startswith("91"):
                    phone = phone[2:]
                if len(phone) != 10:
                    raise CashfreeError(HTTPStatus.UNPROCESSABLE_ENTITY, "Enter a valid 10-digit mobile number.", "invalid_phone")
                order_id = next(
                    (candidate for _ in range(10)
                     if (candidate := self.service._new_order_id()) not in state["orders"]),
                    None,
                )
                if not order_id:
                    raise CashfreeError(HTTPStatus.CONFLICT, "Could not generate a unique order reference.", "order_id_conflict")
                now = datetime.now(timezone.utc).isoformat()
                order = {
                    **calculated, "id": order_id, "paymentMethod": "cashfree",
                    "cashfreeOrderId": order_id, "paymentStatus": "pending", "cashfreePaymentStatus": "PENDING_PAYMENT",
                    "status": "payment_pending", "inventoryCommitted": False,
                    "estimatedDelivery": self.service.estimated_delivery_label(calculated["deliveryMethod"]),
                    "statusHistory": [{"status": "payment_pending", "timestamp": now, "note": "Awaiting verified Cashfree payment"}],
                    "createdAt": now, "updatedAt": now,
                }
                self.service.record_line_pricing(order)
                state["orders"][order_id] = order
                state["idempotency"][scoped_key] = order_id
                self.service.store.save()
            snapshot = {
                "id": order["id"], "amount": order["amount"], "address": dict(order["address"]),
                "createdAt": order["createdAt"], "session": order.get("cashfreePaymentSessionId"),
            }
        if snapshot["session"]:
            return {"payment_session_id": snapshot["session"], "order_id": snapshot["id"]}

        # Step 2 (NO store lock): talk to Cashfree. Holding the shared order lock across a slow provider call
        # would stall every other order, webhook and admin action.
        remote = self._remote_or_none(snapshot["id"])
        if remote is None:
            remote = self._create_remote(snapshot, user_id, email)
        if not self._matches_amount(remote, snapshot):
            raise CashfreeError(HTTPStatus.BAD_GATEWAY, "Payment amount could not be verified. Please use Cash on Delivery.", "amount_mismatch")
        session = remote.get("payment_session_id")
        if not isinstance(session, str) or not session:
            raise CashfreeError(HTTPStatus.BAD_GATEWAY, "Payment checkout could not start. Please use Cash on Delivery.", "missing_payment_session")

        # Step 3 (store lock, no network): keep the session; a concurrent retry may already have stored one.
        with self.service.store.lock:
            stored = self.service.store.state["orders"].get(snapshot["id"])
            if not stored:
                raise CashfreeError(HTTPStatus.CONFLICT, "Checkout state needs review. Please contact support.", "missing_local_order")
            if not stored.get("cashfreePaymentSessionId"):
                stored["cashfreePaymentSessionId"] = session
                self.service.store.save()
            return {"payment_session_id": stored["cashfreePaymentSessionId"], "order_id": snapshot["id"]}

    # ------------------------------------------------------------ quote payments (outside-Neemuch delivery requests)
    def create_delivery_request_order(self, user: dict[str, Any], request_id: Any, payload: Any) -> dict[str, str]:
        """Pay a quoted outside-Neemuch delivery request through Cashfree.

        The quote checks are the server's own (``_quoted_delivery_item``, shared with the Razorpay path); the amount is
        the stored quote, never the browser's. A request has at most one open Cashfree attempt: a retry hands out the
        same one. An attempt that can no longer be paid (Cashfree says EXPIRED/TERMINATED, or it never reached Cashfree
        and its window has passed) is closed and replaced. An unpaid Razorpay attempt from before is superseded; if that
        Razorpay order is ever captured anyway, the existing Razorpay paid-after-cancellation alert applies and the
        request is not touched."""
        return self._logged("create_delivery_request_order", self._create_delivery_request_order, user, request_id, payload)

    def _create_delivery_request_order(self, user: dict[str, Any], request_id: Any, payload: Any) -> dict[str, str]:
        self._require_enabled()
        if not isinstance(payload, dict) or set(payload) != {"paymentMethod"} or payload.get("paymentMethod") != "cashfree":
            raise CashfreeError(HTTPStatus.BAD_REQUEST, "Invalid delivery payment request.", "invalid_delivery_payment")
        user_id = str(user.get("id") or "")
        if not user_id:
            raise CashfreeError(HTTPStatus.FORBIDDEN, "Please sign in again before paying.", "authentication_required")
        email = str(user.get("email") or "").strip()
        if not isinstance(request_id, str) or not DELIVERY_REQUEST_ID_PATTERN.fullmatch(request_id):
            raise CashfreeError(HTTPStatus.NOT_FOUND, "Delivery request not found.", "delivery_request_not_found")
        self.service.refresh_shop_products()
        products = self.service.product_snapshot()
        # Normally one pass. A closed attempt is replaced on the next pass; the bound stops any loop.
        for _ in range(3):
            snapshot = self._quote_local_order(user_id, request_id, products)
            if snapshot["session"] and not snapshot["cancelled"] and self._within_seconds(snapshot["createdAt"], QUOTE_SESSION_REUSE_SECONDS):
                return {"payment_session_id": snapshot["session"], "order_id": snapshot["id"]}
            # No store lock is held while talking to Cashfree.
            remote = self._remote_or_none(snapshot["id"])
            if remote is None:
                if snapshot["cancelled"] or not self._within_seconds(snapshot["createdAt"], QUOTE_CLOSE_UNCREATED_SECONDS):
                    # Cashfree has no such order, so it can never be paid: close it and start a fresh attempt.
                    self._close_quote_attempt(request_id, snapshot["id"], "NOT_CREATED")
                    continue
                if not self._within_seconds(snapshot["createdAt"], QUOTE_LATE_CREATE_SECONDS):
                    raise CashfreeError(HTTPStatus.CONFLICT, "Your previous payment attempt is still being checked. Please try again in a few minutes.", "previous_attempt_open")
                remote = self._create_remote(snapshot, user_id, email)
            if not self._matches_amount(remote, snapshot):
                raise CashfreeError(HTTPStatus.BAD_GATEWAY, "Payment amount could not be verified. Please contact Vibe4You.", "amount_mismatch")
            remote_status = remote.get("order_status")
            if remote_status == "PAID":
                # Paid while the webhook/return page had not been processed yet: record it now, never take a second payment.
                self._finalize_paid(snapshot["id"], remote, "cashfree_quote_retry_check")
                raise CashfreeError(HTTPStatus.CONFLICT, "Your payment for this request has been received. Please check Your Orders.", "already_paid")
            if remote_status in ("EXPIRED", "TERMINATED"):
                self._close_quote_attempt(request_id, snapshot["id"], remote_status)
                continue
            if snapshot["cancelled"] or remote_status != "ACTIVE":
                # Still open at Cashfree but no longer payable here (or terminating): never hand it out, never add a second.
                raise CashfreeError(HTTPStatus.CONFLICT, "Your previous payment attempt is still open. Please try again in a few minutes, or contact Vibe4You.", "previous_attempt_open")
            session = remote.get("payment_session_id")
            if not isinstance(session, str) or not session:
                raise CashfreeError(HTTPStatus.BAD_GATEWAY, "Payment checkout could not start. Please try again.", "missing_payment_session")
            with self.service.store.lock:
                state = self.service.store.state
                stored = state["orders"].get(snapshot["id"])
                if not stored:
                    raise CashfreeError(HTTPStatus.CONFLICT, "Payment state needs review. Please contact Vibe4You.", "missing_local_order")
                current = state["deliveryRequests"].get(request_id)
                if (stored.get("status") == "cancelled" or stored.get("paymentStatus") != "pending"
                        or not isinstance(current, dict) or current.get("orderId") != snapshot["id"]
                        or current.get("status") != "payment_pending"):
                    # Closed, replaced, cancelled or paid while we were talking to Cashfree: never hand this session out.
                    continue
                if stored.get("cashfreePaymentSessionId") != session:
                    stored["cashfreePaymentSessionId"] = session
                    self.service.store.save()
            return {"payment_session_id": session, "order_id": snapshot["id"]}
        raise CashfreeError(HTTPStatus.CONFLICT, "Payment could not start. Please try again.", "delivery_payment_retry")

    @staticmethod
    def _service_error(exc: Exception) -> CashfreeError | None:
        """The server's own ApiError (status/message/code) as a CashfreeError, so the route answers it the same way."""
        status, message, code = (getattr(exc, name, None) for name in ("status", "message", "code"))
        if isinstance(status, int) and isinstance(message, str) and isinstance(code, str):
            return CashfreeError(status, message, code)
        return None

    def _quote_local_order(self, user_id: str, request_id: str, products: dict[str, Any]) -> dict[str, Any]:
        """Under the store lock, no network: find the request's open Cashfree attempt, or record a new one (and link the
        request to it) BEFORE Cashfree is contacted, so a lost reply can never lead to a second chargeable order."""
        with self.service.store.lock:
            state = self.service.store.state
            request = state["deliveryRequests"].get(request_id)
            if not isinstance(request, dict) or request.get("userId") != user_id:
                raise CashfreeError(HTTPStatus.NOT_FOUND, "Delivery request not found.", "delivery_request_not_found")
            status = request.get("status")
            if status == "paid":
                raise CashfreeError(HTTPStatus.CONFLICT, "This delivery request is already paid.", "delivery_request_paid")
            now = datetime.now(timezone.utc).isoformat()
            superseded = False
            if status == "payment_pending":
                linked_id = request.get("orderId")
                linked = state["orders"].get(linked_id) if isinstance(linked_id, str) else None
                if not isinstance(linked, dict) or linked.get("deliveryRequestId") != request_id or linked.get("userId") != user_id:
                    raise CashfreeError(HTTPStatus.CONFLICT, "This payment request needs review. Please contact Vibe4You.", "delivery_request_needs_review")
                if linked.get("paymentMethod") == "cashfree":
                    if linked.get("status") == "cancelled" and linked.get("paymentStatus") == "refunded":
                        # Cancelled by Vibe4You and its payment refunded: the request can be paid again.
                        self._detach_quote_attempt(request, linked, now)
                        status = "quoted"
                        superseded = True
                    elif linked.get("status") == "cancelled" and linked.get("paymentStatus") == "paid":
                        raise CashfreeError(HTTPStatus.CONFLICT, "A payment was received after this order was cancelled. Vibe4You will refund it; please contact Vibe4You before paying again.", "payment_held_for_refund")
                    elif linked.get("paymentStatus") != "pending":
                        raise CashfreeError(HTTPStatus.CONFLICT, "Your payment for this request has been received. Please check Your Orders.", "already_paid")
                    else:
                        return self._quote_snapshot(linked)
                elif (
                    linked.get("paymentMethod") in ("upi", "card")
                    and linked.get("razorpayOrderId")
                    and not linked.get("razorpayPaymentId")
                    and linked.get("paymentStatus") == "pending"
                    and linked.get("status") == "payment_pending"
                    and not linked.get("externalPayment")
                ):
                    # An unpaid Razorpay attempt from before Cashfree: close it locally. A late Razorpay capture on it is
                    # handled by the Razorpay paid-after-cancellation path (alert, no fulfilment, request untouched).
                    linked.update({"status": "cancelled", "updatedAt": now, "cancelledAt": now})
                    linked.setdefault("statusHistory", []).append({
                        "status": "cancelled", "timestamp": now,
                        "note": "Never paid; replaced by a Cashfree payment for the same delivery request",
                    })
                    request.setdefault("previousOrderIds", []).append(linked["id"])
                    for key in ("orderId", "razorpayOrderId", "paymentRequestedAt"):
                        request.pop(key, None)
                    request.update({"status": "quoted", "updatedAt": now})
                    status = "quoted"
                    superseded = True
                else:
                    raise CashfreeError(HTTPStatus.CONFLICT, "This payment request needs review. Please contact Vibe4You.", "delivery_request_needs_review")
            if status != "quoted" or not isinstance(request.get("quote"), dict):
                if superseded:
                    self.service.store.save()
                raise CashfreeError(HTTPStatus.CONFLICT, "Wait for Vibe4You to confirm the delivery charge before paying.", "delivery_quote_required")
            try:
                trusted_item, quote_data = self.service._quoted_delivery_item(state, request, products)
            except Exception as exc:
                if superseded:
                    self.service.store.save()
                translated = self._service_error(exc)
                if translated is None:
                    raise
                raise translated from None
            phone = re.sub(r"\D", "", str(request["address"].get("phone") or ""))
            if len(phone) == 12 and phone.startswith("91"):
                phone = phone[2:]
            if len(phone) != 10:
                if superseded:
                    self.service.store.save()
                raise CashfreeError(HTTPStatus.UNPROCESSABLE_ENTITY, "The delivery phone number must have 10 digits. Please contact Vibe4You.", "invalid_phone")
            order_id = next(
                (candidate for _ in range(10)
                 if (candidate := self.service._new_order_id()) not in state["orders"]),
                None,
            )
            if not order_id:
                if superseded:
                    self.service.store.save()
                raise CashfreeError(HTTPStatus.CONFLICT, "Could not generate a unique order reference.", "order_id_conflict")
            amount_paise = int(quote_data["grandTotal"]) * 100
            order = {
                # The same shape as the Razorpay quote order, with the Cashfree payment fields of create_order.
                "items": [trusted_item], "address": dict(request["address"]), "userId": user_id[:128],
                "deliveryMethod": "outstation", "couponCode": None,
                "subtotal": quote_data["productSubtotal"], "discount": 0, "walletAmount": 0,
                "deliveryFee": quote_data["deliveryFee"], "taxes": 0, "tryAtHomeFee": 0,
                "grandTotal": quote_data["grandTotal"], "amount": amount_paise, "currency": "INR",
                "id": order_id, "receipt": order_id,
                "paymentMethod": "cashfree", "cashfreeOrderId": order_id,
                "paymentStatus": "pending", "cashfreePaymentStatus": "PENDING_PAYMENT",
                "status": "payment_pending", "inventoryCommitted": False,
                "estimatedDelivery": quote_data.get("estimatedDelivery") or "Delivery timing will be confirmed by Vibe4You.",
                "statusHistory": [{
                    "status": "payment_pending", "timestamp": now,
                    "note": f"Awaiting verified Cashfree payment for delivery request {request_id}",
                }],
                "createdAt": now, "updatedAt": now,
                "deliveryRequestId": request_id, "adminLabels": [QUOTE_ORDER_LABEL],
            }
            self.service.record_line_pricing(order)
            state["orders"][order_id] = order
            request.update({
                "status": "payment_pending", "orderId": order_id, "cashfreeOrderId": order_id,
                "paymentRequestedAt": now, "updatedAt": now,
            })
            self.service.store.save()
            return self._quote_snapshot(order)

    @staticmethod
    def _detach_quote_attempt(request: dict[str, Any], order: dict[str, Any], now: str) -> None:
        """Unlink a finished attempt from its request (kept in previousOrderIds) and return the request to "quoted"."""
        request.setdefault("previousOrderIds", []).append(order["id"])
        for key in ("orderId", "cashfreeOrderId", "razorpayOrderId", "paymentRequestedAt"):
            request.pop(key, None)
        request.update({"status": "quoted", "updatedAt": now})

    @staticmethod
    def _quote_snapshot(order: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": order["id"], "amount": order["amount"], "address": dict(order["address"]),
            "createdAt": order["createdAt"], "session": order.get("cashfreePaymentSessionId"),
            "cancelled": order.get("status") == "cancelled",
        }

    def _close_quote_attempt(self, request_id: str, order_id: str, remote_status: str) -> None:
        """Close an attempt that Cashfree can no longer accept payment for, and return the request to "quoted" so a fresh
        attempt can be made. Changes nothing unless the request still points at this same, still unpaid attempt."""
        with self.service.store.lock:
            state = self.service.store.state
            request = state["deliveryRequests"].get(request_id)
            order = state["orders"].get(order_id)
            if not (
                isinstance(request, dict) and isinstance(order, dict)
                and request.get("status") == "payment_pending" and request.get("orderId") == order_id
                and order.get("paymentMethod") == "cashfree" and order.get("paymentStatus") == "pending"
            ):
                return
            now = datetime.now(timezone.utc).isoformat()
            if order.get("status") != "cancelled":
                order.update({"status": "cancelled", "cancelledAt": now})
                order.setdefault("statusHistory", []).append({
                    "status": "cancelled", "timestamp": now,
                    "note": f"Cashfree payment window ended without payment ({remote_status}); the customer can pay again",
                })
            order.update({"cashfreePaymentStatus": remote_status, "updatedAt": now})
            request.setdefault("previousOrderIds", []).append(order_id)
            for key in ("orderId", "cashfreeOrderId", "paymentRequestedAt"):
                request.pop(key, None)
            request.update({"status": "quoted", "updatedAt": now})
            self.service.store.save()

    def _remote_or_none(self, order_id: str) -> dict[str, Any] | None:
        try:
            return self._remote_order(order_id)
        except CashfreeError as exc:
            if exc.status != HTTPStatus.NOT_FOUND:
                raise
            return None

    def _create_remote(self, snapshot: dict[str, Any], user_id: str, email: str) -> dict[str, Any]:
        address = snapshot["address"]
        phone = re.sub(r"\D", "", str(address.get("phone") or ""))[-10:]
        created = datetime.fromisoformat(snapshot["createdAt"])
        expires = (created + timedelta(minutes=UNPAID_WINDOW_MINUTES)).astimezone(timezone.utc)
        request = {
            "order_id": snapshot["id"],
            "order_amount": self._rupees(snapshot["amount"]),
            "order_currency": "INR",
            "customer_details": {
                "customer_id": self._customer_id(user_id),
                "customer_name": str(address.get("name") or "Customer")[:100],
                "customer_phone": phone,
            },
            "order_meta": {
                # The literal order id (not a provider placeholder). /checkout already exists in the live app, and the
                # checkout page shows the verified payment status when it is opened with ?cf_order=<order id>.
                "return_url": f"{self.site_url}/checkout?cf_order={snapshot['id']}",
                "notify_url": f"{self.site_url}/api/payments/cashfree/webhook",
            },
            "order_expiry_time": expires.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        # Cashfree requires customer ID and phone; email is optional. Never invent an address.
        if email and "@" in email:
            request["customer_details"]["customer_email"] = email[:100]
        try:
            return self.transport("POST", "/orders", request)
        except CashfreeError as exc:
            if exc.status != HTTPStatus.CONFLICT:
                raise
            # A concurrent retry (or a lost reply) already created it at Cashfree: read it, never create twice.
            return self._remote_order(snapshot["id"])

    def _finalize_paid(self, order_id: str, remote: dict[str, Any], source: str, payment_id: str = "") -> bool:
        inventory_alerts: list[dict[str, Any]] = []
        with self.service.store.lock:
            state = self.service.store.state
            order_id = self._payment_holder(state["orders"], order_id)
            order = state["orders"].get(order_id)
            if not order or order.get("paymentMethod") != "cashfree":
                raise CashfreeError(HTTPStatus.NOT_FOUND, "Payment order was not found.", "order_not_found")
            if remote.get("order_status") != "PAID" or not self._matches_amount(remote, order):
                raise CashfreeError(HTTPStatus.CONFLICT, "Payment details could not be confirmed.", "payment_not_verified")
            if order.get("paymentStatus") == "transferred":
                return False      # moved, but its replacement cannot be found: never count the money again here
            if order.get("paymentStatus") in ("paid", "refunded"):
                # The return URL may verify first; retain a late webhook payment ID for audit.
                if payment_id and not order.get("cashfreePaymentId"):
                    order["cashfreePaymentId"] = payment_id
                    state["processedPayments"][f"cashfree:{payment_id}"] = order_id
                    if order.get("status") != "cancelled" and not self._quote_request_conflict(state, order):
                        self._mark_quote_request_paid(state, order, payment_id, order.get("paymentVerifiedAt") or "")
                    self.service.store.save()
                return False
            if payment_id:
                old_id = state["processedPayments"].get(f"cashfree:{payment_id}")
                if old_id and old_id != order_id:
                    raise CashfreeError(HTTPStatus.CONFLICT, "Payment already belongs to another order.", "payment_conflict")
            now = datetime.now(timezone.utc).isoformat()
            cancelled = order.get("status") == "cancelled"
            quote_conflict = not cancelled and self._quote_request_conflict(state, order)
            # Never put a paid, previously cancelled order back into fulfillment.
            if cancelled:
                committed = False
                next_status = "cancelled"
                order["requiresAdminAttention"] = True
                # The customer's money is held on a cancelled order: put it in the Payment Alerts tab, not only on a flag.
                self._alert(state, f"cashfree_paid_after_cancel:{order_id}", "cashfree_paid_after_cancel", order_id, now,
                            cashfreePaymentId=payment_id)
            elif quote_conflict:
                # A quote order whose request is already paid by ANOTHER order (or was closed): money is held twice.
                # Never fulfil it a second time; the administrator refunds it.
                committed = False
                next_status = "payment_review_required"
                order["requiresAdminAttention"] = True
                self._alert(state, f"cashfree_quote_request_conflict:{order_id}", "cashfree_quote_request_conflict",
                            order_id, now, cashfreePaymentId=payment_id, deliveryRequestId=order.get("deliveryRequestId"))
            else:
                self.service.refresh_shop_products()
                committed = order.get("inventoryCommitted") is True or self.service._try_decrement_inventory(
                    state, order["items"], inventory_alerts=inventory_alerts
                )
                next_status = "placed" if committed else "payment_review_required"
                if not committed:
                    order["inventoryShortfall"] = True
                    order["requiresAdminAttention"] = True
                    # Same alert id and type as the Razorpay path, so the existing admin screens and resolution rules apply.
                    self._alert(state, f"inventory_shortfall_after_capture:{order_id}", "inventory_shortfall_after_capture",
                                order_id, now, cashfreePaymentId=payment_id)
            order.update({
                "paymentStatus": "paid", "cashfreePaymentStatus": "PAID", "status": next_status,
                "inventoryCommitted": committed, "paymentVerifiedAt": now,
                "paymentVerificationSource": source, "updatedAt": now,
            })
            order.pop("lastPaymentFailure", None)
            if payment_id:
                order["cashfreePaymentId"] = payment_id
                state["processedPayments"][f"cashfree:{payment_id}"] = order_id
            order.setdefault("statusHistory", []).append({
                "status": next_status, "timestamp": now,
                "note": "Cashfree payment verified" if committed else "Payment received; manual fulfillment review required",
            })
            if not cancelled and not quote_conflict:
                # As the Razorpay path does: the paid request becomes a normal tracked order (also on a stock shortfall).
                self._mark_quote_request_paid(state, order, payment_id, now)
            self.service.store.save()
            public_order = self.service._public_order(order)
        if self.notify_payment:
            self.notify_payment(public_order)
        if inventory_alerts and self.notify_inventory:
            self.notify_inventory(inventory_alerts)
        return True

    @staticmethod
    def _quote_request_conflict(state: dict[str, Any], order: dict[str, Any]) -> bool:
        """True for a quote order whose delivery request no longer points at it (paid by another order, closed and
        replaced, cancelled or missing). False for any order that is not a quote order."""
        request_id = order.get("deliveryRequestId")
        if not request_id:
            return False
        request = state["deliveryRequests"].get(request_id) if isinstance(request_id, str) else None
        return not (
            isinstance(request, dict) and request.get("orderId") == order["id"]
            and request.get("status") in ("payment_pending", "paid")
        )

    @staticmethod
    def _mark_quote_request_paid(state: dict[str, Any], order: dict[str, Any], payment_id: str, paid_at: str) -> None:
        """Mark the quote order's delivery request paid (no-op for other orders, or a request that points elsewhere)."""
        request_id = order.get("deliveryRequestId")
        request = state["deliveryRequests"].get(request_id) if isinstance(request_id, str) else None
        if not isinstance(request, dict) or request.get("orderId") != order["id"] or request.get("status") != "payment_pending":
            return
        stamp = paid_at or datetime.now(timezone.utc).isoformat()
        request.update({"status": "paid", "cashfreeOrderId": order["id"], "paidAt": stamp, "updatedAt": stamp})
        if payment_id:
            request["cashfreePaymentId"] = payment_id

    @staticmethod
    def _logged(name: str, function: Callable[..., Any], *args: Any) -> Any:
        """Run an entry point; an unexpected error is logged by TYPE only (never a body, header or secret) and re-raised."""
        try:
            return function(*args)
        except CashfreeError:
            raise
        except Exception as exc:
            print(f"Cashfree {name} unexpected error type={type(exc).__name__}", flush=True)
            raise

    def status(self, order_id: str, user_id: str) -> dict[str, Any]:
        """The customer's return page: verify the order with Cashfree (ownership enforced)."""
        return self._logged("status", self._verify_payment, order_id, user_id, "cashfree_status_api")

    def admin_verify_payment(self, order_id: str) -> dict[str, Any]:
        """Administrator action: ask Cashfree about a Cashfree order, for example when a customer paid and closed the page
        and the webhook did not arrive. Cashfree's own answer decides; nothing is taken on trust."""
        result = self._logged("admin_verify_payment", self._verify_payment, order_id, None, "cashfree_admin_check")
        with self.service.store.lock:
            order = self.service.store.state["orders"].get(order_id)
            public_order = self.service._public_order(order) if isinstance(order, dict) else None
        return {"success": True, **result, "order": public_order}

    def _verify_payment(self, order_id: str, user_id: str | None, source: str) -> dict[str, Any]:
        self._require_configured()
        if not isinstance(order_id, str) or not ORDER_ID_PATTERN.fullmatch(order_id):
            raise CashfreeError(HTTPStatus.BAD_REQUEST, "Invalid order reference.", "invalid_order")
        with self.service.store.lock:
            order = self.service.store.state["orders"].get(order_id)
            if not order or (user_id is not None and order.get("userId") != user_id) or order.get("paymentMethod") != "cashfree":
                raise CashfreeError(HTTPStatus.NOT_FOUND, "Order not found.", "order_not_found")
            snapshot = {"id": order["id"], "amount": order["amount"], "quote": bool(order.get("deliveryRequestId")),
                        "cashfreeOrderId": order.get("cashfreeOrderId"),
                        "paymentTransferredFrom": order.get("paymentTransferredFrom")}
        remote = self._remote_order(self._remote_id(snapshot))  # no store lock held during the provider call
        if not self._matches_amount(remote, snapshot):
            raise CashfreeError(HTTPStatus.CONFLICT, "Payment amount does not match the order.", "amount_mismatch")
        review_required = False
        recent = False
        if remote.get("order_status") == "PAID":
            self._finalize_paid(order_id, remote, source)
            with self.service.store.lock:
                orders = self.service.store.state["orders"]
                paid_order = orders[self._payment_holder(orders, order_id)]
                refunded = paid_order.get("paymentStatus") == "refunded"
                # Paid but not confirmed as an order (no stock, or the administrator had already cancelled it): say so.
                review_required = not refunded and paid_order.get("status") in ("payment_review_required", "cancelled")
                recent = False
                # A quote order was not bought from the cart, so its return view never clears the customer's cart.
                # A payment moved to a replacement order was bought long ago: its old link must not clear a newer cart.
                if (source == "cashfree_status_api" and not refunded and not paid_order.get("deliveryRequestId")
                        and not paid_order.get("paymentTransferredFrom")):
                    # Only the customer's own return view counts (not an administrator's check, not a webhook).
                    first_seen = paid_order.get("returnPageFirstSeenAt")
                    if not first_seen:
                        paid_order["returnPageFirstSeenAt"] = datetime.now(timezone.utc).isoformat()
                        self.service.store.save()
                        recent = True
                    else:
                        recent = self._within_seconds(first_seen, RETURN_REPEAT_SECONDS)
            result = "refunded" if refunded else "success"
        elif remote.get("order_status") in ("EXPIRED", "TERMINATED", "TERMINATION_REQUESTED"):
            result = "failed"
        else:
            with self.service.store.lock:
                had_failed_attempt = bool(self.service.store.state["orders"].get(order_id, {}).get("lastPaymentFailure"))
            result = "pending"
            # Cashfree keeps the order open after a failed attempt and the customer may have retried inside the same
            # session: only say "not completed" when no attempt is still in progress (no store lock held here).
            if had_failed_attempt and not self._attempt_in_progress(order_id):
                result = "failed"
        # "quote": an outside-Neemuch delivery request payment (the return page then links back to Delivery Requests).
        return {"status": result, "order_id": order_id, "review_required": review_required, "recent": recent,
                "quote": snapshot["quote"]}

    @staticmethod
    def _within_seconds(stamp: Any, seconds: int) -> bool:
        """True if the ISO timestamp lies in the past and is less than ``seconds`` old (a future or garbage value is False)."""
        try:
            moment = datetime.fromisoformat(str(stamp))
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
            return 0 <= (datetime.now(timezone.utc) - moment).total_seconds() < seconds
        except (TypeError, ValueError):
            return False

    def _attempt_in_progress(self, order_id: str) -> bool:
        """False only when Cashfree lists at least one attempt and EVERY listed attempt is in a final failure state.
        Anything else (a pending or not-yet-attempted payment, one that may have succeeded, an empty or odd answer, an
        error) is True: the customer is told "pending" and never invited to pay a second time."""
        try:
            payments = self.transport("GET", f"/orders/{quote(order_id, safe='')}/payments", None)
        except CashfreeError:
            return True
        if not isinstance(payments, list) or not payments:
            return True
        return not all(isinstance(payment, dict) and payment.get("payment_status") in FINAL_FAILURE_STATES for payment in payments)

    def webhook(self, raw_body: bytes, timestamp: str | None, signature: str | None) -> dict[str, Any]:
        return self._logged("webhook", self._webhook, raw_body, timestamp, signature)

    def _webhook(self, raw_body: bytes, timestamp: str | None, signature: str | None) -> dict[str, Any]:
        self._require_configured()
        if not timestamp or not signature or not re.fullmatch(r"[0-9]{10,13}", timestamp):
            raise CashfreeError(HTTPStatus.UNAUTHORIZED, "Invalid payment webhook signature.", "invalid_signature")
        # The signature covers the timestamp plus the ORIGINAL bytes; re-serialised JSON would not match.
        expected = base64.b64encode(hmac.new(
            self.secret.encode("utf-8"), timestamp.encode("utf-8") + raw_body, hashlib.sha256
        ).digest()).decode("ascii")
        # Compare bytes: a non-ASCII header value must be a plain mismatch (401), never an exception (500).
        if not hmac.compare_digest(expected.encode("ascii"), signature.encode("utf-8", "replace")):
            raise CashfreeError(HTTPStatus.UNAUTHORIZED, "Invalid payment webhook signature.", "invalid_signature")
        try:
            payload = json.loads(raw_body)
        except (ValueError, RecursionError):
            raise CashfreeError(HTTPStatus.BAD_REQUEST, "Malformed payment webhook.", "invalid_webhook") from None
        event_type = payload.get("type") if isinstance(payload, dict) else None
        if event_type == "REFUND_STATUS_WEBHOOK":
            return self._refund_webhook(payload)
        if event_type == "AUTO_REFUND_STATUS_WEBHOOK":
            return self._auto_refund_webhook(payload)
        if event_type not in PAYMENT_EVENTS:
            # Refund, settlement, dispute, the dashboard's endpoint test and anything new: acknowledge with
            # HTTP 200 so Cashfree stops retrying. These events never change fulfilment.
            return {"success": True, "ignored": True}
        try:
            data = payload["data"]
            order_data = data["order"]
            payment_data = data["payment"]
            order_id = order_data["order_id"]
            payment_id = str(payment_data.get("cf_payment_id") or "")
            payment_status = payment_data.get("payment_status")
        except (KeyError, TypeError, AttributeError):
            raise CashfreeError(HTTPStatus.BAD_REQUEST, "Malformed payment webhook.", "invalid_webhook") from None
        if not isinstance(order_id, str) or not ORDER_ID_PATTERN.fullmatch(order_id):
            raise CashfreeError(HTTPStatus.BAD_REQUEST, "Invalid payment order reference.", "invalid_order")
        event_key = f"cashfree:{event_type}:{order_id}:{payment_id or hashlib.sha256(raw_body).hexdigest()}"
        with self.service.store.lock:
            state = self.service.store.state
            order = state["orders"].get(order_id)
            if not isinstance(order, dict):
                # Not ours (for example another system on the same Cashfree account): acknowledge so it is not retried.
                print(f"Cashfree webhook event={event_type} order={order_id} result=unknown_order", flush=True)
                return {"success": True, "ignored": True}
            if order.get("paymentMethod") != "cashfree":
                if (event_type == "PAYMENT_SUCCESS_WEBHOOK" and payment_status == "SUCCESS"
                        and (order.get("cashfreeOrderId") or order.get("cashfreePaymentSessionId"))):
                    # The order was started as a Cashfree order, then its payment method was changed, and the customer
                    # has now paid at Cashfree anyway: money is held that no screen would otherwise show.
                    now = datetime.now(timezone.utc).isoformat()
                    order["requiresAdminAttention"] = True
                    self._alert(state, f"cashfree_payment_on_converted_order:{order_id}", "cashfree_payment_on_converted_order",
                                order_id, now, cashfreePaymentId=payment_id)
                    self.service.store.save()
                print(f"Cashfree webhook event={event_type} order={order_id} result=not_a_cashfree_order", flush=True)
                return {"success": True, "ignored": True}
            if state["processedWebhookEvents"].get(event_key):
                return {"success": True, "duplicate": True}
            expected_amount = Decimal(order["amount"]) / 100
            if order_data.get("order_currency") not in (None, "INR") or payment_data.get("payment_currency") not in (None, "INR"):
                raise CashfreeError(HTTPStatus.CONFLICT, "Webhook currency did not match.", "currency_mismatch")
            try:
                if order_data.get("order_amount") is not None and Decimal(str(order_data["order_amount"])) != expected_amount:
                    raise CashfreeError(HTTPStatus.CONFLICT, "Webhook amount did not match.", "amount_mismatch")
                # Paying less than the order is never accepted; a higher figure can include a convenience fee.
                if payment_status == "SUCCESS" and payment_data.get("payment_amount") is not None \
                        and Decimal(str(payment_data["payment_amount"])) < expected_amount:
                    raise CashfreeError(HTTPStatus.CONFLICT, "Webhook payment amount was too low.", "amount_mismatch")
            except (InvalidOperation, TypeError):
                raise CashfreeError(HTTPStatus.BAD_REQUEST, "Invalid payment amount.", "invalid_amount") from None
        outcome = "ignored"
        if event_type == "PAYMENT_SUCCESS_WEBHOOK" and payment_status == "SUCCESS":
            # The webhook only prompts a check; the order is paid only if Cashfree itself says so.
            remote = self._remote_order(order_id)
            if remote.get("order_status") != "PAID":
                print(f"Cashfree webhook event={event_type} order={order_id} result=verification_pending", flush=True)
                raise CashfreeError(HTTPStatus.SERVICE_UNAVAILABLE, "Payment confirmation is pending.", "verification_pending")
            outcome = "finalized" if self._finalize_paid(order_id, remote, "cashfree_webhook", payment_id) else "already_final"
        elif event_type in ("PAYMENT_FAILED_WEBHOOK", "PAYMENT_USER_DROPPED_WEBHOOK"):
            outcome = self._record_failed_attempt(order_id, payment_id, event_type)
        else:
            return {"success": True, "ignored": True}
        with self.service.store.lock:
            self.service.store.state["processedWebhookEvents"][event_key] = order_id
            self.service.store.save()
        print(f"Cashfree webhook event={event_type} order={order_id} result={outcome}", flush=True)
        return {"success": True}

    def _record_failed_attempt(self, order_id: str, payment_id: str, event_type: str) -> str:
        """Note a failed attempt the way the Razorpay path does: the order stays payable and unfulfilled.

        A failed attempt never changes a paid order, and a later successful payment still completes it.
        """
        with self.service.store.lock:
            current = self.service.store.state["orders"].get(order_id)
            if not current or current.get("paymentStatus") in ("paid", "refunded", "transferred"):
                return "ignored_order_final"
            previous = current.get("lastPaymentFailure")
            if isinstance(previous, dict) and payment_id and previous.get("cashfreePaymentId") == payment_id:
                return "duplicate_failure"
            now = datetime.now(timezone.utc).isoformat()
            current["lastPaymentFailure"] = {"cashfreePaymentId": payment_id, "event": event_type, "recordedAt": now}
            current["updatedAt"] = now
            current.setdefault("statusHistory", []).append({
                "status": "payment_pending", "timestamp": now,
                "note": "Cashfree reported a failed or abandoned payment attempt",
            })
            self.service.store.save()
            return "failure_recorded"

    # ------------------------------------------------------------------ refunds
    @staticmethod
    def _alert(state: dict[str, Any], alert_id: str, kind: str, order_id: str, now: str, **extra: Any) -> None:
        """Open an administrator alert (shown in the admin Payment Alerts tab); never duplicated."""
        existing = state["operationalAlerts"].get(alert_id)
        if isinstance(existing, dict) and existing.get("status") == "resolved":
            existing.update({"status": "open", "recordedAt": now, "reopenedAt": now})
            return
        state["operationalAlerts"].setdefault(alert_id, {
            "id": alert_id, "type": kind, "entityId": order_id, "styleDashOrderId": order_id,
            "status": "open", "recordedAt": now, **extra,
        })

    def admin_refund(self, payload: Any) -> dict[str, Any]:
        return self._logged("admin_refund", self._admin_refund, payload)

    def _admin_refund(self, payload: Any) -> dict[str, Any]:
        """Entry point for the loopback-only administrator bridge. Works even when new checkouts are switched off."""
        self._require_configured()
        if not isinstance(payload, dict):
            raise CashfreeError(HTTPStatus.BAD_REQUEST, "A JSON object is required.", "malformed_request")
        order_id = payload.get("orderId")
        if not isinstance(order_id, str) or not ORDER_ID_PATTERN.fullmatch(order_id):
            raise CashfreeError(HTTPStatus.BAD_REQUEST, "Invalid order reference.", "invalid_order")
        action = payload.get("action")
        if action == "initiate":
            return self.initiate_refund(order_id, payload.get("reason"))
        if action == "reconcile":
            return self.reconcile_refund(order_id)
        if action == "verify":
            return self.admin_verify_payment(order_id)
        raise CashfreeError(HTTPStatus.BAD_REQUEST, "Choose a refund action.", "invalid_refund_action")

    def _refund_result(self, order: dict[str, Any], request: dict[str, Any], idempotent: bool) -> dict[str, Any]:
        status = request.get("status")
        return {
            "success": True, "idempotent": idempotent, "pending": status != "processed",
            "refundId": request.get("cashfreeRefundId"), "status": status,
            "order": self.service._public_order(order),
        }

    def initiate_refund(self, order_id: str, reason: Any) -> dict[str, Any]:
        """Refund a paid Cashfree order in full and cancel it, but only once Cashfree itself confirms the refund."""
        self._require_configured()
        if not isinstance(reason, str):
            raise CashfreeError(HTTPStatus.BAD_REQUEST, "A cancellation reason is required.", "cancellation_reason_required")
        reason = " ".join(INVISIBLE_CHARACTERS.sub("", reason).split())
        # At least three VISIBLE characters (letters, digits, punctuation or symbols): the invisible ones listed above are
        # removed, and combining marks or other format characters never count on their own.
        # Letters, digits, punctuation and symbols are visible, and so are spacing combining marks (the vowel signs of
        # Devanagari, Tamil and other scripts); non-spacing marks and format characters are not.
        visible = sum(1 for character in reason if unicodedata.category(character)[0] in "LNPS" or unicodedata.category(character) == "Mc")
        if not 3 <= len(reason) <= 500 or visible < 3:
            raise CashfreeError(HTTPStatus.BAD_REQUEST, "A cancellation reason is required.", "cancellation_reason_required")
        # Step 1 (store lock, no network): validate, and record the refund BEFORE asking Cashfree for it, so a
        # timeout can never leave an unrecorded refund or cause a second one.
        with self.service.store.lock:
            state = self.service.store.state
            order = state["orders"].get(order_id)
            if not isinstance(order, dict) or order.get("paymentMethod") != "cashfree":
                raise CashfreeError(HTTPStatus.NOT_FOUND, "Order not found.", "order_not_found")
            existing = order.get("refundRequest")
            ours = isinstance(existing, dict) and existing.get("provider") == "cashfree"
            if order.get("paymentStatus") == "refunded" or (ours and existing.get("status") == "processed"):
                return self._refund_result(order, existing if ours else {"status": "processed"}, True)
            if order.get("paymentStatus") != "paid":
                raise CashfreeError(HTTPStatus.CONFLICT, "Only a verified payment can be refunded.", "payment_not_refundable")
            if order.get("status") not in REFUNDABLE_ORDER_STATUSES or order.get("fulfillmentRequired") is False:
                raise CashfreeError(HTTPStatus.CONFLICT, "This order can no longer be refunded by cancellation.", "cancellation_unavailable")
            if isinstance(existing, dict) and existing.get("provider") != "cashfree" and existing.get("status") in REFUND_IN_FLIGHT | {"processed"}:
                raise CashfreeError(HTTPStatus.CONFLICT, "Another refund is already in progress for this order.", "refund_conflict")
            if ours and existing.get("status") in REFUND_IN_FLIGHT:
                return self._refund_result(order, existing, True)
            held_back = order_money.gateway_refund_block(order)
            if held_back:
                # money recorded outside the gateway (a balance payment, a return) is settled by hand first; checked here, under
                # the same lock that records the refund, so nothing can slip in between the admin check and this one
                raise CashfreeError(HTTPStatus.CONFLICT, held_back, "gateway_refund_blocked")
            cancellation = order.get("cancellationRequest")
            if (order.get("status") == "out_for_delivery" and isinstance(cancellation, dict)
                    and int(cancellation.get("feeDue", 0) or 0) > 0 and cancellation.get("feePaid") is not True):
                raise CashfreeError(HTTPStatus.CONFLICT, "Collect the Rs 50 after-dispatch cancellation fee before refunding.", "cancellation_fee_required")
            amount = order.get("amount")
            if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0 or order.get("currency") != "INR":
                raise CashfreeError(HTTPStatus.CONFLICT, "The paid amount is unavailable.", "payment_amount_unavailable")
            now = datetime.now(timezone.utc).isoformat()
            # A retry after Cashfree never confirmed the first request REUSES its refund id: Cashfree de-duplicates by
            # refund_id, so even if that first request did reach it (a read that lagged behind the write) no second
            # refund can come into existence. A fresh id is minted only when Cashfree itself finished the old refund
            # as cancelled or rejected (or this is the first attempt).
            if (ours and existing.get("status") == "failed" and existing.get("reuseRefundId") is True
                    and isinstance(existing.get("cashfreeRefundId"), str) and existing.get("cashfreeRefundId")):
                refund_id = existing["cashfreeRefundId"]
            else:
                refund_id = "RF" + secrets.token_hex(10)  # 22 alphanumeric characters (Cashfree: 3-40, alphanumeric)
            attempt = int(existing.get("attempt", 0)) + 1 if ours else 1
            order["refundRequest"] = {
                "provider": "cashfree", "status": "submitting", "requestedAt": now,
                # The administrator's identity is in the audit log; it is deliberately not stored on the order.
                "requestedBy": "administrator", "amount": amount, "currency": "INR", "reason": reason,
                "cancelAfterRefund": True, "cashfreeRefundId": refund_id, "attempt": attempt,
            }
            order["updatedAt"] = now
            order.setdefault("statusHistory", []).append({
                "status": order.get("status"), "timestamp": now,
                "note": "Administrator approved cancellation; full Cashfree refund submission started",
            })
            self.service.store.save()
            amount_rupees = self._rupees(amount)
            remote_id = self._remote_id(order)
        # Step 2 (NO store lock): ask Cashfree. Never create a refund twice for the same refund_id.
        try:
            remote = self._remote_refund_or_none(remote_id, refund_id)
            if remote is None:
                remote = self._create_remote_refund(remote_id, refund_id, amount_rupees)
        except CashfreeError:
            self._mark_refund(order_id, refund_id, "uncertain", "Cashfree did not confirm the refund request")
            raise CashfreeError(
                HTTPStatus.BAD_GATEWAY,
                "Cashfree did not confirm the refund. Use 'Check refund status' before trying again.",
                "refund_outcome_uncertain",
            ) from None
        # Step 3 (store lock, no network): record what Cashfree says.
        return self._apply_refund_truth(order_id, refund_id, remote)

    def _remote_refund(self, order_id: str, refund_id: str) -> dict[str, Any]:
        return self.transport("GET", f"/orders/{quote(order_id, safe='')}/refunds/{quote(refund_id, safe='')}", None)

    def _remote_refund_or_none(self, order_id: str, refund_id: str) -> dict[str, Any] | None:
        try:
            return self._remote_refund(order_id, refund_id)
        except CashfreeError as exc:
            if exc.status != HTTPStatus.NOT_FOUND:
                raise
            return None

    def _create_remote_refund(self, order_id: str, refund_id: str, amount_rupees: float) -> dict[str, Any]:
        request = {
            "refund_amount": amount_rupees,
            "refund_id": refund_id,
            "refund_note": f"Refund for order {order_id}"[:100],
            "refund_speed": "STANDARD",
        }
        try:
            return self.transport("POST", f"/orders/{quote(order_id, safe='')}/refunds", request)
        except CashfreeError as exc:
            if exc.status != HTTPStatus.CONFLICT:
                raise
            return self._remote_refund(order_id, refund_id)   # it already exists: read it, never create twice

    def _mark_refund(self, order_id: str, refund_id: str, status: str, note: str, reuse_id: bool = False) -> None:
        with self.service.store.lock:
            order = self.service.store.state["orders"].get(order_id)
            request = order.get("refundRequest") if isinstance(order, dict) else None
            if not isinstance(request, dict) or request.get("cashfreeRefundId") != refund_id or request.get("status") == "processed":
                return
            now = datetime.now(timezone.utc).isoformat()
            request["status"] = status
            request["updatedAt"] = now
            if reuse_id:
                request["reuseRefundId"] = True      # Cashfree never had this refund: the retry must reuse the same id
            order["updatedAt"] = now
            order["requiresAdminAttention"] = True
            if status in ("uncertain", "failed"):
                self._alert(self.service.store.state, f"cashfree_refund_{status}:{order_id}", f"cashfree_refund_{status}", order_id, now)
            order.setdefault("statusHistory", []).append({"status": order.get("status"), "timestamp": now, "note": note})
            self.service.store.save()

    def reconcile_refund(self, order_id: str) -> dict[str, Any]:
        """Ask Cashfree what happened to the recorded refund and update the order only from its answer."""
        self._require_configured()
        with self.service.store.lock:
            order = self.service.store.state["orders"].get(order_id)
            request = order.get("refundRequest") if isinstance(order, dict) else None
            if not isinstance(order, dict) or order.get("paymentMethod") != "cashfree":
                raise CashfreeError(HTTPStatus.NOT_FOUND, "Order not found.", "order_not_found")
            if not isinstance(request, dict) or request.get("provider") != "cashfree":
                raise CashfreeError(HTTPStatus.CONFLICT, "No Cashfree refund has been started for this order.", "refund_not_started")
            if request.get("status") == "processed":
                return self._refund_result(order, request, True)
            refund_id = str(request.get("cashfreeRefundId") or "")
            remote_id = self._remote_id(order)
        remote = self._remote_refund_or_none(remote_id, refund_id)   # no store lock during the provider call
        if remote is None:
            # Cashfree has no such refund: nothing was refunded, so a new attempt is safe.
            self._mark_refund(order_id, refund_id, "failed", "Cashfree has no record of this refund request; it can be retried",
                              reuse_id=True)
            with self.service.store.lock:
                order = self.service.store.state["orders"][order_id]
                return self._refund_result(order, order["refundRequest"], False)
        return self._apply_refund_truth(order_id, refund_id, remote)

    def _apply_refund_truth(self, order_id: str, refund_id: str, remote: dict[str, Any]) -> dict[str, Any]:
        finalized = False
        with self.service.store.lock:
            state = self.service.store.state
            order = state["orders"].get(order_id)
            request = order.get("refundRequest") if isinstance(order, dict) else None
            if (not isinstance(order, dict) or order.get("paymentMethod") != "cashfree" or not isinstance(request, dict)
                    or request.get("provider") != "cashfree" or request.get("cashfreeRefundId") != refund_id):
                raise CashfreeError(HTTPStatus.NOT_FOUND, "Refund not found for this order.", "refund_not_found")
            if request.get("status") == "processed":
                return self._refund_result(order, request, True)
            now = datetime.now(timezone.utc).isoformat()
            try:
                amount_ok = Decimal(str(remote.get("refund_amount"))) == Decimal(order["amount"]) / 100
            except (InvalidOperation, TypeError, ValueError, KeyError):
                amount_ok = False
            verified = (
                amount_ok and remote.get("order_id") == self._remote_id(order) and remote.get("refund_id") == refund_id
                and remote.get("refund_currency") in (None, "INR")
            )
            mapped = REFUND_STATUS_MAP.get(remote.get("refund_status"))
            if not verified or mapped is None:
                request.update({"status": "uncertain", "updatedAt": now})
                order["requiresAdminAttention"] = True
                self._alert(state, f"cashfree_refund_uncertain:{order_id}", "cashfree_refund_uncertain", order_id, now)
                self.service.store.save()
                raise CashfreeError(HTTPStatus.CONFLICT, "The refund details could not be confirmed with Cashfree.", "refund_not_verified")
            request["cashfreeCfRefundId"] = str(remote.get("cf_refund_id") or "")
            if mapped == "processed":
                finalized = self._finalize_refund(state, order, request, now)
            else:
                request.update({"status": mapped, "updatedAt": now})
                order["updatedAt"] = now
                order.setdefault("statusHistory", []).append({
                    "status": order.get("status"), "timestamp": now,
                    "note": ("Cashfree refund is processing" if mapped == "processing"
                             else "Cashfree did not complete the refund; it can be retried"),
                })
                if mapped == "failed":
                    order["requiresAdminAttention"] = True
                    self._alert(state, f"cashfree_refund_failed:{order_id}", "cashfree_refund_failed", order_id, now)
            self.service.store.save()
            result = self._refund_result(order, request, False)
            public_order = result["order"]
        if finalized and self.notify_refund:
            self.notify_refund(public_order)
        return result

    @staticmethod
    def _settle_order_alerts(state: dict[str, Any], order: dict[str, Any], now: str) -> None:
        """Resolve the alerts a completed refund settles; keep the attention flag only while another alert is open."""
        for alert in state["operationalAlerts"].values():
            if (isinstance(alert, dict) and alert.get("styleDashOrderId") == order["id"] and alert.get("status") == "open"
                    and alert.get("type") in REFUND_RESOLVES_ALERTS):
                alert.update({"status": "resolved", "resolvedAt": now, "resolution": "order_cancelled_after_admin_refund"})
        if any(isinstance(alert, dict) and alert.get("styleDashOrderId") == order["id"] and alert.get("status") == "open"
               for alert in state["operationalAlerts"].values()):
            order["requiresAdminAttention"] = True
        else:
            order.pop("requiresAdminAttention", None)

    @staticmethod
    def _complete_cancellation_request(order: dict[str, Any], now: str) -> None:
        cancellation = order.get("cancellationRequest")
        if isinstance(cancellation, dict):
            cancellation.update({"status": "completed", "completedAt": now})

    def _finalize_refund(self, state: dict[str, Any], order: dict[str, Any], request: dict[str, Any], now: str) -> bool:
        """Cashfree confirmed the full refund: mirror the Razorpay result, release stock exactly once, cancel."""
        request.update({"status": "processed", "processedAt": now, "updatedAt": now})
        order.update({
            "paymentStatus": "refunded", "refundId": request["cashfreeRefundId"], "refundAmount": order.get("amount"),
            "refundCurrency": "INR", "refundProcessedAt": now, "updatedAt": now,
        })
        state["processedRefunds"][f"cashfree:{request['cashfreeRefundId']}"] = {"orderId": order["id"], "recordedAt": now}
        if order.get("status") == "cancelled":
            order.setdefault("statusHistory", []).append({
                "status": "cancelled", "timestamp": now,
                "note": "Cashfree confirmed a full refund for an order that was already cancelled",
            })
            self._complete_cancellation_request(order, now)
            self._settle_order_alerts(state, order, now)
            return True
        try:
            self.service._release_inventory(state, order)
        except Exception:
            # Money is back but stock could not be released safely: hold the cancellation for a person.
            request["cancellationHeld"] = True
            order["requiresAdminAttention"] = True
            self._alert(state, f"refund_inventory_release_failed:{order['id']}", "refund_inventory_release_failed", order["id"], now)
            order.setdefault("statusHistory", []).append({
                "status": order.get("status"), "timestamp": now,
                "note": "Cashfree confirmed a full refund; cancellation is held because stock could not be released",
            })
            return True
        order.update({
            "status": "cancelled", "cancelledAt": now,
            "cancellationReason": request.get("reason") or "Administrator approved cancellation",
        })
        request["cancellationCompletedAt"] = now
        self._complete_cancellation_request(order, now)
        self._settle_order_alerts(state, order, now)
        order.setdefault("statusHistory", []).append({
            "status": "cancelled", "timestamp": now,
            "note": "Cashfree confirmed a full refund; administrator-approved cancellation completed",
        })
        return True

    def _refund_webhook(self, payload: dict[str, Any]) -> dict[str, Any]:
        """A refund event is only a prompt: the order changes only from Cashfree's own record of the refund."""
        try:
            refund = payload["data"]["refund"]
            refund_id, order_id, status = refund["refund_id"], refund["order_id"], refund.get("refund_status")
        except (KeyError, TypeError):
            # A refund event in a shape we cannot act on: acknowledge it (a 4xx would only make Cashfree retry).
            return {"success": True, "ignored": True}
        if not isinstance(refund_id, str) or not isinstance(order_id, str) or not ORDER_ID_PATTERN.fullmatch(order_id):
            return {"success": True, "ignored": True}
        event_key = f"cashfree:refund:{refund_id}:{status}"
        with self.service.store.lock:
            state = self.service.store.state
            local_id = self._payment_holder(state["orders"], order_id)
            order = state["orders"].get(local_id)
            if not isinstance(order, dict) or order.get("paymentMethod") != "cashfree":
                return {"success": True, "ignored": True}
            if state["processedWebhookEvents"].get(event_key):
                return {"success": True, "duplicate": True}
            request = order.get("refundRequest")
            ours = (isinstance(request, dict) and request.get("provider") == "cashfree"
                    and request.get("cashfreeRefundId") == refund_id)
            if not ours:
                # A refund made outside this system (for example in the Cashfree dashboard). Never guess:
                # flag it for an administrator and leave the order exactly as it is.
                now = datetime.now(timezone.utc).isoformat()
                order["requiresAdminAttention"] = True
                self._alert(state, f"cashfree_unlinked_refund:{refund_id}", "cashfree_unlinked_refund", local_id, now,
                            refundStatus=str(status)[:30])
                state["processedWebhookEvents"][event_key] = order_id
                self.service.store.save()
                return {"success": True, "ignored": True}
        remote = self._remote_refund(order_id, refund_id)       # Cashfree's own record, fetched server to server
        self._apply_refund_truth(local_id, refund_id, remote)
        with self.service.store.lock:
            self.service.store.state["processedWebhookEvents"][event_key] = order_id
            self.service.store.save()
        print(f"Cashfree webhook event=REFUND_STATUS_WEBHOOK order={order_id} result=applied", flush=True)
        return {"success": True}

    def _auto_refund_webhook(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Cashfree refunded a duplicate payment by itself. Nothing to change; tell an administrator."""
        try:
            order_id = payload["data"]["auto_refund"]["order_id"]
        except (KeyError, TypeError):
            return {"success": True, "ignored": True}
        if isinstance(order_id, str) and ORDER_ID_PATTERN.fullmatch(order_id):
            with self.service.store.lock:
                state = self.service.store.state
                if order_id in state["orders"]:
                    order_id = self._payment_holder(state["orders"], order_id)
                    now = datetime.now(timezone.utc).isoformat()
                    self._alert(state, f"cashfree_auto_refund:{order_id}", "cashfree_auto_refund", order_id, now)
                    self.service.store.save()
        return {"success": True, "ignored": True}
