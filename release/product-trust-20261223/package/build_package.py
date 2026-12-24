#!/usr/bin/env python3
"""Build ``dist/`` of V4Y-TRUST-20261223 (buyer trust on product pages, five phases). Offline and deterministic.

    python -X utf8 -I -B release/product-trust-20261223/package/build_package.py

Order of work:  ../storefront/build_frontend.py patches the 8 shop page files (kept under their live names in ../storefront/out);
make_candidate.py builds the 8 server files from the branch and the pinned live bytes; derive_templates.py derives the deploy
and preflight scripts from the 22 December scripts; this script renames ALL 56 shop page files to a new tag (so nothing a
browser or Cloudflare cached under an old name can be confused with the new files), fills the pins and zips.
base/live-manifest-226a555f.sha256 is the live manifest AFTER the 23 December WATCHIDS r5 release AND the 23 December
Stories release (the Stories package's new integrity manifest). Deploy Stories first.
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
BASE_MANIFEST_FILE = "live-manifest-226a555f.sha256"
BASE_MANIFEST_SHA256 = "226a555f0cf70dcde535e208b3aff32e8b773d8c92d225578ef3bdbd41666bef"
BASE_MANIFEST_ROWS = 2208
OLD_TAG, NEW_TAG = "-v4y-outpol-r1", "-v4y-trust-r1"
MAIN = "index-MMTPd8z_"
SHOP_INDEX = "server/index.html"
PAYLOAD_NAME = "TRUST_PAYLOAD_20261223.zip"
DEPLOY_NAME = "TRUST_DEPLOY.sh"
PREFLIGHT_NAME = "TRUST_PREFLIGHT_READONLY.sh"
ZIP_TIME = (2026, 12, 23, 0, 0, 0)
SERVER_FILES = (
    "admin/serve.py", "admin/styledash_shops.py", "admin/styledash_reviews.py", "admin/admin/admin.js", "admin/admin/index.html",
    "server/serve.py", "server/styledash_shops.py", "server/styledash_reviews.py",
)
REPLACED = SERVER_FILES + (SHOP_INDEX,)
PAGE_FILES = sorted(p.name for p in LIVE_PAGES.glob(f"*{OLD_TAG}.*"))
ADDED = tuple("server/assets/" + name.replace(OLD_TAG, NEW_TAG) for name in PAGE_FILES)
# live files the new code reads and this release leaves alone: they must be exactly the live files
UNCHANGED = (
    "admin/styledash_security.py", "admin/catalog_normalization.py", "admin/store_categories.py", "admin/styledash_admin.py",
    "server/styledash_security.py", "server/catalog_normalization.py", "server/store_categories.py",
    "server/seo_catalog.py", "server/watch_seo_titles.json", "server/watch_merchant_fields.py", "server/watch_seo_titles.py",
    "server/merchant_field_edits.json",
    # the 23 December Stories release must be live first: the page loads its script and the servers import its module
    "server/product_stories.py", "admin/product_stories.py", "server/assets/v4y-stories-universal-20261223-r2.js",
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
    """The 56 renamed page files and the new index.html."""
    if len(PAGE_FILES) != 56:
        fail(f"expected 56 live page files, found {len(PAGE_FILES)}")
    subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", str(STORE / "build_frontend.py")], cwd=STORE, check=True,
                   stdout=subprocess.DEVNULL)
    patched = {p.name: p.read_bytes() for p in (STORE / "out").glob("*.js")}
    for name in patched:
        if name not in PAGE_FILES:
            fail(f"the storefront build made {name}, which is not a live page file")
    old, new = OLD_TAG.encode(), NEW_TAG.encode()
    files: dict[str, bytes] = {}
    for name in PAGE_FILES:
        live = (LIVE_PAGES / name).read_bytes()
        if sha(live) != rows.get(f"server/assets/{name}"):
            fail(f"base/storefront-live/{name} is not the live file")
        data = patched.get(name, live)
        if old not in data and name.endswith(".js") and name.startswith("index-"):
            fail("the main script names no page file")
        files["server/assets/" + name.replace(OLD_TAG, NEW_TAG)] = data.replace(old, new)
    for path, data in files.items():
        if old in data:
            fail(f"{path} still names an old page file")
        for ref in re.findall(rb'["\']\./([A-Za-z0-9_.-]+\.(?:js|css))["\']', data):
            if new in ref and "server/assets/" + ref.decode() not in files:
                fail(f"{path} names a missing file {ref.decode()}")
    index_live = (LIVE_PAGES / "index.html").read_bytes()
    if sha(index_live) != rows[SHOP_INDEX]:
        fail("base/storefront-live/index.html is not the live page")
    sys.path.insert(0, str(STORE))
    import build_frontend  # noqa: E402
    index = build_frontend.build_index(index_live.decode("utf-8")).encode("utf-8")
    if index.count(old) != 1:
        fail("the new index.html must name exactly one page file (the main script)")
    index = once(index, f'src="/assets/{MAIN}{OLD_TAG}.js"'.encode(), f'src="/assets/{MAIN}{NEW_TAG}.js"'.encode())
    if b"product-assurances" in index:
        fail("the new index.html still loads the old assurance row")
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
        "release": "trust-20261223",
        "summary": "Buyer trust on product pages: trust box and honest delivery text, authorised-dealer and seller details, "
                   "warranty / box / watch facts and photo labels, reviews only from delivered orders, whole-rupee prices.",
        "source_commit": make_candidate.BASE_COMMIT + ".." + make_candidate.TIP,
        "built_on_live_manifest_sha256": BASE_MANIFEST_SHA256,
        "replaced": {path: {"old_sha256": old[path], "new_sha256": new[path]} for path in REPLACED},
        "added": {path: new[path] for path in ADDED},
        "services_restarted": ["vibe4you-production-public (first; the tunnel follows it)", "vibe4you-production-admin"],
        "database_changes_at_deploy": "two new empty tables (authorised_dealer_settings, product_trust_info); schema markers 14 and 15",
        "rollback": "code only; the two empty tables stay",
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
