"""Whole-rupee customer prices: the price a customer sees is the price in the catalogue the payment code reads,
rounded DOWN to a whole rupee, never above the old (paise) price, never above MRP, never below the shop's own price."""
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from scripts.styledash_shops import ShopWorkflow, _customer_price_paise

from server.tests import test_shop_workflow as fixture


class RoundingFunction(unittest.TestCase):
    def test_examples(self):
        self.assertEqual(_customer_price_paise(66500), 69800)        # 665.00 + 5% = 698.25 -> 698
        self.assertEqual(_customer_price_paise(100000), 105000)      # already whole: unchanged
        self.assertEqual(_customer_price_paise(1500), 1500)          # 15.00 + 0.75 = 15.75 -> 15 (the shop's own price)
        self.assertEqual(_customer_price_paise(159900), 167800)      # 1599.00 + 79.95 = 1678.95 -> 1678
        self.assertEqual(_customer_price_paise(999, 0), 1000)        # 0% commission on a fractional shop price: never below it

    def test_never_a_fraction_never_a_rupee_off_and_never_below_the_shop_price(self):
        for override in (None, 0, 100, 250, 500, 1000, 2500):
            for shop in list(range(100, 5_000, 7)) + list(range(5_000, 500_000, 1_013)):
                rate = 500 if override is None else override
                old = shop + ((shop * rate + 5_000) // 10_000)               # the previous (paise) customer price
                new = _customer_price_paise(shop, override)
                self.assertEqual(new % 100, 0, (shop, override))
                self.assertGreaterEqual(new, shop, (shop, override))
                if old - old % 100 >= shop:
                    self.assertEqual(new, old - old % 100, (shop, override))  # rounded DOWN, by less than a rupee
                    self.assertLessEqual(new, old)
                else:
                    self.assertEqual(new, old - old % 100 + 100, (shop, override))   # the only upward case


class PublishedProducts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        path = Path(self.temporary.name) / "styledash.db"
        fixture.create_base_database(path)
        self.store = ShopWorkflow(path)
        self.store.create_draft("user-a", fixture.ShopWorkflowTests.complete_application("Time Shop"))
        app = self.store.submit_application("user-a")
        for target in ("UNDER_REVIEW", "APPROVED", "ACTIVE"):
            app = self.store.admin_transition_application("admin-a", app["id"], target)

    def publish(self, name, price_paise, mrp_paise):
        payload = fixture.ShopWorkflowTests.complete_product(name)
        payload["pricePaise"], payload["originalPricePaise"] = price_paise, mrp_paise
        product = self.store.create_product_draft("user-a", payload)
        product = self.store.submit_product("user-a", product["id"])
        for target in ("UNDER_REVIEW", "APPROVED", "PUBLISHED"):
            product = self.store.admin_transition_product("admin-a", product["id"], target)
        return product["id"]

    def test_page_catalogue_and_payment_prices_agree_and_are_whole(self):
        pid = self.publish("Brooks Shoes", 66500, 100000)                    # shop 665.00 -> customer 698.25 before
        shown = next(p for p in self.store.list_published_products() if p["id"] == pid)
        detail = self.store.get_published_product(pid)
        payment = next(p for p in self.store.payment_catalog_products() if p["id"] == pid)
        self.assertEqual((shown["price"], detail["price"], payment["price"]), (698, 698, 698))
        self.assertEqual(payment["priceSnapshot"]["customerPricePaise"], 69800)
        self.assertEqual(Decimal(str(payment["price"])), Decimal(698))
        self.assertEqual(shown["discount"], 30)                              # (1000-698)/1000 = 30.2% -> 30
        self.assertTrue(all(v["price"] == 698 for v in shown["variants"]))

    def test_price_equal_to_mrp_is_kept_and_cheaper_than_mrp_never_exceeds_it(self):
        a = self.publish("At MRP", 100000, 105000)                           # 1000 + 50 = 1050 = MRP
        b = self.publish("Near MRP", 118900, 124800)                         # 1189 + 59.45 = 1248.45 -> 1248 <= MRP 1248.00
        prices = {p["id"]: p for p in self.store.list_published_products()}
        self.assertEqual(prices[a]["price"], 1050)
        self.assertEqual(prices[b]["price"], 1248)
        for item in prices.values():
            self.assertLessEqual(item["price"], item["originalPrice"])


if __name__ == "__main__":
    unittest.main()
