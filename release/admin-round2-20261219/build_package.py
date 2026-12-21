#!/usr/bin/env python3
"""Build ``dist/`` of V4Y-ADMR2-20261219 (admin Orders round 2 fixes; admin only).  Offline and deterministic.

    <python> -I -B release/admin-round2-20261219/build_package.py

The old files come from BASE_COMMIT and the new ones from TARGET_COMMIT, so a change in the working folder cannot slip
into the package.  Every old file must equal its row in ``base/live-manifest.sha256``, the live integrity manifest as
the returns release of 19 December left it.  The shop, the database and the public program are not part of this.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = HERE / "dist"

BASE_COMMIT = "b174327"
TARGET_COMMIT = "3af3d4a"
BASE_MANIFEST_SHA256 = "2d63885bdfd3c336d131f4902bc88c9c1b0479f7af6c03bcec5dd3e3e268f8b9"
BASE_MANIFEST_ROWS = 2207
PAYLOAD_NAME = "ADMR2_PAYLOAD_20261219.zip"
DEPLOY_NAME = "ADMR2_DEPLOY.sh"
PREFLIGHT_NAME = "ADMR2_PREFLIGHT_READONLY.sh"
ZIP_TIME = (2026, 12, 19, 0, 0, 0)

# server path -> repository path
ADMIN_REPLACED = {
    "admin/serve.py": "scripts/termux-admin-server.py",
    "admin/order_list.py": "scripts/order_list.py",
    "admin/admin/admin.js": "server/admin/admin.js",
    "admin/admin/admin.css": "server/admin/admin.css",
    "admin/admin/index.html": "server/admin/index.html",
}
ADMIN_ADDED: dict[str, str] = {}
REPLACED = tuple(ADMIN_REPLACED)
ADDED = tuple(ADMIN_ADDED)
# live files the new code calls, and this release leaves alone
UNCHANGED = ("admin/order_documents.py", "admin/order_profit.py", "admin/gst_engine.py", "admin/order_changes.py",
             "admin/styledash_admin.py")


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


def release_files() -> dict[str, bytes]:
    return {server: show(TARGET_COMMIT, repo) for server, repo in {**ADMIN_REPLACED, **ADMIN_ADDED}.items()}


def load() -> tuple[dict[str, bytes], dict[str, str], dict[str, str], dict[str, str]]:
    rows = dict(live_rows())
    files = release_files()
    old, new = {}, {}
    for server, data in files.items():
        new[server] = sha(data)
        before = show(BASE_COMMIT, ADMIN_REPLACED[server])
        if sha(before) != rows.get(server):
            fail(f"{server}: {BASE_COMMIT} does not hold the live file")
        if sha(data) == rows[server]:
            fail(f"{server} is unchanged")
        if data.count(b"\r") > before.count(b"\r"):
            fail(f"{server} gained carriage returns")
        if any(byte < 32 and byte not in (9, 10, 13) for byte in data):
            fail(f"{server} contains a control byte")
        old[server] = rows[server]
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
        "release": "admr2-20261219",
        "summary": "Admin Orders: honest quick-filter counts, Awaiting payment and Payment review chips, clearer "
                   "timeline, Preparing to Packed, chips visible on every screen width, exact refund amounts.",
        "source_commit": TARGET_COMMIT,
        "built_on_live_manifest_sha256": BASE_MANIFEST_SHA256,
        "replaced": {path: {"old_sha256": old[path], "new_sha256": new[path]} for path in REPLACED},
        "added": {},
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
    preflight = fill("ADMR2_PREFLIGHT.template.sh", dict(values, PREFLIGHT_MAPS=(
        bash_map("OLD", old) + f"NEW_ROWS=({' '.join(ADDED)})\n" + bash_map("IMPORTED", unchanged))))
    (OUT / PREFLIGHT_NAME).write_bytes(preflight)
    deploy = fill("ADMR2_DEPLOY.template.sh", dict(values, PREFLIGHT_SHA256=sha(preflight), FILE_MAPS=(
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
