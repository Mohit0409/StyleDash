"""Optional trust information per product: warranty, box contents, originality, GST bill, watch facts, photo labels,
and the admin list of missing information.  Nothing is ever guessed or filled in."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts.styledash_security import SecurityError
from scripts.styledash_shops import ShopWorkflow

from server.tests import test_shop_workflow as fixture

EMPTY = {
    "warrantyPeriod": "", "warrantyType": "", "boxContents": "", "originalityConfirmed": False, "gstBillAvailable": False,
    "caseSize": "", "strapMaterial": "", "waterResistance": "", "movement": "", "photoLabels": {},
}


class ProductTrustInfo(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary.name) / "styledash.db"
        fixture.create_base_database(self.path)
        self.store = ShopWorkflow(self.path)
        self.store.create_draft("user-a", fixture.ShopWorkflowTests.complete_application("Time Shop"))
        app = self.store.submit_application("user-a")
        for target in ("UNDER_REVIEW", "APPROVED", "ACTIVE"):
            app = self.store.admin_transition_application("admin-a", app["id"], target)
        self.app = app

    def tearDown(self):
        self.temporary.cleanup()

    def publish(self, name, category=None, subcategory=None, description=None):
        payload = fixture.ShopWorkflowTests.complete_product(name)
        if category:
            payload["category"] = category
        if subcategory:
            payload["subcategory"] = subcategory
        if description:
            payload["description"] = description
        product = self.store.create_product_draft("user-a", payload)
        product = self.store.submit_product("user-a", product["id"])
        for target in ("UNDER_REVIEW", "APPROVED", "PUBLISHED"):
            product = self.store.admin_transition_product("admin-a", product["id"], target)
        return product["id"]

    def public(self, product_id):
        return next(p for p in self.store.list_published_products() if p["id"] == product_id)

    def save(self, pid, **changes):
        return self.store.admin_set_product_trust_info("admin-a", pid, {**EMPTY, **changes})

    def assert_error(self, code, callback):
        with self.assertRaises(SecurityError) as caught:
            callback()
        self.assertEqual(caught.exception.code, code)

    def watch(self):
        return self.publish("Casio Test Watch", category="Accessories", subcategory="Watches")

    def test_nothing_is_shown_until_something_is_entered(self):
        pid = self.publish("Plain Kurta")
        public = self.public(pid)
        for key in ("warrantyPeriod", "warrantyType", "boxContents", "originalityConfirmed", "gstBillAvailable", "watchSpecs", "photoLabels"):
            self.assertNotIn(key, public)

    def test_only_completed_fields_are_public(self):
        pid = self.watch()
        self.save(pid, warrantyPeriod="1 year", warrantyType="brand", originalityConfirmed=True, caseSize="43 mm")
        public = self.public(pid)
        self.assertEqual(public["warrantyPeriod"], "1 year")
        self.assertEqual(public["warrantyType"], "brand")
        self.assertIs(public["originalityConfirmed"], True)
        self.assertEqual(public["watchSpecs"], {"caseSize": "43 mm"})
        for absent in ("gstBillAvailable", "boxContents"):
            self.assertNotIn(absent, public)
        self.assertEqual(self.store.get_published_product(pid)["watchSpecs"], {"caseSize": "43 mm"})

    def test_placeholders_are_not_stored_and_blank_clears(self):
        pid = self.watch()
        self.save(pid, warrantyPeriod="Not specified", boxContents="N/A", movement="none")
        self.assertNotIn("warrantyPeriod", self.public(pid))
        db = sqlite3.connect(self.path)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM product_trust_info").fetchone()[0], 0)   # an empty record leaves no row
        self.save(pid, boxContents="Watch\n  Warranty card  \n\nManual")
        self.assertEqual(self.public(pid)["boxContents"], "Watch\nWarranty card\nManual")
        self.save(pid)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM product_trust_info").fetchone()[0], 0)
        self.assertNotIn("boxContents", self.public(pid))
        db.close()

    def test_validation(self):
        pid = self.watch()
        self.assert_error("invalid_product_trust_info", lambda: self.save(pid, warrantyType="lifetime"))
        self.assert_error("invalid_product_trust_info", lambda: self.save(pid, warrantyPeriod="x" * 41))
        self.assert_error("invalid_product_trust_info", lambda: self.save(pid, boxContents="x" * 501))
        self.assert_error("invalid_product_trust_info", lambda: self.save(pid, originalityConfirmed="yes"))
        self.assert_error("invalid_product_trust_info", lambda: self.save(pid, movement="a\x00b"))
        self.assert_error("invalid_product_trust_info", lambda: self.store.admin_set_product_trust_info("admin-a", pid, {"warrantyPeriod": "1 year"}))
        self.assert_error("product_not_found", lambda: self.store.admin_set_product_trust_info("admin-a", "shopprod_nope", dict(EMPTY)))
        with self.assertRaises(SecurityError):
            self.store.admin_set_product_trust_info("user-a", pid, dict(EMPTY))

    def test_watch_facts_only_on_watches(self):
        kurta = self.publish("Plain Kurta")
        self.assert_error("trust_watch_fields_not_allowed", lambda: self.save(kurta, caseSize="43 mm"))
        self.save(kurta, warrantyPeriod="6 months", warrantyType="seller")      # the general fields are fine on anything
        self.assertEqual(self.public(kurta)["warrantyType"], "seller")

    def test_photo_labels_must_match_the_products_own_photos(self):
        pid = self.watch()
        images = self.public(pid)["images"]
        self.assertTrue(images)
        self.assert_error("invalid_product_trust_info", lambda: self.save(pid, photoLabels={"/media/product-images/other.webp": "Box"}))
        self.assert_error("invalid_product_trust_info", lambda: self.save(pid, photoLabels={images[0]: "Selfie"}))
        self.save(pid, photoLabels={images[0]: "Box"})
        self.assertEqual(self.public(pid)["photoLabels"], {images[0]: "Box"})
        self.save(pid, photoLabels={images[0]: "Product"})                       # "Product" is stored but never badged
        self.assertNotIn("photoLabels", self.public(pid))
        form = self.store.admin_get_product_trust_info("admin-a", pid)
        self.assertEqual(form["info"]["photoLabels"], {images[0]: "Product"})
        self.assertTrue(form["product"]["isWatch"])
        self.assertEqual(form["photoLabels"], ["Product", "Box", "Tag", "Warranty card"])

    def test_missing_information_list(self):
        thin = self.publish("Plain Kurta", description="Short text here.")
        full = self.publish(
            "Detailed Watch", category="Accessories", subcategory="Watches",
            description=" ".join(["word"] * 30),
        )
        self.save(full, warrantyPeriod="1 year", boxContents="Watch and box")
        result = self.store.admin_trust_gaps("admin-a")
        by_id = {p["id"]: p for p in result["products"]}
        self.assertEqual(set(by_id[thin]["missing"]), {"noWarranty", "thinDescription", "noBoxContents", "fewPhotos"})
        self.assertEqual(by_id[full]["missing"], ["fewPhotos"]) if full in by_id else None
        self.assertEqual(result["counts"]["noWarranty"], 1)
        self.assertEqual(result["counts"]["noBoxContents"], 1)
        self.assertEqual(result["counts"]["thinDescription"], 1)
        only = self.store.admin_trust_gaps("admin-a", gap="noWarranty")
        self.assertEqual([p["id"] for p in only["products"]], [thin])
        self.assertEqual(self.store.admin_trust_gaps("admin-a", query="nothing like this")["matching"], 0)
        self.assertEqual(self.store.admin_trust_gaps("admin-a", shop="other-shop")["total"], 0)
        self.assertEqual(self.store.admin_trust_gaps("admin-a", page=2, page_size=1)["page"], 2)
        self.assert_error("invalid_trust_gap_filter", lambda: self.store.admin_trust_gaps("admin-a", gap="bogus"))
        with self.assertRaises(SecurityError):
            self.store.admin_trust_gaps("user-a")

    def test_catalogue_version_changes_and_migration_is_idempotent_and_additive(self):
        pid = self.watch()
        before = {k: v for k, v in self.public(pid).items()}
        v0 = self.store.catalog_version()
        self.save(pid, warrantyPeriod="1 year")
        self.assertNotEqual(v0, self.store.catalog_version())
        ShopWorkflow(self.path)
        db = sqlite3.connect(self.path)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM shop_schema_migrations WHERE version=15").fetchone()[0], 1)
        db.close()
        after = self.public(pid)
        changed = {k for k in set(before) | set(after) if before.get(k) != after.get(k)}
        self.assertEqual(changed, {"warrantyPeriod"})       # nothing else about the product moved (price, name, variants ...)


if __name__ == "__main__":
    unittest.main()
