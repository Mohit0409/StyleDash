"""Shop GST label, and GST added at checkout for shops that are not GST registered.

A shop without GST registration cannot give Vibe4You a GST bill, so Vibe4You pays
the output GST on those sales with no input credit. Once an administrator marks the
shop "not_registered" AND applies the previewed list:

* the website keeps showing today's customer price (shop price + commission),
* the product's own GST rate is added to it at checkout, and
* a product whose price plus GST would be above its MRP is unpublished (hidden and
  not sellable) for as long as that is true.

The shop's stored price and publication status are never changed. A shop's GST status
and GSTIN are private to administrators and must never appear in a customer response.

If the GST rate file cannot be read, an applied shop's products are unpublished until it can: they are
never sold without their GST.

Money is integer paise throughout. GST is rounded half-up to the paisa.

Identical copies live in server/ and admin/.
"""
from __future__ import annotations

import itertools
import re
import sqlite3
import time
from contextlib import closing
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Callable

try:
    import gst_engine
except ModuleNotFoundError:
    from scripts import gst_engine


UNKNOWN = "unknown"
REGISTERED = "registered"
NOT_REGISTERED = "not_registered"
STATUSES = (UNKNOWN, REGISTERED, NOT_REGISTERED)
REGISTRY_FILE = "vibe4you-tax-classifications.sqlite3"
# A new number for every failed read, so nothing built during a failure is kept (see catalog_version).
READ_FAILURES = itertools.count(1)
# State code, PAN (5 letters, 4 digits, 1 letter), entity number, "Z", check character.
GSTIN_PATTERN = re.compile(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]")


def gst_paise(price_paise: int, rate: Decimal) -> int:
    return int((Decimal(price_paise) * rate / 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def added_paise(price_paise: int, rate: Decimal | None) -> int:
    """GST added at checkout on one unit. Nothing without an approved rate above zero."""
    if rate is None or rate <= 0:
        return 0
    return gst_paise(price_paise, rate)


def above_mrp(price_paise: int, added: int, mrp_paise: int | None) -> bool:
    """Whether price plus GST breaks the MRP, also after the order line is rounded to whole rupees.

    Only a product that has GST added can be unpublished by this rule.
    """
    if added <= 0 or not mrp_paise or mrp_paise <= 0:
        return False
    total = price_paise + added
    return max(total, (total + 50) // 100 * 100) > mrp_paise


class RateBook:
    """Today's approved GST rate per product, read from the private classification registry."""

    def __init__(self, registry_path: Path | str | None,
                 on_unreadable: Callable[[], None] | None = None) -> None:
        self._book = gst_engine.ClassificationBook(registry_path)
        self._today = gst_engine.today_ist()
        self._on_unreadable = on_unreadable
        try:
            self._missing = self._book.path is not None and not self._book.path.is_file()
        except OSError:
            self._missing = True

    @property
    def readable(self) -> bool:
        """False when the registry is missing, locked or damaged. That never means "no GST due"."""
        return self._book.readable and not self._missing

    def rate(self, product_id: Any) -> Decimal | None:
        found = self._book.lookup(product_id, self._today)
        if not self.readable and self._on_unreadable is not None:
            self._on_unreadable()
            self._on_unreadable = None
        return None if found is None else found["gstRate"]


def is_applied(row: Any) -> bool:
    keys = row.keys()
    return (
        "shop_gst_status" in keys
        and row["shop_gst_status"] == NOT_REGISTERED
        and bool(row["shop_gst_applied_at"])
    )


def row_status(row: Any) -> str:
    return row["shop_gst_status"] if "shop_gst_status" in row.keys() else UNKNOWN


def row_pricing(row: Any, current_paise: int, rates: RateBook | None) -> tuple[int, bool]:
    """(GST added at checkout, unpublished) for a product row joined with its shop's GST columns."""
    if rates is None or not is_applied(row):
        return 0, False
    rate = rates.rate(row["id"])
    if not rates.readable:
        return 0, True
    added = added_paise(current_paise, rate)
    return added, above_mrp(current_paise, added, row["original_price_paise"])


def registry_signature(registry_path: Path | str | None) -> tuple:
    """Changes whenever a GST rate is saved, or the day (a scheduled rate starts) changes.

    An unreadable registry returns a new value every time, so no price built without it is kept.
    """
    today = gst_engine.today_ist()
    path = Path(registry_path) if registry_path else None
    try:
        if path is None or not path.is_file():
            return (today, "none")
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)) as con:
            if con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='classification_audit'"
            ).fetchone() is None:
                return (today, "empty")
            row = con.execute("SELECT COUNT(*),MAX(audit_id) FROM classification_audit").fetchone()
        return (today, row[0], row[1])
    except (sqlite3.Error, OSError, ValueError):
        return (today, "unreadable", time.monotonic_ns())


def preview_row(row: Any, current_paise: int, rate: Decimal | None) -> dict[str, Any]:
    """What applying would do to one product (admin only)."""
    mrp = row["original_price_paise"]
    added = added_paise(current_paise, rate)
    if rate is None:
        flag = "no_rate"
    elif added == 0:
        flag = "no_gst_due"
    elif above_mrp(current_paise, added, mrp):
        flag = "unpublished"
    else:
        flag = "added"
    return {
        "shopPricePaise": row["price_paise"],
        "currentPricePaise": current_paise,
        "gstRate": None if rate is None else format(rate.normalize(), "f"),
        "mrpPaise": mrp,
        "gstAddedPaise": added,
        "checkoutPricePaise": current_paise + added,
        "flag": flag,
    }
