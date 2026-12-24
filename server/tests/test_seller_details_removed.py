"""V4Y-SELLER-20261224: shop details are off the product page.  Server side: the offers (Deals) answer carries no shop name,
and the seller route and link flag are off unless the owner switches them on."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import recommendations  # noqa: E402


def product(pid, slug, store):
    return {"id": pid, "slug": slug, "name": f"Watch {pid}", "category": "Watches", "subcategory": "", "price": 700, "originalPrice": 1000,
            "storeName": store, "vendorId": "v-" + store, "storeSlug": "s-" + store, "images": ["/media/a.webp"], "thumbnail": "/media/a.webp",
            "variants": [{"id": pid + "-v", "price": 700, "stock": 5, "available": True}], "tags": ["watch"], "active": True}


class OffersCarryNoShop(unittest.TestCase):
    def test_view_has_no_store_name(self):
        view = recommendations._view(product("p1", "watch-one", "Prime Time"))
        self.assertIsNotNone(view)
        self.assertNotIn("storeName", view)
        self.assertNotIn("Prime Time", repr(view))
        for key in ("vendorId", "storeSlug", "vendor", "address", "phone"):
            self.assertNotIn(key, view)

    def test_link_flag_is_off_by_default(self):
        from styledash_shops import ShopWorkflow
        env = {k: v for k, v in os.environ.items() if k != "STYLEDASH_SELLER_DETAILS_LINK"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertFalse(ShopWorkflow._seller_link_enabled())
        with mock.patch.dict(os.environ, {"STYLEDASH_SELLER_DETAILS_LINK": "on"}):
            self.assertTrue(ShopWorkflow._seller_link_enabled())
        for off in ("off", "OFF", "", "no", "0"):
            with mock.patch.dict(os.environ, {"STYLEDASH_SELLER_DETAILS_LINK": off}):
                self.assertFalse(ShopWorkflow._seller_link_enabled(), off)


if __name__ == "__main__":
    unittest.main()
