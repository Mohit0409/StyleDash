"""gtin / mpn: validation, storage, admin setter, public output, feed helpers."""
import sqlite3
import sys
import unittest
from pathlib import Path

from scripts.styledash_security import SecurityError
from scripts.styledash_shops import ShopWorkflow, normalize_gtin, normalize_mpn

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import seo_catalog  # noqa: E402

import tempfile  # noqa: E402

from server.tests import test_shop_workflow as fixture  # noqa: E402

VALID_13 = "4006381333931"      # valid GS1 check digit
VALID_8 = "96385074"
VALID_12 = "036000291452"


class GtinRules(unittest.TestCase):
    def test_valid_lengths_and_check_digit(self):
        for good in (VALID_8, VALID_12, VALID_13, "00012345600012"):
            self.assertEqual(normalize_gtin(good), good, good)
            self.assertEqual(seo_catalog.valid_gtin(good), good, good)

    def test_rejects_bad_input(self):
        for bad in ("123", "12345678901", "4006381333930", "49718500188A1", "४९७१८५००१८८९१", 4006381333931, "1" * 15):
            with self.assertRaises(ValueError, msg=repr(bad)):
                normalize_gtin(bad)
            if isinstance(bad, str):
                self.assertEqual(seo_catalog.valid_gtin(bad), "", bad)

    def test_placeholders_are_refused(self):
        for bad in ("0" * 8, "0" * 12, "0" * 13, "0" * 14):
            with self.assertRaises(ValueError, msg=bad):
                normalize_gtin(bad)
            self.assertEqual(seo_catalog.valid_gtin(bad), "", bad)
        for bad in ("N/A", "n a", "None", "default", "Unknown", "TBD", "0", "000", "-", "0-0"):
            with self.assertRaises(ValueError, msg=bad):
                normalize_mpn(bad)
        for good in ("F-91W-1", "MW-240-1E2V", "A168WG-9", "0A-1"):
            self.assertEqual(normalize_mpn(good), good)
            self.assertFalse(seo_catalog.mpn_is_placeholder(good), good)
        self.assertTrue(seo_catalog.mpn_is_placeholder("N/A"))

    def test_placeholder_sets_agree(self):
        from scripts.styledash_shops import _MPN_PLACEHOLDERS as shop_set
        self.assertEqual(set(shop_set), set(seo_catalog._MPN_PLACEHOLDERS))

    def test_blank_is_none_never_empty_string(self):
        for blank in (None, "", "   "):
            self.assertIsNone(normalize_gtin(blank))
            self.assertIsNone(normalize_mpn(blank))

    def test_mpn_format(self):
        self.assertEqual(normalize_mpn("  F-91W-1  "), "F-91W-1")
        self.assertEqual(normalize_mpn("MRW-200H-1B2V"), "MRW-200H-1B2V")
        for bad in ("<script>", "A" * 71, "-X", "a;b"):
            with self.assertRaises(ValueError, msg=bad):
                normalize_mpn(bad)


class StoredIdentifiers(unittest.TestCase):
    """Uses the shop-workflow fixture helpers on a temporary database."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary.name) / "styledash.db"
        fixture.create_base_database(self.path)
        self.store = ShopWorkflow(self.path)

    def tearDown(self):
        self.temporary.cleanup()

    complete_application = staticmethod(fixture.ShopWorkflowTests.complete_application)
    complete_product = staticmethod(fixture.ShopWorkflowTests.complete_product)

    def assert_error(self, code, callback):
        with self.assertRaises(SecurityError) as caught:
            callback()
        self.assertEqual(caught.exception.code, code)

    def create_active_shop(self, user_id, name):
        self.store.create_draft(user_id, self.complete_application(name))
        application = self.store.submit_application(user_id)
        for target in ("UNDER_REVIEW", "APPROVED", "ACTIVE"):
            application = self.store.admin_transition_application("admin-a", application["id"], target)
        return application

    def published(self, name="Casio Test Watch"):
        self.create_active_shop("user-a", "Watch Shop " + name)
        product = self.store.create_product_draft("user-a", self.complete_product(name))
        product = self.store.submit_product("user-a", product["id"])
        for target in ("UNDER_REVIEW", "APPROVED", "PUBLISHED"):
            product = self.store.admin_transition_product("admin-a", product["id"], target)
        return product["id"]

    def public(self, product_id):
        return next(p for p in self.store.list_published_products() if p["id"] == product_id)

    def test_existing_products_have_no_identifiers_anywhere(self):
        pid = self.published()
        self.assertNotIn("gtin", self.public(pid))
        self.assertNotIn("mpn", self.public(pid))
        admin = next(p for p in self.store.admin_list_products("admin-a") if p["id"] == pid)
        self.assertIsNone(admin["gtin"])
        self.assertIsNone(admin["mpn"])

    def test_admin_saves_and_public_shows_only_set_values(self):
        pid = self.published()
        self.store.admin_set_product_identifiers("admin-a", pid, VALID_13, None)
        public = self.public(pid)
        self.assertEqual(public["gtin"], VALID_13)
        self.assertNotIn("mpn", public)
        self.store.admin_set_product_identifiers("admin-a", pid, "", "F-91W-1")
        public = self.public(pid)
        self.assertNotIn("gtin", public)
        self.assertEqual(public["mpn"], "F-91W-1")
        self.assertEqual(self.store.get_published_product(pid)["mpn"], "F-91W-1")

    def test_invalid_values_are_rejected_and_nothing_changes(self):
        pid = self.published()
        self.assert_error(
            "invalid_product_identifier",
            lambda: self.store.admin_set_product_identifiers("admin-a", pid, "4006381333930", "OK-1"),
        )
        self.assertNotIn("mpn", self.public(pid))

    def test_non_admin_and_unknown_product(self):
        pid = self.published()
        with self.assertRaises(SecurityError):
            self.store.admin_set_product_identifiers("user-a", pid, VALID_13, None)
        self.assert_error(
            "product_not_found",
            lambda: self.store.admin_set_product_identifiers("admin-a", "shopprod_nope", VALID_13, None),
        )

    def test_values_survive_a_seller_edit_and_orders_data_untouched(self):
        pid = self.published()
        before = self.public(pid)
        self.store.admin_set_product_identifiers("admin-a", pid, VALID_13, "F-91W-1")
        after = self.public(pid)
        for key in ("price", "originalPrice", "name", "slug", "variants"):
            self.assertEqual(before[key], after[key], key)
        self.store.admin_update_product("admin-a", pid, {"deliveryType": "both"})
        self.assertEqual(self.public(pid)["gtin"], VALID_13)

    def test_migration_is_additive_nullable_and_idempotent(self):
        ShopWorkflow(self.path)  # second start must not fail
        db = sqlite3.connect(self.path)
        info = {r[1]: r for r in db.execute("PRAGMA table_info(shop_product_submissions)")}
        for name in ("gtin", "mpn"):
            self.assertIn(name, info)
            self.assertEqual(info[name][3], 0, "must be nullable")   # notnull
            self.assertIsNone(info[name][4])                          # no default
        self.assertEqual(db.execute("SELECT COUNT(*) FROM shop_schema_migrations WHERE version=13").fetchone()[0], 1)
        db.close()


class FeedHelpers(unittest.TestCase):
    def test_gtin_and_mpn_publishing_rules(self):
        self.assertEqual(seo_catalog.product_gtin({"gtin": VALID_13}), VALID_13)
        self.assertEqual(seo_catalog.product_gtin({"gtin": "4006381333930"}), "")
        self.assertEqual(seo_catalog.product_gtin({}), "")
        self.assertEqual(seo_catalog.product_mpn({"mpn": "F-91W-1", "name": "x"}), "F-91W-1")
        # A code guessed from the name is still held back (owner decision 20 Nov 2026).
        self.assertEqual(seo_catalog.product_mpn({"name": "Casio F-91WF-3A", "brand": "Casio"}), "")


if __name__ == "__main__":
    unittest.main()


# --- the feed builder itself, with a stub handler and two product records -----------------

import importlib.util  # noqa: E402
from types import SimpleNamespace  # noqa: E402
from xml.etree import ElementTree as ET  # noqa: E402

_SPEC = importlib.util.spec_from_file_location(
    "watch_feed_server", Path(__file__).resolve().parents[2] / "scripts" / "termux-spa-server.py"
)
SERVER = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(SERVER)
_G = "{http://base.google.com/ns/1.0}"


def _product(pid, name, brand="Casio", sizes=("Default",), colours=("Black",), **extra):
    variants = [
        {"id": f"{pid}-var-{n}", "size": size, "colourName": colour, "stock": 2, "price": 998.55, "images": ["/m/a.webp"]}
        for n, (size, colour) in enumerate(zip(sizes, colours), start=1)
    ]
    base = {
        "id": pid, "slug": pid + "-slug", "name": name, "brand": brand, "department": "unisex",
        "category": "Clothing & Fashion", "subcategory": None, "description": "A fine product, stocked locally.",
        "price": 998.55, "images": ["/m/a.webp"], "variants": variants, "active": True,
        "storeName": "Some Store", "outsideNeemuchDeliveryAvailable": True,
    }
    base.update(extra)
    return base


def build_feed(products):
    fake = SimpleNamespace()
    fake._seo_origin = lambda: "https://shop.example"
    fake._with_live_inventory = lambda items: items
    fake._shops = lambda: SimpleNamespace(list_published_products=lambda: products)
    fake._seo_redirects = lambda: {}
    xml = SERVER.StyleDashRequestHandler._merchant_feed_body(fake)
    items = {}
    for item in ET.fromstring(xml).iter("item"):
        items[item.findtext(_G + "id")] = item
    return items


class FeedOutput(unittest.TestCase):
    def test_gtin_and_mpn_appear_only_when_set_and_valid(self):
        items = build_feed([
            _product("p1", "CASIO MW-240-1E2V Watch", gtin=VALID_13, mpn="MW-240-1E2V"),
            _product("p2", "CASIO W-218H Watch"),
            _product("p3", "CASIO LA-20WH Watch", gtin="4006381333930", mpn=""),
        ])
        self.assertEqual(items["p1"].findtext(_G + "gtin"), VALID_13)
        self.assertEqual(items["p1"].findtext(_G + "mpn"), "MW-240-1E2V")
        for blank in ("p2", "p3"):
            self.assertIsNone(items[blank].find(_G + "gtin"), blank)
            self.assertIsNone(items[blank].find(_G + "mpn"), blank)

    def test_barcode_and_model_are_not_repeated_on_variant_items(self):
        two = _product("m1", "CASIO MW-240-1E2V Watch", sizes=("Default", "Default"), colours=("Black", "Silver"),
                       gtin=VALID_13, mpn="MW-240-1E2V")
        one = _product("s1", "CASIO F-91W-1 Watch", gtin=VALID_13, mpn="F-91W-1")
        items = build_feed([two, one])
        variant_items = [item for key, item in items.items() if key.startswith("m1")]
        self.assertEqual(len(variant_items), 2)
        for item in variant_items:
            self.assertIsNone(item.find(_G + "gtin"))
            self.assertIsNone(item.find(_G + "mpn"))
            self.assertEqual(item.findtext(_G + "brand"), "Casio")
        self.assertEqual(items["s1"].findtext(_G + "gtin"), VALID_13)
        self.assertEqual(items["s1"].findtext(_G + "mpn"), "F-91W-1")

    def test_stored_placeholder_model_is_not_published(self):
        items = build_feed([_product("n1", "CASIO F-91W-1 Watch", mpn="N/A", gtin="0000000000000")])
        self.assertIsNone(items["n1"].find(_G + "mpn"))
        self.assertIsNone(items["n1"].find(_G + "gtin"))

    def test_watch_titles_never_carry_placeholder_words(self):
        items = build_feed([
            _product("w1", "Casio MDV-107D-3AV Analog Watch", sizes=("Default",), colours=("As Shown",)),
            _product("w2", "Casio LWS-2200H Watch", sizes=("One Size",), colours=("Default",)),
            _product("w3", "Fastrack UFO Watch", sizes=("M",), colours=("Black",)),
        ])
        for key in ("w1", "w2", "w3"):
            title = items[key].findtext("title")
            self.assertNotRegex(title.lower(), r"\b(default|one size|as shown|free|standard)\b", title)
        self.assertEqual(items["w1"].findtext("title"), "Casio MDV-107D-3AV Analog Watch")
        self.assertTrue(items["w3"].findtext("title").endswith("Black"))

    def test_real_sizes_stay_for_clothes(self):
        items = build_feed([_product("c1", "Cotton Kurta", brand="Local Loom", sizes=("XL",), colours=("Blue",))])
        self.assertTrue(items["c1"].findtext("title").endswith("XL"), items["c1"].findtext("title"))
