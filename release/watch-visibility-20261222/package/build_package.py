#!/usr/bin/env python3
"""Build ``dist/`` of V4Y-WATCHIDS-20261222 (barcode/model number for products, watch title cleanup). Offline and deterministic.

    python -I -B release/watch-visibility-20261222/package/build_package.py

Order of work:  make_candidate.py builds the 8 new files from the commit and the pinned live bytes; derive_templates.py
derives the deploy and preflight scripts from the 21 December admin scripts; this script fills the pins and zips.
base/live-manifest.sha256 is the live manifest AFTER the 21 December admin release (rebuilt, hash checked against the one recorded then).
"""
from __future__ import annotations

import hashlib
import json
import sys
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import derive_templates  # noqa: E402
import make_candidate  # noqa: E402

OUT = HERE / "dist"
BASE_MANIFEST_SHA256 = "c7608aab4be995465747f41a547b0b2da976f9f6bc8e4b6018c3af526ccd15f2"
BASE_MANIFEST_ROWS = 2207
PAYLOAD_NAME = "WATCHIDS_PAYLOAD_20261222.zip"
DEPLOY_NAME = "WATCHIDS_DEPLOY.sh"
PREFLIGHT_NAME = "WATCHIDS_PREFLIGHT_READONLY.sh"
ZIP_TIME = (2026, 12, 22, 0, 0, 0)
REPLACED = (
    "admin/serve.py", "admin/styledash_shops.py", "admin/admin/admin.js", "admin/admin/index.html",
    "server/serve.py", "server/seo_catalog.py", "server/styledash_shops.py", "server/watch_seo_titles.json",
)
ADDED: tuple[str, ...] = ()
# live files the new code reads and this release leaves alone: they must be exactly the live files
UNCHANGED = (
    "admin/styledash_security.py", "admin/catalog_normalization.py", "admin/store_categories.py", "admin/styledash_admin.py",
    "server/styledash_security.py", "server/catalog_normalization.py", "server/store_categories.py",
    "server/watch_merchant_fields.py", "server/watch_seo_titles.py", "server/merchant_field_edits.json",
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fail(message: str) -> None:
    sys.exit(f"STOP: {message}")


def live_rows() -> list[tuple[str, str]]:
    data = (HERE / "base" / "live-manifest.sha256").read_bytes()
    if sha(data) != BASE_MANIFEST_SHA256:
        fail("base/live-manifest.sha256 is not the pinned live manifest")
    rows = [(line.split("  ", 1)[1], line.split("  ", 1)[0]) for line in data.decode().splitlines()]
    if len(rows) != BASE_MANIFEST_ROWS or len(dict(rows)) != len(rows):
        fail(f"live manifest has {len(rows)} rows")
    return rows


def load() -> tuple[dict[str, bytes], dict[str, str], dict[str, str], dict[str, str]]:
    rows = dict(live_rows())
    files = make_candidate.build()
    if set(files) != set(REPLACED):
        fail(f"candidate files {sorted(files)} are not the replaced list")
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
        "release": "watchids-20261222",
        "summary": "Barcode (gtin) and model number (mpn) for products: admin form, product data, Google feed and page data; "
                   "placeholder words dropped from watch feed titles; 92 more reviewed watch titles.",
        "source_commit": make_candidate.COMMIT,
        "built_on_live_manifest_sha256": BASE_MANIFEST_SHA256,
        "replaced": {path: {"old_sha256": old[path], "new_sha256": new[path]} for path in REPLACED},
        "added": {},
        "services_restarted": ["vibe4you-production-public (first; the tunnel follows it)", "vibe4you-production-admin"],
        "database_changes_at_deploy": "shop_product_submissions gains nullable gtin and mpn; schema marker 13",
        "rollback": "code only; the two columns stay",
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
                    "COMMIT": make_candidate.COMMIT}, "runbook")
    (OUT / "RUNBOOK.md").write_bytes(runbook)
    names = [PAYLOAD_NAME, DEPLOY_NAME, PREFLIGHT_NAME, "RUNBOOK.md"]
    (OUT / "SHA256SUMS").write_bytes("".join(f"{sha((OUT / n).read_bytes())}  {n}\n" for n in names).encode())
    for name in names:
        print(sha((OUT / name).read_bytes()), name)
    print(values["NEW_MANIFEST_SHA256"], "new integrity manifest")


if __name__ == "__main__":
    main()
