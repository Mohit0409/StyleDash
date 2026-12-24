#!/usr/bin/env python3
"""The files of V4Y-EDITFORM-20261224 that come from the repository.  Offline, deterministic.

    python -I -B make_candidate.py [OUTDIR]

At BASE_COMMIT every file below equals the live file (its sha256 is the sha256 in the pinned live manifest 683df751); the check below
proves that for each of them.  The candidate is therefore simply the file at TIP.  The two order_money.py copies are new files."""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
BASE = HERE / "base"
BASE_COMMIT = "7ce185d"     # repository version whose files equal the live files (manifest 683df751)
TIP = "036d952"         # last commit of the released sources
MANIFEST = "live-manifest-683df751.sha256"

# (path on the server, path in the repository)
REPLACED_PLAN = (
    ("admin/serve.py", "scripts/termux-admin-server.py"),
    ("admin/order_changes.py", "scripts/order_changes.py"),
    ("admin/order_list.py", "scripts/order_list.py"),
    ("admin/order_profit.py", "scripts/order_profit.py"),
    ("admin/receipt_pdf.py", "scripts/receipt_pdf.py"),
    ("admin/admin/admin.js", "server/admin/admin.js"),
    ("admin/admin/index.html", "server/admin/index.html"),
    ("server/serve.py", "scripts/termux-spa-server.py"),
    ("server/receipt_pdf.py", "scripts/receipt_pdf.py"),
    ("admin/cashfree_payments.py", "scripts/cashfree_payments.py"),
    ("server/cashfree_payments.py", "scripts/cashfree_payments.py"),
)
ADDED_PLAN = (
    ("admin/order_money.py", "scripts/order_money.py"),
    ("server/order_money.py", "scripts/order_money.py"),
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def stop(message: str) -> None:
    sys.exit(f"STOP: {message}")


def show(commit: str, path: str) -> bytes:
    return subprocess.run(["git", "show", f"{commit}:{path}"], cwd=REPO, check=True, capture_output=True).stdout


def live_rows() -> dict[str, str]:
    return {line.split("  ", 1)[1]: line.split("  ", 1)[0] for line in (BASE / MANIFEST).read_text().splitlines()}


def build() -> dict[str, bytes]:
    if TIP == "TIP-NOT-SET":
        stop("TIP is not set")
    rows = live_rows()
    out: dict[str, bytes] = {}
    for server_path, repo_path in REPLACED_PLAN:
        if sha(show(BASE_COMMIT, repo_path)) != rows[server_path]:
            stop(f"{repo_path} at {BASE_COMMIT} is not the live {server_path}")
        out[server_path] = show(TIP, repo_path)
        if sha(out[server_path]) == rows[server_path]:
            stop(f"{server_path} is unchanged")
    for server_path, repo_path in ADDED_PLAN:
        if server_path in rows:
            stop(f"{server_path} already has a live manifest row")
        out[server_path] = show(TIP, repo_path)
    if out["admin/order_money.py"] != out["server/order_money.py"]:
        stop("the two order_money.py copies differ")
    if out["admin/cashfree_payments.py"] != out["server/cashfree_payments.py"]:
        stop("the two cashfree_payments.py copies differ")
    if out["admin/receipt_pdf.py"] != out["server/receipt_pdf.py"]:
        stop("the two receipt_pdf.py copies differ")
    return out


if __name__ == "__main__":
    files = build()
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    for name, data in sorted(files.items()):
        print(sha(data), name)
        if dest:
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            (dest / name).write_bytes(data)
