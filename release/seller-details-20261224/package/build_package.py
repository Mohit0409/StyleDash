#!/usr/bin/env python3
"""Build ``dist/`` of V4Y-SELLER-20261224 (no shop name, address or phone on product pages; CODE only, no data is changed). Offline, deterministic.

    python -X utf8 -I -B release/seller-details-20261224/package/build_package.py

Order of work:  ../storefront/build_frontend.py patches 3 shop page files and the main script (kept under their live names in
../storefront/out) and the Deals overlay; make_candidate.py builds the 4 server files from the branch and the pinned live bytes;
derive_templates.py derives the deploy and preflight scripts from the trust ones; this script renames ALL 56 shop page files to a
new tag (so nothing a browser or Cloudflare cached under an old name can be confused with the new files), adds the new Deals
overlay under a new name, fills the pins and zips.  The old files stay on disk: an open browser tab keeps working and a rollback
only has to restore index.html.
base/live-manifest-0530dc19.sha256 is the live manifest AFTER the 23 December product-trust release (rebuilt offline from the
226a555f manifest; it hashes to the value the owner's deploy output printed).
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import derive_templates  # noqa: E402
import make_candidate  # noqa: E402

OUT = HERE / "dist"
STORE = HERE.parent / "storefront"
LIVE_PAGES = HERE / "base" / "storefront-live"
BASE_MANIFEST_FILE = "live-manifest-0530dc19.sha256"
BASE_MANIFEST_SHA256 = "0530dc19336f2f806fd0cea30e17f436d5c9e215f2bc573a6a7a0242cc54c696"
BASE_MANIFEST_ROWS = 2264
OLD_TAG, NEW_TAG = "-v4y-trust-r1", "-v4y-seller-r1"
MAIN = "index-MMTPd8z_"
SHOP_INDEX = "server/index.html"
PAYLOAD_NAME = "SELLER_PAYLOAD_20261224.zip"
DEPLOY_NAME = "SELLER_DEPLOY.sh"
PREFLIGHT_NAME = "SELLER_PREFLIGHT_READONLY.sh"
ZIP_TIME = (2026, 12, 24, 0, 0, 0)
DEALS_OLD, DEALS_NEW = "v4y-deals-20261129.js", "v4y-deals-20261224-r1.js"
SERVER_FILES = ("admin/styledash_shops.py", "server/serve.py", "server/styledash_shops.py", "server/recommendations.py")
REPLACED = SERVER_FILES + (SHOP_INDEX,)
PAGE_FILES = sorted(p.name for p in LIVE_PAGES.glob(f"*{OLD_TAG}.*"))
ADDED = tuple("server/assets/" + name.replace(OLD_TAG, NEW_TAG) for name in PAGE_FILES) + ("server/assets/" + DEALS_NEW,)
# live files the new code reads and this release leaves alone: they must be exactly the live files
UNCHANGED = (
    "admin/serve.py", "admin/styledash_reviews.py", "admin/styledash_security.py", "admin/catalog_normalization.py",
    "admin/store_categories.py", "admin/styledash_admin.py", "admin/shop_gst.py", "admin/product_stories.py",
    "server/styledash_reviews.py", "server/styledash_security.py", "server/catalog_normalization.py", "server/store_categories.py",
    "server/seo_catalog.py", "server/watch_seo_titles.json", "server/watch_merchant_fields.py", "server/watch_seo_titles.py",
    "server/merchant_field_edits.json", "server/shop_gst.py", "server/product_stories.py",
    "server/assets/v4y-stories-universal-20261223-r2.js", "server/assets/" + DEALS_OLD,
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fail(message: str) -> None:
    sys.exit(f"STOP: {message}")


def live_rows() -> list[tuple[str, str]]:
    data = (HERE / "base" / BASE_MANIFEST_FILE).read_bytes()
    if sha(data) != BASE_MANIFEST_SHA256:
        fail("the pinned live manifest file does not hash to the pinned value")
    rows = [(line.split("  ", 1)[1], line.split("  ", 1)[0]) for line in data.decode().splitlines()]
    if len(rows) != BASE_MANIFEST_ROWS or len(dict(rows)) != len(rows):
        fail(f"live manifest has {len(rows)} rows")
    return rows


def once(data: bytes, old: bytes, new: bytes) -> bytes:
    if data.count(old) != 1:
        fail(f"expected exactly one {old[:80]!r}")
    return data.replace(old, new)


def storefront_files(rows: dict[str, str]) -> dict[str, bytes]:
    """The 56 renamed page files, the new Deals overlay and the new index.html."""
    if len(PAGE_FILES) != 56:
        fail(f"expected 56 live page files, found {len(PAGE_FILES)}")
    subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", str(STORE / "build_frontend.py")], cwd=STORE, check=True,
                   stdout=subprocess.DEVNULL)
    patched = {p.name: p.read_bytes() for p in (STORE / "out").glob("*.js")}
    deals = patched.pop(DEALS_OLD, None)
    if deals is None or hashlib.sha256((HERE / ".." / "storefront" / "base" / DEALS_OLD).read_bytes()).hexdigest() != rows["server/assets/" + DEALS_OLD]:
        fail("the Deals overlay build is missing or its base is not the live file")
    for name in patched:
        if name not in PAGE_FILES:
            fail(f"the storefront build made {name}, which is not a live page file")
        if sha((STORE / "base" / name).read_bytes()) != sha((LIVE_PAGES / name).read_bytes()):
            fail(f"storefront/base/{name} is not the live file")
    old, new = OLD_TAG.encode(), NEW_TAG.encode()
    files: dict[str, bytes] = {}
    for name in PAGE_FILES:
        live = (LIVE_PAGES / name).read_bytes()
        if sha(live) != rows.get(f"server/assets/{name.replace(NEW_TAG, OLD_TAG)}"):
            fail(f"base/storefront-live/{name} is not the live file")
        data = patched.get(name, live)
        files["server/assets/" + name.replace(OLD_TAG, NEW_TAG)] = data.replace(old, new)
    files["server/assets/" + DEALS_NEW] = deals
    for path, data in files.items():
        if old in data:
            fail(f"{path} still names an old page file")
        for ref in re.findall(rb'["\']\./([A-Za-z0-9_.-]+\.(?:js|css))["\']', data):
            if new in ref and "server/assets/" + ref.decode() not in files:
                fail(f"{path} names a missing file {ref.decode()}")
    index_live = (LIVE_PAGES / "index.html").read_bytes()
    if sha(index_live) != rows[SHOP_INDEX]:
        fail("base/storefront-live/index.html is not the live page")
    index = index_live
    index = once(index, f'src="/assets/{MAIN}{OLD_TAG}.js"'.encode(), f'src="/assets/{MAIN}{NEW_TAG}.js"'.encode())
    index = once(index, f'src="/assets/{DEALS_OLD}"'.encode(), f'src="/assets/{DEALS_NEW}"'.encode())
    if old in index:
        fail("the new index.html still names an old page file")
    files[SHOP_INDEX] = index
    return files


def load() -> tuple[dict[str, bytes], dict[str, str], dict[str, str], dict[str, str]]:
    rows = dict(live_rows())
    files = make_candidate.build()
    if set(files) != set(SERVER_FILES):
        fail(f"candidate files {sorted(files)} are not the server list")
    files.update(storefront_files(rows))
    if set(files) != set(REPLACED) | set(ADDED):
        fail("the file lists do not match the files")
    for path in ADDED:
        if path in rows:
            fail(f"{path} already has a live manifest row")
    old = {path: rows[path] for path in REPLACED}
    new = {path: sha(data) for path, data in files.items()}
    unchanged = {path: rows[path] for path in UNCHANGED}
    return files, old, new, unchanged


def new_manifest(new: dict[str, str]) -> bytes:
    """The same steps as stage_manifest in the deploy script."""
    result = [f"{new.get(path, digest) if path in REPLACED else digest}  {path}" for path, digest in live_rows()]
    result += [f"{new[path]}  {path}" for path in sorted(ADDED)]
    return ("\n".join(result) + "\n").encode("utf-8")


def write_payload(files: dict[str, bytes], old: dict[str, str], new: dict[str, str]) -> str:
    members = dict(files)
    release = {
        "release": "seller-20261224",
        "summary": "No shop name, address or phone on product pages: seller details link and route off, single-product and related "
                   "answers carry no shop fields (the product list is unchanged), Deals offers carry no shop name, no Local Shop badge, "
                   "trust line 'Sold and supported by Vibe4You, Neemuch'.  Code only: no product, order or setting is changed.",
        "source_commit": make_candidate.OLD_COMMIT + ".." + make_candidate.TIP,
        "built_on_live_manifest_sha256": BASE_MANIFEST_SHA256,
        "replaced": {path: {"old_sha256": old[path], "new_sha256": new[path]} for path in REPLACED},
        "added": {path: new[path] for path in ADDED},
        "services_restarted": ["vibe4you-production-public (first; the tunnel follows it)", "vibe4you-production-admin"],
        "database_changes_at_deploy": "none",
        "rollback": "code only; the old shop page files stay on disk, so a rollback restores 5 files and the manifest",
    }
    members["RELEASE_MANIFEST.json"] = (json.dumps(release, indent=2, sort_keys=True) + "\n").encode()
    members["candidate.sha256"] = "".join(f"{sha(members[name])}  {name}\n" for name in sorted(members)).encode()
    target = OUT / PAYLOAD_NAME
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name in sorted(members):
            info = zipfile.ZipInfo(name, date_time=ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            info.create_system = 3
            archive.writestr(info, members[name], compresslevel=9)
    return sha(target.read_bytes())


def bash_map(name: str, rows: dict[str, str]) -> str:
    return f"declare -A {name}=(\n" + "".join(f'  [{k}]="{v}"\n' for k, v in rows.items()) + ")\n"


def fill(text: str, values: dict[str, str], label: str) -> bytes:
    for key, value in values.items():
        text = text.replace(f"@@{key}@@", value)
    if "@@" in text:
        fail(f"{label} has an unfilled placeholder")
    if "\r" in text:
        fail(f"{label} has Windows line endings")
    return text.encode("utf-8")


def main() -> None:
    files, old, new, unchanged = load()
    OUT.mkdir(exist_ok=True)
    payload_sha = write_payload(files, old, new)
    members = ["candidate.sha256", "RELEASE_MANIFEST.json"] + list(REPLACED) + list(ADDED)
    allow = ",\n".join(f'    "{name}"' for name in members)
    main_script = f"{MAIN}{NEW_TAG}.js"
    values = {"BASE_MANIFEST_SHA256": BASE_MANIFEST_SHA256, "PAYLOAD_SHA256": payload_sha, "ALLOWLIST": allow,
              "NEW_MANIFEST_SHA256": sha(new_manifest(new)), "MAIN_SCRIPT": main_script}
    preflight = fill(derive_templates.derive_preflight(), dict(values, PREFLIGHT_MAPS=(
        bash_map("OLD", old) + f"NEW_ROWS=({' '.join(ADDED)})\n" + bash_map("IMPORTED", unchanged))), "preflight")
    (OUT / PREFLIGHT_NAME).write_bytes(preflight)
    deploy = fill(derive_templates.derive_deploy(), dict(values, PREFLIGHT_SHA256=sha(preflight), FILE_MAPS=(
        f"readonly REPLACED=({' '.join(REPLACED)})\nreadonly ADDED=({' '.join(ADDED)})\n"
        + bash_map("OLD", old) + bash_map("NEW", new) + bash_map("UNCHANGED", unchanged)),
        STAGE_LISTS=f"replaced = {json.dumps(old)}\nadded = {json.dumps(list(ADDED))}\n"), "deploy")
    (OUT / DEPLOY_NAME).write_bytes(deploy)
    runbook = fill((HERE / "templates" / "RUNBOOK.template.md").read_text(encoding="utf-8"),
                   {"PAYLOAD_SHA256": payload_sha, "DEPLOY_SHA256": sha(deploy), "PREFLIGHT_SHA256": sha(preflight),
                    "COMMIT": make_candidate.TIP}, "runbook")
    (OUT / "RUNBOOK.md").write_bytes(runbook)
    names = [PAYLOAD_NAME, DEPLOY_NAME, PREFLIGHT_NAME, "RUNBOOK.md"]
    (OUT / "SHA256SUMS").write_bytes("".join(f"{sha((OUT / n).read_bytes())}  {n}\n" for n in names).encode())
    for name in names:
        print(sha((OUT / name).read_bytes()), name)
    print(values["NEW_MANIFEST_SHA256"], "new integrity manifest")


if __name__ == "__main__":
    main()
