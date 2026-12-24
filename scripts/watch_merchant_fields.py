"""Apply guarded, offer-specific Merchant feed corrections."""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def _reviewed_edits() -> dict[str, dict[str, object]]:
    path = Path(__file__).with_name("merchant_field_edits.json")
    with path.open(encoding="utf-8") as source:
        data = json.load(source)
    return data if isinstance(data, dict) else {}


def reviewed_merchant_fields(
    item_id: str,
    description: str,
    product_type: str,
) -> tuple[str, str]:
    """Return reviewed values only when the exact source values still match."""

    entry = _reviewed_edits().get(item_id)
    if not isinstance(entry, dict):
        return description, product_type

    description_edit = entry.get("description")
    if isinstance(description_edit, dict) and isinstance(description, str):
        expected_hash = description_edit.get("before_sha256")
        replacement = description_edit.get("after")
        current_hash = hashlib.sha256(description.encode("utf-8")).hexdigest()
        if current_hash == expected_hash and isinstance(replacement, str):
            description = replacement

    product_type_edit = entry.get("product_type")
    if isinstance(product_type_edit, dict):
        before = product_type_edit.get("before")
        after = product_type_edit.get("after")
        if product_type == before and isinstance(after, str):
            product_type = after

    return description, product_type
