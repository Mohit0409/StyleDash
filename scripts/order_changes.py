"""Change a paid order without refunding it: edit its delivery address or product, or cancel it and move its payment to a
replacement order.

These changes are made on the shared order state in ONE saved write (orders, delivery requests, stock and history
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
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Callable

try:
    import gst_engine
except ModuleNotFoundError:
    from scripts import gst_engine

try:
    import order_money
except ModuleNotFoundError:
    from scripts import order_money


SHIPPABLE_STATUSES = frozenset({"placed", "confirmed", "preparing", "packed"})
REFUND_IN_FLIGHT = frozenset({"submitting", "submitted", "processing", "uncertain"})
MAX_LEDGER_ENTRIES = 50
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

    # ------------------------------------------------------------------ edit product
    @staticmethod
    def _stored_rupees(order: dict[str, Any], key: str) -> Decimal:
        value = order.get(key) or 0
        try:
            amount = Decimal(str(value))
        except (ArithmeticError, ValueError):
            amount = Decimal("NaN")
        if isinstance(value, bool) or not amount.is_finite():
            raise OrderChangeError(409, "This order's totals could not be read. Nothing was changed.", "totals_unreadable")
        return amount

    def _tax_is_inside_the_total(self, order: dict[str, Any]) -> bool:
        """False when GST was charged on top of the prices (very old orders): that total depends on the product."""
        before_tax = (
            self._stored_rupees(order, "subtotal") - self._stored_rupees(order, "discount")
            - self._stored_rupees(order, "walletAmount") + self._stored_rupees(order, "deliveryFee")
            + self._stored_rupees(order, "tryAtHomeFee")
        )
        return self._stored_rupees(order, "taxes") == 0 or before_tax == self._stored_rupees(order, "grandTotal")

    @staticmethod
    def _swapped_item(old: dict[str, Any], product: dict[str, Any], variant: dict[str, Any]) -> dict[str, Any]:
        """The new product with the OLD quantity and price.  Built afresh, so no GST rate, HSN or image of the old
        product can stay on the line."""
        item: dict[str, Any] = {
            "productId": product["id"], "productName": product["name"], "productSlug": product.get("slug"),
            "variantId": variant["id"], "sku": variant.get("sku"), "size": variant.get("size"),
            "colourName": variant.get("colourName"), "quantity": old["quantity"], "unitPrice": old.get("unitPrice"),
            "lineTotal": old.get("lineTotal"), "reservedVariantIds": [variant["id"]],
        }
        if "exchangeEligible" in old:
            item["exchangeEligible"] = product.get("exchangeAvailable") is True
        images = variant.get("images") or product.get("images") or []
        for key, value in (
            ("storeId", product.get("vendorId")), ("storeName", product.get("storeName")),
            ("storeSlug", product.get("storeSlug")), ("imageUrl", product.get("thumbnail") or (images[0] if images else None)),
        ):
            if value:
                item[key] = value
        return item

    @staticmethod
    def _reprice_line(state: dict[str, Any], order_id: str, line: int, item: dict[str, Any], product: dict[str, Any]) -> Any:
        """Replace the private pricing record of one line (it says whether the shop is GST-registered)."""
        pricing = state.setdefault("linePricing", {})
        rows = pricing.get(order_id) or []
        previous = next((row for row in rows if row.get("line") == line), None)
        kept = [row for row in rows if row.get("line") != line]
        snapshot = product.get("priceSnapshot")
        if snapshot:
            row = {"line": line, "productId": item["productId"], "variantId": item["variantId"], **snapshot}
            unit = item.get("unitPrice")
            listed = (Decimal(snapshot["customerPricePaise"]) / 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
            if isinstance(unit, int) and unit != listed:
                row.update(customerPricePaise=unit * 100, gstAddedPaise=None)
            kept.append(row)
        if kept:
            pricing[order_id] = sorted(kept, key=lambda row: row.get("line", 0))
        else:
            pricing.pop(order_id, None)
        return copy.deepcopy(previous)

    def edit_product(self, admin: dict[str, Any], order_id: str, payload: Any) -> dict[str, Any]:
        """Swap the product on one line.  Quantity, price, total, payment, tracking and status are never changed."""
        required = {"line", "currentVariantId", "productId", "variantId", "reason"}
        if (
            not isinstance(payload, dict) or set(payload) != required
            or isinstance(payload["line"], bool) or not isinstance(payload["line"], int)
            or any(not isinstance(payload[key], str) or not payload[key]
                   for key in ("currentVariantId", "productId", "variantId"))
        ):
            raise OrderChangeError(400, "Invalid product change.", "invalid_product_change")
        reason = _reason(payload["reason"])
        line = payload["line"]
        self.payments.refresh_shop_products()
        with self.payments.store.lock:
            state = self.payments.store.state
            order = self._changeable_order(state, order_id)
            items = order.get("items") or []
            if not 0 <= line < len(items) or not isinstance(items[line], dict):
                raise OrderChangeError(409, "That product line is no longer on the order. Refresh the page.", "line_changed")
            old = copy.deepcopy(items[line])
            if old.get("variantId") != payload["currentVariantId"]:
                raise OrderChangeError(409, "The order changed since you opened it. Refresh the page.", "line_changed")
            if payload["variantId"] == old.get("variantId"):
                raise OrderChangeError(400, "That product is already on the order.", "product_unchanged")
            cancellation = order.get("cancellationRequest")
            if isinstance(cancellation, dict) and cancellation.get("status") == "requested":
                raise OrderChangeError(
                    409, "The customer asked to cancel this order. Resolve that request first.", "cancellation_request_open"
                )
            if old.get("tryAtHome") or order.get("exchangeRequests"):
                raise OrderChangeError(
                    409, "The product of a Try at Home or exchange order cannot be changed here.", "product_locked"
                )
            quantity = old.get("quantity")
            if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
                raise OrderChangeError(409, "This order's quantity could not be read.", "invalid_quantity")
            product = self.payments.product_snapshot().get(payload["productId"])
            variant = next(
                (entry for entry in (product.get("variants") or [] if isinstance(product, dict) else [])
                 if entry.get("id") == payload["variantId"] and entry.get("active") is not False), None,
            )
            if variant is None or product.get("active") is not True or product.get("gstHidden") is True:
                raise OrderChangeError(409, "The new product is not available for sale.", "product_unavailable")
            if any(
                payload["variantId"] in self.payments._reserved_variant_ids(entry)
                for index, entry in enumerate(items) if index != line and isinstance(entry, dict)
            ):
                raise OrderChangeError(409, "That product is already on another line of this order.", "duplicate_product")
            if self._is_outside(order) and product.get("outsideNeemuchDeliveryAvailable") is not True:
                raise OrderChangeError(
                    409, "The new product is not marked for delivery outside Neemuch.", "outside_delivery_unavailable"
                )
            if not self._tax_is_inside_the_total(order):
                raise OrderChangeError(
                    409, "GST was added on top of this order's price, so its product cannot be changed here.",
                    "tax_added_to_total",
                )
            new = self._swapped_item(old, product, variant)
            now = _now()
            try:
                released_at = order.get("inventoryReleasedAt")
                try:
                    held = self.payments._release_inventory(state, order)
                except Exception as error:
                    if isinstance(getattr(error, "code", None), str):
                        raise OrderChangeError(
                            409, "The old product's stock could not be put back safely. Nothing was changed.",
                            "inventory_release_failed",
                        ) from None
                    raise
                items[line] = new
                order["items"] = items
                if held:
                    if not self.payments._try_decrement_inventory(state, items):
                        raise OrderChangeError(409, "The new product does not have enough stock.", "insufficient_stock")
                    order["inventoryCommitted"] = True
                    order.pop("inventoryReleasedAt", None)
                    if released_at is not None:
                        order["inventoryReleasedAt"] = released_at
                elif self.payments._inventory(state, variant) < quantity:
                    raise OrderChangeError(409, "The new product does not have enough stock.", "insufficient_stock")
                entry: dict[str, Any] = {
                    "type": "product_changed", "at": now, "by": admin["id"], "byName": admin.get("username"),
                    "reason": reason, "line": line, "itemFrom": old, "itemTo": copy.deepcopy(new),
                    "previousLinePricing": self._reprice_line(state, order_id, line, new, product),
                }
                # The checkout GST belongs to the old product.  Without it every screen rebuilds the GST from the
                # rates approved for the NEW product on the order date.
                for key in ("gstSnapshot", "taxes", "taxInvoiceSnapshotStatus"):
                    if key in order:
                        entry["previous" + key[0].upper() + key[1:]] = copy.deepcopy(order[key])
                order.pop("gstSnapshot", None)
                order["taxes"] = 0
                order["taxInvoiceSnapshotStatus"] = "unavailable"
                order["updatedAt"] = now
                order.setdefault("statusHistory", []).append({
                    "status": order["status"], "timestamp": now,
                    "note": f"Product changed by Vibe4You: {old.get('productName')} to {new['productName']}",
                })
                request = self._linked_request(state, order)
                if request is not None and request.get("variantId") == old.get("variantId"):
                    fields = ("productId", "productName", "productSlug", "variantId", "size", "colourName",
                              "storeId", "storeName", "storeSlug")
                    entry["deliveryRequestId"] = request["id"]
                    entry["deliveryRequestFrom"] = {key: request.get(key) for key in fields}
                    request.update({key: new.get(key) for key in fields})
                    request["updatedAt"] = now
                self._remember(state, order_id, entry)
                self.payments.store.save()
            except BaseException:
                self._discard_unsaved()
                raise
        audited = self._audit(admin["id"], "order_product_changed", order_id, {
            "line": line, "reason": reason, "quantity": quantity,
            "from": {key: old.get(key) for key in ("productId", "productName", "variantId", "storeName")},
            "to": {key: new.get(key) for key in ("productId", "productName", "variantId", "storeName")},
        })
        return {"orderId": order_id, "productName": new["productName"], "stockMoved": held, "auditRecorded": audited}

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
            if original.get(order_money.ADJUSTED_KEY) is True or order_money.has_ledger(original):
                raise OrderChangeError(
                    409, "The price of this order was changed after it was paid, so its payment cannot be moved to a "
                         "replacement order. Nothing was changed.", "price_changed_after_payment",
                )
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

    # ------------------------------------------------------------------ one Edit: product, price and address together
    EDIT_KEYS = frozenset({
        "reason", "product", "address", "withdrawCancellationRequest", "expectedTotalPaise", "balancePayment",
    })

    @staticmethod
    def _ist_today() -> Any:
        return datetime.now(timezone(timedelta(hours=5, minutes=30))).date()

    @staticmethod
    def _checked_reference(value: Any) -> str:
        reference = value.strip().upper() if isinstance(value, str) else ""
        if not re.fullmatch(r"[A-Z0-9-]{6,50}", reference):
            raise OrderChangeError(
                422, "Enter the 6-50 character bank, UPI or receipt reference (letters, numbers and -).",
                "invalid_external_reference",
            )
        return reference

    def _checked_date(self, value: Any, label: str) -> str:
        try:
            if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
                raise ValueError
            if date.fromisoformat(value) > self._ist_today():
                raise ValueError
        except ValueError:
            raise OrderChangeError(422, f"Enter a valid {label} that is not in the future.", "invalid_payment_date") from None
        return value

    @staticmethod
    def _not_before_order(order: dict[str, Any], value: str, label: str) -> None:
        """Money cannot arrive or leave before the order existed: that would file it under the wrong month."""
        try:
            created = datetime.fromisoformat(str(order.get("createdAt")).replace("Z", "+00:00"))
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            day = created.astimezone(timezone(timedelta(hours=5, minutes=30))).date()
        except ValueError:
            return
        if date.fromisoformat(value) < day:
            raise OrderChangeError(
                422, f"The {label} cannot be before the order was placed ({day.isoformat()}).", "invalid_payment_date"
            )

    @staticmethod
    def _money_is_open(order: dict[str, Any]) -> None:
        """No balance payment or return while the order is cancelled, refunded, or a refund has been sent."""
        refund = order.get("refundRequest")
        if (
            order.get("status") == "cancelled" or order.get("externalRefund")
            or order.get("paymentStatus") in {"refunded", "refund_pending", "partially_refunded"}
            or (isinstance(refund, dict) and (refund.get("status") in REFUND_IN_FLIGHT or refund.get("status") == "processed"))
        ):
            raise OrderChangeError(409, "This order is cancelled or refunded, or a refund is in progress.", "order_closed")
        for key in (order_money.BALANCE_KEY, order_money.RETURN_KEY):
            if len(order.get(key) or []) >= MAX_LEDGER_ENTRIES:
                raise OrderChangeError(409, "This order already has the most payment records allowed.", "too_many_payments")

    def _checked_receipt(self, payload: Any) -> dict[str, Any]:
        """A balance payment the administrator says arrived: method, whole rupees, date, reference, and that the credit was checked."""
        fields = {"method", "amount", "paymentDate", "reference", "bankCreditVerified"}
        if not isinstance(payload, dict) or set(payload) != fields:
            raise OrderChangeError(400, "Invalid payment record.", "invalid_external_payment")
        if payload["method"] not in order_money.BALANCE_METHODS:
            raise OrderChangeError(422, "Choose cash, UPI or bank transfer.", "invalid_external_payment")
        if payload["bankCreditVerified"] is not True:
            raise OrderChangeError(
                422, "Confirm that you checked the money really arrived before recording it.", "payment_verification_required"
            )
        amount = payload["amount"]
        if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
            raise OrderChangeError(422, "Enter the exact amount received in whole rupees.", "invalid_external_amount")
        return {
            "method": payload["method"], "amountPaise": amount * 100,
            "paymentDate": self._checked_date(payload["paymentDate"], "payment date"),
            "reference": self._checked_reference(payload["reference"]),
        }

    @staticmethod
    def _reference_taken(state: dict[str, Any], reference: str, order_id: str, entry_key: str, same: dict[str, Any]) -> str | None:
        """None when the reference is free, "same" when this exact record is already saved (a repeated click), else "taken"."""
        holder = state.get("externalPayments", {}).get(reference)
        orders = state["orders"]
        mine = orders.get(order_id) or {}
        # one transfer is one transaction: it cannot also be a return or a refund that was sent
        if any(
            isinstance(other, dict) and (
                any(isinstance(row, dict) and row.get("reference") == reference and row.get("method") != "cash"
                    for row in other.get(order_money.RETURN_KEY) or [])
                or (isinstance(other.get("externalRefund"), dict) and other["externalRefund"].get("method") != "cash"
                    and other["externalRefund"].get("reference") == reference)
            ) for other in orders.values()
        ):
            return "taken"
        if holder is not None or any(
            isinstance(other, dict) and any(
                isinstance(row, dict) and row.get("reference") == reference for row in other.get(order_money.BALANCE_KEY) or []
            ) for other in orders.values()
        ):
            if holder == order_id and any(
                isinstance(row, dict) and all(row.get(key) == value for key, value in same.items())
                for row in mine.get(entry_key) or []
            ):
                return "same"
            return "taken"
        return None

    @staticmethod
    def _current_price(product: dict[str, Any], variant: dict[str, Any]) -> tuple[int, Decimal]:
        """The customer price in the shop now, exactly as checkout reads it: the option's own price, else the product's."""
        raw = variant.get("price", product.get("price"))
        try:
            price = Decimal(str(raw))
        except Exception:
            price = Decimal("NaN")
        if isinstance(raw, bool) or not price.is_finite() or price <= 0:
            raise OrderChangeError(409, "The current price of that product could not be read. Nothing was changed.", "price_unavailable")
        return int(price.quantize(Decimal("1"), rounding=ROUND_HALF_UP)), price

    @staticmethod
    def _whole(value: Decimal) -> Any:
        return int(value) if value == value.to_integral_value() else float(value)

    def _edit_payload(self, payload: Any, *, saving: bool) -> dict[str, Any]:
        if not isinstance(payload, dict) or set(payload) - self.EDIT_KEYS:
            raise OrderChangeError(400, "Invalid order change.", "invalid_order_change")
        if saving:
            _reason(payload.get("reason"))
        withdraw = payload.get("withdrawCancellationRequest", False)
        if not isinstance(withdraw, bool):
            raise OrderChangeError(400, "Invalid order change.", "invalid_order_change")
        product = payload.get("product")
        if product is not None:
            ids = {"mode", "line", "currentVariantId"}
            wanted = ids | {"productId", "variantId"} if isinstance(product, dict) and product.get("mode") == "change" else ids
            if (
                not isinstance(product, dict) or set(product) != wanted or product["mode"] not in ("change", "reprice")
                or isinstance(product["line"], bool) or not isinstance(product["line"], int)
                or any(not isinstance(product[key], str) or not product[key] for key in wanted - {"mode", "line"})
            ):
                raise OrderChangeError(400, "Invalid product change.", "invalid_product_change")
        if payload.get("address") is None and product is None and not withdraw:
            raise OrderChangeError(400, "Nothing was changed. Choose a product, an address or both.", "nothing_to_change")
        expected = payload.get("expectedTotalPaise")
        if expected is not None and (isinstance(expected, bool) or not isinstance(expected, int) or expected <= 0):
            raise OrderChangeError(400, "Invalid order change.", "invalid_order_change")
        if saving and product is not None and expected is None:
            raise OrderChangeError(
                400, "Review the new total before saving: open the form again.", "total_review_required"
            )
        if payload.get("balancePayment") is not None and product is None:
            raise OrderChangeError(400, "A payment can be recorded here only with a price change.", "invalid_order_change")
        return payload

    def _plan(self, state: dict[str, Any], order_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Every check and every new figure of one Edit, without writing anything.  Preview and save both use this, so
        what the administrator approves is exactly what is saved.  Call while holding the store lock."""
        order = self._changeable_order(state, order_id)
        plan: dict[str, Any] = {"order": order, "orderId": order_id, "status": order["status"]}
        product_part = payload.get("product")
        address_part = payload.get("address")
        withdraw = payload.get("withdrawCancellationRequest", False)
        cancellation = order.get("cancellationRequest")
        open_request = isinstance(cancellation, dict) and cancellation.get("status") == "requested"

        if product_part is not None:
            if open_request:
                raise OrderChangeError(
                    409, "The customer asked to cancel this order. Resolve that request first.", "cancellation_request_open"
                )
            owed = order_money.to_return_paise(order)
            if owed > 0:
                raise OrderChangeError(
                    409, f"Rs {order_money.rupees(owed)} is still to be returned to the customer. Record that return before "
                         "changing the product or its price.", "return_pending",
                )
            items = order.get("items") or []
            line = product_part["line"]
            if not 0 <= line < len(items) or not isinstance(items[line], dict):
                raise OrderChangeError(409, "That product line is no longer on the order. Refresh the page.", "line_changed")
            old = copy.deepcopy(items[line])
            if old.get("variantId") != product_part["currentVariantId"]:
                raise OrderChangeError(409, "The order changed since you opened it. Refresh the page.", "line_changed")
            if old.get("tryAtHome") or order.get("exchangeRequests"):
                raise OrderChangeError(
                    409, "The product of a Try at Home or exchange order cannot be changed here.", "product_locked"
                )
            quantity = old.get("quantity")
            if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
                raise OrderChangeError(409, "This order's quantity could not be read.", "invalid_quantity")
            if not self._tax_is_inside_the_total(order):
                raise OrderChangeError(
                    409, "GST was added on top of this order's price, so its product cannot be changed here.",
                    "tax_added_to_total",
                )
            cod = order.get("paymentMethod") == "cod"
            if not cod and (order.get("paymentStatus") != "paid" or order_money.charged_paise(order) is None):
                raise OrderChangeError(
                    409, "The payment of this order is not confirmed, so its price cannot be changed here.", "payment_not_confirmed"
                )
            catalogue = self.payments.product_snapshot()
            if product_part["mode"] == "change":
                if product_part["variantId"] == old.get("variantId"):
                    raise OrderChangeError(400, "That product is already on the order.", "product_unchanged")
                product = catalogue.get(product_part["productId"])
                variant = next(
                    (entry for entry in (product.get("variants") or [] if isinstance(product, dict) else [])
                     if entry.get("id") == product_part["variantId"] and entry.get("active") is not False), None,
                )
                if variant is None or product.get("active") is not True or product.get("gstHidden") is True:
                    raise OrderChangeError(409, "The new product is not available for sale.", "product_unavailable")
                if any(
                    product_part["variantId"] in self.payments._reserved_variant_ids(entry)
                    for index, entry in enumerate(items) if index != line and isinstance(entry, dict)
                ):
                    raise OrderChangeError(409, "That product is already on another line of this order.", "duplicate_product")
                if self._is_outside(order) and product.get("outsideNeemuchDeliveryAvailable") is not True:
                    raise OrderChangeError(
                        409, "The new product is not marked for delivery outside Neemuch.", "outside_delivery_unavailable"
                    )
                new = self._swapped_item(old, product, variant)
            else:
                product = catalogue.get(old.get("productId"))
                variant = next(
                    (entry for entry in (product.get("variants") or [] if isinstance(product, dict) else [])
                     if entry.get("id") == old.get("variantId")), None,
                )
                if variant is None:
                    raise OrderChangeError(
                        409, "This product is no longer listed, so its current price cannot be read.", "product_unavailable"
                    )
                new = copy.deepcopy(old)
            unit, price = self._current_price(product, variant)
            line_total = int((price * quantity).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            new["unitPrice"], new["lineTotal"] = unit, line_total
            old_line = self._stored_rupees(old, "lineTotal") if old.get("lineTotal") is not None else (
                self._stored_rupees(old, "unitPrice") * quantity
            )
            delta = Decimal(line_total) - old_line
            if product_part["mode"] == "reprice" and delta == 0 and unit == old.get("unitPrice"):
                raise OrderChangeError(400, "The price on this order is already the current price.", "price_current")
            old_total = self._stored_rupees(order, "grandTotal")
            new_total = old_total + delta
            if new_total < 1:
                raise OrderChangeError(409, "The new total would be below Rs 1.", "invalid_total")
            advance = order.get("codAdvanceAmount") if cod else None
            if cod and isinstance(advance, (int, float)) and not isinstance(advance, bool) and new_total < Decimal(str(advance)):
                raise OrderChangeError(
                    409, "The new total is below the booking amount the customer already paid. Cancel and refund instead.",
                    "total_below_advance",
                )
            expected = payload.get("expectedTotalPaise")
            if expected is not None and expected != order_money.paise(new_total):
                raise OrderChangeError(
                    409, "The price changed since you reviewed it. Open the form again to see the new total.", "total_changed"
                )
            plan.update(
                line=line, old=old, new=new, product=product, variant=variant, mode=product_part["mode"], quantity=quantity,
                delta=delta, oldTotal=old_total, newTotal=new_total, cod=cod,
                oldSubtotal=self._stored_rupees(order, "subtotal"),
            )
            trial = {**order, "grandTotal": self._whole(new_total), order_money.ADJUSTED_KEY: True} if delta != 0 else order
            plan["after"] = order_money.summary(trial) if not cod else None
            if cod:
                due = order.get("codAmountDue")
                if "codAmountDue" in order or isinstance(advance, (int, float)):
                    plan["newCodDue"] = self._whole(new_total - Decimal(str(advance or 0)))
                    plan["oldCodDue"] = due
        else:
            plan["delta"] = Decimal(0)

        old_address = copy.deepcopy(order.get("address") or {})
        plan["oldAddress"] = old_address
        plan["address"] = None
        if address_part is not None:
            address = self._address(self._keep_map_pin(address_part, old_address), local=not self._is_outside(order))
            address = {"id": old_address.get("id") or "addr-outstation", **address}
            if address != old_address:
                plan["address"] = address
        if withdraw and not open_request:
            raise OrderChangeError(409, "There is no open cancellation request to withdraw.", "no_cancellation_request")
        plan["withdraw"] = bool(withdraw)
        if product_part is None and plan["address"] is None and not withdraw:
            raise OrderChangeError(400, "The address is unchanged.", "address_unchanged")

        pay = payload.get("balancePayment")
        plan["payment"] = None
        if pay is not None:
            after = plan.get("after")
            pending = after["pendingPaise"] if after else 0
            if pending <= 0:
                raise OrderChangeError(409, "There is no pending balance to record a payment for.", "no_pending_balance")
            plan["payment"] = self._checked_receipt(pay)
            self._not_before_order(order, plan["payment"]["paymentDate"], "payment date")
            if plan["payment"]["amountPaise"] > pending:
                raise OrderChangeError(
                    409, f"The payment is more than the pending Rs {order_money.rupees(pending)}.", "payment_exceeds_balance"
                )
            taken = self._reference_taken(state, plan["payment"]["reference"], order_id, order_money.BALANCE_KEY, {})
            if taken:
                raise OrderChangeError(409, "This transaction reference is already recorded.", "duplicate_external_payment")
        return plan

    def _money_view(self, plan: dict[str, Any]) -> dict[str, Any]:
        order = plan["order"]
        before = order_money.summary(order)
        paid_before = before["paidPaise"] if before else order_money.charged_paise(order)
        total_before = order_money.paise(plan.get("oldTotal", order.get("grandTotal")))
        total_after = order_money.paise(plan.get("newTotal", order.get("grandTotal")))
        after = plan.get("after")
        view: dict[str, Any] = {
            "oldTotalPaise": total_before, "newTotalPaise": total_after,
            "paidPaise": (after["paidPaise"] if after else paid_before),
            "differencePaise": (total_after - total_before) if total_before is not None and total_after is not None else 0,
            "pendingPaise": after["pendingPaise"] if after else 0,
            "toReturnPaise": after["toReturnPaise"] if after else 0,
            "kind": "cod" if order.get("paymentMethod") == "cod" else "paid",
            "discount": order.get("discount") or 0, "walletAmount": order.get("walletAmount") or 0,
            "deliveryFee": order.get("deliveryFee") or 0, "tryAtHomeFee": order.get("tryAtHomeFee") or 0,
        }
        if "newCodDue" in plan:
            view.update(oldCodDue=plan.get("oldCodDue"), newCodDue=plan["newCodDue"], codAdvance=order.get("codAdvanceAmount"))
        return view

    def preview(self, order_id: str, payload: Any) -> dict[str, Any]:
        """What an Edit would do, without doing it."""
        payload = self._edit_payload(payload, saving=False)
        if payload.get("product") is not None:
            self.payments.refresh_shop_products()
        with self.payments.store.lock:
            plan = self._plan(self.payments.store.state, order_id, {**payload, "expectedTotalPaise": None, "balancePayment": None})
            result: dict[str, Any] = {"orderId": order_id, "money": self._money_view(plan),
                                      "addressChanged": plan["address"] is not None, "withdraw": plan["withdraw"]}
            if "new" in plan:
                result["line"] = plan["line"]
                result["from"] = {key: plan["old"].get(key) for key in ("productName", "colourName", "size", "unitPrice", "lineTotal", "quantity")}
                result["to"] = {key: plan["new"].get(key) for key in ("productName", "colourName", "size", "unitPrice", "lineTotal", "quantity")}
                result["mode"] = plan["mode"]
                result["stockMoves"] = plan["mode"] == "change" and plan["order"].get("inventoryCommitted") is True
            return result

    def edit(self, admin: dict[str, Any], order_id: str, payload: Any) -> dict[str, Any]:
        """Change the product (or only its price) and / or the delivery address in ONE saved write: all of it or none."""
        payload = self._edit_payload(payload, saving=True)
        reason = _reason(payload["reason"])
        if payload.get("product") is not None:
            self.payments.refresh_shop_products()
        held = False
        with self.payments.store.lock:
            state = self.payments.store.state
            plan = self._plan(state, order_id, payload)
            order, now = plan["order"], _now()
            who = {"by": admin["id"], "byName": admin.get("username")}
            entries: list[dict[str, Any]] = []
            try:
                if "new" in plan:
                    items, line, old, new = order["items"], plan["line"], plan["old"], plan["new"]
                    if plan["mode"] == "change":
                        released_at = order.get("inventoryReleasedAt")
                        try:
                            held = self.payments._release_inventory(state, order)
                        except Exception as error:
                            if isinstance(getattr(error, "code", None), str):
                                raise OrderChangeError(
                                    409, "The old product's stock could not be put back safely. Nothing was changed.",
                                    "inventory_release_failed",
                                ) from None
                            raise
                        items[line] = new
                        order["items"] = items
                        if held:
                            if not self.payments._try_decrement_inventory(state, items):
                                raise OrderChangeError(409, "The new product does not have enough stock.", "insufficient_stock")
                            order["inventoryCommitted"] = True
                            order.pop("inventoryReleasedAt", None)
                            if released_at is not None:
                                order["inventoryReleasedAt"] = released_at
                        elif self.payments._inventory(state, plan["variant"]) < plan["quantity"]:
                            raise OrderChangeError(409, "The new product does not have enough stock.", "insufficient_stock")
                    else:
                        items[line] = new
                        order["items"] = items
                    entry: dict[str, Any] = {
                        "type": "product_changed" if plan["mode"] == "change" else "price_updated", "at": now, **who,
                        "reason": reason, "line": line, "itemFrom": old, "itemTo": copy.deepcopy(new),
                        "previousLinePricing": self._reprice_line(state, order_id, line, new, plan["product"]),
                        "previousSubtotal": order.get("subtotal"), "previousGrandTotal": order.get("grandTotal"),
                    }
                    for key in ("gstSnapshot", "taxes", "taxInvoiceSnapshotStatus", "codAmountDue"):
                        if key in order:
                            entry["previous" + key[0].upper() + key[1:]] = copy.deepcopy(order[key])
                    order.pop("gstSnapshot", None)
                    order["taxes"] = 0
                    order["taxInvoiceSnapshotStatus"] = "unavailable"
                    if plan["delta"] != 0:
                        order["subtotal"] = self._whole(plan["oldSubtotal"] + plan["delta"])
                        order["grandTotal"] = self._whole(plan["newTotal"])
                        order[order_money.ADJUSTED_KEY] = True
                        if "newCodDue" in plan:
                            order["codAmountDue"] = plan["newCodDue"]
                    entry["newSubtotal"], entry["newGrandTotal"] = order.get("subtotal"), order.get("grandTotal")
                    entries.append(entry)
                    history = order.setdefault("statusHistory", [])
                    if plan["mode"] == "change":
                        history.append({
                            "status": order["status"], "timestamp": now,
                            "note": f"Product changed by Vibe4You: {old.get('productName')} to {new['productName']}",
                        })
                    if plan["delta"] != 0:
                        history.append({
                            "status": order["status"], "timestamp": now,
                            "note": f"Order total updated by Vibe4You: Rs {order_money.rupees(order_money.paise(plan['oldTotal']))} "
                                    f"to Rs {order_money.rupees(order_money.paise(plan['newTotal']))}",
                        })
                    request = self._linked_request(state, order)
                    if request is not None and request.get("variantId") == old.get("variantId"):
                        fields = ("productId", "productName", "productSlug", "variantId", "size", "colourName",
                                  "storeId", "storeName", "storeSlug")
                        entry["deliveryRequestId"] = request["id"]
                        entry["deliveryRequestFrom"] = {key: request.get(key) for key in (*fields, "unitPrice", "productSubtotal", "quote")}
                        request.update({key: new.get(key) for key in fields})
                        request["unitPrice"] = new["unitPrice"]
                        request["productSubtotal"] = order.get("subtotal")
                        if isinstance(request.get("quote"), dict):
                            request["quote"] = {**request["quote"], "unitPrice": new["unitPrice"],
                                                "productSubtotal": order.get("subtotal"), "grandTotal": order.get("grandTotal")}
                        request["updatedAt"] = now
                if plan["address"] is not None or plan["withdraw"]:
                    address, old_address = plan["address"], plan["oldAddress"]
                    entry = {"type": "address_changed", "at": now, **who, "reason": reason,
                             "from": old_address, "to": copy.deepcopy(address if address is not None else old_address)}
                    if address is not None:
                        order["address"] = address
                        if (
                            gst_engine.normalize_state(old_address.get("state")) != gst_engine.normalize_state(address["state"])
                            and "gstSnapshot" in order
                        ):
                            entry["previousGstSnapshot"] = order.pop("gstSnapshot")
                        order.setdefault("statusHistory", []).append(
                            {"status": order["status"], "timestamp": now, "note": "Delivery address updated by Vibe4You"}
                        )
                    if plan["withdraw"]:
                        entry["withdrawnCancellationRequest"] = {**order.pop("cancellationRequest"), "status": "withdrawn"}
                        order.setdefault("statusHistory", []).append({
                            "status": order["status"], "timestamp": now,
                            "note": "Cancellation request closed by Vibe4You; the order continues",
                        })
                    request = self._linked_request(state, order)
                    if request is not None and address is not None:
                        entry["deliveryRequestId"] = request["id"]
                        entry["deliveryRequestFrom"] = copy.deepcopy(request.get("address"))
                        request["address"] = self._request_address(address)
                        request["updatedAt"] = now
                    entries.append(entry)
                if plan["payment"] is not None:
                    entries.append(self._write_balance_payment(state, order, order_id, plan["payment"], admin, now, "edit"))
                order["updatedAt"] = now
                for entry in entries:
                    self._remember(state, order_id, entry)
                self.payments.store.save()
            except BaseException:
                self._discard_unsaved()
                raise
            money = order_money.summary(order)
            after_pending = money["pendingPaise"] if money else 0
            after_return = money["toReturnPaise"] if money else 0
            total_now = order.get("grandTotal")
        audited = self._audit(admin["id"], "order_edited", order_id, {
            "reason": reason, "product": plan.get("mode"), "addressChanged": plan["address"] is not None,
            "cancellationRequestWithdrawn": plan["withdraw"], "total": total_now,
            "pendingPaise": after_pending, "toReturnPaise": after_return, "balancePayment": bool(plan["payment"]),
            **({"method": plan["payment"]["method"], "amountPaise": plan["payment"]["amountPaise"],
                "reference": plan["payment"]["reference"], "paymentDate": plan["payment"]["paymentDate"]} if plan["payment"] else {}),
        })
        return {
            "orderId": order_id, "stockMoved": held, "pendingPaise": after_pending, "toReturnPaise": after_return,
            "deliveryRequestUpdated": any(entry.get("deliveryRequestId") for entry in entries), "auditRecorded": audited,
            "productName": plan["new"]["productName"] if "new" in plan else None,
        }

    # ------------------------------------------------------------------ money that arrives or goes back later
    def _write_balance_payment(
        self, state: dict[str, Any], order: dict[str, Any], order_id: str, receipt: dict[str, Any], admin: dict[str, Any],
        now: str, source: str,
    ) -> dict[str, Any]:
        row = {"id": "bal_" + secrets.token_hex(8), **receipt, "verifiedAt": now, "verifiedBy": admin["id"], "source": source}
        order.setdefault(order_money.BALANCE_KEY, []).append(row)
        # the one place that says a reference was used: an original payment cannot reuse it later
        state.setdefault("externalPayments", {})[receipt["reference"]] = order_id
        after = order_money.summary(order)
        pending_note = f"; Rs {order_money.rupees(after['pendingPaise'])} still pending" if after and after["pendingPaise"] else ""
        order.setdefault("statusHistory", []).append({
            "status": order["status"], "timestamp": now,
            "note": f"Balance payment of Rs {order_money.rupees(receipt['amountPaise'])} received{pending_note}",
        })
        return {"type": "balance_payment", "at": now, "by": admin["id"], "byName": admin.get("username"),
                "payment": copy.deepcopy(row)}

    def record_balance_payment(self, admin: dict[str, Any], order_id: str, payload: Any) -> dict[str, Any]:
        """Record money that arrived for the pending balance.  The original payment record is not touched."""
        receipt = self._checked_receipt(payload)
        with self.payments.store.lock:
            state = self.payments.store.state
            order = state["orders"].get(order_id)
            if not isinstance(order, dict):
                raise OrderChangeError(404, "Order not found.", "order_not_found")
            if order.get("fulfillmentRequired") is False or order.get("isPaymentTestOrder") is True:
                raise OrderChangeError(409, "This payment validation order takes no balance payment.", "no_fulfillment_order")
            self._money_is_open(order)
            self._not_before_order(order, receipt["paymentDate"], "payment date")
            current = order_money.summary(order)
            if current is None:
                raise OrderChangeError(409, "This order has no pending balance.", "no_pending_balance")
            taken = self._reference_taken(state, receipt["reference"], order_id, order_money.BALANCE_KEY, {
                "reference": receipt["reference"], "method": receipt["method"], "amountPaise": receipt["amountPaise"],
                "paymentDate": receipt["paymentDate"],
            })
            if taken == "same":
                return {"orderId": order_id, "idempotent": True, "pendingPaise": current["pendingPaise"], "auditRecorded": True}
            if taken:
                raise OrderChangeError(409, "This transaction reference is already recorded.", "duplicate_external_payment")
            if current["pendingPaise"] <= 0:
                raise OrderChangeError(409, "This order has no pending balance.", "no_pending_balance")
            if receipt["amountPaise"] > current["pendingPaise"]:
                raise OrderChangeError(
                    409, f"The payment is more than the pending Rs {order_money.rupees(current['pendingPaise'])}.",
                    "payment_exceeds_balance",
                )
            now = _now()
            try:
                entry = self._write_balance_payment(state, order, order_id, receipt, admin, now, "pending_payment")
                order["updatedAt"] = now
                self._remember(state, order_id, entry)
                self.payments.store.save()
            except BaseException:
                self._discard_unsaved()
                raise
            pending = order_money.pending_paise(order)
        audited = self._audit(admin["id"], "order_balance_payment_recorded", order_id, {
            "method": receipt["method"], "amountPaise": receipt["amountPaise"], "paymentDate": receipt["paymentDate"],
            "reference": receipt["reference"], "pendingPaise": pending,
        })
        return {"orderId": order_id, "idempotent": False, "pendingPaise": pending, "auditRecorded": audited}

    def record_customer_return(self, admin: dict[str, Any], order_id: str, payload: Any) -> dict[str, Any]:
        """Record money the owner sent back to the customer by hand after the price went down.  Never sends anything."""
        fields = {"method", "amount", "returnDate", "reference", "moneySent"}
        if not isinstance(payload, dict) or set(payload) != fields:
            raise OrderChangeError(400, "Invalid return record.", "invalid_customer_return")
        if payload["method"] not in order_money.BALANCE_METHODS:
            raise OrderChangeError(422, "Choose cash, UPI or bank transfer.", "invalid_customer_return")
        if payload["moneySent"] is not True:
            raise OrderChangeError(422, "Send the money back before recording it.", "return_confirmation_required")
        amount = payload["amount"]
        if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
            raise OrderChangeError(422, "Enter the amount returned in whole rupees.", "invalid_external_amount")
        record = {
            "method": payload["method"], "amountPaise": amount * 100,
            "returnDate": self._checked_date(payload["returnDate"], "return date"),
            "reference": self._checked_reference(payload["reference"]),
        }
        with self.payments.store.lock:
            state = self.payments.store.state
            order = state["orders"].get(order_id)
            if not isinstance(order, dict):
                raise OrderChangeError(404, "Order not found.", "order_not_found")
            self._money_is_open(order)
            self._not_before_order(order, record["returnDate"], "return date")
            current = order_money.summary(order)
            if current is None:
                raise OrderChangeError(409, "Nothing is to be returned on this order.", "nothing_to_return")
            same = [
                row for row in order.get(order_money.RETURN_KEY) or []
                if isinstance(row, dict) and all(row.get(key) == value for key, value in record.items())
            ]
            if same:
                return {"orderId": order_id, "idempotent": True, "toReturnPaise": current["toReturnPaise"], "auditRecorded": True}
            if any(isinstance(row, dict) and row.get("reference") == record["reference"] for row in order.get(order_money.RETURN_KEY) or []):
                raise OrderChangeError(409, "This reference is already recorded for another return on this order.", "duplicate_external_reference")
            # A bank or UPI transaction ID names one transfer: it cannot also be a payment, a refund or another return.
            # Cash references are free-form receipt names.
            if record["method"] != "cash" and (
                record["reference"] in state.get("externalPayments", {})
                or any(
                    isinstance(other, dict) and (
                        any(isinstance(row, dict) and row.get("reference") == record["reference"] and row.get("method") != "cash"
                            for row in other.get(order_money.RETURN_KEY) or [])
                        or (isinstance(other.get("externalRefund"), dict) and other["externalRefund"].get("method") != "cash"
                            and other["externalRefund"].get("reference") == record["reference"])
                    ) for other in state["orders"].values()
                )
            ):
                raise OrderChangeError(409, "This transaction reference is already recorded.", "duplicate_external_reference")
            if current["returnablePaise"] <= 0:
                raise OrderChangeError(409, "Nothing is to be returned on this order.", "nothing_to_return")
            if record["amountPaise"] > current["returnablePaise"]:
                raise OrderChangeError(
                    409, f"The return is more than the Rs {order_money.rupees(current['returnablePaise'])} that can be returned.",
                    "return_exceeds_balance",
                )
            now = _now()
            try:
                row = {"id": "ret_" + secrets.token_hex(8), **record, "recordedAt": now, "recordedBy": admin["id"]}
                order.setdefault(order_money.RETURN_KEY, []).append(row)
                order["updatedAt"] = now
                order.setdefault("statusHistory", []).append({
                    "status": order["status"], "timestamp": now,
                    "note": f"Rs {order_money.rupees(record['amountPaise'])} returned to you by Vibe4You after the price change",
                })
                self._remember(state, order_id, {"type": "customer_return", "at": now, "by": admin["id"],
                                                 "byName": admin.get("username"), "return": copy.deepcopy(row)})
                self.payments.store.save()
            except BaseException:
                self._discard_unsaved()
                raise
            owed = order_money.to_return_paise(order)
        audited = self._audit(admin["id"], "order_customer_return_recorded", order_id, {
            "method": record["method"], "amountPaise": record["amountPaise"], "returnDate": record["returnDate"],
            "reference": record["reference"], "toReturnPaise": owed,
        })
        return {"orderId": order_id, "idempotent": False, "toReturnPaise": owed, "auditRecorded": audited}
