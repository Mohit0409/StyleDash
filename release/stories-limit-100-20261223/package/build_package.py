#!/usr/bin/env python3
"""Build ``dist/`` of V4Y-STORIES-20261223 (site-wide stories up to 100, paged, light on first load). Offline and deterministic.

    python -X utf8 -I -B release/stories-limit-100-20261223/package/build_package.py

make_candidate.py builds the 6 server files, the new shop page and the new stories script from the branch and the pinned live
bytes; derive_templates.py derives the deploy and preflight scripts from the 22 December scripts; this script fills the pins
and zips. base/live-manifest-60fdd77e.sha256 is the live manifest AFTER the 23 December WATCHIDS r5 release.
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
BASE_MANIFEST_FILE = "live-manifest-60fdd77e.sha256"
BASE_MANIFEST_SHA256 = "60fdd77efd37ddc465dbb2e9aa52f3d96f6e4710cb19ca0a8223a6adb3b09be0"
BASE_MANIFEST_ROWS = 2207
SHOP_INDEX = "server/index.html"
PAYLOAD_NAME = "STORIES_PAYLOAD_20261223.zip"
DEPLOY_NAME = "STORIES_DEPLOY.sh"
PREFLIGHT_NAME = "STORIES_PREFLIGHT_READONLY.sh"
ZIP_TIME = (2026, 12, 23, 0, 0, 0)
SERVER_FILES = (
    "admin/serve.py", "admin/product_stories.py", "admin/admin/admin.js", "admin/admin/index.html",
    "server/serve.py", "server/product_stories.py",
)
REPLACED = SERVER_FILES + (SHOP_INDEX,)
ADDED = ("server/assets/" + make_candidate.SCRIPT,)
# live files the new code reads and this release leaves alone: they must be exactly the live files
UNCHANGED = (
    "admin/styledash_security.py", "admin/styledash_shops.py", "admin/styledash_reviews.py", "server/styledash_security.py",
    "server/styledash_shops.py", "server/styledash_reviews.py", "server/catalog_normalization.py", "server/store_categories.py",
    "server/seo_catalog.py", "server/watch_seo_titles.json",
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
        "release": "stories-20261223",
        "summary": "Site-wide stories up to 100: public summary and paged list, one video at a time, 1-year video cache, "
                   "admin paged list and poster tools; new storefront stories script (the old one stays).",
        "source_commit": make_candidate.BASE_COMMIT + ".." + make_candidate.TIP,
        "built_on_live_manifest_sha256": BASE_MANIFEST_SHA256,
        "replaced": {path: {"old_sha256": old[path], "new_sha256": new[path]} for path in REPLACED},
        "added": {path: new[path] for path in ADDED},
        "services_restarted": ["vibe4you-production-public (first; the tunnel follows it)", "vibe4you-production-admin"],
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
    main_script = make_candidate.SCRIPT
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
