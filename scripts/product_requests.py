"""Customer requests for products that are not listed on the website (V4Y-REQUEST-20261205).

A request is a message to the shop owner, not an order: no price, stock, payment or inventory is touched.
Requests are kept under the ``productRequests`` key of the shared state store (the same locked, atomically written
file that already holds outside-Neemuch delivery requests), so the public and admin services see the same data and
the existing backups cover it. Older server code keeps the key untouched when it saves.
"""
from __future__ import annotations

import re
import secrets
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit

KEY = "productRequests"
STATUSES = ("requested", "sourcing", "available", "unavailable", "closed", "cancelled")
ADMIN_STATUSES = ("requested", "sourcing", "available", "unavailable", "closed")
# Requests still waiting for the shop: these count toward a customer's limit and can be cancelled by them.
OPEN_STATUSES = frozenset({"requested", "sourcing"})
MAX_OPEN_PER_CUSTOMER = 5
MAX_KEPT_PER_CUSTOMER = 30   # finished requests beyond this are dropped, oldest first
MAX_PER_DAY = 10             # new requests per customer in 24 hours, cancelled ones included
MAX_TOTAL = 1000             # keeps the shared state file small; the oldest finished requests make room
MAX_ALERTS_PER_HOUR = 12     # owner alerts share a channel with order and payment alerts
MAX_ALERTS_PER_CUSTOMER = 2  # in the same hour, so one customer cannot use up everybody's alerts
MAX_ALERTS_PER_DAY = 30      # in 24 hours: the alert service has a daily allowance that order alerts also need
MAX_QUANTITY = 20

# "budget" is no longer asked for. Pages opened before this change may still send it: it is accepted and dropped.
_CREATE_FIELDS = {"productName", "details", "quantity", "budget", "link", "name", "phone"}
_CUSTOMER_FIELDS = (
    "id", "productName", "details", "quantity", "link", "name", "phone",
    "status", "reply", "createdAt", "updatedAt",
)
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f​-‏ -‮⁦-⁩\ud800-\udfff]")


_alert_lock = threading.Lock()
_alerts: deque[tuple[float, str]] = deque()
# Accounts deleted since this process started. Changed and read under the state lock only.
_erased: set[str] = set()


class ProductRequestError(Exception):
    def __init__(self, status: int, message: str, code: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _invalid(message: str) -> ProductRequestError:
    return ProductRequestError(422, message, "invalid_product_request")


def _text(value: Any, label: str, minimum: int, maximum: int, *, lines: bool = False) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise _invalid(f"Check the {label}.")
    value = _CONTROL.sub("", value.replace("\r\n", "\n").replace("\r", "\n"))
    value = value.strip() if lines else " ".join(value.split())
    if len(value) < minimum:
        raise _invalid(f"Enter the {label}." if not value else f"The {label} is too short.")
    if len(value) > maximum:
        raise _invalid(f"The {label} can be at most {maximum} characters.")
    return value


def _phone(value: Any) -> str:
    digits = re.sub(r"[\s\-()]", "", value) if isinstance(value, str) else ""
    match = re.fullmatch(r"(?:\+91|91|0)?([6-9][0-9]{9})", digits)
    if not match:
        raise _invalid("Enter a 10-digit mobile number.")
    return match.group(1)


def _link(value: Any) -> str:
    link = _text(value, "link", 0, 500)
    if not link:
        return ""
    try:
        parts = urlsplit(link)
        host = parts.hostname
    except ValueError:
        host, parts = None, None
    if (parts is None or parts.scheme not in ("http", "https") or not host or " " in link or "\\" in link
            or parts.username or parts.password or not _public_host(host)):
        raise _invalid("The link must be a full web address starting with https://")
    return link


def _public_host(host: str) -> bool:
    """A shop's web address, not this computer or the local network: the owner opens these links."""
    # Plain letters and digits only: browsers rewrite look-alike dots, wide letters and %-codes into other names.
    if not re.fullmatch(r"[A-Za-z0-9._-]+", host):
        return False
    labels = host.rstrip(".").lower().split(".")
    if len(labels) < 2 or labels[-1] in ("local", "localhost", "internal", "lan", "home"):
        return False
    return labels[-1][:1].isalpha()  # refuses every numeric address form, which browsers read loosely


def take_alert(user_id: str, now: float | None = None) -> int | None:
    """Use one owner alert. None: do not send one. Otherwise how many more could be sent now, for all customers.

    A request without an alert is still saved and listed in admin.
    """
    now = time.monotonic() if now is None else now
    with _alert_lock:
        while _alerts and now - _alerts[0][0] >= 86400:
            _alerts.popleft()
        hour = [who for at, who in _alerts if now - at < 3600]
        if (len(_alerts) >= MAX_ALERTS_PER_DAY or len(hour) >= MAX_ALERTS_PER_HOUR
                or hour.count(user_id) >= MAX_ALERTS_PER_CUSTOMER):
            return None
        _alerts.append((now, user_id))
        return min(MAX_ALERTS_PER_DAY - len(_alerts), MAX_ALERTS_PER_HOUR - len(hour) - 1)


def _whole(value: Any, label: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise _invalid(f"The {label} must be a whole number from {minimum} to {maximum}.")
    return value


def _rows(state: dict[str, Any]) -> dict[str, Any]:
    rows = state.get(KEY)
    if not isinstance(rows, dict):
        rows = state[KEY] = {}
    return rows


def _view(request: dict[str, Any], *, admin: bool = False) -> dict[str, Any]:
    result = {key: request[key] for key in _CUSTOMER_FIELDS if key in request}
    if admin:
        for key in ("userId", "updatedBy"):
            if key in request:
                result[key] = request[key]
    return result


def _newest(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(rows, key=lambda item: (item.get("createdAt", ""), item.get("id", "")), reverse=True)


def _owned(rows: dict[str, Any], user_id: str) -> list[dict[str, Any]]:
    return [row for row in rows.values() if isinstance(row, dict) and row.get("userId") == user_id]


def create(store: Any, user_id: str, payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict) or set(payload) - _CREATE_FIELDS:
        raise ProductRequestError(400, "Invalid product request.", "invalid_product_request")
    clean = {
        "productName": _text(payload.get("productName"), "product name", 3, 120),
        "details": _text(payload.get("details"), "details", 0, 1000, lines=True),
        "quantity": _whole(payload.get("quantity", 1), "quantity", 1, MAX_QUANTITY),
        "link": _link(payload.get("link")),
        "name": _text(payload.get("name"), "name", 2, 80),
        "phone": _phone(payload.get("phone")),
    }
    with store.lock:
        # The sign-in was checked before the body arrived. Account deletion erases under this same lock, so a send
        # that finishes afterwards is refused here, without a database call while the shared lock is held.
        if user_id in _erased:
            raise ProductRequestError(401, "Authentication required.", "authentication_required")
        rows = _rows(store.state)
        mine = _owned(rows, user_id)
        waiting = [row for row in mine if row.get("status") in OPEN_STATUSES]
        for row in waiting:  # a double tap or a retried send must not create a second request
            if all(row.get(key) == value for key, value in clean.items()):
                return {"idempotent": True, "request": _view(row)}
        if len(waiting) >= MAX_OPEN_PER_CUSTOMER:
            raise ProductRequestError(
                409,
                f"You already have {MAX_OPEN_PER_CUSTOMER} requests waiting. Please wait for a reply or cancel one.",
                "product_request_limit",
            )
        day_ago = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        if sum(str(row.get("createdAt", "")) > day_ago for row in mine) >= MAX_PER_DAY:
            raise ProductRequestError(
                429, "You have sent several requests today. Please try again tomorrow or contact us on WhatsApp.",
                "product_request_daily_limit",
            )
        finished = _newest([row for row in mine if row.get("status") not in OPEN_STATUSES])
        for old in finished[max(0, MAX_KEPT_PER_CUSTOMER - len(waiting) - 1):]:
            rows.pop(old.get("id"), None)
        if len(rows) >= MAX_TOTAL:  # make room: drop whatever was finished longest ago, anybody's
            done = sorted(
                (str(row.get("updatedAt", "")), key) for key, row in rows.items()
                if isinstance(row, dict) and row.get("status") not in OPEN_STATUSES
            )
            for _updated, key in done[:len(rows) - MAX_TOTAL + 1]:
                del rows[key]
        if len(rows) >= MAX_TOTAL:
            raise ProductRequestError(
                503, "Product requests cannot be accepted right now. Please contact us on WhatsApp.",
                "product_requests_full",
            )
        now = _now()
        request_id = "prodreq_" + secrets.token_hex(12)
        request = {"id": request_id, "userId": user_id[:128], **clean,
                   "status": "requested", "reply": "", "createdAt": now, "updatedAt": now}
        rows[request_id] = request
        store.save()
        return {"idempotent": False, "request": _view(request)}


def list_for_customer(store: Any, user_id: str) -> list[dict[str, Any]]:
    with store.lock:
        return [_view(row) for row in _newest(_owned(_rows(store.state), user_id))]


def cancel(store: Any, user_id: str, request_id: str) -> dict[str, Any]:
    with store.lock:
        request = _rows(store.state).get(request_id)
        if not isinstance(request, dict) or request.get("userId") != user_id:
            raise ProductRequestError(404, "Product request not found.", "product_request_not_found")
        if request.get("status") not in OPEN_STATUSES:
            raise ProductRequestError(409, "This request can no longer be cancelled.", "product_request_not_cancellable")
        request.update({"status": "cancelled", "updatedAt": _now()})
        store.save()
        return _view(request)


def admin_list(store: Any) -> list[dict[str, Any]]:
    with store.lock:
        return [_view(row, admin=True) for row in _newest([r for r in _rows(store.state).values() if isinstance(r, dict)])]


def admin_update(store: Any, request_id: str, payload: Any, admin_name: str) -> dict[str, Any]:
    """Set the status and the message the customer sees. ``previousUpdatedAt`` stops one screen overwriting another."""
    if not isinstance(payload, dict) or set(payload) != {"status", "reply", "previousUpdatedAt"}:
        raise ProductRequestError(400, "Invalid product request update.", "invalid_product_request")
    status = payload.get("status")
    if status not in ADMIN_STATUSES:
        raise _invalid("Choose a status.")
    reply = _text(payload.get("reply"), "reply", 0, 500, lines=True)
    with store.lock:
        request = _rows(store.state).get(request_id)
        if not isinstance(request, dict):
            raise ProductRequestError(404, "Product request not found.", "product_request_not_found")
        if request.get("status") == "cancelled":
            raise ProductRequestError(409, "The customer cancelled this request.", "product_request_cancelled")
        if request.get("updatedAt") != payload.get("previousUpdatedAt"):
            raise ProductRequestError(409, "This request changed. Reload and try again.", "product_request_stale")
        request.update({"status": status, "reply": reply, "updatedAt": _now(), "updatedBy": str(admin_name)[:80]})
        store.save()
        return _view(request, admin=True)


def erase_customer(store: Any, user_id: str) -> int:
    """Account deletion: remove every request (they hold the customer's name and mobile number)."""
    with store.lock:
        _erased.add(user_id)
        rows = _rows(store.state)
        mine = [request_id for request_id, row in rows.items() if isinstance(row, dict) and row.get("userId") == user_id]
        for request_id in mine:
            del rows[request_id]
        if mine:
            store.save()
        return len(mine)
