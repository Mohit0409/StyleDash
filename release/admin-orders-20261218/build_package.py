#!/usr/bin/env python3
"""Build ``dist/`` of V4Y-ADMORD-20261218 (admin Orders list improvements and the customer Delivery Requests page).
Offline and deterministic.

    <python> -I -B release/admin-orders-20261218/build_package.py

The old files come from BASE_COMMIT (the live files, byte for byte) and the new ones from TARGET_COMMIT, so a change in
the working folder cannot slip into the package.  Every old file must equal its row in ``base/live-manifest.sha256``,
a copy of the live integrity manifest.  The two scripts are ``templates/`` with the hashes filled in; compare them with
the 4 December admin-only scripts in ``base/`` to see what changed.

The customer page is not built from git main (the live shop differs from it).  ``storefront/live/`` holds the live
index.html and the 54 linked page files (each must equal its manifest row); ``storefront/view/`` holds the output of
``scripts/build-delivery-request-view.mjs`` of DELIVERY_COMMIT run on the live delivery page.  Browsers cache page
files for a year, so all of them get new names here and index.html points at the new main file.  The old files stay.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = HERE / "dist"

BASE_COMMIT = "a76c18e"
TARGET_COMMIT = "840eb20"
BASE_MANIFEST_SHA256 = "42e0f2cf1a50c198cd85bef6d667ee6af2b0b800bd69ede5c6dc66c1fb69b7d3"
BASE_MANIFEST_ROWS = 2094
PAYLOAD_NAME = "ADMORD_PAYLOAD_20261218.zip"
DEPLOY_NAME = "ADMORD_DEPLOY.sh"
PREFLIGHT_NAME = "ADMORD_PREFLIGHT_READONLY.sh"
ZIP_TIME = (2026, 12, 18, 0, 0, 0)

# server path -> repository path
ADMIN_REPLACED = {
    "admin/serve.py": "scripts/termux-admin-server.py",
    "admin/admin/admin.js": "server/admin/admin.js",
    "admin/admin/admin.css": "server/admin/admin.css",
    "admin/admin/index.html": "server/admin/index.html",
}
ADMIN_ADDED = {"admin/order_list.py": "scripts/order_list.py"}
DELIVERY_COMMIT = "3d8d5ce"  # branch dev/delivery-requests-ux-20261218
OLD_TAG, NEW_TAG = "-v4y-rates-split-r1.js", "-v4y-drview-r1.js"
MAIN, PAGE = "index-MMTPd8z_", "OutsideDeliveryRequests-ClStqVLS"
VIEW = "delivery-request-view"
SHOP_INDEX = "server/index.html"
REPLACED = (*ADMIN_REPLACED, SHOP_INDEX)
ADDED = (*ADMIN_ADDED, *sorted("server/assets/" + p.name.replace(OLD_TAG, NEW_TAG)
                               for p in (HERE / "storefront" / "live").glob("*" + OLD_TAG)),
         *(f"server/assets/{VIEW}{NEW_TAG[:-3]}{extension}" for extension in (".js", ".css")))
# live files the new code calls or sits beside, and this release leaves alone
UNCHANGED = ("admin/order_documents.py", "admin/order_profit.py", "admin/gst_engine.py", "admin/order_changes.py",
             "admin/styledash_admin.py", f"server/assets/{MAIN}{OLD_TAG}",
             f"server/assets/{PAGE}{OLD_TAG}")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fail(message: str) -> None:
    sys.exit(f"STOP: {message}")


def show(commit: str, path: str) -> bytes:
    return subprocess.run(["git", "show", f"{commit}:{path}"], cwd=REPO, check=True, capture_output=True).stdout


def live_rows() -> list[tuple[str, str]]:
    data = (HERE / "base" / "live-manifest.sha256").read_bytes()
    if sha(data) != BASE_MANIFEST_SHA256:
        fail("base/live-manifest.sha256 is not the pinned live manifest")
    rows = [(line.split("  ", 1)[1], line.split("  ", 1)[0]) for line in data.decode().splitlines()]
    if len(rows) != BASE_MANIFEST_ROWS or len(dict(rows)) != len(rows):
        fail(f"live manifest has {len(rows)} rows")
    return rows


def once(data: bytes, old: bytes, new: bytes) -> bytes:
    if data.count(old) != 1:
        fail(f"expected exactly one {old!r}")
    return data.replace(old, new)


def storefront() -> tuple[bytes, dict[str, bytes]]:
    """The new index.html and the new page files, by server path."""
    rows = dict(live_rows())
    live, view = HERE / "storefront" / "live", HERE / "storefront" / "view"
    index = (live / "index.html").read_bytes()
    if sha(index) != rows.get(SHOP_INDEX):
        fail("storefront/live/index.html is not the live page")
    chunks = sorted(live.glob("*" + OLD_TAG))
    if len(chunks) != 54:
        fail(f"expected 54 live page files, found {len(chunks)}")
    old, new = OLD_TAG.encode(), NEW_TAG.encode()
    stem = NEW_TAG[:-len(".js")]
    added: dict[str, bytes] = {}
    for chunk in chunks:
        data = chunk.read_bytes()
        if sha(data) != rows.get(f"server/assets/{chunk.name}"):
            fail(f"storefront/live/{chunk.name} is not the live file")
        if chunk.name == PAGE + OLD_TAG:
            data = (view / chunk.name).read_bytes()
            for extension in (".js", ".css"):
                reference = f"./{VIEW}{extension}".encode()
                if data.count(reference) != 1:
                    fail(f"the built page does not name {VIEW}{extension} exactly once")
                data = data.replace(reference, f"./{VIEW}{stem}{extension}".encode())
        added["server/assets/" + chunk.name.replace(OLD_TAG, NEW_TAG)] = data.replace(old, new)
    # Two changes to what DELIVERY_COMMIT says, both asked for by the owner after review:
    # - not every failed order is refunded by itself, so the page no longer promises that;
    # - cancelling an unpaid order must not close its request: the live page still offers Pay, so this one does too.
    view_js = once((view / f"{VIEW}.js").read_bytes(), b"it's refunded automatically.",
                   b"contact us and we'll check it and refund you.")
    view_js = once(view_js, b'["cancelled", "delivered", "completed"].includes(order.status)) return order.status;',
                   b'["cancelled", "delivered", "completed"].includes(order.status) && !(order.status === "cancelled" && '
                   b'["quoted", "payment_pending"].includes(status))) return order.status;')
    # A live script (v4y-product-request) puts "Can't find a product? Request it" into the first <footer> of the page,
    # which must stay the site footer.  The new cards used <footer> for their buttons, so the button landed in the first
    # card.  The card row becomes a <div> here; the source on DELIVERY_COMMIT still says <footer>.
    script = once(view_js, b'createElement("footer", { className: "dr-actions" }',
                  b'createElement("div", { className: "dr-actions dr-foot" }')
    if b'"footer"' in script:
        fail("the built page still creates a footer element")
    added[f"server/assets/{VIEW}{stem}.js"] = script.replace(old, new)
    added[f"server/assets/{VIEW}{stem}.css"] = once((view / f"{VIEW}.css").read_bytes(), b".dr-card footer", b".dr-card .dr-foot")
    for path, data in added.items():
        if old in data:
            fail(f"{path} still names an old page file")
        for name in re.findall(rb'["\']\./([A-Za-z0-9_.-]+\.(?:js|css))["\']', data):
            if name.endswith((new, f"{stem}.css".encode())) and "server/assets/" + name.decode() not in added:
                fail(f"{path} names a missing file {name.decode()}")
    main_old, main_new = f'src="/assets/{MAIN}{OLD_TAG}"'.encode(), f'src="/assets/{MAIN}{NEW_TAG}"'.encode()
    if index.count(main_old) != 1:
        fail("index.html does not load the main file exactly once")
    return index.replace(main_old, main_new), added


def release_files() -> dict[str, bytes]:
    """Every file this release installs: the admin files from git, then the shop page (index.html last)."""
    index, added = storefront()
    files = {server: show(TARGET_COMMIT, repo) for server, repo in {**ADMIN_REPLACED, **ADMIN_ADDED}.items()}
    files.update(added)
    files[SHOP_INDEX] = index
    return files


def load() -> tuple[dict[str, bytes], dict[str, str], dict[str, str], dict[str, str]]:
    rows = dict(live_rows())
    files = release_files()
    old, new = {}, {}
    for server, data in files.items():
        new[server] = sha(data)
        if server not in REPLACED:
            if server in rows:
                fail(f"{server} already has a live manifest row")
        else:
            if server in ADMIN_REPLACED:
                before = show(BASE_COMMIT, ADMIN_REPLACED[server])
                if sha(before) != rows.get(server):
                    fail(f"{server}: {BASE_COMMIT} does not hold the live file")
            else:
                before = (HERE / "storefront" / "live" / "index.html").read_bytes()
            if sha(data) == rows[server]:
                fail(f"{server} is unchanged")
            if data.count(b"\r") > before.count(b"\r"):
                fail(f"{server} gained carriage returns")
            old[server] = rows[server]
        if server in ADMIN_ADDED and b"\r" in data:
            fail(f"{server} contains a carriage return")
        if server.startswith("admin/") and any(byte < 32 and byte not in (9, 10, 13) for byte in data):
            fail(f"{server} contains a control byte")
    if set(REPLACED) | set(ADDED) != set(files):
        fail("the file lists do not match the files")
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
        "release": "admord-20261218",
        "summary": "Admin Orders list: paging and search on the server, quick filters, tidier order cards, grouped menu, "
                   "status timeline, supplier bill badge and printable parcel labels. Shop: redesigned Delivery Requests page.",
        "source_commit": TARGET_COMMIT,
        "built_on_live_manifest_sha256": BASE_MANIFEST_SHA256,
        "delivery_page_commit": DELIVERY_COMMIT,
        "replaced": {path: {"old_sha256": old[path], "new_sha256": new[path]} for path in REPLACED},
        "added": {path: new[path] for path in ADDED},
        "services_restarted": ["vibe4you-production-admin"],
        "database_changes_at_deploy": "none",
        "rollback": "code only",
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


def fill(name: str, values: dict[str, str]) -> bytes:
    text = (HERE / "templates" / name).read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace(f"@@{key}@@", value)
    if "@@" in text:
        fail(f"{name} has an unfilled placeholder")
    if "\r" in text:
        fail(f"{name} has Windows line endings")
    return text.encode("utf-8")


def main() -> None:
    files, old, new, unchanged = load()
    OUT.mkdir(exist_ok=True)
    payload_sha = write_payload(files, old, new)
    members = ["candidate.sha256", "RELEASE_MANIFEST.json"] + list(REPLACED) + list(ADDED)
    allow = ",\n".join(f'    "{name}"' for name in members)
    values = {"BASE_MANIFEST_SHA256": BASE_MANIFEST_SHA256, "PAYLOAD_SHA256": payload_sha, "ALLOWLIST": allow,
              "NEW_MANIFEST_SHA256": sha(new_manifest(new))}
    preflight = fill("ADMORD_PREFLIGHT.template.sh", dict(values, PREFLIGHT_MAPS=(
        bash_map("OLD", old) + f"NEW_ROWS=({' '.join(ADDED)})\n" + bash_map("IMPORTED", unchanged))))
    (OUT / PREFLIGHT_NAME).write_bytes(preflight)
    deploy = fill("ADMORD_DEPLOY.template.sh", dict(values, PREFLIGHT_SHA256=sha(preflight), FILE_MAPS=(
        f"readonly REPLACED=({' '.join(REPLACED)})\nreadonly ADDED=({' '.join(ADDED)})\n"
        + bash_map("OLD", old) + bash_map("NEW", new) + bash_map("UNCHANGED", unchanged)),
        STAGE_LISTS=f"replaced = {json.dumps(old)}\nadded = {json.dumps(list(ADDED))}\n"))
    (OUT / DEPLOY_NAME).write_bytes(deploy)
    runbook = fill("RUNBOOK.template.md", {"PAYLOAD_SHA256": payload_sha, "DEPLOY_SHA256": sha(deploy),
                                           "PREFLIGHT_SHA256": sha(preflight)})
    (OUT / "RUNBOOK.md").write_bytes(runbook)
    names = [PAYLOAD_NAME, DEPLOY_NAME, PREFLIGHT_NAME, "RUNBOOK.md"]
    (OUT / "SHA256SUMS").write_bytes("".join(f"{sha((OUT / n).read_bytes())}  {n}\n" for n in names).encode())
    for name in names:
        print(sha((OUT / name).read_bytes()), name)
    print(values["NEW_MANIFEST_SHA256"], "new integrity manifest")


if __name__ == "__main__":
    main()
