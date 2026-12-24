"""Manual-order ownership only. Never finalizes payments or sends notifications."""
from __future__ import annotations

import copy
import json
import logging
import os
import re
import secrets
from typing import Any

try:
    from report_manual_order_accounts import phone_identity_has_otp
except ModuleNotFoundError:
    from scripts.report_manual_order_accounts import phone_identity_has_otp

try:
    from styledash_security import SecurityError, normalize_phone, iso, utc_now
except ModuleNotFoundError:
    from scripts.styledash_security import SecurityError, normalize_phone, iso, utc_now


def matching_accounts(db: Any, phone: str) -> list[dict[str, Any]]:
    """Include legacy account formatting, but never infer OTP from a profile."""
    matches = []
    def normalized(value):
        try:
            return normalize_phone(value)
        except SecurityError:
            return None
    # Legacy phones may contain separators or a leading zero. Filter in SQL;
    # never materialize every account for a profile hydration.
    db.create_function("manual_normalize_phone", 1, normalized, deterministic=True)
    for row in db.execute("SELECT id,name,phone,is_active,role FROM users "
                          "WHERE is_active=1 AND role='customer' AND manual_normalize_phone(phone)=?", (phone,)):
        if not row["is_active"] or row["role"] != "customer":
            continue
        try:
            if normalize_phone(row["phone"]) != phone:
                continue
        except SecurityError:
            continue
        verified = False
        for identity in db.execute(
            "SELECT verified_phone,provider_subject FROM customer_auth_identities "
            "WHERE user_id=? AND provider='phone' AND verified_phone IS NOT NULL", (row["id"],),
        ):
            try:
                verified = verified or (normalize_phone(identity[0]) == phone and phone_identity_has_otp({
                    "provider": "phone", "provider_subject": identity["provider_subject"]}))
            except SecurityError:
                continue
        matches.append({"id": row["id"], "name": row["name"], "phone": phone,
                        "phoneVerified": verified})
    return matches


def order_phone(order: dict[str, Any]) -> str:
    return normalize_phone(order.get("customerPhoneNormalized") or (order.get("address") or {}).get("phone"))


def change_owner(store: Any, connect: Any, order_id: str, customer_id: str | None,
                 *, admin_id: str | None = None, automatic: bool = False) -> dict[str, Any]:
    """Recheck eligibility under the shared order lock; audit before publishing.

    Audit starts as pending and is marked successful only after atomic order
    persistence. A crash can leave a pending record, never an unaudited change.
    """
    with store.lock:
        order = store.state["orders"].get(order_id)
        if not order or order.get("orderSource") != "manual":
            raise SecurityError(404, "Manual order not found.", "order_not_found")
        if automatic and os.path.exists(store.path.parent / "manual_claim_disabled"):
            return dict(order)
        before = copy.deepcopy(order)
        old_id = order.get("userId", "")
        phone = order_phone(order)
        with connect() as db:
            if customer_id:
                candidates = matching_accounts(db, phone)
                target = next((row for row in candidates if row["id"] == customer_id), None)
                if target is None:
                    raise SecurityError(409, "Customer phone does not match.", "customer_mismatch")
                if automatic and (len(candidates) != 1 or not target["phoneVerified"] or
                                  not old_id.startswith("manual_") or order.get("manualClaimBlocked") or
                                  order.get("customerPhoneNormalized") != phone):
                    return dict(order)
                if old_id == customer_id:
                    return dict(order)
                if not old_id.startswith("manual_"):
                    raise SecurityError(409, "Unlink the current customer first.", "order_already_linked")
            elif old_id.startswith("manual_"):
                return dict(order)
            new_id = customer_id or "manual_" + secrets.token_hex(12)
            action = "manual_order_claimed" if automatic else (
                "manual_order_linked" if customer_id else "manual_order_unlinked")
            metadata = {"previousUserId": old_id, "userId": new_id,
                        "customerPhoneNormalized": phone, "source": "otp" if automatic else "admin"}
            db.execute("""CREATE TABLE IF NOT EXISTS manual_order_link_audit(
                id INTEGER PRIMARY KEY AUTOINCREMENT, admin_user_id TEXT,
                action TEXT NOT NULL, target_type TEXT NOT NULL, target_id TEXT NOT NULL,
                result TEXT NOT NULL, metadata_json TEXT NOT NULL, created_at TEXT NOT NULL)""")
            audit_id = db.execute(
                "INSERT INTO manual_order_link_audit(admin_user_id,action,target_type,target_id,result,metadata_json,created_at) "
                "VALUES(?,?,'order',?,'pending',?,?)",
                (admin_id, action, order_id, json.dumps(metadata), iso(utc_now())),
            ).lastrowid
            db.commit()
            db.execute("BEGIN IMMEDIATE")
            if customer_id:
                current = matching_accounts(db, phone)
                target = next((row for row in current if row["id"] == customer_id), None)
                if target is None or (automatic and (len(current) != 1 or not target["phoneVerified"])):
                    db.execute("UPDATE manual_order_link_audit SET result='failed' WHERE id=?", (audit_id,))
                    db.commit()
                    raise SecurityError(409, "Customer phone changed; try again.", "customer_mismatch")
            order.update(userId=new_id, customerPhoneNormalized=phone)
            order["manualClaimBlocked"] = customer_id is None
            try:
                store.save()
            except Exception:
                store.state["orders"][order_id] = before
                # save() can complete os.replace before a later chmod fails.
                # Keep the durable pending record for reconciliation.
                db.rollback()
                raise
            db.execute("UPDATE manual_order_link_audit SET result='success' WHERE id=?", (audit_id,))
        return dict(order)


def _claim_failed(order_id: str, error: Exception) -> None:
    # Do not log exception messages: database and validation errors may contain PII.
    safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", str(order_id))[:80]
    logging.getLogger(__name__).warning("%s %s", safe_id, type(error).__name__)


def claim_orders(store: Any, security: Any, user_id: str, *, profile_phone: Any = None) -> None:
    """Best-effort automatic ownership; a failure must never break auth/profile."""
    order_id = "-"
    try:
        if os.path.exists(store.path.parent / "manual_claim_disabled"):
            return
        phone = normalize_phone(profile_phone) if profile_phone else None
        # The shared lock reloads other processes' atomic saves before this
        # in-memory check. No users query is made when there is no work.
        with store.lock:
            pending = [order for order in store.state["orders"].values()
                       if order.get("orderSource") == "manual"
                       and str(order.get("userId", "")).startswith("manual_")
                       and not order.get("manualClaimBlocked")
                       and order.get("customerPhoneNormalized")
                       and (phone is None or order.get("customerPhoneNormalized") == phone)]
            if not pending:
                return
            order_id = pending[0]["id"]
        with security.connect() as db:
            if phone is None:
                user = db.execute("SELECT phone FROM users WHERE id=?", (user_id,)).fetchone()
                if not user or not user["phone"]:
                    return
                phone = normalize_phone(user["phone"])
            ids = [order["id"] for order in pending if order.get("customerPhoneNormalized") == phone]
            if not ids:
                return
            candidates = matching_accounts(db, phone)
            if len(candidates) != 1 or candidates[0]["id"] != user_id or not candidates[0]["phoneVerified"]:
                return
        for order_id in ids:
            try:
                if os.path.exists(store.path.parent / "manual_claim_disabled"):
                    return
                change_owner(store, security.connect, order_id, user_id, automatic=True)
            except Exception as error:
                _claim_failed(order_id, error)
    except Exception as error:
        _claim_failed(order_id, error)


def create_admin_manual_order(application, admin_id: str, payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise SecurityError(400, "Manual order must be an object.", "invalid_manual_order")
    original_payload = payload
    payload = normalize_manual_payload(payload)
    phone = payload["address"]["phone"]
    with application.identity.connect() as db:
        candidates = matching_accounts(db, phone)
    customer_id = payload.get("customerId")
    if customer_id is not None:
        if not isinstance(customer_id, str) or not any(row["id"] == customer_id for row in candidates):
            raise SecurityError(409, "Customer account phone does not match the order phone.", "customer_mismatch")
    elif len(candidates) == 1 and candidates[0]["phoneVerified"]:
        customer_id = candidates[0]["id"]
    try:
        result = application.payments.create_manual_order(
            {key: value for key, value in original_payload.items() if key != "customerId"}
        )
    except application._public_api_error as exc:
        raise SecurityError(exc.status, exc.message, exc.code) from None
    if not result["idempotent"]:
        application.identity.record_action(admin_id, "manual_order_created", "order", result["order"]["id"], "success", {
            "channel": payload["source"], "grandTotal": result["order"]["grandTotal"],
            "registeredCustomer": bool(customer_id), "deliveryMethod": payload["deliveryMethod"],
        })
    if customer_id:
        linked = change_owner(application.payments.store, application.identity.connect,
                              result["order"]["id"], customer_id, admin_id=admin_id,
                              automatic=payload.get("customerId") is None)
        result["order"] = application.payments._public_order(linked)
    return result



def normalize_manual_payload(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict) or not isinstance(payload.get("address"), dict):
        raise SecurityError(400, "Enter a valid address.", "invalid_manual_order")
    return {**payload, "address": {**payload["address"],
            "phone": normalize_phone(payload["address"].get("phone"))}}


def manual_order_metadata(payload: dict[str, Any]) -> dict[str, str]:
    return {"customerPhoneNormalized": payload["address"]["phone"]}


def manual_retry_matches(existing: Any, fingerprint: str) -> bool:
    return isinstance(existing, dict) and existing.get("orderSource") == "manual" and existing.get("manualOrderInputHash") == fingerprint


def manual_order_matches(store: Any, connect: Any, order_id: str) -> dict[str, Any]:
    with store.lock:
        order = store.state["orders"].get(order_id)
        if not order or order.get("orderSource") != "manual":
            raise SecurityError(404, "Manual order not found.", "order_not_found")
        phone, current_id = order_phone(order), order.get("userId")
    with connect() as db:
        return {"phone": phone, "userId": current_id, "accounts": matching_accounts(db, phone)}


def link_order_request(store: Any, connect: Any, admin_id: str, order_id: str, payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict) or set(payload) != {"customerId"} or (
        payload["customerId"] is not None and
        (not isinstance(payload["customerId"], str) or not payload["customerId"])):
        raise SecurityError(400, "Choose a customer account or unlink.", "invalid_customer_link")
    return change_owner(store, connect, order_id, payload["customerId"], admin_id=admin_id)


def profile_with_manual_claims(store: Any, security: Any, user_id: str) -> dict[str, Any]:
    profile = security.profile(user_id)
    try:
        claim_orders(store, security, user_id, profile_phone=profile.get("phone"))
    except Exception as error:
        _claim_failed("-", error)
    return profile


def hide_link_metadata(display_order: dict[str, Any]) -> None:
    if display_order.get("orderSource") == "manual":
        display_order["paymentDisplayLabel"] = (
            "COD" if display_order.get("paymentMethod") == "cod" else
            "Paid outside website" if display_order.get("paymentStatus") == "paid" else "Payment outside website")
    for key in ("manualOrderInputHash", "customerPhoneNormalized", "manualClaimBlocked"):
        display_order.pop(key, None)


def merge_link_audit(db: Any, original_rows: Any, limit: int) -> list[dict[str, Any]]:
    limit = max(1, min(limit, 500))
    links = []
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='manual_order_link_audit'").fetchone():
        links = db.execute("SELECT * FROM manual_order_link_audit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    combined = [dict(row) for row in [*original_rows, *links]]
    return sorted(combined, key=lambda row: row["created_at"], reverse=True)[:limit]
