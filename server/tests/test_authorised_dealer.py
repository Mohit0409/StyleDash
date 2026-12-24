"""Authorised dealer settings (per shop + brand, off by default, private proof) and seller details."""
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.styledash_security import SecurityError
from scripts.styledash_shops import ShopWorkflow

from server.tests import test_shop_workflow as fixture


class AuthorisedDealerAndSeller(unittest.TestCase):
    def setUp(self):
        # The owner switched SELLER_DETAILS_LINK off by default; these tests exercise the switched-ON behaviour.
        patcher = mock.patch.dict(os.environ, {"STYLEDASH_SELLER_DETAILS_LINK": "on"})
        patcher.start()
        self.addCleanup(patcher.stop)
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

    def active_shop(self, user_id, name):
        self.store.create_draft(user_id, self.complete_application(name))
        application = self.store.submit_application(user_id)
        for target in ("UNDER_REVIEW", "APPROVED", "ACTIVE"):
            application = self.store.admin_transition_application("admin-a", application["id"], target)
        return application

    def publish(self, user_id, name, brand):
        payload = self.complete_product(name)
        payload["brand"] = brand
        product = self.store.create_product_draft(user_id, payload)
        product = self.store.submit_product(user_id, product["id"])
        for target in ("UNDER_REVIEW", "APPROVED", "PUBLISHED"):
            product = self.store.admin_transition_product("admin-a", product["id"], target)
        return product["id"]

    def public(self, product_id):
        return next(p for p in self.store.list_published_products() if p["id"] == product_id)

    def setting(self, shop, brand, enabled=True, fixed=True, proof="Dealer letter 2026-12, folder A"):
        return self.store.admin_set_authorised_dealer("admin-a", shop["id"], brand, enabled, fixed, proof)

    # ---------------------------------------------------------------- authorised dealer
    def test_off_by_default_and_listed_for_the_admin(self):
        shop = self.active_shop("user-a", "Time Shop")
        pid = self.publish("user-a", "Casio Watch One", "Casio")
        self.assertNotIn("authorisedDealer", self.public(pid))
        overview = self.store.admin_authorised_dealer_overview("admin-a")
        row = next(d for d in overview["dealers"] if d["applicationId"] == shop["id"])
        self.assertEqual((row["brand"], row["enabled"], row["supplierFixed"], row["proofReference"]), ("Casio", False, False, ""))

    def test_turning_it_on_needs_a_fixed_supplier_and_a_private_proof(self):
        shop = self.active_shop("user-a", "Time Shop")
        pid = self.publish("user-a", "Casio Watch One", "Casio")
        self.assert_error("authorised_dealer_needs_proof", lambda: self.setting(shop, "Casio", fixed=False))
        self.assert_error("authorised_dealer_needs_proof", lambda: self.setting(shop, "Casio", proof="  "))
        self.assertNotIn("authorisedDealer", self.public(pid))

    def test_on_shows_only_for_that_shop_and_brand_and_never_leaks_the_proof(self):
        shop = self.active_shop("user-a", "Time Shop")
        casio = self.publish("user-a", "Casio Watch One", "Casio")
        other_brand = self.publish("user-a", "Titan Watch One", "Titan")
        self.setting(shop, "casio")                      # brand matching ignores case
        self.assertTrue(self.public(casio)["authorisedDealer"])
        self.assertTrue(self.store.get_published_product(casio)["authorisedDealer"])
        self.assertTrue(self.store.list_store_published_products(shop["id"])[0].get("authorisedDealer")
                        or any(p.get("authorisedDealer") for p in self.store.list_store_published_products(shop["id"])))
        self.assertNotIn("authorisedDealer", self.public(other_brand))
        everything = json.dumps(self.store.list_published_products()) + json.dumps(self.store.get_published_product(casio))
        self.assertNotIn("Dealer letter", everything)
        self.assertNotIn("proof", everything.lower())

    def test_a_second_shop_with_the_same_brand_is_not_covered(self):
        first = self.active_shop("user-a", "Time Shop")
        second = self.active_shop("user-b", "Other Watches")
        mine = self.publish("user-a", "Casio Watch One", "Casio")
        theirs = self.publish("user-b", "Casio Watch Two", "Casio")
        self.setting(first, "Casio")
        self.assertTrue(self.public(mine).get("authorisedDealer"))
        self.assertNotIn("authorisedDealer", self.public(theirs))
        self.assertTrue(second["id"] != first["id"])

    def test_off_again_hides_it_and_the_catalogue_version_changes(self):
        shop = self.active_shop("user-a", "Time Shop")
        pid = self.publish("user-a", "Casio Watch One", "Casio")
        v0 = self.store.catalog_version()
        self.setting(shop, "Casio")
        v1 = self.store.catalog_version()
        self.setting(shop, "Casio", enabled=False, fixed=False, proof="")
        v2 = self.store.catalog_version()
        self.assertTrue(v0 != v1 and v1 != v2)
        self.assertNotIn("authorisedDealer", self.public(pid))

    def test_only_real_brands_of_that_shop_and_only_admins(self):
        shop = self.active_shop("user-a", "Time Shop")
        self.publish("user-a", "Casio Watch One", "Casio")
        self.assert_error("authorised_dealer_brand_not_found", lambda: self.setting(shop, "Rolex"))
        self.assert_error("invalid_authorised_dealer", lambda: self.setting(shop, "Not specified"))
        self.assert_error("invalid_authorised_dealer",
                          lambda: self.store.admin_set_authorised_dealer("admin-a", shop["id"], "Casio", "yes", True, "x" * 5))
        with self.assertRaises(SecurityError):
            self.store.admin_set_authorised_dealer("user-a", shop["id"], "Casio", True, True, "proof")

    def test_migration_is_additive_idempotent_and_does_not_touch_orders_or_products(self):
        self.active_shop("user-a", "Time Shop")
        pid = self.publish("user-a", "Casio Watch One", "Casio")
        before = {k: v for k, v in self.public(pid).items()}
        ShopWorkflow(self.path)
        db = sqlite3.connect(self.path)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM shop_schema_migrations WHERE version=14").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM authorised_dealer_settings").fetchone()[0], 0)
        db.close()
        after = self.public(pid)
        self.assertEqual(before, after)        # nothing in a product changes until a setting is on

    # ---------------------------------------------------------------- seller details
    def set_contact(self, shop, phone, email):
        db = sqlite3.connect(self.path)
        db.execute("UPDATE vendor_applications SET phone=?,email=? WHERE id=?", (phone, email, shop["id"]))
        db.commit()
        db.close()

    def test_seller_details_need_name_address_and_a_contact_and_nothing_is_guessed(self):
        shop = self.active_shop("user-a", "Time Shop")
        pid = self.publish("user-a", "Casio Watch One", "Casio")
        self.set_contact(shop, "", "")
        self.assertNotIn("sellerDetailsAvailable", self.public(pid))
        self.assert_error("seller_details_unavailable", lambda: self.store.get_seller_details(pid))
        report = self.store.admin_authorised_dealer_overview("admin-a")["sellers"]
        self.assertIn("contact", next(s for s in report if s["applicationId"] == shop["id"])["missing"])
        self.set_contact(shop, "9999912345", "")
        self.assertTrue(self.public(pid)["sellerDetailsAvailable"])
        details = self.store.get_seller_details(pid)
        self.assertEqual(details["name"], "Time Shop")
        self.assertEqual(details["phone"], "9999912345")
        self.assertNotIn("email", details)               # a missing field is omitted, never invented
        self.assertEqual(self.store.get_seller_details(self.store.get_published_product(pid)["slug"])["name"], "Time Shop")
        report = self.store.admin_authorised_dealer_overview("admin-a")["sellers"]
        self.assertEqual(next(s for s in report if s["applicationId"] == shop["id"])["missing"], [])

    def test_default_is_off_no_shop_details_leave_the_server(self):
        shop = self.active_shop("user-a", "Time Shop")
        pid = self.publish("user-a", "Casio Watch One", "Casio")
        self.set_contact(shop, "9999912345", "a@example.test")
        env = {k: v for k, v in os.environ.items() if k != "STYLEDASH_SELLER_DETAILS_LINK"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertNotIn("sellerDetailsAvailable", self.public(pid))
            self.assert_error("seller_details_unavailable", lambda: self.store.get_seller_details(pid))
        with mock.patch.dict(os.environ, {"STYLEDASH_SELLER_DETAILS_LINK": ""}):
            self.assertNotIn("sellerDetailsAvailable", self.public(pid))

    def test_switch_off_hides_the_link_and_the_endpoint(self):
        shop = self.active_shop("user-a", "Time Shop")
        pid = self.publish("user-a", "Casio Watch One", "Casio")
        self.set_contact(shop, "9999912345", "a@example.test")
        with mock.patch.dict(os.environ, {"STYLEDASH_SELLER_DETAILS_LINK": "off"}):
            self.assertNotIn("sellerDetailsAvailable", self.public(pid))
            self.assert_error("seller_details_unavailable", lambda: self.store.get_seller_details(pid))

    def test_unknown_or_unpublished_product(self):
        self.assert_error("product_not_found", lambda: self.store.get_seller_details("nope"))
        self.assert_error("invalid_product_request", lambda: self.store.get_seller_details(""))


if __name__ == "__main__":
    unittest.main()
