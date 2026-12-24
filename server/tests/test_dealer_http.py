"""Authorised dealer + seller details over HTTP: the real public and admin servers on one temporary data folder.

Covers who may read or change the setting, that a customer never receives the private proof, the seller endpoint, and
that a saved setting shows up in the public product at once.  Test data only; never run against a live server.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest import mock
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

import pyotp
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[2]
for folder in (ROOT, ROOT / "scripts"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

from scripts.styledash_admin import AdminStore  # noqa: E402
from styledash_security import SecurityStore  # noqa: E402  (bare name, like the servers: one SecurityError class)
from scripts.styledash_shops import ShopWorkflow  # noqa: E402
from server.tests import test_shop_workflow as fixture  # noqa: E402


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PUBLIC = load("dealer_http_public", ROOT / "scripts" / "termux-spa-server.py")
ADMIN = load("dealer_http_admin", ROOT / "scripts" / "termux-admin-server.py")
CATALOG = ROOT / "server" / "payment-data" / "catalog.json"
SETTINGS = ROOT / "server" / "payment-data" / "settings.json"
PROOF = "Dealer letter 2026-12 folder A"


class DealerHttpTests(unittest.TestCase):
    def setUp(self) -> None:
        # SELLER_DETAILS_LINK is OFF by default now; this suite exercises the switched-ON behaviour.
        patcher = mock.patch.dict(os.environ, {"STYLEDASH_SELLER_DETAILS_LINK": "on"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.data = self.root / "data"
        self.data.mkdir()
        self.database = self.data / "styledash.db"
        self.key = Fernet.generate_key().decode()
        security = SecurityStore(self.database, self.key)
        admin_store = AdminStore(self.database, self.key)
        self.secret = pyotp.random_base32()
        admin_store.create_admin("local-owner", "long administrator password 123", self.secret, ["ABCDEF123456"])
        db = sqlite3.connect(self.database)
        self.admin_id = db.execute("SELECT id FROM admin_users WHERE username='local-owner'").fetchone()[0]
        for user_id, email in (("user-a", "owner@example.test"), ("user-b", "other@example.test")):
            db.execute(
                "INSERT INTO users(id,email,password_hash,name,phone,role,is_active,email_verified,created_at,updated_at,password_changed_at)"
                " VALUES(?,?,?,?,?,'customer',1,1,'2026-01-01T00:00:00Z','2026-01-01T00:00:00Z','2026-01-01T00:00:00Z')",
                (user_id, email, "x", "Owner " + user_id, "+919876543210"),
            )
        db.commit()
        db.close()
        self.shops = ShopWorkflow(self.database)
        self.shop, self.product = self.publish("user-a", "Time Shop", "Casio Watch One", "Casio")
        service = PUBLIC.PaymentService(CATALOG, SETTINGS, self.data, security_store=security)
        self.service = service
        web_root = self.root / "web"
        web_root.mkdir()
        (web_root / "index.html").write_text("<!doctype html><title>Vibe4You</title>", encoding="utf-8")
        self.previous = {key: os.environ.get(key) for key in ("STYLEDASH_PUBLIC_ORIGIN", "STYLEDASH_TRUST_LOOPBACK_PROXY")}
        os.environ["STYLEDASH_PUBLIC_ORIGIN"] = "https://styledash.test"
        os.environ["STYLEDASH_TRUST_LOOPBACK_PROXY"] = "1"
        self.public = PUBLIC.create_server("127.0.0.1", 0, web_root, CATALOG, SETTINGS, self.data, service=service)
        self.admin_server = ADMIN.create_admin_server(
            "127.0.0.1", 0, self.database, self.key, CATALOG, SETTINGS, self.data, ROOT / "server/admin", self.root / "backups",
        )
        for server in (self.public, self.admin_server):
            threading.Thread(target=server.serve_forever, daemon=True).start()
        self.public_base = f"http://127.0.0.1:{self.public.server_address[1]}"
        self.admin_base = f"http://127.0.0.1:{self.admin_server.server_address[1]}"
        self.client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        self.anonymous = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        self.csrf = ""

    def tearDown(self) -> None:
        for server in (self.public, self.admin_server):
            server.shutdown()
            server.server_close()
        for key, value in self.previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def publish(self, user_id, shop_name, product_name, brand):
        self.shops.create_draft(user_id, fixture.ShopWorkflowTests.complete_application(shop_name))
        application = self.shops.submit_application(user_id)
        for target in ("UNDER_REVIEW", "APPROVED", "ACTIVE"):
            application = self.shops.admin_transition_application(self.admin_id, application["id"], target)
        payload = fixture.ShopWorkflowTests.complete_product(product_name)
        payload["brand"] = brand
        product = self.shops.create_product_draft(user_id, payload)
        product = self.shops.submit_product(user_id, product["id"])
        for target in ("UNDER_REVIEW", "APPROVED", "PUBLISHED"):
            product = self.shops.admin_transition_product(self.admin_id, product["id"], target)
        return application, product

    def call(self, opener, base, path, payload=None, method=None, headers=None):
        data = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(base + path, data=data, method=method, headers={
            "Host": "127.0.0.1:8081" if base == self.admin_base else "styledash.test",
            "Origin": "http://127.0.0.1:8081", **(headers or {})})
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            response = opener.open(request)
        except urllib.error.HTTPError as error:
            body = error.read()
            status, response_headers = error.code, error.headers
            error.close()
            return status, json.loads(body) if body[:1] == b"{" else body, response_headers
        with response:
            body = response.read()
            parsed = json.loads(body) if response.headers.get_content_type() == "application/json" else body
            return response.status, parsed, response.headers

    def sign_in(self) -> None:
        status, _b, _h = self.call(self.client, self.admin_base, "/api/admin/login",
                                   {"username": "local-owner", "password": "long administrator password 123"}, "POST")
        self.assertEqual(status, 200)
        status, body, _h = self.call(self.client, self.admin_base, "/api/admin/totp", {"code": pyotp.TOTP(self.secret).now()}, "POST")
        self.assertEqual(status, 200)
        self.csrf = body["csrfToken"]

    def admin(self, path, payload=None, method=None, csrf=True):
        headers = {"X-CSRF-Token": self.csrf} if csrf and payload is not None else {}
        return self.call(self.client, self.admin_base, path, payload, method or ("POST" if payload is not None else None), headers)

    def dealer_payload(self, **changes):
        return {"applicationId": self.shop["id"], "brand": "Casio", "enabled": True, "supplierFixed": True,
                "proofReference": PROOF, **changes}

    def test_only_a_signed_in_admin_with_csrf_can_read_or_change_it(self):
        status, body, _h = self.call(self.anonymous, self.admin_base, "/api/admin/authorised-dealers")
        self.assertEqual((status, body["code"]), (401, "admin_authentication_required"))
        status, _b, _h = self.call(self.anonymous, self.admin_base, "/api/admin/authorised-dealers", self.dealer_payload(), "PATCH")
        self.assertEqual(status, 401)
        status, _b, _h = self.call(self.anonymous, self.public_base, "/api/admin/authorised-dealers", self.dealer_payload(), "PATCH")
        self.assertIn(status, (401, 403, 404, 405))
        self.sign_in()
        status, body, _h = self.admin("/api/admin/authorised-dealers", self.dealer_payload(), method="PATCH", csrf=False)
        self.assertEqual((status, body["code"]), (403, "admin_csrf_failed"))
        status, body, _h = self.admin("/api/admin/authorised-dealers")
        self.assertEqual(status, 200)
        row = next(d for d in body["dealers"] if d["brand"] == "Casio")
        self.assertEqual((row["enabled"], row["supplierFixed"]), (False, False))

    def test_saved_setting_reaches_the_public_product_but_the_proof_never_does(self):
        self.sign_in()
        slug = self.product["slug"]
        status, body, _h = self.call(self.anonymous, self.public_base, f"/api/shop-products/published?slug={slug}")
        self.assertEqual(status, 200)
        self.assertNotIn("authorisedDealer", body["product"])
        status, body, _h = self.admin("/api/admin/authorised-dealers", self.dealer_payload(supplierFixed=False), method="PATCH")
        self.assertEqual((status, body["code"]), (400, "authorised_dealer_needs_proof"))
        status, body, _h = self.admin("/api/admin/authorised-dealers", self.dealer_payload(extra=1), method="PATCH")
        self.assertEqual((status, body["code"]), (400, "invalid_authorised_dealer"))
        status, body, _h = self.admin("/api/admin/authorised-dealers", self.dealer_payload(), method="PATCH")
        self.assertEqual(status, 200)
        status, raw, _h = self.call(self.anonymous, self.public_base, f"/api/shop-products/published?slug={slug}")
        self.assertTrue(raw["product"]["authorisedDealer"])
        for path in (f"/api/shop-products/published?slug={slug}", "/api/shop-products/published", "/api/shop-products/homepage"):
            _s, body, _h = self.call(self.anonymous, self.public_base, path)
            self.assertNotIn("Dealer letter", json.dumps(body))
        _s, body, _h = self.admin("/api/admin/authorised-dealers")
        self.assertEqual(next(d for d in body["dealers"] if d["brand"] == "Casio")["proofReference"], PROOF)
        status, body, _h = self.admin("/api/admin/authorised-dealers", self.dealer_payload(enabled=False, supplierFixed=False, proofReference=""), method="PATCH")
        self.assertEqual(status, 200)
        _s, raw, _h = self.call(self.anonymous, self.public_base, f"/api/shop-products/published?slug={slug}")
        self.assertNotIn("authorisedDealer", raw["product"])

    def test_single_product_and_related_answers_name_no_shop_but_the_list_still_does(self):
        # V4Y-SELLER-20261224 option A: storeName, storeSlug, vendorId and the badge are left out of ?slug= and /similar only.
        slug = self.product["slug"]
        _app, other = self.publish("user-b", "Brand Shop", "Casio Watch Two", "Brand Shop")
        status, body, _h = self.call(self.anonymous, self.public_base, f"/api/shop-products/published?slug={slug}")
        self.assertEqual(status, 200)
        for key in ("storeName", "storeSlug", "vendorId", "badge"):
            self.assertNotIn(key, body["product"])
        self.assertNotIn("Time Shop", json.dumps(body))
        status, body, _h = self.call(self.anonymous, self.public_base, f"/api/shop-products/published?slug={other['slug']}")
        self.assertEqual(body["product"]["brand"], "")          # a brand typed as the shop's own name is not a brand
        self.assertNotIn("brand shop", json.dumps(body["product"].get("tags")).lower())
        status, body, _h = self.call(self.anonymous, self.public_base, f"/api/shop-products/similar?slug={slug}&limit=8")
        self.assertEqual(status, 200)
        self.assertTrue(body["products"])
        text = json.dumps(body)
        for key in ("storeName", "storeSlug", "vendorId", '"badge"'):
            self.assertNotIn(key, text)
        self.assertNotIn("Brand Shop", text)
        self.assertNotIn("Time Shop", text)
        # the full list is unchanged: search, Deals and the shop page still get the shop fields
        _s, listing, _h = self.call(self.anonymous, self.public_base, "/api/shop-products/published")
        row = next(item for item in listing["products"] if item["slug"] == slug)
        self.assertEqual(row["storeName"], "Time Shop")
        self.assertTrue(row["vendorId"] and row["storeSlug"])
        self.assertEqual(next(item for item in listing["products"] if item["slug"] == other["slug"])["brand"], "Brand Shop")
        _s, store_page, _h = self.call(self.anonymous, self.public_base, f"/api/shop-products/published?vendorId={row['vendorId']}")
        self.assertIn(slug, [item["slug"] for item in store_page["products"]])

    def test_display_scrub_cuts_shop_wording_and_phones_only(self):
        scrub = PUBLIC._scrub_shop_text
        cases = (
            ("Casio watch. Offered by Prime Time, Neemuch.", "Prime Time", "Casio watch."),
            ("Slim. Sold by Prime Time, Neemuch. MRP \u20b91,595.", "Prime Time", "Slim. MRP \u20b91,595."),
            ("Timex wrist watch from Prime Time, Neemuch", "Prime Time", "Timex wrist watch"),
            ("Balm from Jain pharma invoice A001060. Check.", "Jain pharma", "Balm. Check."),
            ("Shop for Coffee at APNA KIRANA on Vibe4You.", "Shree Shyam Enterprises", "Shop for Coffee on Vibe4You."),
            ("Shop for Joy at Home Kit at StyleDash on Vibe4You.", "StyleDash", "Shop for Joy at Home Kit on Vibe4You."),
            ("Big dial\nBulk qty contact 9999900000", "Example Basket", "Big dial"),
            ("Price \u20b9 12,345.50 and a plain sentence.", "Prime Time", "Price \u20b9 12,345.50 and a plain sentence."),
            ("Nothing to cut here.", "", "Nothing to cut here."),
            # whole words only; SKUs, GTINs and prices that look like phone numbers stay; a plain lower-case phrase stays
            ("Hairstyle gel for lifestyle", "Style", "Hairstyle gel for lifestyle"),
            ("SKU 98765 43210 and UPC 917123456789 and Rs 9999912345", "Prime Time", "SKU 98765 43210 and UPC 917123456789 and Rs 9999912345"),
            ("The life time warranty on the strap.", "Life Time", "The life time warranty on the strap."),
            ("Call 98765 43210 for bulk orders.", "Prime Time", "for bulk orders."),
            ("Available at Life Time, since 1952.", "Life Time", "Available at, since 1952."),
            ("Made for you\n\ncontact us on instagram\n@horolab_", "Horolab", "Made for you\n\ncontact us on instagram"),
            ("Pooja items\n\nExample Baskets \U0001f381", "Example Basket", "Pooja items \U0001f381"),
            ("Strap\n\u2022 Water resistant\n\u2022 Rotating bezel", "Prime Time", "Strap\n\u2022 Water resistant\n\u2022 Rotating bezel"),
        )
        for text, shop, expected in cases:
            self.assertEqual(scrub(text, shop), expected, text)

    def test_display_scrub_is_fast_on_hostile_text(self):
        import time
        scrub = PUBLIC._scrub_shop_text
        for hostile in ("Shop for x" + " at x" * 1000, "Shop for x" + " at y " * 600, "Shop for " + "a " * 1500, "Sold by " + " " * 3000 + "x"):
            started = time.perf_counter()
            scrub(hostile, "Prime Time")
            self.assertLess(time.perf_counter() - started, 0.25, hostile[:20])

    def test_short_description_follows_the_cleaned_description(self):
        text = "x" * 170 + " Sold by Prime Time, Neemuch. More words."
        product = {"storeName": "Prime Time", "description": text, "shortDescription": text[:180], "tags": [], "brand": "Casio"}
        out = PUBLIC._public_product_without_shop(product)
        self.assertNotIn("Prime", out["shortDescription"])
        self.assertNotIn("Prime", out["description"])
        self.assertTrue(out["description"].startswith("x" * 170))

    def test_seller_endpoint_gives_complete_details_only_and_is_not_cached(self):
        slug = self.product["slug"]
        db = sqlite3.connect(self.database)
        db.execute("UPDATE vendor_applications SET phone='',email='' WHERE id=?", (self.shop["id"],))
        db.commit()
        status, body, _h = self.call(self.anonymous, self.public_base, f"/api/shop-products/seller?slug={slug}")
        self.assertEqual((status, body["code"]), (404, "seller_details_unavailable"))
        _s, raw, _h = self.call(self.anonymous, self.public_base, f"/api/shop-products/published?slug={slug}")
        self.assertNotIn("sellerDetailsAvailable", raw["product"])
        db.execute("UPDATE vendor_applications SET phone='9999912345' WHERE id=?", (self.shop["id"],))
        db.commit()
        db.close()
        status, body, headers = self.call(self.anonymous, self.public_base, f"/api/shop-products/seller?slug={slug}")
        self.assertEqual(status, 200)
        self.assertEqual(body["seller"]["name"], "Time Shop")
        self.assertEqual(body["seller"]["phone"], "9999912345")
        self.assertNotIn("email", body["seller"])
        self.assertIn("no-store", headers.get("Cache-Control", ""))
        _s, raw, _h = self.call(self.anonymous, self.public_base, f"/api/shop-products/published?slug={slug}")
        self.assertTrue(raw["product"]["sellerDetailsAvailable"])
        for bad in ("/api/shop-products/seller", "/api/shop-products/seller?slug=a&slug=b"):
            self.assertEqual(self.call(self.anonymous, self.public_base, bad)[0], 400)
        self.assertEqual(self.call(self.anonymous, self.public_base, "/api/shop-products/seller?slug=nothing-here")[0], 404)

    def trust_payload(self, **changes):
        base = {"warrantyPeriod": "", "warrantyType": "", "boxContents": "", "originalityConfirmed": False, "gstBillAvailable": False,
                "caseSize": "", "strapMaterial": "", "waterResistance": "", "movement": "", "photoLabels": {}}
        return {**base, **changes}

    def test_trust_info_routes_need_a_signed_in_admin_and_reach_the_public_product(self):
        pid, slug = self.product["id"], self.product["slug"]
        path = f"/api/admin/shop-products/{pid}/trust-info"
        self.assertEqual(self.call(self.anonymous, self.admin_base, path)[0], 401)
        self.assertEqual(self.call(self.anonymous, self.admin_base, path, self.trust_payload(), "PATCH")[0], 401)
        self.assertEqual(self.call(self.anonymous, self.admin_base, "/api/admin/trust-gaps")[0], 401)
        self.sign_in()
        status, body, _h = self.admin(path, self.trust_payload(), method="PATCH", csrf=False)
        self.assertEqual((status, body["code"]), (403, "admin_csrf_failed"))
        status, body, _h = self.admin(path)
        self.assertEqual(status, 200)
        self.assertEqual(body["info"]["warrantyPeriod"], "")
        images = body["product"]["images"]
        status, body, _h = self.admin(path, self.trust_payload(warrantyPeriod="1 year", warrantyType="brand", boxContents="Watch\nBox",
                                      originalityConfirmed=True, photoLabels={images[0]: "Box"}), method="PATCH")
        self.assertEqual(status, 200)
        status, body, _h = self.admin(path, self.trust_payload(warrantyType="forever"), method="PATCH")
        self.assertEqual((status, body["code"]), (400, "invalid_product_trust_info"))
        status, body, _h = self.admin(path, {"warrantyPeriod": "1 year"}, method="PATCH")
        self.assertEqual((status, body["code"]), (400, "invalid_product_trust_info"))
        status, body, _h = self.admin("/api/admin/shop-products/nope/trust-info")
        self.assertEqual((status, body["code"]), (404, "product_not_found"))
        _s, raw, _h = self.call(self.anonymous, self.public_base, f"/api/shop-products/published?slug={slug}")
        product = raw["product"]
        self.assertEqual((product["warrantyPeriod"], product["warrantyType"], product["boxContents"]), ("1 year", "brand", "Watch\nBox"))
        self.assertIs(product["originalityConfirmed"], True)
        self.assertEqual(product["photoLabels"], {images[0]: "Box"})
        self.assertNotIn("gstBillAvailable", product)
        self.assertEqual(self.call(self.anonymous, self.public_base, f"/api/admin/shop-products/{pid}/trust-info")[0] in (401, 403, 404, 405), True)
        status, body, _h = self.admin("/api/admin/trust-gaps?gap=noBoxContents&page=1&pageSize=10")
        self.assertEqual(status, 200)
        self.assertEqual(body["counts"]["noWarranty"], 0)
        status, body, _h = self.admin("/api/admin/trust-gaps?gap=nonsense")
        self.assertEqual((status, body["code"]), (400, "invalid_trust_gap_filter"))
        status, body, _h = self.admin("/api/admin/trust-gaps?page=abc")
        self.assertEqual((status, body["code"]), (400, "invalid_trust_gap_filter"))

    # ------------------------------------------------------------------ Phase 4: reviews only from delivered buyers
    def shopper(self):
        """A registered customer with its own cookie jar; returns (opener, headers for a state-changing call, user id)."""
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        status, body, response_headers = self.call(opener, self.public_base, "/api/auth/register", {
            "termsAccepted": True, "termsVersion": "2026-09-13", "name": "Review Shopper", "email": f"shopper{id(opener)}@example.test",
            "password": "very secure review password 123", "phone": "98888%05d" % (id(opener) % 100000)}, "POST", {"Origin": "https://styledash.test"})
        self.assertEqual(status, 201, body)
        cookie = response_headers["Set-Cookie"].split(";", 1)[0]       # the session cookie is Secure, so it is sent by hand over http
        return opener, {"Cookie": cookie, "X-CSRF-Token": body["csrfToken"], "Origin": "https://styledash.test"}, body["user"]["id"]

    def give_order(self, user_id, status="delivered", product_id=None, order_id="rev-order-1"):
        with self.service.store.lock:
            self.service.store.state["orders"][order_id] = {
                "id": order_id, "userId": user_id, "status": status, "createdAt": "2026-09-01T01:00:00+00:00",
                "updatedAt": "2026-09-01T02:00:00+00:00", "fulfillmentRequired": True,
                "items": [{"productId": product_id or self.product["id"], "productName": "Review Product"}]}
            self.service.store.save()

    def post_review(self, opener, headers, **changes):
        payload = {"productId": self.product["id"], "rating": 5, "title": "Good", "comment": "Matched the listing.", **changes}
        return self.call(opener, self.public_base, "/api/reviews", payload, "POST", headers)

    def test_only_a_customer_with_a_delivered_order_can_review(self):
        pid = self.product["id"]
        # guest: no account, no review
        status, body, _h = self.call(self.anonymous, self.public_base, "/api/reviews",
                                     {"productId": pid, "rating": 5, "comment": "Nice one"}, "POST", {"Origin": "https://styledash.test"})
        self.assertIn(status, (401, 403))
        self.assertEqual(self.call(self.anonymous, self.public_base, f"/api/reviews/eligibility?productId={pid}")[0], 401)
        # signed in but never bought it
        opener, headers, user_id = self.shopper()
        _s, body, _h = self.call(opener, self.public_base, f"/api/reviews/eligibility?productId={pid}", None, None, headers)
        self.assertEqual((body["eligible"], body["reason"]), (False, "delivered_purchase_required"))
        status, body, _h = self.post_review(opener, headers)
        self.assertEqual((status, body["code"]), (403, "delivered_purchase_required"))
        # ordered, not delivered yet
        self.give_order(user_id, status="placed")
        self.assertEqual(self.post_review(opener, headers)[1]["code"], "delivered_purchase_required")
        # an order for a different product
        self.give_order(user_id, status="delivered", product_id="some-other-product", order_id="rev-order-2")
        self.assertEqual(self.post_review(opener, headers)[1]["code"], "delivered_purchase_required")
        self.assertEqual(self.call(self.anonymous, self.public_base, f"/api/reviews?productId={pid}")[1]["reviewCount"], 0)
        # delivered: allowed, linked to that order, waits for admin approval
        self.give_order(user_id, status="delivered", order_id="rev-order-3")
        status, body, _h = self.post_review(opener, headers)
        self.assertEqual(status, 201)
        review = body["review"]
        self.assertTrue(review["verifiedPurchase"])
        self.assertEqual(review["status"], "pending")
        self.assertEqual(self.call(self.anonymous, self.public_base, f"/api/reviews?productId={pid}")[1]["reviewCount"], 0)
        # a rating is required and must be 1 to 5
        other, other_headers, other_id = self.shopper()
        self.give_order(other_id, order_id="rev-order-4")
        for bad in (0, 6, None, "5", True):
            status, body, _h = self.post_review(other, other_headers, rating=bad)
            self.assertEqual((status, body["code"]), (400, "invalid_rating"), bad)
        # editing needs the delivered order as well; a stolen review id is not found
        status, body, _h = self.call(other, self.public_base, f"/api/reviews/{review['id']}/edit", {"rating": 1, "comment": "tamper"}, "POST", other_headers)
        self.assertEqual((status, body["code"]), (404, "review_not_found"))
        status, body, _h = self.call(opener, self.public_base, f"/api/reviews/{review['id']}/edit", {"rating": 4, "comment": "Still good"}, "POST", headers)
        self.assertEqual(status, 200)

    def test_old_review_without_an_order_is_kept_unlabelled_and_cannot_be_edited_without_one(self):
        pid = self.product["id"]
        opener, headers, user_id = self.shopper()
        db = sqlite3.connect(self.database)
        db.execute("INSERT INTO product_reviews(id,product_id,user_id,order_id,rating,title,comment,status,created_at,updated_at) "
                   "VALUES('rev_old000000000001',?,?,'',4,'Old','Written before the rule.','published','2026-01-01T00:00:00Z','2026-01-01T00:00:00Z')", (pid, user_id))
        db.commit(); db.close()
        _s, body, _h = self.call(self.anonymous, self.public_base, f"/api/reviews?productId={pid}")
        self.assertEqual((body["reviewCount"], body["reviews"][0]["verifiedPurchase"]), (1, False))      # kept, never labelled verified
        status, body, _h = self.call(opener, self.public_base, "/api/reviews/rev_old000000000001/edit", {"rating": 5, "comment": "Rewrite"}, "POST", headers)
        self.assertEqual((status, body["code"]), (403, "delivered_purchase_required"))
        status, _b, _h = self.call(opener, self.public_base, "/api/reviews/rev_old000000000001/delete", {}, "POST", headers)   # the author may still remove their own
        self.assertEqual(status, 200)

    # ------------------------------------------------------------------ Phase 5: one whole-rupee price everywhere
    def test_shown_price_is_the_price_that_is_ordered_and_charged(self):
        slug, pid = self.product["slug"], self.product["id"]
        _s, raw, _h = self.call(self.anonymous, self.public_base, f"/api/shop-products/published?slug={slug}")
        product = raw["product"]
        shown = product["price"]
        self.assertEqual(shown, int(shown), "the shown price is a whole rupee")
        self.assertEqual(shown, 1678)                                           # shop 1599.00 + 5% = 1678.95 -> 1678
        self.assertTrue(all(v["price"] == shown for v in product["variants"]))
        self.assertLessEqual(shown, product["originalPrice"])
        _s, listing, _h = self.call(self.anonymous, self.public_base, "/api/shop-products/published")
        self.assertEqual(next(p for p in listing["products"] if p["id"] == pid)["price"], shown)
        self.service.ordering_enabled = True                                    # test data only; the real switch is an owner setting
        opener, headers, user_id = self.shopper()
        variant = product["variants"][0]
        quantity = 3
        status, body, _h = self.call(opener, self.public_base, "/api/place-cod-order", {
            "items": [{"productId": pid, "variantId": variant["id"], "quantity": quantity}],
            "address": {"name": "Price Shopper", "phone": "9876543210", "street": "12 Main Market Road", "city": "Neemuch", "pincode": "458441"},
            "deliveryMethod": "standard", "paymentMethod": "cod"}, "POST", {**headers, "Idempotency-Key": "whole-rupee-1"})
        self.assertEqual(status, 201, body)
        order = body["order"]
        line = order["items"][0]
        self.assertEqual((line["unitPrice"], line["lineTotal"]), (shown, shown * quantity))     # unit x quantity == line total, no rounding gap
        self.assertEqual(order["subtotal"], shown * quantity)
        self.assertEqual(order["grandTotal"], order["subtotal"] + order.get("deliveryFee", 0) + order.get("tryAtHomeFee", 0) - order.get("couponDiscount", 0) + order.get("gstAdded", 0))
        db = sqlite3.connect(self.database)
        stored = db.execute("SELECT COUNT(*) FROM shop_product_submissions WHERE price_paise=159900").fetchone()[0]
        db.close()
        self.assertEqual(stored, 1)                                             # the stored shop price is untouched


if __name__ == "__main__":
    unittest.main()
