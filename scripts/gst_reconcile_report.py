#!/usr/bin/env python3
"""Read-only GST reconciliation of historical orders.

Answers, order by order, "what GST does the single GST source say this order
included, and where did that figure come from?" and flags every disagreement
with what is stored.  It NEVER changes an order, payment, invoice, product,
price or classification:

* orders.json is read, never written (no lock is taken, no state is saved);
* the classification registry and the invoice ledger are opened SQLite
  ``mode=ro``;
* the report is written to a NEW file outside the data directory, and an
  existing file is never overwritten.

Usage:
    python3 gst_reconcile_report.py --data-dir /var/lib/vibe4you-production/runtime \
        --out /tmp/gst-reconciliation.csv [--month 2026-11]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

try:
    import gst_engine
    from order_profit import _paise, _rupees, customer_gst
except ModuleNotFoundError:  # repository layout
    from scripts import gst_engine
    from scripts.order_profit import _paise, _rupees, customer_gst

COLUMNS = (
    "order_id", "order_date_ist", "status", "customer_total_inr", "gst_status", "gst_inr", "gst_source",
    "reasons", "stored_taxes_field_inr", "issued_invoice_gst_inr", "flags",
)


def reconcile(data_dir: Path, month: str | None = None) -> list[dict]:
    orders_path = data_dir / "orders.json"
    state = json.loads(orders_path.read_text(encoding="utf-8"))
    orders = state.get("orders", {}) if isinstance(state, dict) else {}
    registry = data_dir / "vibe4you-tax-classifications.sqlite3"
    invoices = data_dir / "gst-invoice-ledger.sqlite3"
    policy = data_dir / "vibe4you-receipt-service-tax-policy.json"
    book = gst_engine.ClassificationBook(registry)
    rows = []
    for order_id, order in sorted(orders.items()):
        if not isinstance(order, dict):
            continue
        date_text = gst_engine.order_date_ist(order.get("createdAt")) or ""
        if month and not date_text.startswith(month):
            continue
        total = _paise(order.get("grandTotal"), "total")
        found = customer_gst(order, order_id=str(order_id), total=total, invoice_path=invoices,
                             registry_path=registry, service_policy_path=policy, book=book)
        stored = _paise(order.get("taxes"), "taxes")
        issued_gst, issued_source = (None, None)
        if found["source"] == "issued_tax_invoice":
            issued_gst = found["gst"]
        flags = []
        if found["gst"] is None:
            flags.append("GST_VERIFICATION_REQUIRED")
        if found["gst"] is not None and stored is not None and stored != found["gst"]:
            flags.append("STORED_TAXES_FIELD_DIFFERS")
        if found["gst"] is not None and stored == 0 and found["gst"] > 0:
            flags.append("STORED_ZERO_BUT_GST_VERIFIED")
        if isinstance(order.get("gstSnapshot"), dict) and order["gstSnapshot"].get("version") == gst_engine.SNAPSHOT_VERSION \
                and not gst_engine.validate_snapshot(order, order["gstSnapshot"]):
            flags.append("CHECKOUT_SNAPSHOT_FAILED_VALIDATION")
        if found["source"] == "issued_tax_invoice":
            rebuilt = customer_gst({**order, "gstSnapshot": None}, order_id="__no_invoice__", total=total,
                                   invoice_path=invoices, registry_path=registry,
                                   service_policy_path=policy, book=book)
            if rebuilt["gst"] is not None and rebuilt["gst"] != found["gst"]:
                flags.append("ISSUED_INVOICE_DIFFERS_FROM_REBUILT_GST_(INVOICE_NOT_CHANGED)")
        rows.append({
            "order_id": order_id, "order_date_ist": date_text, "status": order.get("status"),
            "customer_total_inr": _rupees(total), "gst_status": "verified" if found["gst"] is not None else "GST Verification Required",
            "gst_inr": _rupees(found["gst"]), "gst_source": found["source"],
            "reasons": "; ".join(found["reasons"]), "stored_taxes_field_inr": _rupees(stored),
            "issued_invoice_gst_inr": _rupees(issued_gst), "flags": " ".join(flags),
        })
    return rows


def write_report(rows: list[dict], out: Path, data_dir: Path) -> None:
    out = out.resolve()
    if out.exists():
        raise SystemExit(f"Refusing to overwrite existing file: {out}")
    if data_dir.resolve() in out.parents:
        raise SystemExit("Write the report outside the data directory.")
    with out.open("x", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--month", help="Only orders created in this month, YYYY-MM")
    opts = parser.parse_args(argv)
    rows = reconcile(opts.data_dir, opts.month)
    write_report(rows, opts.out, opts.data_dir)
    by_source = Counter(r["gst_source"] for r in rows)
    by_status = Counter(r["gst_status"] for r in rows)
    flagged = Counter(flag for r in rows for flag in r["flags"].split())
    total = sum(Decimal(r["gst_inr"]) for r in rows if r["gst_inr"])
    print(f"orders={len(rows)} verified_gst_total_inr={total} report={opts.out}")
    print("by_status:", dict(by_status))
    print("by_source:", dict(by_source))
    print("flags:", dict(flagged))
    return 0


if __name__ == "__main__":
    sys.exit(main())
