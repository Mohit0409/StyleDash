"""Product SEO, structured-data and Merchant-feed helpers.

Release: V4Y-SEO-MERCHANT-20261120 (candidate, not deployed).

Pure functions over the public product dictionaries that
``ShopWorkflow.list_published_products()`` / ``get_published_product()``
already return.  The only I/O is ``load_redirects`` (a read-only SELECT on
the seo_product_redirects table).  Nothing here writes the database or
touches prices, stock or orders, and nothing here invents product data:
every value is copied from the catalogue or the live delivery settings.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import unicodedata
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Callable, Iterable
from xml.sax.saxutils import escape as xml_escape

from watch_merchant_fields import reviewed_merchant_fields
from watch_seo_titles import reviewed_watch_title

# ---------------------------------------------------------------------------
# Owner choices and policy values
# ---------------------------------------------------------------------------

# Where "Neemuch" lives for product pages.  OWNER DECISION 20 Nov 2026:
# "description" approved.
#   "description"  - title "{Brand Model attr} | Vibe4You"; Neemuch delivery
#                    text in the meta description
#   "title_suffix" - title "{Brand Model attr} | Vibe4You Neemuch"
#   "legacy"       - keep the live titles/descriptions exactly as today
PRODUCT_TITLE_NEEMUCH_MODE = os.environ.get("V4Y_PRODUCT_TITLE_MODE", "description")
PRODUCT_TITLE_LIMIT = 60
META_DESCRIPTION_LIMIT = 160

# Same-day delivery inside the checkout service area (owner, 13 Nov 2026:
# "Neemuch 458441 same-day, 0-1 days, dispatched from Neemuch").  The fee and
# the free-delivery threshold are NOT copied here: they are read from the
# live payment settings (deliveryFees.standard / freeDeliveryThreshold).
# OWNER DECISION 22 Nov 2026: "same day is only for 458441". The checkout's serviceable list
# (supported_pincodes) was wider on that day (458441, 458442, 458001, 458002); only the
# postcodes in BOTH sets are published as same-day.
SAME_DAY_PINCODES = frozenset({"458441"})
LOCAL_HANDLING_DAYS = (0, 0)
LOCAL_TRANSIT_DAYS = (0, 1)
# Outside Neemuch: OWNER DECISION 21 Nov 2026 - keep quotation-based delivery,
# no flat charge.  Each request is quoted by Vibe4You (quote_delivery_request,
# Rs 1-10,000, free-text ETA), so no outside-Neemuch shipping rate or time is
# published anywhere; descriptions say "delivery by request".

# Returns: OWNER DECISION 20 Nov 2026 - HOLD.  "Do not publish an assumed Rs 50
# customer pickup charge or classify all non-exchange items as
# unconditionally non-returnable."  No hasMerchantReturnPolicy is emitted
# until the policy is confirmed.  merchant_return_policy() below documents
# what the Returns page says today and is used only by tests/reports.
RETURN_POLICY_PUBLISHED = False
EXCHANGE_PICKUP_FEE_RUPEES = 50
RETURN_POLICY_COUNTRY = "IN"

# Manufacturer part numbers: OWNER DECISION 20 Nov 2026 - "require evidence;
# do not invent model numbers for watches".  Seller-typed codes are not
# evidence (one "F-91WF-1A Blue" listing describes a black strap), so no
# mpn is published until each code is confirmed (reports/11).
MPN_PUBLISHED = False

# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def text_key(value: Any) -> str:
    """Accent/case/punctuation-insensitive comparison key."""
    folded = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", folded.casefold()).strip()


def _money(value: Any) -> Decimal | None:
    try:
        amount = Decimal(str(value))
    except Exception:
        return None
    if not amount.is_finite() or amount < 0:
        return None
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def checkout_price(product: dict[str, Any]) -> Any:
    """The amount charged for one unit: the website price plus any GST added at checkout."""
    price, extra = product.get("price"), product.get("gstExtra")
    if extra and isinstance(price, (int, float)):
        return round(price + extra, 2)
    return price


def rupees_text(value: Any) -> str:
    """'378' -> 'Rs 378' style text with the rupee sign; keeps paise if present."""
    amount = _money(value)
    if amount is None:
        return ""
    if amount == amount.to_integral_value():
        return f"₹{int(amount):,}"
    return f"₹{amount:,.2f}"


def _json_number(value: Decimal) -> int | float:
    return int(value) if value == value.to_integral_value() else float(value)


# ---------------------------------------------------------------------------
# Brands
# ---------------------------------------------------------------------------

# Seller-entered words that are not manufacturer brands.
PSEUDO_BRAND_KEYS = frozenset({
    "unbranded", "no brand", "non branded", "nonbranded", "generic", "unknown",
    "na", "n a", "none", "local", "best quality", "sports shoes", "sport shoes",
    "sneaker", "sneakers", "slider", "sliders",
})
# "Imported ..." / "... Pattern" / "... Style" / "UK ..." / "IMP ..." brand text
# describes look-alike stock.  Never mapped to the brand it imitates (policy
# risk); sent without a brand and listed for the owner.
LOOKALIKE_BRAND_RE = re.compile(
    r"^(imp|imported|uk)\b|\b(imported|pattern|style|copy|replica|first copy|master copy)\b"
)
# Device names that sellers type as "brand" for covers/screen guards.
COMPATIBILITY_BRAND_KEYS = frozenset({
    "apple", "iphone", "samsung", "oppo", "vivo", "realme", "redmi", "xiaomi", "mi",
    "oneplus", "motorola", "poco", "iqoo", "google", "nokia", "infinix", "tecno", "nothing",
})
# The brand field can look clean while the listing itself is look-alike
# stock: the NAME starts "Imported/IMP/UK-IMP/UK" or says "Pattern", or the
# name/URL names another brand's product (the seller first listed it as
# "Skechers", "adidas", ...).  Such a brand field is not evidence of the
# manufacturer, so it is not sent.  "Crocs" is not listed: it is used for
# clogs generically; "Nitro" counts only for footwear (a protein powder uses it).
LOOKALIKE_NAME_MARK_RE = re.compile(
    r"^(imported|imp|uk[- ]imp|uk)\b|\b(pattern|first copy|master copy|replica)\b", re.IGNORECASE
)
OTHER_BRAND_PRODUCT_RE = re.compile(
    r"\b(nike|adidas|puma|skechers|reebok|jordan|yeezy|air ?force|zoomx|dunks?|samba+|new balance|asics)\b",
    re.IGNORECASE,
)
FOOTWEAR_OTHER_BRAND_RE = re.compile(r"\bnitro\b", re.IGNORECASE)
COMPATIBILITY_PRODUCT_RE = re.compile(
    r"\b(cover|case|back cover|tempered glass|screen (guard|protector)|protector|skin)\b"
)
# Same brand typed differently -> one display value (majority or official form).
BRAND_DISPLAY = {
    "casio": "Casio",
    "fastrack vyb": "Fastrack Vyb",
    "kellogg s": "Kellogg's",
    "l oreal": "L'Oréal",
    "lofu": "LOFU",
    "neo seal": "Neo Seal",
    "oneplus": "OnePlus",
    "sonata poze": "Sonata Poze",
    "timex": "Timex",
    "tresemme": "TRESemme",
    "uphaar baskets": "Uphaar",
}
# Brand field that carries "Brand + model" (e.g. "KDM K11", "KDM KM- C1").
BRAND_PREFIX_DISPLAY = {"kdm": "KDM"}
# Designer brands whose authenticity is unverified (OWNER DECISION 20 Nov
# 2026: "require evidence; obtain original supplier evidence").  Not sent to
# Google as a brand and not put in titles until the evidence is on file.
BRAND_EVIDENCE_HOLD = frozenset({"burberry", "ray ban"})


def brand_info(product: dict[str, Any]) -> tuple[str, str]:
    """Return (brand to publish or "", status).

    status: brand | normalised | store_name | pseudo | lookalike_review |
            compatibility_review | evidence_hold | empty
    """
    raw = clean(product.get("brand"))
    key = text_key(raw)
    if not key:
        return "", "empty"
    if key == text_key(product.get("storeName")):
        return "", "store_name"
    if key in BRAND_EVIDENCE_HOLD:
        return "", "evidence_hold"
    if key in PSEUDO_BRAND_KEYS:
        return "", "pseudo"
    if LOOKALIKE_BRAND_RE.search(key):
        return "", "lookalike_review"
    if key in COMPATIBILITY_BRAND_KEYS:
        haystack = text_key(f"{product.get('name')} {product.get('subcategory')}")
        if COMPATIBILITY_PRODUCT_RE.search(haystack) or re.search(rf"\bfor (an? )?{re.escape(key)}\b|\bfor iphone\b", haystack):
            return "", "compatibility_review"
    name = clean(product.get("name"))
    listing = f"{text_key(name)} {text_key(str(product.get('slug') or '').replace('-', ' '))}"
    other = OTHER_BRAND_PRODUCT_RE.search(listing)
    if not other and clean(product.get("category")).casefold() == "footwear":
        other = FOOTWEAR_OTHER_BRAND_RE.search(listing)
    if LOOKALIKE_NAME_MARK_RE.search(name) or (other and text_key(other.group(0)) not in key):
        return "", "lookalike_review"
    if key in BRAND_DISPLAY:
        display = BRAND_DISPLAY[key]
        return display, "brand" if display == raw else "normalised"
    first = key.split(" ", 1)[0]
    if first in BRAND_PREFIX_DISPLAY and key != first:
        return BRAND_PREFIX_DISPLAY[first], "normalised"
    return raw, "brand"


# ---------------------------------------------------------------------------
# Names, titles, descriptions
# ---------------------------------------------------------------------------

_NEUTRAL_COLOURS = frozenset({
    "default", "standard", "as shown", "as pictured", "one size", "assorted", "mixed",
    "multi", "multicolor", "multicolour", "non", "none", "n a", "unknown",
    "not specified", "unspecified",
})
_SUPPLIER_NOTE_RE = re.compile(
    r"\b(invoice|check original packaging|bulk upload|seller to confirm|price to confirm|"
    r"sku to confirm|genuine [^.]{0,80} product image|product image supplied|bulk qty|contact on|"
    r"shelf photo|taken from the uploaded|dmart|image matched)\b"
    r"|\d{10}",
    re.IGNORECASE,
)
_STANDALONE_SYMBOL_TAIL_RE = re.compile(r"(?:\s+[+&/(—-]+)+$")
# Joining words a cut can leave dangling; numbers are NOT in this list (they distinguish products).
# "a" counts only in lower case: a capital "A" is a model or vitamin letter ("Galaxy A", "Vitamin A").
_JOINER_TAIL_RE = re.compile(
    r"(?:[\s,;:—-]+(?:(?i:and|with|the|an|of|for|in|on|to|or|by|from|into|onto|at|as|is|your|featuring|that|its)|a))+$"
)
# _strip_dangling only ever looks at this many trailing characters (keeps its cost bounded).
_DANGLING_WINDOW = 120


def single_colour(product: dict[str, Any]) -> str:
    colours = {
        clean(variant.get("colourName"))
        for variant in (product.get("variants") or [])
        if isinstance(variant, dict) and variant.get("active") is not False
        and clean(variant.get("colourName"))
        and text_key(variant.get("colourName")) not in _NEUTRAL_COLOURS
    }
    if len(colours) != 1:
        return ""
    colour = next(iter(colours))
    if re.search(r"[,/+&]| and ", colour) or len(colour) > 24:
        return ""
    return colour


def seo_product_name(product: dict[str, Any]) -> str:
    """Brand + catalogue name (+ single colour when the name lacks it)."""
    reviewed_title = reviewed_watch_title(product)
    if reviewed_title:
        return reviewed_title
    name = clean(product.get("name")) or "Product"
    brand, _status = brand_info(product)
    if brand:
        if text_key(name).startswith(text_key(brand)):
            # "CASIO F-91W-1" -> "Casio F-91W-1": keep one canonical spelling.
            words = len(brand.split())
            name = " ".join([brand, *name.split()[words:]])
        elif text_key(brand) not in text_key(name):
            name = f"{brand} {name}"
    colour = single_colour(product)
    if colour and text_key(colour) not in text_key(name):
        name = f"{name} {colour}"
    # Shoppers search "casio f91w watch": add the product noun for watches
    # whose name does not say it (catalogue subcategory, not a guess).
    tags = {text_key(tag) for tag in (product.get("tags") or []) if isinstance(tag, str)}
    is_watch = "watch" in text_key(product.get("subcategory")) or bool(tags & {"watch", "watches"})
    if is_watch and "watch" not in text_key(name):
        name = f"{name} Watch"
    return clean(re.sub(r"\s+-\s+", " ", name))


def _strip_dangling(text: str) -> str:
    """Remove trailing joining words/symbols ("... with", "... for", "... +") left by a cut.

    Numbers and symbols that belong to a word are kept: "Mass Gainer 3", "SPF 50+",
    "Redmi A2+" stay distinct; only a standalone "+", "&", "/", "(" or dash is removed.
    The regexes run on the last _DANGLING_WINDOW characters only, so the cost stays bounded even
    for long uncut input (Security I1 note, 22 Nov 2026).
    """
    head, tail = text[:-_DANGLING_WINDOW], text[-_DANGLING_WINDOW:]
    while True:
        shorter = _STANDALONE_SYMBOL_TAIL_RE.sub("", tail.rstrip(" .,;:"))
        shorter = _JOINER_TAIL_RE.sub("", shorter).rstrip(" .,;:")
        if shorter == tail:
            break
        tail = shorter
    return (head + tail).rstrip(" .,;:") if not tail else head + tail


_CLAUSE_BREAK_RE = re.compile(r",\s|;\s|\s[—-]\s")


def trim_attribute(sentence: str, budget: int) -> str:
    """The attribute sentence whole; else cut at a clause boundary (ends "."); else cut
    at a word and end with "…" so a shortened phrase never reads as a complete claim
    ("Detergent powder for bright…", never "Detergent powder for bright.": Tester L2)."""
    sentence = clean(sentence).rstrip(" .")
    if len(sentence) + 1 <= budget:
        return sentence + "." if len(sentence) >= 15 else ""
    for match in reversed(list(_CLAUSE_BREAK_RE.finditer(sentence[:budget]))):
        head = _strip_dangling(sentence[: match.start()])
        if len(head) >= 15 and len(head) + 1 <= budget:
            return head + "."
    head = _strip_dangling(_cut(sentence, budget - 1))
    return head + "…" if len(head) >= 15 else ""


def _cut_name(value: str, budget: int) -> str:
    """Whole-word cut of a product name that never ends on a joiner or symbol."""
    cut = _cut(value, budget)
    return _strip_dangling(cut) if cut != clean(value) else cut


def _cut(value: str, budget: int) -> str:
    value = clean(value)
    if len(value) <= budget:
        return value
    head = value[:budget + 1]
    # No space to cut at (one long word): hard cut, never over budget.
    shortened = head.rsplit(" ", 1)[0].rstrip(" -,:;/(") if " " in head else ""
    return shortened or value[:budget].rstrip(" -,:;/(")


def product_title(product: dict[str, Any], mode: str | None = None) -> str | None:
    """New <title>; None means "keep the legacy title"."""
    mode = mode or PRODUCT_TITLE_NEEMUCH_MODE
    if mode == "legacy":
        return None
    suffix = " | Vibe4You Neemuch" if mode == "title_suffix" else " | Vibe4You"
    return _cut_name(seo_product_name(product), PRODUCT_TITLE_LIMIT - len(suffix)) + suffix


def key_attribute(product: dict[str, Any], seo_name: str) -> str:
    """First factual sentence of the seller's summary, without supplier notes."""
    summary = clean(product.get("shortDescription") or product.get("description"))
    if not summary:
        return ""
    sentence = re.split(r"(?<=[.!?])\s+|\s+[|•]\s+", summary, maxsplit=1)[0].strip()
    if _SUPPLIER_NOTE_RE.search(sentence):
        return ""
    for prefix in (clean(product.get("name")), seo_name):
        if prefix and sentence.casefold().startswith(prefix.casefold()):
            sentence = sentence[len(prefix):].strip(" .,-:")
    if len(sentence) < 15:
        return ""
    # Skip sentences that only repeat the name ("Casio F-91W watch in Blue").
    words = text_key(sentence).split()
    known = set(text_key(seo_name).split()) | {"in", "pack", "watch", "the", "a", "of", "with", "g", "ml"}
    if words and sum(word in known for word in words) / len(words) >= 0.7:
        return ""
    sentence = trim_attribute(sentence, 90)
    return sentence[:1].upper() + sentence[1:]


def delivery_sentence(product: dict[str, Any], price: Any, settings: dict[str, Any]) -> str:
    local = local_delivery_fee(price, settings)
    if local is None:
        text = "Same-day delivery and Cash on Delivery in Neemuch."
    elif local == 0:
        text = "Free same-day delivery and Cash on Delivery in Neemuch."
    else:
        threshold = _money(settings.get("freeDeliveryThreshold"))
        # Checkout: subtotal >= freeDeliveryThreshold -> free ("from", not "over").
        text = (
            f"Same-day delivery in Neemuch ({rupees_text(local)}, free from "
            f"{rupees_text(threshold)}), Cash on Delivery."
        )
    if product.get("outsideNeemuchDeliveryAvailable") is True:
        # Same words as the product page: outside delivery is quoted per request.
        text += " Outside Neemuch: delivery by request."
    return text


def product_meta_description(
    product: dict[str, Any], settings: dict[str, Any], *, attribute_override: str = ""
) -> str | None:
    if PRODUCT_TITLE_NEEMUCH_MODE == "legacy":
        return None
    seo_name = seo_product_name(product)
    price = rupees_text(product.get("price"))
    if price and product.get("gstExtra"):
        price += " + GST"
    price_part = f" at {price}." if price else "."
    delivery = delivery_sentence(product, product.get("price"), settings)
    # Price and delivery/COD text are always kept; only the name and the
    # optional attribute sentence are shortened (whole words).
    name_budget = max(24, META_DESCRIPTION_LIMIT - len(price_part) - len(delivery) - 1)
    lead = _cut_name(seo_name, name_budget) + price_part
    attribute = clean(attribute_override) or key_attribute(product, seo_name)
    room = META_DESCRIPTION_LIMIT - len(lead) - len(delivery) - 2
    if attribute and len(attribute) > room:
        attribute = trim_attribute(attribute, room - 1) if room >= 25 else ""
    return " ".join(part for part in (lead, attribute, delivery) if part)


# ---------------------------------------------------------------------------
# Structured data
# ---------------------------------------------------------------------------


def local_delivery_fee(price: Any, settings: dict[str, Any]) -> Decimal | None:
    fees = settings.get("deliveryFees") if isinstance(settings.get("deliveryFees"), dict) else {}
    fee = _money(fees.get("standard"))
    threshold = _money(settings.get("freeDeliveryThreshold"))
    amount = _money(price)
    if fee is None or threshold is None or amount is None:
        return None
    return Decimal("0.00") if amount >= threshold else fee


def _delivery_time(handling: tuple[int, int], transit: tuple[int, int]) -> dict[str, Any]:
    def span(days: tuple[int, int]) -> dict[str, Any]:
        return {"@type": "QuantitativeValue", "minValue": days[0], "maxValue": days[1], "unitCode": "DAY"}

    return {"@type": "ShippingDeliveryTime", "handlingTime": span(handling), "transitTime": span(transit)}


def offer_shipping_details(
    product: dict[str, Any], settings: dict[str, Any], pincodes: Iterable[str]
) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    local_fee = local_delivery_fee(product.get("price"), settings)
    # Same-day (0-1 days) is published only for SAME_DAY_PINCODES, and only while checkout also
    # accepts them: the live checkout list is wider (owner, 22 Nov 2026: "same day is only for 458441").
    postcodes = sorted(
        code for code in pincodes if re.fullmatch(r"\d{6}", str(code)) and str(code) in SAME_DAY_PINCODES
    )
    if local_fee is not None and postcodes:
        details.append({
            "@type": "OfferShippingDetails",
            "shippingRate": {"@type": "MonetaryAmount", "value": _json_number(local_fee), "currency": "INR"},
            "shippingDestination": {
                "@type": "DefinedRegion", "addressCountry": "IN", "postalCode": postcodes,
            },
            "deliveryTime": _delivery_time(LOCAL_HANDLING_DAYS, LOCAL_TRANSIT_DAYS),
        })
    # No entry outside 458441: outside delivery is quoted per request.
    return details


def offer_return_policy(product: dict[str, Any], origin: str) -> dict[str, Any] | None:
    """hasMerchantReturnPolicy for the offer, or None while the owner holds it."""
    if not RETURN_POLICY_PUBLISHED:
        return None
    return merchant_return_policy(product, origin)


def merchant_return_policy(product: dict[str, Any], origin: str) -> dict[str, Any]:
    try:
        days = int(product.get("returnWindowDays") or 0)
    except (TypeError, ValueError):
        days = 0
    policy: dict[str, Any] = {
        "@type": "MerchantReturnPolicy",
        "applicableCountry": RETURN_POLICY_COUNTRY,
        "merchantReturnLink": origin + "/returns",
    }
    if days <= 0:
        policy["returnPolicyCategory"] = "https://schema.org/MerchantReturnNotPermitted"
        return policy
    policy.update({
        "returnPolicyCategory": "https://schema.org/MerchantReturnFiniteReturnWindow",
        "merchantReturnDays": days,
        "refundType": "https://schema.org/ExchangeRefund",
        "customerRemorseReturnFees": "https://schema.org/ReturnShippingFees",
        "customerRemorseReturnShippingFeesAmount": {
            "@type": "MonetaryAmount", "value": EXCHANGE_PICKUP_FEE_RUPEES, "currency": "INR",
        },
        "itemDefectReturnFees": "https://schema.org/FreeReturn",
    })
    return policy


def product_image_urls(product: dict[str, Any], absolute_url: Callable[[Any], str]) -> list[str]:
    """All product images, then any variant-only images, without duplicates."""
    urls: list[str] = []
    sources = list(product.get("images") or [])
    for variant in product.get("variants") or []:
        if isinstance(variant, dict) and variant.get("active") is not False:
            sources.extend(variant.get("images") or [])
    if not sources and product.get("thumbnail"):
        sources.append(product.get("thumbnail"))
    for value in sources:
        url = absolute_url(value)
        if url and url not in urls:
            urls.append(url)
    return urls


_CASIO_MODEL_RE = re.compile(r"\b([A-Z]{1,4}-?\d{1,4}[A-Z]{0,3}-\d[A-Z0-9]{0,4})\b")


# Words typed because a form wanted a value; never a model number.  Keep in step with styledash_shops.
_MPN_PLACEHOLDERS = frozenset({
    "na", "n a", "n/a", "none", "null", "nil", "default", "unknown", "unspecified", "not specified",
    "not available", "tbd", "test", "sample", "model", "code",
})


def mpn_is_placeholder(value: Any) -> bool:
    text = " ".join(clean(value).split())
    return text.casefold() in _MPN_PLACEHOLDERS or not text.strip(" 0./_-")


def product_mpn(product: dict[str, Any]) -> str:
    """Published mpn.

    An mpn an admin saved on the product (read from the box) is always sent.
    A code guessed from the catalogue name is sent only while MPN_PUBLISHED.
    """
    stored = clean(product.get("mpn"))
    if stored and not mpn_is_placeholder(stored):
        return stored
    return catalogue_model_code(product) if MPN_PUBLISHED else ""


# Words a seller typed because a form required a value; never part of a Google title.
_TITLE_PLACEHOLDERS = frozenset({
    "free", "free size", "default", "m", "one size", "standard", "as pictured", "as shown",
    "not specified", "na", "n a", "n/a", "unspecified", "none", "non",
})
_WATCH_WORD_RE = re.compile(r"\bwatch(?:es)?\b", re.IGNORECASE)


def is_watch_listing(product: dict[str, Any]) -> bool:
    """A watch, by its own catalogue words (name or subcategory)."""
    return bool(_WATCH_WORD_RE.search(f"{clean(product.get('name'))} {clean(product.get('subcategory'))}"))


def title_part_is_placeholder(value: Any, product: dict[str, Any]) -> bool:
    """True when a size or colour value must not be appended to the feed title.

    Only watches are affected: "M", "Free" or "Default" can be a real value for
    clothes, shoes and groceries, so other products keep their titles unchanged.
    """
    key = text_key(value)
    if not key:
        return False
    return is_watch_listing(product) and key in _TITLE_PLACEHOLDERS


def valid_gtin(value: Any) -> str:
    """The barcode as digits when it is a real GTIN-8/12/13/14, else "" (never guessed)."""
    text = clean(value)
    if not text or not text.isascii() or not text.isdigit() or len(text) not in (8, 12, 13, 14):
        return ""
    if not text.strip("0"):
        return ""
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(text[:-1])))
    return text if (10 - total % 10) % 10 == int(text[-1]) else ""


def product_gtin(product: dict[str, Any]) -> str:
    """Barcode to publish: only a stored, check-digit-valid GTIN."""
    return valid_gtin(product.get("gtin"))


def catalogue_model_code(product: dict[str, Any]) -> str:
    """Full model code as the seller typed it in the catalogue name.

    Restricted to Casio, whose names carry the full model code (F-91W-1,
    F-91WF-3A ...).  A bare line name such as "F-91W" is not an MPN.  This is
    the seller's claim, not evidence; reports list it for confirmation.
    """
    brand, _status = brand_info(product)
    if text_key(brand) != "casio":
        return ""
    found = _CASIO_MODEL_RE.findall(clean(product.get("name")).upper())
    return found[0] if len(set(found)) == 1 else ""


_NO_MATERIAL_KEYS = frozenset({"not specified", "na", "n a", "none", "unknown", "other", "form form"})
# A value is sent only if it names a material ("Herbal", "IMPORTED",
# "Fully flexible", "Non Alcohol" are seller text, not materials).
_MATERIAL_WORDS = frozenset({
    "cotton", "polyester", "nylon", "spandex", "lycra", "elastane", "rayon", "viscose", "linen", "wool", "silk",
    "denim", "hosiery", "leather", "suede", "canvas", "rubber", "eva", "pu", "tpu", "tpr", "pvc", "cpvc",
    "mesh", "foam", "synthetic", "plastic", "silicon", "silicone", "metal", "metallic", "steel", "stainless",
    "brass", "copper", "alloy", "aluminium", "aluminum", "iron", "glass", "wood", "wooden", "bamboo", "jute",
    "ceramic", "porcelain", "resin", "stone", "acrylic", "velvet", "satin", "chiffon", "georgette", "crepe",
})


def feed_material(product: dict[str, Any]) -> str:
    """Seller-entered material when it is a short material name, not prose."""
    material = clean(product.get("material"))
    if not material or text_key(material) in _NO_MATERIAL_KEYS:
        return ""
    if len(material) > 40 or re.search(r"[.!?]\s|\d{3,}", material):
        return ""
    if not set(text_key(material).split()) & _MATERIAL_WORDS:
        return ""
    return material


_XML_INVALID_RE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿\ud800-\udfff]")


def xml_safe(value: str) -> str:
    """Drop characters XML 1.0 forbids (one \\x01 makes the whole feed unparsable)."""
    return _XML_INVALID_RE.sub("", value)


_UNISEX_TEXT_RE = re.compile(r"\bunisex\b", re.IGNORECASE)
_AUDIENCE_TEXT_RE = re.compile(
    r"\b(men|women|man|woman|ladies|gents|boys?|girls?|kids?|child|children|junior|baby|toddler)\b",
    re.IGNORECASE,
)


def feed_confirmed_unisex(product: dict[str, Any]) -> bool:
    """Footwear gender=unisex only where the seller's own text says so.

    OWNER DECISION 20 Nov 2026: "use unisex where confirmed; adult only where
    the footwear is actually adult-sized".  The seller form pre-selects
    department "unisex" and tags copy the department, so neither confirms
    anything; the listing's name or description must say "unisex" and must
    not also name a gender or age group.  No age_group is added: kids'
    listings here use the same UK 6-11 size labels as adult ones, so the size
    values alone do not prove adult sizing.
    """
    if clean(product.get("category")).casefold() != "footwear":
        return False
    if clean(product.get("department")).casefold() != "unisex":
        return False
    text = " ".join(clean(product.get(key)) for key in ("name", "shortDescription", "description"))
    return bool(_UNISEX_TEXT_RE.search(text)) and not _AUDIENCE_TEXT_RE.search(text)


# ---------------------------------------------------------------------------
# Redirects (301) - rows in the live database, written only by
# tools/reslug.py in the same transaction as the slug change, so the map is
# in every database backup and no code deploy can overwrite it.  A missing
# table (nothing applied yet) means "no redirects".
# ---------------------------------------------------------------------------

REDIRECTS_TABLE_SQL = (
    "CREATE TABLE IF NOT EXISTS seo_product_redirects("
    "old_slug TEXT PRIMARY KEY, target TEXT NOT NULL, product_id TEXT, "
    "reason TEXT NOT NULL, created_at TEXT NOT NULL)"
)
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,127}$")
# A redirect may only point at public catalogue pages (never /admin, /api ...):
# exactly /products, or /product|collections|neemuch|store/<one slug>.
_REDIRECT_TARGET_RE = re.compile(r"^(?:/products|/(?:product|collections|neemuch|store)/[a-z0-9][a-z0-9-]{0,127})$")


class RedirectsUnavailable(RuntimeError):
    """The redirect table exists but cannot be read (answer 503, no-store)."""
_QUERY_RE = re.compile(r"^[A-Za-z0-9._~%&=+-]{1,512}$")


def redirect_location(target: str, query: str) -> str:
    """Target plus the request's query string (gclid/utm) when it is plain."""
    return f"{target}?{query}" if query and _QUERY_RE.fullmatch(query) else target


def parse_redirects(raw: Any) -> dict[str, str]:
    """Validate {"product": {old_slug: new_slug | "/path"}}; drop bad rows."""
    rows = raw.get("product") if isinstance(raw, dict) else None
    if not isinstance(rows, dict):
        return {}
    result: dict[str, str] = {}
    for source, target in rows.items():
        if not isinstance(source, str) or not isinstance(target, str):
            continue
        if not _SLUG_RE.fullmatch(source) or source == target:
            continue
        if _SLUG_RE.fullmatch(target):
            result[source] = "/product/" + target
        elif _REDIRECT_TARGET_RE.fullmatch(target):
            result[source] = target
    # Every old URL keeps working with ONE 301: a chain (a -> b, b -> c, e.g.
    # a product re-slugged twice) is collapsed to a -> c; a loop is dropped.
    resolved: dict[str, str] = {}
    for source, target in result.items():
        seen = {source}
        while target.startswith("/product/") and target.removeprefix("/product/") in result:
            hop = target.removeprefix("/product/")
            if hop in seen:
                target = ""
                break
            seen.add(hop)
            target = result[hop]
        if target:
            resolved[source] = target
    return resolved


def load_redirects(connect: Callable[[], Any] | None) -> dict[str, str]:
    """Validated {old_slug: target_path} from seo_product_redirects.

    Read on every call (one indexed SELECT) so a committed change is served
    at once; there is no cache that could hide a new redirect.
    """
    if connect is None:
        return {}
    try:
        with connect() as db:
            rows = db.execute("SELECT old_slug, target FROM seo_product_redirects").fetchall()
    except sqlite3.Error as error:
        # Nothing applied yet: the table does not exist.  Any other database
        # error (locked, corrupt, wrong columns) is raised so every caller
        # answers 503 no-store, never a 404 or empty page a cache could keep.
        if isinstance(error, sqlite3.OperationalError) and "no such table" in str(error):
            return {}
        raise RedirectsUnavailable(str(error)) from error
    return parse_redirects({"product": {str(row[0]): str(row[1]) for row in rows}})


# ---------------------------------------------------------------------------
# Product collections (internal-link hubs)
# ---------------------------------------------------------------------------

PRODUCT_COLLECTIONS: dict[str, dict[str, Any]] = {
    "/collections/casio-f-91w": {
        "brand_key": "casio",
        "name_pattern": re.compile(r"\bF-?91W", re.IGNORECASE),
        "title": "Casio F-91W Watch - All Colours & Models | Vibe4You",
        "heading": "Casio F-91W watches: every colour and model",
        "family": "Casio F-91W",
        "related": ("/neemuch/casio-watches", "Casio watches in Neemuch"),
    },
}


def collection_for(product: dict[str, Any]) -> str:
    brand, _status = brand_info(product)
    for path, spec in PRODUCT_COLLECTIONS.items():
        if text_key(brand) == spec["brand_key"] and spec["name_pattern"].search(clean(product.get("name"))):
            return path
    return ""


def collection_members(
    path: str, products: Iterable[dict[str, Any]], redirects: dict[str, str]
) -> list[dict[str, Any]]:
    members = [
        product for product in products
        if product.get("active") is True and product.get("slug")
        and product.get("slug") not in redirects and collection_for(product) == path
    ]
    members.sort(key=lambda product: seo_product_name(product).casefold())
    return members


def collection_link_label(product: dict[str, Any]) -> str:
    return seo_product_name(product)


def render_collection_page(path: str, members: list[dict[str, Any]], origin: str) -> str:
    spec = PRODUCT_COLLECTIONS[path]

    def text(value: Any) -> str:
        return xml_escape(clean(value))

    def attr(value: Any) -> str:
        return xml_escape(clean(value), {'"': "&quot;", "'": "&#39;"})

    def absolute(value: Any) -> str:
        raw = clean(value)
        if raw.startswith(("https://", "http://")) or not raw:
            return raw
        return origin + (raw if raw.startswith("/") else "/" + raw)

    colours = []
    for product in members:
        colour = single_colour(product)
        if colour and colour.casefold() not in (c.casefold() for c in colours):
            colours.append(colour)
    canonical = origin + path
    count = len(members)
    description = (
        f"All {count} {spec['family']} listings on Vibe4You"
        + (f" in {', '.join(colours[:8])}" if colours else "")
        + ". Compare prices and photos, then open the exact colour or model you want."
    )[:300]
    cards = []
    items = []
    for index, product in enumerate(members):
        label = collection_link_label(product)
        url = origin + "/product/" + clean(product.get("slug"))
        image = absolute(product.get("thumbnail") or (product.get("images") or [""])[0])
        price = rupees_text(product.get("price"))
        if price and product.get("gstExtra"):
            price += " + GST"
        model = product_mpn(product)
        cards.append(
            f'<a class="card" href="{attr(url)}">'
            + (f'<img src="{attr(image)}" alt="{attr(label)}" loading="lazy" decoding="async">' if image else "")
            + f'<span class="name">{text(label)}</span>'
            + (f'<span class="model">Model {text(model)}</span>' if model else "")
            + (f'<span class="price">{text(price)}</span>' if price else "")
            + "</a>"
        )
        items.append({"@type": "ListItem", "position": index + 1, "url": url, "name": label})
    structured = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "CollectionPage", "@id": canonical + "#page", "url": canonical,
                "name": spec["heading"], "description": description,
                "isPartOf": {"@type": "WebSite", "@id": origin + "/#website", "name": "Vibe4You", "url": origin + "/"},
            },
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Vibe4You", "item": origin + "/"},
                    {"@type": "ListItem", "position": 2, "name": spec["family"], "item": canonical},
                ],
            },
            {"@type": "ItemList", "name": spec["heading"], "numberOfItems": count, "itemListElement": items},
        ],
    }
    structured_json = (
        json.dumps(structured, separators=(",", ":"), ensure_ascii=False)
        .replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    )
    related_path, related_label = spec["related"]
    body_cards = "".join(cards) or '<p>No listings are published right now.</p>'
    # An empty collection is kept out of search (and out of the sitemap).
    robots = "index,follow,max-image-preview:large" if count else "noindex,follow"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{text(spec["title"])}</title>
<meta name="description" content="{attr(description)}">
<meta name="robots" content="{robots}">
<link rel="canonical" href="{attr(canonical)}">
<meta property="og:type" content="website">
<meta property="og:title" content="{attr(spec["title"])}">
<meta property="og:description" content="{attr(description)}">
<meta property="og:url" content="{attr(canonical)}">
<link rel="icon" href="/favicon.svg">
<script type="application/ld+json">{structured_json}</script>
<style>
:root{{font-family:Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;color:#171717;background:#f7f7f7}}*{{box-sizing:border-box}}body{{margin:0}}a{{color:inherit;text-decoration:none}}header{{background:#111;color:#fff}}.nav{{max-width:1180px;margin:auto;padding:16px;display:flex;justify-content:space-between;gap:12px}}.brand{{font-size:22px;font-weight:900}}.brand b{{color:#b7f34a}}.hero{{max-width:1180px;margin:auto;padding:32px 16px 40px}}h1{{font-size:clamp(28px,5vw,48px);line-height:1.08;margin:0 0 12px}}.intro{{color:#d5d5d5;line-height:1.6;max-width:760px;margin:0}}main{{max-width:1180px;margin:auto;padding:28px 16px 56px}}.grid{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}}.card{{background:#fff;border:1px solid #e5e5e5;border-radius:16px;padding:12px;display:flex;flex-direction:column;gap:6px}}.card img{{width:100%;aspect-ratio:1/1;object-fit:contain;background:#f2f2f2;border-radius:10px}}.name{{font-weight:800;font-size:14px;line-height:1.35}}.model{{font-size:12px;color:#666}}.price{{font-weight:900}}.more{{margin-top:28px;display:flex;flex-wrap:wrap;gap:10px}}.more a{{background:#fff;border:1px solid #ddd;border-radius:999px;padding:9px 13px;font-size:13px;font-weight:700}}@media(max-width:900px){{.grid{{grid-template-columns:repeat(3,1fr)}}}}@media(max-width:600px){{.grid{{grid-template-columns:repeat(2,1fr);gap:10px}}}}
</style>
</head>
<body>
<header><nav class="nav"><a class="brand" href="{attr(origin)}/">Vibe<b>4You</b></a><a href="{attr(origin)}/products">All products</a></nav>
<div class="hero"><h1>{text(spec["heading"])}</h1><p class="intro">{text(description)}</p></div></header>
<main><div class="grid">{body_cards}</div>
<nav class="more"><a href="{attr(origin + related_path)}">{text(related_label)}</a><a href="{attr(origin)}/products">Browse the full catalogue</a></nav></main>
</body>
</html>"""


def family_links_html(product: dict[str, Any], members: list[dict[str, Any]], origin: str, collection_path: str) -> str:
    """'Other colours' links for the server-rendered product shell."""
    others = [member for member in members if member.get("slug") != product.get("slug")]
    if not others:
        return ""

    def attr(value: Any) -> str:
        return xml_escape(clean(value), {'"': "&quot;", "'": "&#39;"})

    family = PRODUCT_COLLECTIONS[collection_path]["family"]
    links = "".join(
        f'<li><a href="{attr(origin + "/product/" + clean(other.get("slug")))}">{xml_escape(collection_link_label(other))}</a></li>'
        for other in others[:40]
    )
    return (
        f'<nav aria-label="Other colours and models"><h2>Other {xml_escape(family)} colours and models</h2>'
        f'<ul>{links}</ul><a href="{attr(origin + collection_path)}">All {xml_escape(family)} watches</a></nav>'
    )


# ---------------------------------------------------------------------------
# Slugs
# ---------------------------------------------------------------------------


def slug_stem(name: Any, *, max_words: int = 10, max_chars: int = 60) -> str:
    """Short slug stem from the product NAME only (mirrors styledash_shops)."""
    value = str(name or "")
    # Cut at the first sentence end ("favorite! The slim ...") but not after
    # short abbreviations such as "No. 1"; also at " | " / bullets / newlines.
    value = re.split(r"(?<=[a-z]{4})[.!?](?:\s|$)|\s[|•]\s|\n", value, maxsplit=1, flags=re.IGNORECASE)[0]
    words = [word for word in re.sub(r"[^a-z0-9]+", " ", value.casefold()).split() if word]
    stem = ""
    for word in words[:max_words]:
        candidate = f"{stem}-{word}" if stem else word
        if len(candidate) > max_chars:
            break
        stem = candidate
    return stem or (words[0][:max_chars] if words else "")
