#!/usr/bin/env python3
"""Builds the candidate files of V4Y-STORIES-20261223 from the pinned live files in base/. Offline, deterministic.

    python -I -B make_candidate.py [OUTDIR]

The live files are the ones after the WATCHIDS release (manifest 60fdd77e...). Files whose live bytes equal the commit's
parent version (BASE_COMMIT) are taken from HEAD of the branch. Files whose live version differs from the repository
(public styledash_shops.py is an older copy; admin serve.py has a few CRLF lines; admin.js / index.html carry later
releases) get the SAME line changes applied to the live bytes with the exact-context applier below: every context line must
match, line endings of untouched lines are kept, inserted lines get the line ending of their neighbour.
"""
from __future__ import annotations

import difflib
import hashlib
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
BASE = HERE / "base"
BASE_COMMIT = "643e529"   # repository version the live server code equals (WATCHIDS r5)
TIP = "228aecf"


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
    """Change blocks with up to 2 lines of context, text only (no line endings)."""
    a = [body(x) for x in lines_of(old)]
    b = [body(x) for x in lines_of(new)]
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    groups = matcher.get_grouped_opcodes(2)
    out = []
    for group in groups:
        block: list[tuple[str, bytes]] = []
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                block += [(" ", x) for x in a[i1:i2]]
            else:
                block += [("-", x) for x in a[i1:i2]] + [("+", x) for x in b[j1:j2]]
        out.append(block)
    return out


def apply(live: bytes, old: bytes, new: bytes, label: str) -> bytes:
    """Applies the old->new change blocks to the live bytes."""
    text = lines_of(live)
    keys = [body(x) for x in text]
    result: list[bytes] = []
    cursor = 0
    for block in hunks(old, new):
        before = [x for tag, x in block if tag in " -"]
        # when the exact block is missing, drop context from the end, then from the start (the live copy may be older)
        trials = []
        lead = 0
        while lead < len(block) and block[lead][0] == " ":
            lead += 1
        tail = 0
        while tail < len(block) - lead and block[len(block) - 1 - tail][0] == " ":
            tail += 1
        for drop_tail in range(tail + 1):
            for drop_lead in range(lead + 1):
                trials.append((drop_lead, drop_tail))
        position = None
        used = None
        for drop_lead, drop_tail in trials:
            part = block[drop_lead:len(block) - drop_tail]
            pattern = [x for tag, x in part if tag in " -"]
            if not pattern:
                continue
            found = [i for i in range(cursor, len(keys) - len(pattern) + 1) if keys[i:i + len(pattern)] == pattern]
            if len(found) == 1:
                position, used = found[0], part
                break
        if position is None:
            stop(f"{label}: a change block does not apply (context: {before[0][:70]!r})")
        pattern_len = sum(1 for tag, _ in used if tag in " -")
        result += text[cursor:position]
        ending = eol_of(text[position]) if text[position:position + 1] else b"\n"
        index = position
        for tag, x in used:
            if tag == " ":
                result.append(text[index]); index += 1
            elif tag == "-":
                ending = eol_of(text[index]); index += 1
            else:
                result.append(x + ending)
        cursor = position + pattern_len
    result += text[cursor:]
    return b"".join(result)


def pinned(name: str, digest: str | None = None) -> bytes:
    data = (BASE / name).read_bytes()
    if digest is not None and sha(data) != digest:
        stop(f"base/{name} is not the pinned live file")
    return data


def live_rows() -> dict[str, str]:
    return {line.split("  ", 1)[1]: line.split("  ", 1)[0]
            for line in (BASE / "live-manifest-60fdd77e.sha256").read_text().splitlines()}


def norm(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def added(old: bytes, new: bytes) -> list[bytes]:
    return [x for tag, x in (item for block in hunks(old, new) for item in block) if tag == "+"]


# (server path, repository path, base file name)
PLAN = (
    ("server/serve.py", "scripts/termux-spa-server.py", "live-server-serve.py"),
    ("server/product_stories.py", "scripts/product_stories.py", "live-product_stories.py"),
    ("admin/serve.py", "scripts/termux-admin-server.py", "live-admin-serve.py"),
    ("admin/product_stories.py", "scripts/product_stories.py", "live-product_stories.py"),
    ("admin/admin/admin.js", "server/admin/admin.js", "live-admin-admin.js"),
    ("admin/admin/index.html", "server/admin/index.html", "live-admin-index.html"),
)
SCRIPT = "v4y-stories-universal-20261223-r2.js"
SCRIPT_PATH = "release/stories-limit-100-20261223/frontend/" + SCRIPT
OLD_SCRIPT = b'<script defer src="/assets/v4y-stories-universal-20261126.js">'
NEW_SCRIPT = b'<script defer src="/assets/' + SCRIPT.encode() + b'">'


def build() -> dict[str, bytes]:
    rows = live_rows()
    out: dict[str, bytes] = {}
    for server_path, repo_path, base_name in PLAN:
        live = pinned(base_name, rows[server_path])
        old, new = show(BASE_COMMIT, repo_path), show(TIP, repo_path)
        if live == old:
            out[server_path] = new          # the live file is the repository file: take the branch version
        else:
            work = live
            if server_path == "admin/admin/index.html":
                # the live page names a later admin.js version than the repository did; put the repository's line back for
                # the context match, the branch's own line then replaces it (a new name, so browsers fetch the new admin.js)
                swapped = work.replace(b"/admin.js?v=watch-ids-20261222-r1", b"/admin.js?v=admin-orders-20261218-p4")
                if swapped == work:
                    stop("admin index.html: the live admin.js line was not found")
                work = swapped
            out[server_path] = apply(work, old, new, server_path)
            # proof: the lines added on top of the live file are the lines the branch added
            if added(work, out[server_path]) != added(old, new):
                stop(f"{server_path}: lines added differ from the committed change")
    # the shop page: the old site-wide stories script is replaced by the new one; the new script is a new file
    page = pinned("live-server-index.html", rows["server/index.html"])
    if page.count(OLD_SCRIPT) != 1:
        stop("the live shop page does not load the old stories script exactly once")
    out["server/index.html"] = page.replace(OLD_SCRIPT, NEW_SCRIPT)
    out["server/assets/" + SCRIPT] = show(TIP, SCRIPT_PATH)
    if "server/assets/" + SCRIPT in rows:
        stop("the new stories script already has a manifest row")
    for server_path, data in out.items():
        if server_path in rows and sha(data) == rows[server_path]:
            stop(f"{server_path} is unchanged")
        if any(byte < 32 and byte not in (9, 10, 13) for byte in data):
            stop(f"{server_path} contains a control byte")
    return out


if __name__ == "__main__":
    files = build()
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    for name, data in sorted(files.items()):
        print(sha(data), name)
        if dest:
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            (dest / name).write_bytes(data)
