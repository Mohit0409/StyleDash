"""Product recommendations for the public shop: current deals that suit what a customer is looking at or buying.

Read only. It ranks the published catalogue it is given and returns a small, public description of the chosen
products. Nothing here changes a price: a "deal" is the saving the shop owner already set (original price above the
selling price). No customer information is used or stored.
"""
from __future__ import annotations

import re
import threading
import time
from typing import Any, Callable, Iterable

MIN_SAVING_PERCENT = 10
STRONG_SAVING_PERCENT = 25
DEFAULT_LIMIT = 6
MAX_LIMIT = 12
MAX_REFERENCES = 30
MAX_ANCHORS = 10
MAX_PER_KIND = 2
MAX_PER_STORE = 4
MAX_SUBTOTAL = 10_000_000
CACHE_SECONDS = 60.0
RETRY_SECONDS = 5.0
STALE_LIMIT_SECONDS = 600.0

_REFERENCE = re.compile(r"[A-Za-z0-9_-]{1,200}")
_ADULT = frozenset({"men", "women"})
# Health items are offered only beside the same category; intimate items only beside intimate items of that category.
_HEALTH = frozenset({"health & pharmacy", "health & nutrition"})
_ALWAYS_INTIMATE = re.compile(r"\b(condoms?|contracepti\w*|durex|manforce|skore|viagra)\b", re.IGNORECASE)
# These words only mean an intimate item in the categories below ("brief case", "thong sandals", "engine lubricant",
# "sanitary ware" and "boxer dog toy" elsewhere do not).
_INTIMATE_IN_CATEGORY = re.compile(
    r"\b(lubricants?|lubes?|pregnancy|sanitary|menstrual|period|tampons?|whisper|stayfree|sofy|napkins?|innerwear|"
    r"underwear|lingerie|bras?|bralettes?|brassieres?|shapewear|camisoles?|bikinis?|panty|panties|briefs|boxers?|trunks|"
    r"thongs?|intimate|sexual|adult diapers?)\b", re.IGNORECASE,
)
_INTIMATE_CATEGORIES = _HEALTH | {"beauty & personal care", "clothing & fashion", "general store", "groceries", ""}
# What may sit beside a child's item or a toy.
_CHILD_CATEGORIES = frozenset({"toys & games", "baby care"})
_CHILD_COMPANIONS = _CHILD_CATEGORIES | {"stationery & books"}


class RecommendationError(ValueError):
    """The request is not a valid recommendation request."""


class CatalogueUnavailable(RuntimeError):
    """The catalogue could not be loaded and there is no recent copy to use."""


def parse_request(query: dict[str, list[str]]) -> dict[str, Any]:
    """Validate a parsed query string: for=<ids or slugs, comma separated> & subtotal=<rupees> & limit=<n>."""
    if set(query) - {"for", "subtotal", "limit"} or any(len(values) != 1 for values in query.values()):
        raise RecommendationError("unexpected parameters")
    references: list[str] = []
    raw = query.get("for", [""])[0]
    if raw:
        references = raw.split(",")
        if len(references) > MAX_REFERENCES or not all(_REFERENCE.fullmatch(value) for value in references):
            raise RecommendationError("invalid product reference")

    def whole(name: str, default: int | None, low: int, high: int) -> int | None:
        if name not in query:
            return default
        text = query[name][0]
        if not re.fullmatch(r"[0-9]{1,9}", text) or not low <= int(text) <= high:
            raise RecommendationError(f"invalid {name}")
        return int(text)

    return {
        "references": references,
        "subtotal": whole("subtotal", None, 0, MAX_SUBTOTAL),
        "limit": whole("limit", DEFAULT_LIMIT, 1, MAX_LIMIT),
    }


class CatalogueCache:
    """Keeps the prepared catalogue for a short time, so recommendations never add a catalogue read per visitor.

    When the copy is old, ONE caller reloads it while everyone else is answered at once from the previous copy. A failed
    load is not retried for a few seconds; a previous copy is used for a limited time, otherwise the answer is
    "unavailable" immediately."""

    def __init__(self, seconds: float = CACHE_SECONDS, clock: Callable[[], float] = time.monotonic) -> None:
        self._seconds = seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._value: Any = None
        self._loaded = 0.0
        self._retry_at = 0.0

    def _fresh(self) -> bool:
        return self._value is not None and self._clock() - self._loaded < self._seconds

    def _previous(self) -> Any:
        if self._value is None or self._clock() - self._loaded > STALE_LIMIT_SECONDS:
            raise CatalogueUnavailable("the product list is temporarily unavailable")
        return self._value

    def get(self, load: Callable[[], Any]) -> Any:
        if self._fresh():
            return self._value
        previous = self._value
        if previous is not None and self._clock() - self._loaded <= STALE_LIMIT_SECONDS:
            if not self._lock.acquire(blocking=False):
                return previous
        elif self._clock() < self._retry_at:
            raise CatalogueUnavailable("the product list is temporarily unavailable")
        else:
            self._lock.acquire()
        try:
            if self._fresh():
                return self._value
            if self._clock() < self._retry_at:
                return self._previous()
            try:
                value = load()
            except Exception as error:
                self._retry_at = self._clock() + RETRY_SECONDS
                print(f"Vibe4You recommendations catalogue load failed error={type(error).__name__}", flush=True)
                return self._previous()
            self._value, self._loaded = value, self._clock()
            return value
        finally:
            self._lock.release()


class VersionedValue:
    """A value read again only when the catalogue's version number changes (any product or shop change bumps it)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._version: Any = None
        self._value: Any = None

    def get(self, version: Any, load: Callable[[], Any]) -> Any:
        with self._lock:
            if self._value is None or version != self._version:
                self._value, self._version = load(), version
            return self._value


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    return float(value) if 0 < value < MAX_SUBTOTAL else 0.0


def saving_percent(price: Any, original: Any) -> int:
    """Whole percent saved, rounded DOWN so a saving is never overstated; 0 when there is no real saving."""
    now, before = _number(price), _number(original)
    if not now or before <= now:
        return 0
    return int((round(before * 100) - round(now * 100)) * 100 // round(before * 100))


def _buyable(product: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        variant for variant in product.get("variants") or []
        if isinstance(variant, dict) and variant.get("id") and _number(variant.get("stock"))
    ]


def _text(product: dict[str, Any], key: str) -> str:
    return str(product.get(key) or "").strip().casefold()


def _traits(product: dict[str, Any]) -> dict[str, Any]:
    category, department = _text(product, "category"), _text(product, "department")
    words = " ".join(str(product.get(key) or "") for key in ("name", "category", "subcategory"))
    return {
        "vendor": str(product.get("vendorId") or ""), "category": category, "sub": _text(product, "subcategory"),
        "department": department,
        "intimate": bool(_ALWAYS_INTIMATE.search(words)
                         or (category in _INTIMATE_CATEGORIES and _INTIMATE_IN_CATEGORY.search(words))),
        "child": department == "kids" or category in _CHILD_CATEGORIES,
    }


def _suits(anchor: dict[str, Any], offer: dict[str, Any]) -> bool:
    """May this offer sit beside this product?"""
    same_category = bool(offer["category"]) and anchor["category"] == offer["category"]
    if offer["intimate"] and not (anchor["intimate"] and same_category):
        return False
    if offer["category"] in _HEALTH and not same_category:
        return False
    one, other = anchor["department"], offer["department"]
    if one in _ADULT and other in _ADULT and one != other:
        return False
    if anchor["child"]:
        return other == "kids" or offer["category"] in _CHILD_COMPANIONS
    return not offer["child"]  # children's items and toys are not offered beside adults' purchases


def _view(product: dict[str, Any]) -> dict[str, Any] | None:
    """The public description of one recommended product, built from a variant that is in stock."""
    variants = _buyable(product)
    if not variants:
        return None
    cheapest = min(variants, key=lambda item: (_number(item.get("price")) or _number(product.get("price")), str(item["id"])))
    price = _number(cheapest.get("price")) or _number(product.get("price"))
    saving = saving_percent(price, product.get("originalPrice"))
    image = product.get("thumbnail") or next(iter(product.get("images") or []), None)
    if saving < MIN_SAVING_PERCENT or not product.get("slug") or not product.get("name"):
        return None
    # "Add" in one tap is only offered when there is nothing for the customer to choose.
    single = len(product.get("variants") or []) == 1
    return {
        "id": product["id"],
        "slug": product["slug"],
        "name": product["name"],
        "image": image if isinstance(image, str) else None,
        "storeName": product.get("storeName") or "",
        "price": price,
        "originalPrice": _number(product.get("originalPrice")),
        "savingPercent": saving,
        "variantId": cheapest["id"] if single else None,
        "needsChoice": not single,
    }


def prepare(products: list[dict[str, Any]]) -> dict[str, Any]:
    """Done once per catalogue load, so that answering a visitor is cheap: product traits by id and slug, and the
    ready-made views of every product that is a deal."""
    references: dict[str, tuple[str, dict[str, Any]]] = {}
    offers: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    for product in products:
        identifier = product.get("id")
        if not identifier or product.get("active") is not True:
            continue
        traits = _traits(product)
        references[str(identifier)] = (str(identifier), traits)
        if product.get("slug"):
            references[str(product["slug"])] = (str(identifier), traits)
        view = _view(product)
        if view is not None:
            offers.append((str(identifier), traits, view))
    return {"references": references, "offers": offers}


def _relevance(anchor: dict[str, Any], offer: dict[str, Any]) -> int:
    score = 0
    if anchor["vendor"] and anchor["vendor"] == offer["vendor"]:
        score += 40  # one store, one parcel
    if anchor["category"] and anchor["category"] == offer["category"]:
        score += 35
        if anchor["sub"] and anchor["sub"] == offer["sub"]:
            score += 10
    if anchor["department"] and anchor["department"] == offer["department"]:
        score += 10
    return score


def recommend(
    catalogue: dict[str, Any], request: dict[str, Any], *, free_delivery_threshold: Any, delivery_fee: Any,
    available: Iterable[str] | None = None, hidden_slugs: Iterable[str] = (),
) -> dict[str, Any]:
    """Deals that suit the referenced products; with a cart below the free delivery amount, items that help reach it.

    `available`: the product ids published right now (anything else in the prepared copy is not offered).
    `hidden_slugs`: product addresses merged into another product, which must not be offered."""
    found = [catalogue["references"][ref] for ref in request["references"] if ref in catalogue["references"]]
    excluded = {identifier for identifier, _traits_ in found}
    anchors = [traits for _identifier, traits in found][:MAX_ANCHORS]
    allowed = None if available is None else set(available)
    hidden = set(hidden_slugs)
    threshold, fee = _number(free_delivery_threshold), _number(delivery_fee)
    subtotal = request.get("subtotal")
    gap = threshold - subtotal if subtotal and threshold and subtotal < threshold else 0
    ranked: list[tuple[float, str, dict[str, Any], dict[str, Any]]] = []
    for identifier, traits, view in catalogue["offers"]:
        if identifier in excluded or (allowed is not None and identifier not in allowed) or view["slug"] in hidden:
            continue
        if anchors:
            beside = [anchor for anchor in anchors if _suits(anchor, traits)]
            if not beside:
                continue
        elif traits["intimate"] or traits["category"] in _HEALTH:
            continue
        saving = view["savingPercent"]
        score = float(min(saving, 60) + (15 if saving >= STRONG_SAVING_PERCENT else 0))
        if anchors:
            score += max(_relevance(anchor, traits) for anchor in beside)
        if gap and view["price"] >= gap:
            # reaches free delivery on its own: the smaller the amount spent beyond that, the better
            score += 80 - min(70.0, (view["price"] - gap) / 5)
        ranked.append((-score, identifier, traits, view))
    ranked.sort(key=lambda row: (row[0], row[1]))
    chosen: list[dict[str, Any]] = []
    kinds: dict[tuple[str, str], int] = {}
    stores: dict[str, int] = {}
    for _score, _identifier, traits, view in ranked:
        kind = (traits["category"], traits["sub"])
        store = traits["vendor"]
        if kinds.get(kind, 0) >= MAX_PER_KIND or stores.get(store, 0) >= MAX_PER_STORE:
            continue
        kinds[kind] = kinds.get(kind, 0) + 1
        stores[store] = stores.get(store, 0) + 1
        chosen.append(dict(view))
        if len(chosen) >= request["limit"]:
            break
    return {
        "products": chosen,
        "delivery": {"freeFrom": threshold, "fee": fee, "addForFree": round(gap, 2)},
    }
