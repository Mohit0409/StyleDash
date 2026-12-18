"""Change a paid order without refunding it: edit its delivery address, or cancel it and move its payment to a
replacement order.

Both changes are made on the shared order state in ONE saved write (orders, delivery requests, stock and history
together).  Nothing here contacts a payment gateway and nothing here writes a refund record: this module is given no
gateway, and the only payment fields it writes say where an already received payment now lives.

The change history (old and new address, who, when, why) is kept in ``state["orderChangeHistory"]``, beside the orders
and not inside them, so the customer's order API never carries it.
"""
from __future__ import annotations

import copy
import re
import secrets
import unicodedata
from datetime import datetime, timezone
from typing import Any, Callable

try:
    import gst_engine
except ModuleNotFoundError:
    from scripts import gst_engine


SHIPPABLE_STATUSES = frozenset({"placed", "confirmed", "preparing", "packed"})
REFUND_IN_FLIGHT = frozenset({"submitting", "submitted", "processing", "uncertain"})
HISTORY_KEY = "orderChangeHistory"
# Why an administrator kept an order the customer asked to cancel -> the status of the closed request.
KEEP_REASONS = {"customer_withdrew": "withdrawn", "rejected_by_admin": "rejected"}
# Open alerts that mean money may already have gone back through the gateway without this website asking for it.
KEEP_BLOCKING_ALERTS = {"cashfree_unlinked_refund", "refund.processed_review", "refund.processed"}
# Shown to the customer in the order's status history. The administrator's own note is never shown to them.
KEEP_CUSTOMER_NOTES = {
    "withdrawn": "Your cancellation request was withdrawn. Your order is active.",
    "rejected": "Your cancellation request was not accepted. Your order is active.",
}
ADDRESS_FIELDS = frozenset({
    "name", "phone", "alternatePhone", "street", "city", "state", "pincode", "latitude", "longitude",
})
OUTSIDE_LABEL = "Outside Neemuch delivery request"
# Copied unchanged from the original order to its replacement: what was bought, what was paid and who paid.
# Deliberately NOT copied: refund records, cancellation requests, courier tracking, alerts and status history.
CARRIED_FIELDS = (
    "items", "userId", "deliveryMethod", "couponCode", "subtotal", "discount", "walletAmount", "deliveryFee", "taxes",
    "tryAtHomeFee", "grandTotal", "amount", "currency", "paymentMethod", "cashfreePaymentId", "cashfreePaymentStatus",
    "paymentVerifiedAt", "paymentVerificationSource", "estimatedDelivery", "taxInvoiceSnapshotStatus", "gstSnapshot",
    "fulfillmentRequired", "orderSource", "manualChannel", "adminLabels",
)


class OrderChangeError(Exception):
    def __init__(self, status: int, message: str, code: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _text(value: Any, field: str, minimum: int, maximum: int) -> str:
    if not isinstance(value, str):
        raise OrderChangeError(422, f"Enter a valid {field}.", "invalid_address")
    cleaned = " ".join(value.split())
    if not minimum <= len(cleaned) <= maximum or any(unicodedata.category(character) == "Cc" for character in cleaned):
        raise OrderChangeError(422, f"Enter a valid {field} ({minimum}-{maximum} characters).", "invalid_address")
    return cleaned


def _phone(value: Any, field: str) -> str:
    phone = _text(value, field, 10, 16)
    if not re.fullmatch(r"[0-9+ -]+", phone) or not 10 <= len(re.sub(r"[^0-9]", "", phone)) <= 12:
        raise OrderChangeError(422, f"Enter a valid {field}.", "invalid_address")
    return phone


def _reason(value: Any) -> str:
    cleaned = " ".join(value.split()) if isinstance(value, str) else ""
    visible = sum(1 for character in cleaned if unicodedata.category(character)[0] in "LNPS")
    if not 3 <= len(cleaned) <= 500 or visible < 3:
        raise OrderChangeError(400, "A reason of 3-500 characters is required.", "reason_required")
    return cleaned


def _state_name(value: str) -> str:
    wanted = re.sub(r"[\s.\-]+", "", value.casefold().replace("&", " and "))
    for name in gst_engine.KNOWN_STATES:
        if name.replace(" ", "") == wanted:
            return name.title().replace(" And ", " and ")
    raise OrderChangeError(
        422, "Enter the state's full name, for example Kerala or Maharashtra (not a city or district).", "invalid_state"
    )


class OrderChanges:
    def __init__(
        self,
        payments: Any,
        delivery_zones: Any,
        issued_invoice: Callable[[str], Any],
        record_action: Callable[..., Any],
    ) -> None:
        self.payments = payments
        self.delivery_zones = delivery_zones
        self._issued_invoice = issued_invoice
        self._record_action = record_action

    # ------------------------------------------------------------------ reading
    def history(self, order_id: str) -> list[dict[str, Any]]:
        with self.payments.store.lock:
            entries = self.payments.store.state.get(HISTORY_KEY, {}).get(order_id, [])
            return copy.deepcopy(entries)

    def histories(self, order_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
        """History of many orders with ONE read of the shared state (every outermost lock re-reads the file)."""
        with self.payments.store.lock:
            stored = self.payments.store.state.get(HISTORY_KEY, {})
            return {order_id: copy.deepcopy(stored[order_id]) for order_id in order_ids if order_id in stored}

    # ------------------------------------------------------------------ validation
    @staticmethod
    def _place(address: dict[str, Any]) -> tuple[str, ...]:
        """The parts of an address that say WHERE it is (spacing and capitals ignored)."""
        return tuple(" ".join(str(address.get(key) or "").split()).casefold() for key in ("street", "city", "pincode")) + (
            str(gst_engine.normalize_state(address.get("state")) or address.get("state") or "").casefold(),
        )

    def _keep_map_pin(self, raw: Any, old: dict[str, Any]) -> Any:
        """Coordinates arrive only when the administrator types them.  The stored map pin is carried over only while
        street, city, state and PIN stay the same: a pin must never follow an address to another place."""
        if (
            not isinstance(raw, dict)
            or raw.get("latitude") not in (None, "") or raw.get("longitude") not in (None, "")
            or old.get("latitude") is None or old.get("longitude") is None
            or self._place(raw) != self._place(old)
        ):
            return raw
        return {**raw, "latitude": old["latitude"], "longitude": old["longitude"]}

    def _address(self, payload: Any, *, local: bool) -> dict[str, Any]:
        """A trusted address.  ``local`` re-checks the Neemuch delivery zone; an outside address is never zone-checked."""
        if not isinstance(payload, dict) or set(payload) - ADDRESS_FIELDS:
            raise OrderChangeError(400, "Invalid delivery address.", "invalid_address")
        pincode = payload.get("pincode")
        if not isinstance(pincode, str) or not re.fullmatch(r"[0-9]{6}", pincode):
            raise OrderChangeError(422, "Enter a valid 6-digit PIN code.", "invalid_address")
        address: dict[str, Any] = {
            "name": _text(payload.get("name"), "name", 2, 80),
            "phone": _phone(payload.get("phone"), "phone number"),
            "street": _text(payload.get("street"), "street address", 5, 200),
            "city": _text(payload.get("city"), "city", 2, 80),
            "state": _state_name(_text(payload.get("state"), "state", 2, 80)),
            "pincode": pincode,
        }
        if payload.get("alternatePhone") not in (None, ""):
            address["alternatePhone"] = _phone(payload["alternatePhone"], "alternate phone number")
        try:
            latitude, longitude = self.payments._validate_coordinates(payload.get("latitude"), payload.get("longitude"))
        except Exception as error:
            if isinstance(getattr(error, "code", None), str) or isinstance(error, (OverflowError, TypeError, ValueError)):
                raise OrderChangeError(422, "Enter both latitude and longitude, or neither.", "invalid_location") from None
            raise
        if latitude is not None:
            address.update({"latitude": latitude, "longitude": longitude})
        if not local:
            return address
        if address["state"] != "Madhya Pradesh":
            raise OrderChangeError(422, "A Neemuch delivery address must be in Madhya Pradesh.", "invalid_state")
        decision = self.delivery_zones.policy().check(
            pincode, self.payments.supported_pincodes, latitude=latitude, longitude=longitude
        )
        if decision.get("serviceable") is not True:
            message = {
                "location_required": "Enter the latitude and longitude: the delivery zone needs a map location.",
                "outside_delivery_zone": "That map location is outside the delivery zone.",
            }.get(decision.get("reason"), "Delivery is not available for this PIN code.")
            raise OrderChangeError(422, message, str(decision.get("reason") or "unsupported_pincode"))
        if decision.get("zoneId"):
            address.update({"deliveryZoneId": decision["zoneId"], "deliveryZoneName": decision.get("zoneName")})
        return address

    def _changeable_order(self, state: dict[str, Any], order_id: str) -> dict[str, Any]:
        order = state["orders"].get(order_id)
        if not isinstance(order, dict):
            raise OrderChangeError(404, "Order not found.", "order_not_found")
        if order.get("replacedBy"):
            raise OrderChangeError(409, f"This order was already replaced by {order['replacedBy']}.", "already_replaced")
        if order.get("fulfillmentRequired") is False or order.get("isPaymentTestOrder") is True:
            raise OrderChangeError(409, "This payment validation order requires no fulfillment.", "no_fulfillment_order")
        if order.get("status") not in SHIPPABLE_STATUSES:
            raise OrderChangeError(
                409, "Only an order that is placed, confirmed, preparing or packed can be changed.", "order_locked"
            )
        if order.get("paymentStatus") == "refunded" or order.get("externalRefund"):
            raise OrderChangeError(409, "This order has been refunded.", "refunded_order")
        refund = order.get("refundRequest")
        if isinstance(refund, dict) and refund.get("status") in REFUND_IN_FLIGHT:
            raise OrderChangeError(409, "Resolve the refund already in progress first.", "refund_pending")
        try:
            issued = self._issued_invoice(order_id)
        except Exception:
            raise OrderChangeError(
                503, "The GST invoice record could not be checked. Nothing was changed.", "invoice_check_failed"
            ) from None
        if issued is not None:
            raise OrderChangeError(
                409, "A GST tax invoice was already issued for this order, so it cannot be changed here.",
                "tax_invoice_issued",
            )
        return order

    @staticmethod
    def _linked_request(state: dict[str, Any], order: dict[str, Any]) -> dict[str, Any] | None:
        request_id = order.get("deliveryRequestId")
        request = state["deliveryRequests"].get(request_id) if isinstance(request_id, str) else None
        return request if isinstance(request, dict) and request.get("orderId") == order["id"] else None

    @staticmethod
    def _is_outside(order: dict[str, Any]) -> bool:
        return order.get("deliveryMethod") == "outstation" or bool(order.get("deliveryRequestId"))

    @staticmethod
    def _request_address(address: dict[str, Any]) -> dict[str, Any]:
        return {"id": "addr-outstation", **{key: value for key, value in address.items() if key != "id"}}

    @staticmethod
    def _remember(state: dict[str, Any], order_id: str, entry: dict[str, Any]) -> None:
        state.setdefault(HISTORY_KEY, {}).setdefault(order_id, []).append(entry)

    def _discard_unsaved(self) -> None:
        """A change that failed half way must not stay in memory: read the last saved state again."""
        self.payments.store.state = self.payments.store._load()

    def _audit(self, admin_id: str, action: str, order_id: str, metadata: dict[str, Any]) -> bool:
        """The change is already saved (with its own history entry); a failing audit log must not report it as failed."""
        try:
            self._record_action(admin_id, action, "order", order_id, "success", metadata)
            return True
        except Exception as error:
            print(f"Vibe4You order change audit not saved order={order_id} error={type(error).__name__}", flush=True)
            return False

    # ------------------------------------------------------------------ edit address
    def edit_address(self, admin: dict[str, Any], order_id: str, payload: Any) -> dict[str, Any]:
        if (
            not isinstance(payload, dict)
            or set(payload) - {"address", "reason", "withdrawCancellationRequest"}
            or not isinstance(payload.get("withdrawCancellationRequest", False), bool)
        ):
            raise OrderChangeError(400, "Invalid address change.", "invalid_address_change")
        reason = _reason(payload.get("reason"))
        withdraw = payload.get("withdrawCancellationRequest", False)
        with self.payments.store.lock:
            state = self.payments.store.state
            order = self._changeable_order(state, order_id)
            current = order["status"]
            old = copy.deepcopy(order.get("address") or {})
            address = self._address(
                self._keep_map_pin(payload.get("address"), old), local=not self._is_outside(order)
            )
            address = {"id": old.get("id") or "addr-outstation", **address}
            cancellation = order.get("cancellationRequest")
            if withdraw and not (isinstance(cancellation, dict) and cancellation.get("status") == "requested"):
                raise OrderChangeError(409, "There is no open cancellation request to withdraw.", "no_cancellation_request")
            if address == old and not withdraw:
                raise OrderChangeError(400, "The address is unchanged.", "address_unchanged")
            now = _now()
            entry: dict[str, Any] = {
                "type": "address_changed", "at": now, "by": admin["id"], "byName": admin.get("username"),
                "reason": reason, "from": old, "to": copy.deepcopy(address),
            }
            order["address"] = address
            order["updatedAt"] = now
            # A checkout GST snapshot fixes the place of supply: keep it only while the state is the same.
            if (
                gst_engine.normalize_state(old.get("state")) != gst_engine.normalize_state(address["state"])
                and "gstSnapshot" in order
            ):
                entry["previousGstSnapshot"] = order.pop("gstSnapshot")
            history = order.setdefault("statusHistory", [])
            if address != old:
                history.append({"status": current, "timestamp": now, "note": "Delivery address updated by Vibe4You"})
            if withdraw:
                entry["withdrawnCancellationRequest"] = {**order.pop("cancellationRequest"), "status": "withdrawn"}
                history.append({
                    "status": current, "timestamp": now,
                    "note": "Cancellation request closed by Vibe4You; the order continues",
                })
            request = self._linked_request(state, order)
            if request is not None:
                entry["deliveryRequestId"] = request["id"]
                entry["deliveryRequestFrom"] = copy.deepcopy(request.get("address"))
                request["address"] = self._request_address(address)
                request["updatedAt"] = now
            self._remember(state, order_id, entry)
            try:
                self.payments.store.save()
            except Exception:
                self._discard_unsaved()
                raise
        audited = self._audit(admin["id"], "order_address_updated", order_id, {
            "from": old, "to": address, "reason": reason, "deliveryRequestId": entry.get("deliveryRequestId"),
            "cancellationRequestWithdrawn": withdraw,
        })
        return {"orderId": order_id, "deliveryRequestUpdated": request is not None, "auditRecorded": audited}

    # ------------------------------------------------------------------ keep order (close a cancellation request)
    def keep_order(self, admin: dict[str, Any], order_id: str, payload: Any) -> dict[str, Any]:
        """Close an open cancellation request and leave the order, its payment and its stock exactly as they are.

        The request leaves the order (so the customer sees a normal order and may ask again) and is kept, with who
        closed it, when and why, in the private change history.
        """
        if (
            not isinstance(payload, dict)
            or not {"reason", "requestedAt"} <= set(payload) <= {"reason", "requestedAt", "note"}
            or not isinstance(payload["reason"], str) or payload["reason"] not in KEEP_REASONS
            or not isinstance(payload["requestedAt"], str)
        ):
            raise OrderChangeError(400, "Choose why the order is being kept.", "invalid_keep_reason")
        note = payload.get("note", "")
        if not isinstance(note, str):
            raise OrderChangeError(400, "The note must be text.", "invalid_note")
        note = " ".join(note.split())
        if len(note) > 500:
            raise OrderChangeError(400, "Keep the note within 500 characters.", "invalid_note")
        reason = payload["reason"]
        resolution = KEEP_REASONS[reason]
        # The lock is shared with the public service, where cancellation requests and Cashfree refunds are written:
        # the checks and the change below happen as one step.
        with self.payments.store.lock:
            state = self.payments.store.state
            order = state["orders"].get(order_id)
            if not isinstance(order, dict):
                raise OrderChangeError(404, "Order not found.", "order_not_found")
            if order.get("replacedBy"):
                raise OrderChangeError(409, f"This order was already replaced by {order['replacedBy']}.", "already_replaced")
            if order.get("status") == "cancelled":
                raise OrderChangeError(409, "This order is already cancelled.", "order_cancelled")
            if order.get("status") == "delivered":
                raise OrderChangeError(409, "This order was already delivered.", "order_delivered")
            if order.get("paymentStatus") in {"refunded", "refund_pending", "partially_refunded"} or order.get("externalRefund"):
                raise OrderChangeError(409, "This order has been refunded.", "refunded_order")
            if order.get("refundRequest"):
                raise OrderChangeError(
                    409, "A refund was already started for this order, so the request cannot be closed here.",
                    "refund_started",
                )
            if any(
                isinstance(alert, dict) and alert.get("styleDashOrderId") == order_id and alert.get("status") == "open"
                and alert.get("type") in KEEP_BLOCKING_ALERTS
                for alert in state["operationalAlerts"].values()
            ):
                raise OrderChangeError(
                    409, "A refund made outside the website is flagged on this order (see Payment Alerts), so it "
                         "cannot be kept here. Check the payment gateway first.", "refund_alert_open",
                )
            request = order.get("cancellationRequest")
            if not (isinstance(request, dict) and request.get("status") == "requested"):
                raise OrderChangeError(
                    409, "There is no open cancellation request on this order. Refresh the page.",
                    "no_cancellation_request",
                )
            if payload["requestedAt"] != str(request.get("requestedAt") or ""):
                raise OrderChangeError(
                    409, "This is a newer cancellation request than the one on your screen. Refresh the page.",
                    "request_changed",
                )
            now = _now()
            closed = {
                **order.pop("cancellationRequest"), "status": resolution, "resolvedBy": admin["id"],
                "resolvedAt": now, "resolutionReason": reason, "resolutionNote": note,
            }
            order["updatedAt"] = now
            order.setdefault("statusHistory", []).append(
                {"status": order.get("status"), "timestamp": now, "note": KEEP_CUSTOMER_NOTES[resolution]}
            )
            self._remember(state, order_id, {
                "type": "cancellation_request_closed", "at": now, "by": admin["id"], "byName": admin.get("username"),
                "closedCancellationRequest": closed,
            })
            try:
                self.payments.store.save()
            except Exception:
                self._discard_unsaved()
                raise
        audited = self._audit(admin["id"], "order_cancellation_request_closed", order_id, {
            "resolution": resolution, "reason": reason, "note": note, "requestedAt": closed.get("requestedAt"),
            "feeDue": closed.get("feeDue"), "feePaid": closed.get("feePaid"), "orderStatus": order.get("status"),
        })
        return {"orderId": order_id, "resolution": resolution, "auditRecorded": audited}

    # ------------------------------------------------------------------ cancel (no refund) and replace
    def cancel_and_replace(self, admin: dict[str, Any], order_id: str, payload: Any) -> dict[str, Any]:
        required = {"address", "reason", "confirmation"}
        optional = {"closeCancellationRequest", "courierOutsideLocalArea"}
        if (
            not isinstance(payload, dict) or not required <= set(payload) <= required | optional
            or any(not isinstance(payload.get(key, False), bool) for key in optional)
        ):
            raise OrderChangeError(400, "Invalid replacement request.", "invalid_replacement")
        close_request = payload.get("closeCancellationRequest", False)
        courier = payload.get("courierOutsideLocalArea", False)
        if payload["confirmation"] != order_id:
            raise OrderChangeError(400, "Type the order ID exactly to confirm.", "confirmation_mismatch")
        reason = _reason(payload["reason"])
        self.payments.refresh_shop_products()
        with self.payments.store.lock:
            state = self.payments.store.state
            original = self._changeable_order(state, order_id)
            previous_status = original["status"]
            if original.get("paymentMethod") != "cashfree" or original.get("paymentStatus") != "paid":
                raise OrderChangeError(
                    409, "Only an order with a verified Cashfree payment can be replaced this way.",
                    "payment_not_transferable",
                )
            amount = original.get("amount")
            if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
                raise OrderChangeError(409, "The paid amount is unavailable.", "payment_amount_unavailable")
            if original.get("inventoryCommitted") is not True:
                raise OrderChangeError(409, "This order holds no stock. Resolve that first.", "inventory_not_committed")
            if any(
                isinstance(alert, dict) and alert.get("styleDashOrderId") == order_id and alert.get("status") == "open"
                and str(alert.get("type", "")).startswith("cashfree_")
                for alert in state["operationalAlerts"].values()
            ):
                raise OrderChangeError(
                    409, "Resolve this order's open Cashfree payment alert first.", "payment_needs_review"
                )
            cancellation = original.get("cancellationRequest")
            open_request = isinstance(cancellation, dict) and cancellation.get("status") == "requested"
            if open_request and not close_request:
                raise OrderChangeError(
                    409, "The customer asked to cancel this order. If they want their money back, use Refund via "
                         "Cashfree. Replace only after choosing to close that request. Nothing was changed.",
                    "cancellation_request_open",
                )
            if close_request and not open_request:
                raise OrderChangeError(409, "There is no open cancellation request to close.", "no_cancellation_request")
            request = self._linked_request(state, original)
            if original.get("deliveryRequestId") and request is None:
                raise OrderChangeError(
                    409, "The linked delivery request no longer points at this order. Review it first.",
                    "delivery_request_needs_review",
                )

            old_address = copy.deepcopy(original.get("address") or {})
            raw = self._keep_map_pin(payload["address"], old_address)
            pincode = raw.get("pincode") if isinstance(raw, dict) else None
            was_outside = self._is_outside(original)
            # Leaving the local area is never guessed from a PIN: a typing mistake must not turn into a courier order.
            leaving = (
                not was_outside and isinstance(pincode, str) and bool(re.fullmatch(r"[0-9]{6}", pincode))
                and pincode not in self.payments.supported_pincodes
            )
            if leaving and not courier:
                raise OrderChangeError(
                    422, f"{pincode} is not a local delivery PIN code. Check it. If the new address really is outside "
                         "the local area, choose courier delivery. Nothing was changed.",
                    "outside_local_area",
                )
            if courier and not leaving:
                raise OrderChangeError(
                    422, "Courier delivery was chosen, but this is not a move out of the local area.",
                    "delivery_area_mismatch",
                )
            outside = was_outside or leaving
            address = self._address(raw, local=not outside)
            address = {"id": "addr-outstation" if outside else "addr-checkout", **address}
            if outside and any(isinstance(item, dict) and item.get("tryAtHome") for item in original.get("items") or []):
                raise OrderChangeError(
                    409, "Try at Home items cannot be sent outside Neemuch.", "try_at_home_local_only"
                )
            if leaving:
                self._check_can_leave(original)

            new_id = next(
                (candidate for _ in range(10)
                 if (candidate := self.payments._new_order_id()) not in state["orders"]),
                None,
            )
            if new_id is None:
                raise OrderChangeError(409, "Could not generate a unique order reference.", "order_id_conflict")
            now = _now()
            rupees = f"{amount / 100:.2f}".removesuffix(".00")
            replacement: dict[str, Any] = {
                key: copy.deepcopy(original[key]) for key in CARRIED_FIELDS if key in original
            }
            replacement.update({
                "id": new_id, "receipt": new_id, "address": address, "status": "placed", "paymentStatus": "paid",
                # Cashfree only knows the ORIGINAL order: refunds and payment checks must keep using that reference.
                "cashfreeOrderId": original.get("cashfreeOrderId") or order_id,
                "paymentTransferredFrom": order_id, "createdAt": now, "updatedAt": now,
                "statusHistory": [{
                    "status": "placed", "timestamp": now,
                    "note": f"Replaces order {order_id}. Your payment of Rs {rupees} was moved to this order; "
                            "nothing new was charged.",
                }],
            })
            if leaving:
                replacement["deliveryMethod"] = "outstation"
                replacement["estimatedDelivery"] = "Delivery timing will be confirmed by Vibe4You."
            if gst_engine.normalize_state(old_address.get("state")) != gst_engine.normalize_state(address["state"]):
                replacement.pop("gstSnapshot", None)

            try:
                try:
                    self.payments._release_inventory(state, original)
                    committed = self.payments._try_decrement_inventory(state, replacement["items"])
                except Exception as error:
                    if isinstance(getattr(error, "code", None), str):
                        raise OrderChangeError(409, "Inventory could not be moved safely.", "inventory_release_failed") from None
                    raise
                if not committed:
                    raise OrderChangeError(409, "Stock could not be reserved for the replacement.", "stock_changed")
                replacement["inventoryCommitted"] = True

                request_id = None
                if request is not None:
                    request_id = request["id"]
                    request.setdefault("previousOrderIds", []).append(order_id)
                    request.update({"orderId": new_id, "address": self._request_address(address), "updatedAt": now})
                elif leaving:
                    request_id = self._new_delivery_request(state, replacement, now)
                if request_id:
                    replacement["deliveryRequestId"] = request_id

                original.update({
                    "status": "cancelled", "paymentStatus": "transferred", "replacedBy": new_id, "cancelledAt": now,
                    "cancellationReason": f"Replaced by {new_id}. {reason}", "updatedAt": now,
                })
                original.pop("requiresAdminAttention", None)
                # Not "completed": the customer was not given a cancellation and refund.  It moves to the history.
                withdrawn = {**original.pop("cancellationRequest"), "status": "withdrawn"} if open_request else None
                original.setdefault("statusHistory", []).append({
                    "status": "cancelled", "timestamp": now,
                    "note": f"Replaced by {new_id}. Your payment of Rs {rupees} was moved to the new order; "
                            "no refund was issued.",
                })
                state["orders"][new_id] = replacement
                priced = (state.get("linePricing") or {}).get(order_id)
                if priced:
                    state["linePricing"][new_id] = [dict(record) for record in priced]
                payment_id = original.get("cashfreePaymentId")
                if payment_id:
                    state["processedPayments"][f"cashfree:{payment_id}"] = new_id
                shared = {"at": now, "by": admin["id"], "byName": admin.get("username"), "reason": reason}
                self._remember(state, order_id, {
                    "type": "replaced", **shared, "replacedBy": new_id, "from": old_address,
                    "to": copy.deepcopy(address), "previousStatus": previous_status,
                    **({"withdrawnCancellationRequest": withdrawn} if withdrawn else {}),
                })
                self._remember(state, new_id, {
                    "type": "replacement_of", **shared, "paymentTransferredFrom": order_id, "from": old_address,
                    "to": copy.deepcopy(address),
                })
                self.payments.store.save()
            except BaseException:
                self._discard_unsaved()
                raise

        details = {
            "amountPaise": amount, "reason": reason, "from": old_address, "to": address,
            "previousStatus": previous_status, "deliveryRequestId": request_id, "refundIssued": False,
            "cancellationRequestWithdrawn": open_request,
        }
        audited = self._audit(admin["id"], "order_cancelled_and_replaced", order_id, {**details, "replacedBy": new_id})
        audited = self._audit(admin["id"], "order_created_as_replacement", new_id,
                              {**details, "paymentTransferredFrom": order_id}) and audited
        return {
            "orderId": new_id, "originalOrderId": order_id, "deliveryRequestId": request_id,
            "auditRecorded": audited,
        }

    def _check_can_leave(self, order: dict[str, Any]) -> None:
        """A local order may become a courier order only if it fits one delivery request and the product allows it."""
        items = order.get("items") or []
        if len(items) != 1 or not isinstance(items[0], dict):
            raise OrderChangeError(
                409, "An order with more than one product line cannot be moved to courier delivery. "
                     "Nothing was changed.",
                "multi_item_outside",
            )
        product = self.payments.product_snapshot().get(items[0].get("productId"))
        if not isinstance(product, dict) or product.get("outsideNeemuchDeliveryAvailable") is not True:
            raise OrderChangeError(
                409, "This product is not available for delivery outside Neemuch. Nothing was changed.",
                "outside_delivery_unavailable",
            )

    def _new_delivery_request(self, state: dict[str, Any], order: dict[str, Any], now: str) -> str:
        """One delivery request for a one-line order (``_check_can_leave`` has already required that)."""
        item = order["items"][0]
        request_id = "delreq_" + secrets.token_hex(12)
        state["deliveryRequests"][request_id] = {
            "id": request_id, "userId": order.get("userId"),
            **{key: item.get(key) for key in (
                "productId", "productName", "productSlug", "variantId", "size", "colourName", "quantity", "unitPrice",
                "storeId", "storeName", "storeSlug",
            )},
            "productSubtotal": order.get("subtotal"), "address": self._request_address(order["address"]),
            "status": "paid", "orderId": order["id"],
            "quote": {
                "unitPrice": item.get("unitPrice"), "productSubtotal": order.get("subtotal"),
                "deliveryFee": order.get("deliveryFee"), "grandTotal": order.get("grandTotal"), "note": "",
                "estimatedDelivery": "",
            },
            "createdAt": now, "updatedAt": now, "paidAt": order.get("paymentVerifiedAt") or now,
        }
        order["adminLabels"] = [*(order.get("adminLabels") or []), OUTSIDE_LABEL]
        return request_id
