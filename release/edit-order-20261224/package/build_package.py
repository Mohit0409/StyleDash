#!/usr/bin/env python3
"""Build ``dist/`` of V4Y-EDITORDER-20261224 (admin Edit Order: swap the product on an order that is not shipped; CODE only, no data is
changed at deploy). Offline, deterministic.

    python -X utf8 -I -B release/edit-order-20261224/package/build_package.py

make_candidate.py builds the 3 admin files from the committed branch and the pinned live bytes; derive_templates.py derives the deploy
and preflight scripts from the trust ones; this script fills the pins and zips.  No file is added: 3 files are replaced.
base/live-manifest-375e33ad.sha256 is the live manifest AFTER the seller-details release (rebuilt offline from the 0530dc19 manifest
and the seller payload; it hashes to the value the owner's deploy output printed).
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
BASE_MANIFEST_FILE = "live-manifest-375e33ad.sha256"
BASE_MANIFEST_SHA256 = "375e33adc5de36bdf109978ddba9019bc73f4941680a3601faeef814b3c7f72f"
BASE_MANIFEST_ROWS = 2321
PAYLOAD_NAME = "EDITORDER_PAYLOAD_20261224.zip"
DEPLOY_NAME = "EDITORDER_DEPLOY.sh"
PREFLIGHT_NAME = "EDITORDER_PREFLIGHT_READONLY.sh"
ZIP_TIME = (2026, 12, 24, 0, 0, 0)
SERVER_FILES = ("admin/serve.py", "admin/order_changes.py", "admin/admin/admin.js")
REPLACED = SERVER_FILES
ADDED: tuple[str, ...] = ()
# live files the new code reads and this release leaves alone: they must be exactly the live files
UNCHANGED = (
    "admin/styledash_shops.py", "admin/styledash_reviews.py", "admin/styledash_security.py", "admin/styledash_admin.py",
    "admin/catalog_normalization.py", "admin/store_categories.py", "admin/shop_gst.py", "admin/product_stories.py",
    "admin/order_list.py", "admin/webpush.py", "admin/announcements.py", "admin/admin/index.html",
    "server/serve.py",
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


def load() -> tuple[dict[str, bytes], dict[str, str], dict[str, str], dict[str, str]]:
    rows = dict(live_rows())
    files = make_candidate.build()
    if set(files) != set(SERVER_FILES):
        fail(f"candidate files {sorted(files)} are not the admin list")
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
        "release": "editorder-20261224",
        "summary": "Admin Edit Order: swap the product on an order that is not shipped yet. Quantity, price, total, payment, tracking ID "
                   "and status never change; stock moves from the old product to the new one; GST is worked out again for the new "
                   "product. Code only: no product, order or setting is changed at deploy.",
        "source_commit": make_candidate.OLD_COMMIT + ".." + make_candidate.TIP,
        "built_on_live_manifest_sha256": BASE_MANIFEST_SHA256,
        "replaced": {path: {"old_sha256": old[path], "new_sha256": new[path]} for path in REPLACED},
        "added": {},
        "services_restarted": ["vibe4you-production-public (first; the tunnel follows it)", "vibe4you-production-admin"],
        "database_changes_at_deploy": "none",
        "rollback": "code only; a rollback restores 3 files and the manifest",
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
    values = {"BASE_MANIFEST_SHA256": BASE_MANIFEST_SHA256, "PAYLOAD_SHA256": payload_sha, "ALLOWLIST": allow,
              "NEW_MANIFEST_SHA256": sha(new_manifest(new))}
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
