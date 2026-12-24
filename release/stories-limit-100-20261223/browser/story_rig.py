"""Test rig for the stories browser tests. TEST DATA ONLY: a temporary folder, never a live server.

Starts the real public and admin servers on one temporary data folder, seeds N stories (every third one a video, with a
poster) through the real story store, and serves a small test page with the round icon's host element and the chosen
storefront script. Prints one line `READY {json}` and runs until it is stopped.

    python story_rig.py --stories 100 --script v4y-stories-universal-20261223-r2.js --port 4180
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
for folder in (ROOT, ROOT / "scripts"):
    sys.path.insert(0, str(folder))

import pyotp  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402
from scripts.product_stories import ProductStoryStore  # noqa: E402
from scripts.styledash_admin import AdminStore  # noqa: E402
from scripts.styledash_security import SecurityStore  # noqa: E402


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vibe4You test page</title></head><body>
<div id="root"><h1>Vibe4You</h1><p>Test page with the floating buttons.</p></div>
<div data-v4y-social style="position:fixed;right:16px;bottom:16px;display:flex;flex-direction:column;gap:8px;z-index:50">
<a href="#" style="display:block;width:48px;height:48px;border-radius:9999px;background:#25d366" aria-label="WhatsApp"></a></div>
<script src="/assets/%(script)s" defer></script></body></html>"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stories", type=int, default=100)
    parser.add_argument("--script", required=True, help="file name of the storefront script under frontend/ (or an absolute path)")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--video-every", type=int, default=3)
    parser.add_argument("--admin-port", type=int, default=8081, help="the admin server only accepts Host 127.0.0.1:8081")
    arguments = parser.parse_args()

    folder = Path(tempfile.mkdtemp(prefix="stories-rig-"))
    data = folder / "data"
    data.mkdir()
    database = data / "styledash.db"
    key = Fernet.generate_key().decode()
    security = SecurityStore(database, key)
    secret = pyotp.random_base32()
    AdminStore(database, key).create_admin("local-owner", "long administrator password 123", secret, ["ABCDEF123456"])

    script = Path(arguments.script)
    if not script.is_absolute():
        script = HERE.parent / "frontend" / arguments.script
    web_root = folder / "web"
    (web_root / "assets").mkdir(parents=True)
    shutil.copyfile(script, web_root / "assets" / script.name)
    (web_root / "index.html").write_text(PAGE % {"script": script.name}, encoding="utf-8")

    catalog = ROOT / "server" / "payment-data" / "catalog.json"
    settings = ROOT / "server" / "payment-data" / "settings.json"
    os.environ["STYLEDASH_PUBLIC_ORIGIN"] = "https://styledash.test"
    os.environ["STYLEDASH_TRUST_LOOPBACK_PROXY"] = "1"
    os.environ["STYLEDASH_E2E_RATE_LIMIT_MULTIPLIER"] = "50"
    public_module = load("rig_public", ROOT / "scripts" / "termux-spa-server.py")
    admin_module = load("rig_admin", ROOT / "scripts" / "termux-admin-server.py")

    store = ProductStoryStore(data)
    images = [(HERE / "media" / f"images_{n}.webp").read_bytes() for n in range(4)]
    videos = [(HERE / "media" / f"videos_{n}.webm").read_bytes() for n in range(4)]
    posters = [base64.b64encode((HERE / "media" / f"posters_{n}.webp").read_bytes()).decode() for n in range(4)]
    (data / "product-images").mkdir()
    expected = []
    for number in range(arguments.stories):
        variant = number % 4
        if arguments.video_every and number % arguments.video_every == 0:
            content = videos[variant] + b"\xec\x86" + number.to_bytes(6, "big")  # an EBML void element makes every file unique
            url = store.store_video({"fileName": "s.webm", "contentType": "video/webm",
                                     "dataBase64": base64.b64encode(content).decode(),
                                     **({"posterBase64": posters[variant]} if number % 2 == 0 else {})})
            story = store.add("", "video", url, f"Story {number}", "admin-1")
        else:
            content = images[variant] + b"\x00" * 2 + number.to_bytes(4, "big")
            name = hashlib.sha256(content).hexdigest()[:32] + ".webp"
            (data / "product-images" / name).write_bytes(content)
            story = store.add("", "image", f"/media/product-images/{name}", f"Story {number}", "admin-1")
        expected.append({"id": story["id"], "kind": story["kind"], "url": story["url"], "caption": story["caption"]})
        time.sleep(0.002)  # distinct creation times

    service = public_module.PaymentService(catalog, settings, data, security_store=security)
    public = public_module.create_server("127.0.0.1", arguments.port, web_root, catalog, settings, data, service=service)
    admin = admin_module.create_admin_server("127.0.0.1", arguments.admin_port, database, key, catalog, settings, data, ROOT / "server/admin", folder / "backups")
    for server in (public, admin):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    print("READY " + json.dumps({
        "publicPort": public.server_address[1], "adminPort": admin.server_address[1], "totpSecret": secret,
        "newestFirst": list(reversed(expected)), "folder": str(folder),
    }), flush=True)
    try:
        sys.stdin.read()  # runs until the test closes our input
    finally:
        public.shutdown(); admin.shutdown()
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()
