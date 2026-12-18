"""Guarded public SEO names for reviewed non-F-91 watch listings."""

from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any


_F91_RE = re.compile(r"\bf[\W_]*91(?!\d)", re.IGNORECASE)


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


@lru_cache(maxsize=1)
def _reviewed_titles() -> dict[str, dict[str, Any]]:
    path = Path(__file__).with_name("watch_seo_titles.json")
    with path.open(encoding="utf-8") as source:
        data = json.load(source)
    return data if isinstance(data, dict) else {}


def reviewed_watch_title(product: dict[str, Any]) -> str:
    """Return the reviewed name only when all catalogue evidence still matches."""

    product_id = _clean(product.get("id"))
    entry = _reviewed_titles().get(product_id)
    if not isinstance(entry, dict):
        return ""

    raw_name = _clean(product.get("name"))
    if _F91_RE.search(raw_name):
        return ""
    if raw_name != entry.get("name") or _clean(product.get("brand")) != entry.get("brand"):
        return ""

    description = _clean(product.get("description"))
    description_hash = hashlib.sha256(description.encode("utf-8")).hexdigest()
    if description_hash != entry.get("description_sha256"):
        return ""

    colours = sorted({
        _clean(variant.get("colourName"))
        for variant in (product.get("variants") or [])
        if isinstance(variant, dict)
    })
    if colours != sorted({_clean(colour) for colour in entry.get("colors") or []}):
        return ""

    title = _clean(entry.get("title"))
    return title if 1 <= len(title) <= 150 else ""
