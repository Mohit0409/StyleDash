#!/usr/bin/env python3
"""Build ``dist/`` of V4Y-OUTPOL-20261219: the returns rule for orders outside Neemuch.  Offline and deterministic.

    <python> -I -B release/returns-outside-20261219/build_package.py

``storefront/live/`` holds the live index.html and the 56 linked page files as released on 18 December; each must
equal its row in ``base/live-manifest.sha256``, a copy of the live integrity manifest.  Two of them get new text (the
Returns page and the Delivery Requests page).  Browsers cache page files for a year, so all of them get new names and
index.html points at the new main file.  The old files stay.  No admin file, server program or database changes.
The new names must never be requested from the public site before the deploy: the "not found" answer is cached there.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = HERE / "dist"

BASE_MANIFEST_SHA256 = "d712107671837536781297a6ccf0c1c6a0b3e74ace8bd847a4ae1c217b2a28ba"
BASE_MANIFEST_ROWS = 2151
PAYLOAD_NAME = "OUTPOL_PAYLOAD_20261219.zip"
DEPLOY_NAME = "OUTPOL_DEPLOY.sh"
PREFLIGHT_NAME = "OUTPOL_PREFLIGHT_READONLY.sh"
ZIP_TIME = (2026, 12, 19, 0, 0, 0)
ADMIN_COMMIT = "840eb20"  # the admin files that are live since 18 December (used by the rehearsal only)

OLD_TAG, NEW_TAG = "-v4y-drview-r1", "-v4y-outpol-r1"
MAIN, DELIVERY, RETURNS = "index-MMTPd8z_", "OutsideDeliveryRequests-ClStqVLS", "Returns-B0TWXGCR"
PRODUCT = "ProductDetail-CvQ_LhJ-"
VIEW = "delivery-request-view"
SHOP_INDEX = "server/index.html"

# ---------------------------------------------------------------------------------------------- the new words
# The owner approved this text on 19 December 2026.
INTRO_OLD = (b'"This policy applies to orders placed through Vibe4You in the current service area. Keep the item unused, '
             b'unwashed, unaltered, with original tags and packaging until your request is reviewed."})')
INTRO_NEW = (b'"The return rules depend on your delivery address: see Outside Neemuch or Neemuch orders below. Keep the '
             b'item unused, unwashed, unaltered, with original tags and packaging until your request is reviewed."})')
SECTION = (
    b'e.jsxs("section",{className:"space-y-2 rounded-xl border border-neutral-300 p-4",children:['
    b'e.jsx("h2",{className:"font-black",children:"Outside Neemuch"}),'
    b'e.jsx("p",{className:"text-sm text-neutral-600",children:"For delivery outside Neemuch (458441), we accept a '
    b'return or give a refund only if your product arrives damaged, is fake, or is the wrong item."}),'
    b'e.jsxs("ol",{className:"space-y-1 text-sm text-neutral-600",style:{listStyle:"decimal",paddingLeft:"1.25rem"},'
    b'children:['
    b'e.jsx("li",{children:"Record a video while opening the parcel. Start with it sealed, show the delivery label, '
    b'and do not pause or cut."}),'
    b'e.jsxs("li",{children:["Within ",a.LEGAL.ISSUE_REPORT_WINDOW_DAYS," days of delivery, send the video, photos and '
    b'your order number on WhatsApp to ",a.LEGAL.SUPPORT_PHONE,", or email ",a.LEGAL.SUPPORT_EMAIL,"."]}),'
    b'e.jsx("li",{children:"We check your proof. If we confirm the problem, we arrange the return and pay for it."}),'
    b'e.jsxs("li",{children:["We start your refund within ",a.LEGAL.REFUND_TIMELINE_DAYS," calendar days of '
    b'approving it."]})]}),'
    b'e.jsx("p",{className:"text-sm font-bold text-neutral-700",children:"Without an unboxing video, we cannot accept '
    b'a claim. We do not offer returns or size exchanges for a change of mind, size or colour."})]}),')
# The rest of the Returns page is grouped under two headings, so each rule says who it is for.  The sections themselves
# are not changed, only their order: (start of the section, group).
def heading(text: bytes) -> bytes:
    return b'e.jsx("h2",{className:"text-xl font-black pt-2",children:"' + text + b'"}),'


def section_start(title: bytes) -> bytes:
    return b'e.jsxs("section",{className:"space-y-2",children:[e.jsx("h2",{className:"font-black",children:"' + title + b'"})'


SECTIONS = (
    (b'e.jsxs("section",{className:"space-y-2",children:[e.jsxs("h2",{className:"font-black",children:[a.LEGAL.EXCHANGE_WINDOW_DAYS',
     "neemuch"),
    (section_start(b"Wrong, damaged, defective, or missing item"), "neemuch"),
    (section_start(b"Eligibility"), "all"),
    (b'e.jsxs("section",{className:"space-y-2",children:[e.jsx("h2",{className:"font-black",children:"Pickup and exchange charges"})',
     "neemuch"),
    (section_start(b"Refund timing"), "all"),
    (section_start(b"Cancellation"), "all"),
    (section_start(b"Try at Home"), "neemuch"),
    (b'e.jsxs("section",{className:"rounded-xl bg-neutral-100 p-4 text-sm text-neutral-700"', "all"),
)
PAGE_END = b'e.jsxs("p",{className:"text-xs text-neutral-500"'


def regroup(data: bytes) -> bytes:
    marks = [start for start, _ in SECTIONS] + [PAGE_END]
    if any(data.count(mark) != 1 for mark in marks):
        fail("a section of the Returns page was not found exactly once")
    at = [data.index(mark) for mark in marks]
    if at != sorted(at):
        fail("the sections of the Returns page are not in the expected order")
    parts = [(data[at[i]:at[i + 1]], group) for i, (_, group) in enumerate(SECTIONS)]
    if not all(part.endswith(b",") for part, _ in parts):
        fail("a section of the Returns page does not end where expected")
    of = lambda wanted: b"".join(part for part, group in parts if group == wanted)
    return (data[:at[0]] + heading(b"Neemuch orders (458441)") + of("neemuch")
            + heading(b"All orders") + of("all") + data[at[-1]:])


# the two other places on the site that offered a size exchange without saying where
FOOTER_OLD, FOOTER_NEW = b'"-Day Size Exchange"', b'"-Day Size Exchange in Neemuch"'
PRODUCT_EDITS = ((b'"Eligible items may be requested for a size exchange within 2 days.',
                  b'"In Neemuch, eligible items may be requested for a size exchange within 2 days.'),
                 (b'`Eligible for size exchange within ${t.returnWindowDays}',
                  b'`In Neemuch: eligible for size exchange within ${t.returnWindowDays}'))

# on the Delivery Requests page, above the pay buttons' refund line
VIEW_BEFORE = (b'/* @__PURE__ */ react_default.createElement("p", null, "For approved returns and cancellations, '
               b'we start refunds within ')
VIEW_LINE = (b'/* @__PURE__ */ react_default.createElement("p", null, "Outside Neemuch: returns only if the item is '
             b'damaged, fake or wrong, with an unboxing video, sent to us within 2 days of delivery."), ')

CHUNKS = sorted((HERE / "storefront" / "live").glob(f"*{OLD_TAG}.*"))
REPLACED = (SHOP_INDEX,)
ADDED = tuple("server/assets/" + p.name.replace(OLD_TAG, NEW_TAG) for p in CHUNKS)
# live files that this release leaves alone and checks
UNCHANGED = ("admin/serve.py", "admin/order_list.py", "admin/admin/admin.js", "admin/admin/admin.css",
             "admin/admin/index.html", f"server/assets/{MAIN}{OLD_TAG}.js", f"server/assets/{DELIVERY}{OLD_TAG}.js",
             f"server/assets/{RETURNS}{OLD_TAG}.js")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fail(message: str) -> None:
    sys.exit(f"STOP: {message}")


def once(data: bytes, old: bytes, new: bytes) -> bytes:
    if data.count(old) != 1:
        fail(f"expected exactly one {old[:80]!r}")
    return data.replace(old, new)


def live_rows() -> list[tuple[str, str]]:
    data = (HERE / "base" / "live-manifest.sha256").read_bytes()
    if sha(data) != BASE_MANIFEST_SHA256:
        fail("base/live-manifest.sha256 is not the pinned live manifest")
    rows = [(line.split("  ", 1)[1], line.split("  ", 1)[0]) for line in data.decode().splitlines()]
    if len(rows) != BASE_MANIFEST_ROWS or len(dict(rows)) != len(rows):
        fail(f"live manifest has {len(rows)} rows")
    return rows


def release_files() -> dict[str, bytes]:
    """Every file this release installs: the new page files, then index.html."""
    rows = dict(live_rows())
    index = (HERE / "storefront" / "live" / "index.html").read_bytes()
    if sha(index) != rows.get(SHOP_INDEX):
        fail("storefront/live/index.html is not the live page")
    if len(CHUNKS) != 56:
        fail(f"expected 56 live page files, found {len(CHUNKS)}")
    old, new = OLD_TAG.encode(), NEW_TAG.encode()
    files: dict[str, bytes] = {}
    for chunk in CHUNKS:
        data = chunk.read_bytes()
        if sha(data) != rows.get(f"server/assets/{chunk.name}"):
            fail(f"storefront/live/{chunk.name} is not the live file")
        if chunk.name == f"{RETURNS}{OLD_TAG}.js":
            data = once(data, INTRO_OLD, INTRO_NEW)
            data = once(regroup(data), INTRO_NEW + b",", INTRO_NEW + b"," + SECTION)
        if chunk.name == f"{MAIN}{OLD_TAG}.js":
            data = once(data, FOOTER_OLD, FOOTER_NEW)
        if chunk.name == f"{PRODUCT}{OLD_TAG}.js":
            for before, after in PRODUCT_EDITS:
                data = once(data, before, after)
        if chunk.name == f"{VIEW}{OLD_TAG}.js":
            data = once(data, VIEW_BEFORE, VIEW_LINE + VIEW_BEFORE)
        files["server/assets/" + chunk.name.replace(OLD_TAG, NEW_TAG)] = data.replace(old, new)
    for path, data in files.items():
        if old in data:
            fail(f"{path} still names an old page file")
        for name in re.findall(rb'["\']\./([A-Za-z0-9_.-]+\.(?:js|css))["\']', data):
            if new in name and "server/assets/" + name.decode() not in files:
                fail(f"{path} names a missing file {name.decode()}")
    files[SHOP_INDEX] = once(index, f'src="/assets/{MAIN}{OLD_TAG}.js"'.encode(),
                             f'src="/assets/{MAIN}{NEW_TAG}.js"'.encode())
    return files


def load() -> tuple[dict[str, bytes], dict[str, str], dict[str, str], dict[str, str]]:
    rows = dict(live_rows())
    files = release_files()
    if set(files) != set(REPLACED) | set(ADDED):
        fail("the file lists do not match the files")
    new = {path: sha(data) for path, data in files.items()}
    for path in ADDED:
        if path in rows:
            fail(f"{path} already has a live manifest row")
    old = {path: rows[path] for path in REPLACED}
    return files, old, new, {path: rows[path] for path in UNCHANGED}


def new_manifest(new: dict[str, str]) -> bytes:
    """The same steps as stage_manifest in the deploy script."""
    result = [f"{new.get(path, digest) if path in REPLACED else digest}  {path}" for path, digest in live_rows()]
    result += [f"{new[path]}  {path}" for path in sorted(ADDED)]
    return ("\n".join(result) + "\n").encode("utf-8")


def write_payload(files: dict[str, bytes], old: dict[str, str], new: dict[str, str]) -> str:
    members = dict(files)
    release = {
        "release": "outpol-20261219",
        "summary": "Returns rule for orders outside Neemuch, on the Returns and Delivery Requests pages.",
        "built_on_live_manifest_sha256": BASE_MANIFEST_SHA256,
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
              "NEW_MANIFEST_SHA256": sha(new_manifest(new)), "MAIN_SCRIPT": f"{MAIN}{NEW_TAG}.js"}
    preflight = fill("OUTPOL_PREFLIGHT.template.sh", dict(values, PREFLIGHT_MAPS=(
        bash_map("OLD", old) + f"NEW_ROWS=({' '.join(ADDED)})\n" + bash_map("IMPORTED", unchanged))))
    (OUT / PREFLIGHT_NAME).write_bytes(preflight)
    deploy = fill("OUTPOL_DEPLOY.template.sh", dict(values, PREFLIGHT_SHA256=sha(preflight), FILE_MAPS=(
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
