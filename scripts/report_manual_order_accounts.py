#!/usr/bin/env python3
"""Standalone read-only manual-order report (Python 3 standard library only).

--export accepts a JSON export, a backup directory containing styledash.db and
orders.json, or a copied SQLite database with --orders-export orders.json.
A JSON export contains orders (list or mapping), users (list), and optionally
customer_auth_identities (list of user_id/provider/verified_phone records).
Missing OTP evidence never counts as verified. No --apply option exists.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3


def normalize_phone(value):
    """Single canonical formatter, also used by the application."""
    if not isinstance(value, str):
        raise ValueError("Enter a valid phone number.")
    condensed = re.sub(r"[\s\-()]", "", value.strip())
    if condensed.startswith("+"):
        if not re.fullmatch(r"\+[1-9][0-9]{7,14}", condensed):
            raise ValueError("Enter a valid phone number.")
        return condensed
    if condensed.startswith("0"):
        condensed = condensed[1:]
    if len(condensed) == 12 and condensed.startswith("91"):
        condensed = condensed[2:]
    if not re.fullmatch(r"[0-9]{10}", condensed):
        raise ValueError("Enter a valid phone number.")
    return "+91" + condensed


def phone_identity_has_otp(identity):
    """The live admin-pending subject is a reservation, never an OTP proof."""
    if identity.get("provider") != "phone":
        return False
    if "provider_subject" in identity:
        subject = identity["provider_subject"]
        return isinstance(subject, str) and bool(subject.strip()) and not subject.strip().casefold().startswith("admin-pending:")
    return identity.get("phone_otp_verified") is True


def records(value, label):
    if isinstance(value, dict):
        value = list(value.values())
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise ValueError(label + " must be a list or mapping of records")
    return value


def load_export(export_path, orders_path=None):
    export_path = Path(export_path).resolve(strict=True)
    if export_path.is_dir():
        orders_path = orders_path or export_path / "orders.json"
        export_path = (export_path / "styledash.db").resolve(strict=True)
    # Inspect only enough bytes to distinguish SQLite from JSON.
    with export_path.open("rb") as handle:
        is_database = handle.read(16) == b"SQLite format 3\x00"
    if is_database:
        orders_path = Path(orders_path) if orders_path else export_path.with_name("orders.json")
        state = json.loads(orders_path.read_text(encoding="utf-8-sig"))
        orders = records(state.get("orders") if isinstance(state, dict) else state, "orders")
        for suffix in ("-wal", "-journal"):
            sidecar = Path(str(export_path) + suffix)
            if sidecar.exists() and sidecar.stat().st_size:
                raise ValueError("SQLite snapshot has recovery data; supply a consistent online backup or a JSON export")
        # Immutable is safe only for a consistent offline snapshot. It also
        # prevents SQLite from creating WAL/SHM sidecars in the export folder.
        uri = export_path.resolve().as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            users = [dict(row) for row in db.execute("SELECT id,phone,role,is_active FROM users")]
            has_otp = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='customer_auth_identities'").fetchone() is not None
            identities = [dict(row) for row in db.execute("SELECT user_id,provider,provider_subject,verified_phone FROM customer_auth_identities")] if has_otp else None
        return orders, users, identities
    payload = json.loads(export_path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict) or "orders" not in payload or "users" not in payload:
        raise ValueError("JSON must contain orders and users; include customer_auth_identities for OTP evidence")
    identities = payload.get("customer_auth_identities")
    return records(payload["orders"], "orders"), records(payload["users"], "users"), (
        records(identities, "customer_auth_identities") if identities is not None else None)


def build_report(orders, users, identities):
    phone_users = {}
    verified = set()
    for identity in identities or []:
        if not phone_identity_has_otp(identity):
            continue
        try:
            verified.add((identity.get("user_id"), normalize_phone(identity.get("verified_phone"))))
        except ValueError:
            pass
    for user in users:
        if not isinstance(user.get("id"), str) or not user["id"]:
            raise ValueError("Every user must have a nonempty id")
        try:
            phone = normalize_phone(user.get("phone"))
        except ValueError:
            continue
        phone_users.setdefault(phone, []).append({
            "id": user["id"], "phone": phone,
            "active": user.get("is_active", True) in (True, 1),
            "customer": user.get("role", "customer") == "customer",
            "phoneVerified": (user["id"], phone) in verified,
        })
    rows = []
    seen = set()
    for order in orders:
        if order.get("orderSource") != "manual":
            continue
        order_id = order.get("id")
        if not isinstance(order_id, str) or not order_id or order_id in seen:
            raise ValueError("Every manual order needs a unique nonempty id")
        seen.add(order_id)
        address = order.get("address") if isinstance(order.get("address"), dict) else {}
        raw_phone = order.get("customerPhoneNormalized") or address.get("phone")
        try:
            phone = normalize_phone(raw_phone)
        except ValueError:
            phone = None
        matches = sorted(phone_users.get(phone, []), key=lambda row: row["id"])
        eligible = [match for match in matches if match["active"] and match["customer"]]
        row = {"orderId": order_id, "phone": phone or raw_phone, "userId": order.get("userId"),
               "accounts": matches, "verificationDataPresent": identities is not None,
               "claimBlocked": bool(order.get("manualClaimBlocked")), "action": "SKIP", "reason": ""}
        if not str(order.get("userId", "")).startswith("manual_"):
            row["reason"] = "already linked or not guest-owned"
        elif row["claimBlocked"]:
            row["reason"] = "admin unlinked; admin must relink"
        elif phone is None:
            row["reason"] = "invalid or missing phone"
        elif len(eligible) > 1:
            row["reason"] = "multiple matching customer accounts; admin must select"
        elif matches and not eligible:
            row["reason"] = "matching accounts are inactive or not customers"
        elif not eligible:
            row.update(action="LATER_OTP", reason="no account; awaiting account and verified OTP")
        elif eligible[0]["phoneVerified"]:
            row.update(action="LINK", reason="unique active customer with matching OTP-verified phone")
        else:
            row.update(action="LATER_OTP", reason=("account phone not OTP verified" if identities is not None else "OTP verification data missing; no automatic link"))
        rows.append(row)
    return sorted(rows, key=lambda row: row["orderId"])


def summarize(rows):
    return {"manualOrders": len(rows), "wouldLink": sum(row["action"] == "LINK" for row in rows),
            "skipped": sum(row["action"] != "LINK" for row in rows),
            "laterOtpClaim": sum(row["action"] == "LATER_OTP" for row in rows)}


def report_digest(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", required=True, type=Path)
    parser.add_argument("--orders-export", type=Path, help="orders.json accompanying a copied SQLite database")
    parser.add_argument("--dry-run", action="store_true", help="Always read-only, whether or not this flag is supplied")
    parser.add_argument("--json", action="store_true", help="Print one JSON object containing rows, summary and digest")
    args = parser.parse_args()
    try:
        rows = build_report(*load_export(args.export, args.orders_export))
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(2, "Report unavailable: " + str(error) + "\n")
    summary = summarize(rows)
    digest = report_digest(rows)
    if args.json:
        print(json.dumps({"orders": rows, "summary": summary, "reportSha256": digest}, indent=2, sort_keys=True))
        return
    print("READ-ONLY DRY RUN - no changes, no notifications")
    print("ORDER ID | PHONE | MATCHING ACCOUNT (OTP) | ACTION | REASON")
    for row in rows:
        accounts = ", ".join(match["id"] + " (" + (
            "verified" if match["phoneVerified"] else "not verified" if row["verificationDataPresent"] else "unknown") + ")" for match in row["accounts"]) or "no account"
        print(" | ".join(str(value) for value in (row["orderId"], row["phone"], accounts, row["action"], row["reason"])))
    print("Manual orders: {manualOrders}; would link: {wouldLink}; skipped: {skipped}; left for later OTP claim: {laterOtpClaim}".format(**summary))
    print("Skipped includes orders left for a later OTP claim.")
    print("Report SHA256: " + digest)


if __name__ == "__main__":
    main()
