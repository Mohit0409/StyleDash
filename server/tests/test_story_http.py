"""Stories over HTTP: the real public and admin servers on one data folder.

Covers the 100 limit (101st refused, concurrent uploads), who may add or remove, paging and its cache headers,
the summary, video range requests and caching, and posters. Test data only; never run against a live server.
"""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.cookiejar import CookieJar
from pathlib import Path

import pyotp
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[2]
for folder in (ROOT, ROOT / "scripts"):  # the servers import their sibling modules by bare name, as on the host
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

from scripts.styledash_admin import AdminStore  # noqa: E402
from scripts.styledash_security import SecurityStore  # noqa: E402


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PUBLIC = load("story_http_public", ROOT / "scripts" / "termux-spa-server.py")
ADMIN = load("story_http_admin", ROOT / "scripts" / "termux-admin-server.py")
CATALOG = ROOT / "server" / "payment-data" / "catalog.json"
SETTINGS = ROOT / "server" / "payment-data" / "settings.json"


def mp4_payload(seed: int) -> dict:
    content = b"\x00\x00\x00\x18ftypmp42" + seed.to_bytes(4, "big") + bytes(range(256)) * 4
    return {"fileName": f"s{seed}.mp4", "contentType": "video/mp4", "dataBase64": base64.b64encode(content).decode("ascii")}


def webp_b64(extra: bytes = b"") -> str:
    return base64.b64encode(b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 24 + extra).decode("ascii")


class StoryHttpTests(unittest.TestCase):
    def setUp(self) -> None:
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
        service = PUBLIC.PaymentService(CATALOG, SETTINGS, self.data, security_store=security)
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
        self.jar = CookieJar()
        self.client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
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

    # ------------------------------------------------------------------------------------------ helpers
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
        status, _body, _h = self.call(self.client, self.admin_base, "/api/admin/login",
                                      {"username": "local-owner", "password": "long administrator password 123"}, "POST")
        self.assertEqual(status, 200)
        status, body, _h = self.call(self.client, self.admin_base, "/api/admin/totp", {"code": pyotp.TOTP(self.secret).now()}, "POST")
        self.assertEqual(status, 200)
        self.csrf = body["csrfToken"]

    def admin(self, path, payload=None, method=None, csrf=True):
        headers = {"X-CSRF-Token": self.csrf} if csrf and payload is not None else {}
        return self.call(self.client, self.admin_base, path, payload, method or ("POST" if payload is not None else None), headers)

    def upload(self, seed: int, **extra):
        return self.admin("/api/admin/product-stories", {**mp4_payload(seed), "caption": f"c{seed}", **extra})

    def public_get(self, path, headers=None):
        return self.call(self.anonymous, self.public_base, path, headers=headers)

    def story_files(self) -> list[str]:
        folder = self.data / "story-media"
        return sorted(item.name for item in folder.iterdir() if item.suffix in (".mp4", ".webm")) if folder.is_dir() else []

    # --------------------------------------------------------------------------------------------- tests
    def test_only_a_signed_in_admin_with_csrf_can_add_or_remove(self):
        status, body, _h = self.call(self.anonymous, self.admin_base, "/api/admin/product-stories")
        self.assertEqual((status, body["code"]), (401, "admin_authentication_required"))
        status, body, _h = self.call(self.anonymous, self.admin_base, "/api/admin/product-stories", mp4_payload(1), "POST")
        self.assertEqual(status, 401)
        status, body, _h = self.call(self.anonymous, self.admin_base, "/api/admin/product-stories/poster", {"videoUrl": "x", "dataBase64": "y"}, "POST")
        self.assertEqual(status, 401)
        # a story the public site shows cannot be added or removed through the public server
        status, _b, _h = self.call(self.anonymous, self.public_base, "/api/admin/product-stories", mp4_payload(1), "POST")
        self.assertIn(status, (401, 403, 404, 405))
        self.sign_in()
        status, body, _h = self.admin("/api/admin/product-stories", mp4_payload(1), csrf=False)
        self.assertEqual((status, body["code"]), (403, "admin_csrf_failed"))
        self.assertEqual(self.story_files(), [])
        status, body, _h = self.upload(1)
        self.assertEqual(status, 201)
        story_id = body["story"]["id"]
        status, body, _h = self.call(self.anonymous, self.admin_base, f"/api/admin/product-stories/{story_id}/remove", {}, "POST")
        self.assertEqual(status, 401)
        status, body, _h = self.admin(f"/api/admin/product-stories/{story_id}/remove", {}, csrf=False)
        self.assertEqual(status, 403)
        status, body, _h = self.admin(f"/api/admin/product-stories/{story_id}/remove", {})
        self.assertEqual(status, 200)
        self.assertEqual(self.story_files(), [])

    def test_101st_story_is_refused_with_a_clear_message_and_the_admin_page_reads_the_limit(self):
        self.sign_in()
        status, body, _h = self.admin("/api/admin/product-stories")
        self.assertEqual((body["limit"], body["universalCount"]), (100, 0))
        for seed in range(100):
            status, body, _h = self.upload(seed)
            self.assertEqual(status, 201, (seed, body))
        status, body, _h = self.upload(500)
        self.assertEqual(status, 409)
        self.assertEqual(body["code"], "story_limit_reached")
        self.assertIn("100", body["error"])
        self.assertEqual(len(self.story_files()), 100)  # the refused upload wrote no file
        status, body, _h = self.admin("/api/admin/product-stories?limit=1")
        self.assertEqual((body["universalCount"], body["total"], body["limit"]), (100, 100, 100))

    def test_concurrent_uploads_never_go_over_100_and_leave_no_extra_file(self):
        self.sign_in()
        for seed in range(94):
            self.assertEqual(self.upload(seed)[0], 201)
        with ThreadPoolExecutor(14) as pool:
            codes = list(pool.map(lambda seed: self.upload(1000 + seed)[0], range(14)))
        self.assertEqual(sorted(codes).count(201), 6)
        self.assertEqual(sorted(codes).count(409), 8)
        stories = json.loads((self.data / "product-stories.json").read_text(encoding="utf-8"))["stories"]
        self.assertEqual(len(stories), 100)
        self.assertEqual(len(self.story_files()), 100)

    def test_public_summary_and_pages_with_short_cache_and_no_admin_data(self):
        self.sign_in()
        for seed in range(40):
            self.assertEqual(self.upload(seed)[0], 201)
        status, summary, headers = self.public_get("/api/stories/summary")
        self.assertEqual((status, summary["count"]), (200, 40))
        self.assertEqual(set(summary), {"success", "count", "version"})
        self.assertEqual(headers["Cache-Control"], "public, max-age=30")
        self.assertEqual(len(headers.get_all("Cache-Control")), 1)
        seen, cursor, pages = [], None, 0
        while True:
            path = "/api/stories?limit=15" + (f"&cursor={cursor}" if cursor else "")
            status, page, headers = self.public_get(path)
            self.assertEqual(status, 200)
            self.assertEqual(headers["Cache-Control"], "public, max-age=30")
            self.assertLessEqual(len(page["stories"]), 15)
            for story in page["stories"]:
                self.assertEqual(set(story) - {"caption"}, {"id", "kind", "url"})
            seen.extend(story["id"] for story in page["stories"])
            pages += 1
            cursor = page["nextCursor"]
            if not cursor:
                break
        self.assertEqual((pages, len(seen), len(set(seen))), (3, 40, 40))
        status, body, _h = self.public_get("/api/stories?limit=15&cursor=not-a-valid-cursor")
        self.assertEqual((status, body["code"]), (400, "invalid_story_cursor"))
        # an old copy of the script asks for the whole list and still gets it, uncached
        status, everything, headers = self.public_get("/api/stories")
        self.assertEqual((status, len(everything["stories"])), (200, 40))
        self.assertEqual(headers["Cache-Control"], "no-store")

    def test_video_range_requests_and_long_cache_and_posters(self):
        self.sign_in()
        status, body, _h = self.upload(1, posterBase64=webp_b64())
        story = body["story"]
        status, video, headers = self.public_get(story["url"])
        self.assertEqual(status, 200)
        self.assertEqual(headers["Accept-Ranges"], "bytes")
        self.assertEqual(headers["Cache-Control"], "public, max-age=31536000, immutable")
        status, part, headers = self.public_get(story["url"], {"Range": "bytes=0-99"})
        self.assertEqual((status, len(part)), (206, 100))
        self.assertEqual(headers["Content-Range"], f"bytes 0-99/{len(video)}")
        status, _p, headers = self.public_get(story["url"], {"Range": "bytes=999999-"})
        self.assertEqual(status, 416)
        status, _b, headers = self.public_get("/media/story-media/" + "0" * 32 + ".mp4")
        self.assertEqual((status, headers["Cache-Control"]), (404, "no-store"))
        status, page, _h = self.public_get("/api/stories?limit=15")
        poster = page["stories"][0]["poster"]
        status, image, headers = self.public_get(poster)
        self.assertEqual((status, headers["Content-Type"]), (200, "image/webp"))
        self.assertEqual(headers["Cache-Control"], "public, max-age=31536000, immutable")

    def test_posters_for_existing_videos_are_added_once_without_touching_the_video(self):
        self.sign_in()
        story = self.upload(1)[1]["story"]
        video_path = self.data / "story-media" / Path(story["url"]).name
        before = hashlib.sha256(video_path.read_bytes()).hexdigest()
        status, body, _h = self.admin("/api/admin/product-stories/missing-posters")
        self.assertEqual(body["videos"], [{"id": story["id"], "url": story["url"]}])
        status, body, _h = self.admin("/api/admin/product-stories/poster", {"videoUrl": story["url"], "dataBase64": webp_b64()})
        self.assertEqual((status, body["created"]), (200, True))
        status, body, _h = self.admin("/api/admin/product-stories/poster", {"videoUrl": story["url"], "dataBase64": webp_b64(b"x")})
        self.assertEqual((status, body["created"]), (200, False))
        status, body, _h = self.admin("/api/admin/product-stories/poster", {"videoUrl": story["url"], "dataBase64": base64.b64encode(b"not webp" * 10).decode()})
        self.assertEqual((status, body["code"]), (400, "invalid_story_poster"))
        status, body, _h = self.admin("/api/admin/product-stories/poster", {"videoUrl": story["url"], "dataBase64": webp_b64(), "x": 1})
        self.assertEqual(status, 400)
        self.assertEqual(hashlib.sha256(video_path.read_bytes()).hexdigest(), before)
        self.assertEqual(self.admin("/api/admin/product-stories/missing-posters")[1]["videos"], [])
        page = self.admin("/api/admin/product-stories?limit=24")[1]
        self.assertTrue(page["stories"][0]["poster"].endswith(".poster.webp"))

    def test_removing_a_story_makes_room_again(self):
        self.sign_in()
        ids = [self.upload(seed)[1]["story"]["id"] for seed in range(100)]
        self.assertEqual(self.upload(900)[0], 409)
        self.assertEqual(self.admin(f"/api/admin/product-stories/{ids[0]}/remove", {})[0], 200)
        self.assertEqual(self.upload(901)[0], 201)
        self.assertEqual(self.upload(902)[0], 409)


if __name__ == "__main__":
    unittest.main()
