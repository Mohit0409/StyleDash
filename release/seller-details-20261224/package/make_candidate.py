#!/usr/bin/env python3
"""Builds the four server-side candidate files of V4Y-SELLER-20261224 from the pinned live files in base/.  Offline, deterministic.

    python -I -B make_candidate.py [OUTDIR]

Live files: the state after the product-trust release (manifest 0530dc19...).  For each file the change is the difference between
the repository at OLD_COMMIT (equals the live file, or differs from it only elsewhere) and at TIP, applied to the LIVE bytes with the
exact-context applier (every context line must match; line endings of untouched lines are kept).  The public styledash_shops.py is an
older copy than the admin one (see ../SHOPS_COPIES.md): only the one hunk this release needs is applied, the file is never replaced."""
from __future__ import annotations

import difflib
import hashlib
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
BASE = HERE / "base"
OLD_COMMIT = "62856cd"   # repository version whose server code equals the live trust release
TIP = "c7cb66d"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def stop(message: str) -> None:
    sys.exit(f"STOP: {message}")


def show(commit: str, path: str) -> bytes:
    return subprocess.run(["git", "show", f"{commit}:{path}"], cwd=REPO, check=True, capture_output=True).stdout


def lines_of(data: bytes) -> list[bytes]:
    return data.splitlines(keepends=True)


def body(line: bytes) -> bytes:
    return line.rstrip(b"\r\n")


def eol_of(line: bytes) -> bytes:
    return line[len(body(line)):] or b"\n"


def hunks(old: bytes, new: bytes) -> list[list[tuple[str, bytes]]]:
    a = [body(x) for x in lines_of(old)]
    b = [body(x) for x in lines_of(new)]
    out = []
    for group in difflib.SequenceMatcher(None, a, b, autojunk=False).get_grouped_opcodes(2):
        block: list[tuple[str, bytes]] = []
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                block += [(" ", x) for x in a[i1:i2]]
            else:
                block += [("-", x) for x in a[i1:i2]] + [("+", x) for x in b[j1:j2]]
        out.append(block)
    return out


def apply(live: bytes, old: bytes, new: bytes, label: str) -> bytes:
    """Every change block must match the live bytes exactly once, with all its context."""
    text = lines_of(live)
    keys = [body(x) for x in text]
    result: list[bytes] = []
    cursor = 0
    for block in hunks(old, new):
        pattern = [x for tag, x in block if tag in " -"]
        found = [i for i in range(cursor, len(keys) - len(pattern) + 1) if keys[i:i + len(pattern)] == pattern]
        if len(found) != 1:
            stop(f"{label}: a change block matches {len(found)} times in the live file (context {pattern[0][:70]!r})")
        position = found[0]
        result += text[cursor:position]
        ending = eol_of(text[position])
        index = position
        for tag, x in block:
            if tag == " ":
                result.append(text[index]); index += 1
            elif tag == "-":
                ending = eol_of(text[index]); index += 1
            else:
                result.append(x + ending)
        cursor = position + len(pattern)
    result += text[cursor:]
    return b"".join(result)


def added(old: bytes, new: bytes) -> list[bytes]:
    return [x for block in hunks(old, new) for tag, x in block if tag == "+"]


def live_rows() -> dict[str, str]:
    return {line.split("  ", 1)[1]: line.split("  ", 1)[0]
            for line in (BASE / "live-manifest-0530dc19.sha256").read_text().splitlines()}


# (server path, repository path, base file name)
PLAN = (
    ("server/serve.py", "scripts/termux-spa-server.py", "live-server-serve.py"),
    ("server/styledash_shops.py", "scripts/styledash_shops.py", "live-server-styledash_shops.py"),
    ("server/recommendations.py", "scripts/recommendations.py", "live-server-recommendations.py"),
    ("admin/styledash_shops.py", "scripts/styledash_shops.py", "live-admin-styledash_shops.py"),
)


def build() -> dict[str, bytes]:
    rows = live_rows()
    out: dict[str, bytes] = {}
    for server_path, repo_path, base_name in PLAN:
        live = (BASE / base_name).read_bytes()
        if sha(live) != rows[server_path]:
            stop(f"base/{base_name} is not the live file")
        old, new = show(OLD_COMMIT, repo_path), show(TIP, repo_path)
        if live == old:
            out[server_path] = new          # the live file is the repository file: take the branch version
        else:
            out[server_path] = apply(live, old, new, server_path)
            if added(live, out[server_path]) != added(old, new):
                stop(f"{server_path}: lines added differ from the committed change")
        if sha(out[server_path]) == rows[server_path]:
            stop(f"{server_path} is unchanged")
    return out


if __name__ == "__main__":
    files = build()
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    for name, data in sorted(files.items()):
        print(sha(data), name)
        if dest:
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            (dest / name).write_bytes(data)
