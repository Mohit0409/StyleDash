#!/usr/bin/env python3
"""Offline rehearsal of V4Y-ADMORD-20261218.  Nothing here touches a server.

    <python with the project's test dependencies> -B release/admin-orders-20261218/check_package.py
    ... check_package.py files preflight post | clean | failures refused   (three processes side by side are faster)

The shipped deploy script is copied into a temporary folder with its paths pointed at a copy of the live layout, and
its own run_deploy / run_rollback / on_exit / snapshot / manifest / data-guard functions run there for real.  Only what
needs root or a Linux host is replaced by a stand-in: systemctl, runuser, flock, the backup run, the configuration
digest, fsync, the terminal prompt and install's ownership options.  The post-checks run against a sandbox admin
service serving the new files and a stand-in public service.  Needs bash, curl, sha256sum (Git for Windows) and git.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_package as BUILD  # noqa: E402

DIST = HERE / "dist"
BASH = shutil.which("bash") or "bash"
PY = Path(sys.executable).as_posix()
results: list[bool] = []
# run everything, or only the parts named on the command line (separate processes can run at the same time)
ALL_PARTS = ("files", "preflight", "post", "clean", "failures", "refused")
PARTS = set(sys.argv[1:]) or set(ALL_PARTS)
FILES = BUILD.release_files()
sha = BUILD.sha


def check(ok: bool, message: str, detail: str = "") -> None:
    results.append(bool(ok))
    print(("PASS  " if ok else "FAIL  ") + message + ("" if ok or not detail else "\n" + detail[-1500:]), flush=True)


def posix(path: Path) -> str:
    text = path.as_posix()
    return f"/{text[0].lower()}{text[2:]}" if len(text) > 2 and text[1] == ":" else text


def repo_path(live: str) -> str | None:
    if live == "admin/serve.py":
        return "scripts/termux-admin-server.py"
    if live.startswith("admin/admin/"):
        return "server/admin/" + live[len("admin/admin/"):]
    if live.startswith("admin/") and live.endswith(".py") and live.count("/") == 1:
        return "scripts/" + live[len("admin/"):]
    return None


def baseline_files() -> dict[str, bytes]:
    """The live admin files this repository holds byte for byte, by their server path."""
    found = {}
    for live, digest in BUILD.live_rows():
        repo = repo_path(live)
        if not repo:
            continue
        done = subprocess.run(["git", "show", f"{BUILD.BASE_COMMIT}:{repo}"], cwd=BUILD.REPO, capture_output=True)
        if done.returncode == 0 and sha(done.stdout) == digest:
            found[live] = done.stdout
    # the live shop page and its files (storefront/live, checked against the manifest by the builder)
    live = HERE / "storefront" / "live"
    found[BUILD.SHOP_INDEX] = (live / "index.html").read_bytes()
    for chunk in live.glob("*" + BUILD.OLD_TAG):
        found[f"server/assets/{chunk.name}"] = chunk.read_bytes()
    return found


def manifest_of(files: dict[str, bytes]) -> bytes:
    """A manifest with the live file's row order, limited to the files the sandbox holds."""
    return "".join(f"{sha(files[p])}  {p}\n" for p, _ in BUILD.live_rows() if p in files).encode()


# -------------------------------------------------------------------------------------------------- the sandbox
def make_sandbox(root: Path, base: dict[str, bytes]) -> dict[str, Path]:
    shutil.rmtree(root, ignore_errors=True)
    paths = {name: root / name for name in ("app", "data", "backups", "snapshots", "tmp", "package", "shim")}
    for path in paths.values():
        path.mkdir(parents=True)
    app, data = paths["app"], paths["data"]
    for live, content in base.items():
        (app / live).parent.mkdir(parents=True, exist_ok=True)
        (app / live).write_bytes(content)
    (app / "server").mkdir(exist_ok=True)
    (app / ".migration").mkdir()
    (app / ".migration/artifact-files-remediated.sha256").write_bytes(manifest_of(base))
    (app / "venv/bin").mkdir(parents=True)
    (app / "venv/bin/python").write_bytes(f'#!/usr/bin/env bash\nexec "{PY}" "$@"\n'.encode())
    (data / "runtime").mkdir()
    write_orders(data)
    db = sqlite3.connect(data / "styledash.db")
    db.executescript("create table users(id text primary key);insert into users values('u1'),('u2');"
                     "create table customer_auth_identities(id text primary key);"
                     "insert into customer_auth_identities values('i1');")
    db.commit()
    db.close()
    (root / "self-heal.lock").write_bytes(b"")
    return paths


def write_orders(data: Path, extra: list | None = None) -> None:
    orders = {
        "SD-20261218-AAAAAA": {"id": "SD-20261218-AAAAAA", "status": "placed", "paymentMethod": "cod",
                               "paymentStatus": "pending", "createdAt": "2026-12-18T04:00:00.000Z",
                               "grandTotal": 649, "address": {"name": "Test Person", "phone": "9000000000"},
                               "items": [{"productName": "Thing"}]},
        # deliberately odd records: the new list rules must not fail on them
        "SD-ODD-1": {"id": "SD-ODD-1", "createdAt": None, "address": None, "items": None},
        "SD-ODD-2": {"id": "SD-ODD-2", "createdAt": 17, "status": None, "paymentMethod": "cod",
                     "paymentStatus": "pending", "codAmountDue": "n/a", "trackingId": 5,
                     "address": "somewhere", "items": ["x"], "cancellationRequest": "yes"},
    }
    state = {"orders": orders if extra is None else extra, "processedPayments": {"p1": 1}, "externalPayments": {},
             "processedRefunds": {}, "processedWebhookEvents": {}}
    (data / "runtime/orders.json").write_bytes(json.dumps(state).encode())


STUBS = r'''
# ---- rehearsal stand-ins (not part of the shipped script) ----
export PATH="$PATH:/mingw64/bin"
LOG="@LOG@"
note() { printf '%s\n' "$*" >> "$LOG"; }
python3() { "@PY@" "$@"; }
require_trusted_location() { return 0; }
require_terminal() { return 0; }
fsync_path() { return 0; }
flock() { return 0; }
runuser() { shift 3; "$@"; }
# Git Bash invents permission bits (a "#!" line makes a file executable), so the mode is a fixed stand-in here
stat() { case "$*" in *%U*) echo vibeadmin ;; *%a*) echo 644 ;; *) command stat "$@" ;; esac; }
install() {
  local args=()
  while [ "$#" -gt 0 ]; do case "$1" in -o|-g) shift 2 ;; *) args+=("$1"); shift ;; esac; done
  command install "${args[@]}"
}
systemctl() {
  case "$1" in
    show)
      case "$*" in
        *MainPID*) case "$2" in *public*) echo "${PUBLIC_PID:-111}" ;; *cloudflared*) echo 222 ;; *) echo 333 ;; esac ;;
        *ActiveState*) echo inactive ;;
        *) echo success ;;
      esac ;;
    is-active) return 0 ;;
    *) note "systemctl $*" ;;
  esac
}
config_digest() { echo cfg; }
fresh_backup() { note backup; [ -z "${BACKUP_FAILS:-}" ] || { die "fresh backup failed"; return 1; }; fresh_backup_stamp=20261218T000000Z; }
admin_stop() { note admin_stop; admin_stopped=1; }
admin_start() {
  note admin_start
  if [ -n "${ADMIN_FAILS:-}" ] && [ ! -e "@ROOT@/admin-failed-once" ]; then : > "@ROOT@/admin-failed-once"; return 1; fi
  admin_stopped=0
}
wait_code() { return 0; }
post_checks() { note post_checks; [ -z "${CHECKS_FAIL:-}" ]; }
'''


def sandbox_script(paths: dict[str, Path], manifest_sha: str, new_manifest_sha: str, stubs: str) -> str:
    """The shipped script with its paths redirected and the final command dispatch removed."""
    text = (DIST / BUILD.DEPLOY_NAME).read_text(encoding="utf-8")
    root = paths["app"].parent
    swaps = {
        'readonly APP_ROOT="/opt/vibe4you-production"': f'readonly APP_ROOT="{posix(paths["app"])}"',
        'readonly DATA_ROOT="/var/lib/vibe4you-production"': f'readonly DATA_ROOT="{posix(paths["data"])}"',
        'readonly BACKUP_ROOT="/var/backups/vibe4you-production/data"': f'readonly BACKUP_ROOT="{posix(paths["backups"])}"',
        'readonly SNAPSHOT_ROOT="/var/backups/vibe4you-production/release-snapshots"':
            f'readonly SNAPSHOT_ROOT="{posix(paths["snapshots"])}"',
        'readonly LOCK_DIR="/run/v4y-admord.lock"': f'readonly LOCK_DIR="{posix(root)}/release.lock"',
        'readonly SELF_HEAL_LOCK="/tmp/vibe4you-self-heal.lock"': f'readonly SELF_HEAL_LOCK="{posix(root)}/self-heal.lock"',
        f'readonly KNOWN_MANIFESTS=("{BUILD.BASE_MANIFEST_SHA256}")': f'readonly KNOWN_MANIFESTS=("{manifest_sha}")',
    }
    for old, new in swaps.items():
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    real_new = sha(BUILD.new_manifest({p: sha(data) for p, data in FILES.items()}))
    assert text.count(f'EXPECTED_NEW_MANIFEST="{real_new}"') == 1
    text = text.replace(real_new, new_manifest_sha)
    assert text.count('[ "${EUID:-$(id -u)}" -eq 0 ] || die "run from an interactive sudo terminal"') == 2
    text = text.replace('[ "${EUID:-$(id -u)}" -eq 0 ] || die "run from an interactive sudo terminal"', ":")
    assert text.count(" </dev/tty\n") == 2
    text = text.replace(" </dev/tty\n", "\n")
    text = text.replace("/var/tmp/v4y-admord-", f"{posix(paths['tmp'])}/v4y-admord-")
    head, mark, _ = text.partition('\n[ "$#" -eq 2 ] ||')
    assert mark
    return head + "\n" + stubs


def run_bash(text: str, work: Path, **env: str) -> subprocess.CompletedProcess:
    work.mkdir(parents=True, exist_ok=True)
    (work / "run.sh").write_bytes(text.encode("utf-8"))
    return subprocess.run([BASH, "run.sh"], cwd=work, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=1200, env=dict(os.environ, **env))


def tree_state(app: Path) -> dict[str, str]:
    return {p.relative_to(app).as_posix(): sha(p.read_bytes())
            for p in app.rglob("*") if p.is_file() and "__pycache__" not in p.parts}


# ------------------------------------------------------------------------------------------------------ package
def check_files() -> None:
    sums = dict(line.split("  ", 1)[::-1] for line in (DIST / "SHA256SUMS").read_text().splitlines())
    check(set(sums) == {BUILD.PAYLOAD_NAME, BUILD.DEPLOY_NAME, BUILD.PREFLIGHT_NAME, "RUNBOOK.md"}
          and all(sha((DIST / n).read_bytes()) == h for n, h in sums.items()), "package: SHA256SUMS match the files")
    for name in (BUILD.DEPLOY_NAME, BUILD.PREFLIGHT_NAME):
        check(subprocess.run([BASH, "-n", name], cwd=DIST).returncode == 0 and b"\r" not in (DIST / name).read_bytes(),
              f"package: {name} parses and has Unix line endings")
    deploy = (DIST / BUILD.DEPLOY_NAME).read_text(encoding="utf-8")
    check(sums[BUILD.PAYLOAD_NAME] in deploy and sums[BUILD.PREFLIGHT_NAME] in deploy
          and sums[BUILD.PAYLOAD_NAME] in (DIST / BUILD.PREFLIGHT_NAME).read_text(encoding="utf-8"),
          "package: the scripts pin this payload and this preflight")
    with zipfile.ZipFile(DIST / BUILD.PAYLOAD_NAME) as archive:
        members = {i.filename: archive.read(i) for i in archive.infolist()}
    wanted = {**BUILD.ADMIN_REPLACED, **BUILD.ADMIN_ADDED}
    check(set(members) == set(FILES) | {"candidate.sha256", "RELEASE_MANIFEST.json"}
          and all(members[p] == data for p, data in FILES.items())
          and all(members[p] == BUILD.show(BUILD.TARGET_COMMIT, r) for p, r in wanted.items()),
          "package: the payload holds exactly the committed admin files and the built shop files")
    pages = [p for p in FILES if p.startswith("server/assets/")]
    check(len(pages) == 56 and all(BUILD.OLD_TAG.encode() not in FILES[p] for p in pages)
          and f'src="/assets/{BUILD.MAIN}{BUILD.NEW_TAG}"'.encode() in FILES[BUILD.SHOP_INDEX],
          "package: 56 shop files with new names, none pointing back, and the page loads the new main file")
    head = subprocess.run(["git", "diff", "--name-only", BUILD.TARGET_COMMIT, "HEAD", "--", *wanted.values()],
                          cwd=BUILD.REPO, capture_output=True, text=True).stdout.strip()
    check(not head, "package: the branch has no later change to a released file", head)


# -------------------------------------------------------------------------------------------------------- flow
def check_flow(work: Path, base: dict[str, bytes]) -> None:
    payload_name = BUILD.PAYLOAD_NAME
    new_files = FILES
    old_manifest = manifest_of(base)
    staged = [f"{sha(new_files[p]) if p in BUILD.REPLACED else h}  {p}"
              for h, p in (line.split("  ", 1) for line in old_manifest.decode().splitlines())]
    staged += [f"{sha(new_files[p])}  {p}" for p in sorted(BUILD.ADDED)]
    new_manifest = ("\n".join(staged) + "\n").encode()
    payload_sha = sha((DIST / payload_name).read_bytes())
    phrase = f"RELEASE APPROVED {payload_sha}"

    def prepare(name: str, mutate=None):
        root = work / name
        paths = make_sandbox(root, base)
        shutil.copy(DIST / payload_name, paths["package"] / payload_name)
        shutil.copy(DIST / BUILD.PREFLIGHT_NAME, paths["package"] / BUILD.PREFLIGHT_NAME)
        # the deploy runs the reviewed preflight by hash; its stand-in must keep that hash, so it is run as is and
        # its answer replaced below
        stubs = STUBS.replace("@LOG@", posix(root / "log")).replace("@PY@", PY).replace("@ROOT@", posix(root))
        script = sandbox_script(paths, sha(old_manifest), sha(new_manifest), stubs)
        swap = '"$preflight" "$payload" || die "read-only preflight failed"'
        assert script.count(swap) == 1
        script = script.replace(swap, "note preflight")
        (paths["package"] / BUILD.DEPLOY_NAME).write_bytes(script.encode())
        if mutate:
            mutate(paths)
        return root, paths

    def deploy(root: Path, paths: dict[str, Path], answer: str = phrase, **env: str):
        (paths["package"] / "answer.txt").write_bytes((answer + "\n").encode())
        call = f'\nrun_deploy "{posix(paths["package"] / payload_name)}" < answer.txt\n'
        text = (paths["package"] / BUILD.DEPLOY_NAME).read_text() + call
        (paths["package"] / "run.sh").write_bytes(text.encode())
        done = subprocess.run([BASH, "run.sh"], cwd=paths["package"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1200,
                              env=dict(os.environ, **env))
        log = (root / "log").read_text().splitlines() if (root / "log").exists() else []
        return done, log, done.stdout + done.stderr

    def clean_run_and_rollback():
        root, paths = prepare("ok")
        before = tree_state(paths["app"])
        done, log, out = deploy(root, paths)
        check(done.returncode == 0 and "ADMORD_DEPLOYMENT=PASS" in out, "deploy: a clean run passes", out)
        app = paths["app"]
        check(all((app / p).exists() and (app / p).read_bytes() == data for p, data in new_files.items())
              and (app / ".migration/artifact-files-remediated.sha256").read_bytes() == new_manifest,
              f"deploy: all {len(new_files)} released files and the new manifest are in place")
        changed = {p for p, h in tree_state(app).items() if before.get(p) != h}
        check(changed == set(new_files) | {".migration/artifact-files-remediated.sha256"},
              "deploy: nothing else in the app folder changed", str(changed))
        order = [log.index(s) for s in ("backup", "admin_stop", "admin_start", "post_checks") if s in log]
        check(len(order) == 4 and order == sorted(order) and not [l for l in log if l.startswith("systemctl")],
              "deploy: backup, admin stop, start, checks in order; no other unit is stopped or restarted", str(log))
        check("ADMORD_ORDERS_CHECK=OK orders_read=3" in out and "Test Person" not in out,
              "deploy: the order list rules ran on the sandbox orders and printed a count only", out)
        snapshot = next(paths["snapshots"].iterdir())

        def rollback(answer: str = "ROLLBACK ADMORD RELEASE"):
            (paths["package"] / "answer.txt").write_bytes((answer + "\n").encode())
            text = ((paths["package"] / BUILD.DEPLOY_NAME).read_text()
                    + f'\nrun_rollback "{posix(snapshot)}" < answer.txt\n')
            (paths["package"] / "rb.sh").write_bytes(text.encode())
            return subprocess.run([BASH, "rb.sh"], cwd=paths["package"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1200)

        deployed = tree_state(app)
        done = rollback("yes")
        check(done.returncode != 0 and tree_state(app) == deployed, "rollback: a wrong phrase changes nothing")
        original = (app / "admin/order_list.py").read_bytes()
        (app / "admin/order_list.py").write_bytes(original + b"# later\n")
        drifted = tree_state(app)
        done = rollback()
        check(done.returncode != 0 and tree_state(app) == drifted, "rollback: refused when a released file changed later")
        (app / "admin/order_list.py").write_bytes(original)
        manifest = app / ".migration/artifact-files-remediated.sha256"
        manifest.write_bytes(new_manifest.replace(b"  admin/gst_engine.py", b"  admin/gst_engine2.py"))
        done = rollback()
        check(done.returncode != 0 and (app / "admin/order_list.py").exists(), "rollback: refused when a later release is live")
        manifest.write_bytes(new_manifest)
        done = rollback()
        check(done.returncode == 0 and "ADMORD_ROLLBACK=PASS" in done.stdout and tree_state(app) == before,
              "rollback: restores the old files and manifest and removes the added files", done.stdout + done.stderr)

    def failing(case):
        name, label, env = case
        root, paths = prepare(name)
        before = tree_state(paths["app"])
        done, log, out = deploy(root, paths, **env)
        check(done.returncode != 0 and "ADMORD_AUTO_ROLLBACK=PASS" in out and tree_state(paths["app"]) == before
              and log[-1] == "admin_start", f"deploy: {label} is rolled back and the admin started again", out)

    def failures():
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(failing, (("checks", "failed post-checks", {"CHECKS_FAIL": "1"}),
                                    ("start", "a new admin that does not start", {"ADMIN_FAILS": "1"}))))

    def add_order_list(paths):
        (paths["app"] / "admin/order_list.py").write_bytes(b"# already here\n")

    def add_page_file(paths):
        (paths["app"] / f"server/assets/{BUILD.MAIN}{BUILD.NEW_TAG}").write_bytes(b"// already here\n")

    def change_live(paths):
        (paths["app"] / "admin/order_documents.py").write_bytes(b"# changed\n")

    def change_manifest(paths):
        path = paths["app"] / ".migration/artifact-files-remediated.sha256"
        path.write_bytes(path.read_bytes() + b"0" * 64 + b"  server/other\n")

    def break_orders(paths):
        (paths["data"] / "runtime/orders.json").write_bytes(b'{"orders": "private-text"}')

    def tamper_payload(paths):
        with (paths["package"] / payload_name).open("ab") as handle:
            handle.write(b"x")

    def refused(case):
        name, label, mutate, answer, env = case
        root, paths = prepare(name, mutate)
        before = tree_state(paths["app"])
        done, log, out = deploy(root, paths, answer, **env)
        check(done.returncode != 0 and "admin_stop" not in log and tree_state(paths["app"]) == before
              and "private-text" not in out, f"deploy: {label} stops it with nothing changed", out)

    cases = (
            ("phrase", "a wrong approval phrase", None, "yes", {}),
            ("payload", "a changed payload", tamper_payload, phrase, {}),
            ("manifest", "an unknown live manifest", change_manifest, phrase, {}),
            ("module", "a changed live module", change_live, phrase, {}),
            ("added", "an existing order_list.py", add_order_list, phrase, {}),
            ("page", "an existing new shop file", add_page_file, phrase, {}),
            ("orders", "orders the new rules cannot read", break_orders, phrase, {}),
            ("backup", "a failed backup", None, phrase, {"BACKUP_FAILS": "1"}))
    def refusals():
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(refused, cases))

    for name, part in (("clean", clean_run_and_rollback), ("failures", failures), ("refused", refusals)):
        if name in PARTS:
            part()


# ------------------------------------------------------------------------------- the real post-checks, sandboxed
class PublicStub(BaseHTTPRequestHandler):
    pages = {"/": FILES[BUILD.SHOP_INDEX], "/delivery-requests": FILES[BUILD.SHOP_INDEX], "/api/health": b'{"status":"ok"}',
             **{p[len("server"):]: data for p, data in FILES.items() if p.startswith("server/assets/")}}

    def do_GET(self):  # noqa: N802
        body = self.pages.get(self.path)
        self.send_response(404 if body is None else 200)
        self.end_headers()
        self.wfile.write(b"{}" if body is None else body)

    def log_message(self, *args):
        pass


def check_post_checks(work: Path, base: dict[str, bytes]) -> None:
    tree = work / "candidate-tree"
    tree.mkdir(parents=True)
    archive = subprocess.run(["git", "archive", BUILD.TARGET_COMMIT, "server", "scripts"], cwd=BUILD.REPO, check=True,
                             capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(tree, filter="data")
    admin = subprocess.Popen([sys.executable, "-B", str(HERE / "sandbox_admin.py"), str(tree)], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True, encoding="utf-8")
    public = ThreadingHTTPServer(("127.0.0.1", 0), PublicStub)
    threading.Thread(target=public.serve_forever, daemon=True).start()
    try:
        admin_port = None
        for line in admin.stdout:
            if line.startswith("SANDBOX:"):
                admin_port = int(line.split(":", 1)[1])
                break
        if admin_port is None:
            check(False, "post-checks: the sandbox admin did not start")
            return
        paths = make_sandbox(work / "post", base)
        new = {p: sha(data) for p, data in FILES.items()}
        stubs = ('\nexport PATH="$PATH:/mingw64/bin"\n'
                 f'ss() {{ printf "State R S Local Peer\\nLISTEN 0 5 127.0.0.1:{admin_port} 0.0.0.0:*\\n"; }}\n'
                 'systemctl() { case "$1" in show) echo "${PID_NOW:-111}" ;; *) return 0 ;; esac; }\n'
                 'public_pid_before=111\ntunnel_pid_before=111\n')
        script = sandbox_script(paths, "0" * 64, "1" * 64, stubs)
        script = script.replace("127.0.0.1:8081", f"127.0.0.1:{admin_port}").replace(":8081$", f":{admin_port}$")
        script = script.replace("127.0.0.1:8080", f"127.0.0.1:{public.server_address[1]}")
        script = script.replace("seq 1 30", "seq 1 2")
        done = run_bash(script + "\npost_checks && echo CHECKS_OK\n", work / "post-run")
        check("CHECKS_OK" in done.stdout, "post-checks: all pass against the new admin service", done.stdout + done.stderr)
        wrong = script.replace(new["admin/admin/admin.js"], "f" * 64)
        done = run_bash(wrong + "\npost_checks && echo CHECKS_OK\n", work / "post-run")
        check("CHECKS_OK" not in done.stdout and "ADMORD_POSTCHECK_FAILED 5" in done.stderr,
              "post-checks: a different served admin.js fails and is named", done.stderr)
        wrong = script.replace(new[f"server/assets/delivery-request-view-v4y-drview-r1.js"], "f" * 64)
        done = run_bash(wrong + "\npost_checks && echo CHECKS_OK\n", work / "post-run")
        check("CHECKS_OK" not in done.stdout and "ADMORD_POSTCHECK_FAILED 16" in done.stderr,
              "post-checks: a shop file served differently fails", done.stderr)
        done = run_bash(script + "\npost_checks && echo CHECKS_OK\n", work / "post-run", PID_NOW="999")
        check("CHECKS_OK" not in done.stdout and "ADMORD_POSTCHECK_FAILED 14" in done.stderr,
              "post-checks: a restarted public service fails", done.stderr)
    finally:
        public.shutdown()
        try:
            admin.communicate("STOP\n", timeout=20)
        except subprocess.TimeoutExpired:
            admin.kill()


# ------------------------------------------------------------------------------------------- preflight (read only)
def check_preflight(work: Path, base: dict[str, bytes]) -> None:
    paths = make_sandbox(work / "preflight", base)
    text = (DIST / BUILD.PREFLIGHT_NAME).read_text(encoding="utf-8")
    swaps = {"APP=/opt/vibe4you-production\n": f"APP={posix(paths['app'])}\n",
             "DATA=/var/lib/vibe4you-production\n": f"DATA={posix(paths['data'])}\n",
             f'EXPECTED_MANIFESTS="{BUILD.BASE_MANIFEST_SHA256}"': f'EXPECTED_MANIFESTS="{sha(manifest_of(base))}"'}
    for old, new in swaps.items():
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    stubs = ('export PATH="$PATH:/mingw64/bin"\n'
             'python3() { case "$*" in *sqlite3*) echo "3.14.4 sqlite 3.45" ;; *) "' + PY + '" "$@" ;; esac; }\n'
             'systemctl() { case "$*" in *Result*) echo success ;; *ActiveState*) echo inactive ;; *) return 0 ;; esac; }\n'
             'ss() { printf "LISTEN 0 5 127.0.0.1:8081 x\\nLISTEN 0 5 127.0.0.1:8080 x\\n"; }\n'
             'df() { printf "h\\nx 1 1 99999999 1%% /\\n"; }\n')
    mark = "PASS=0; FAIL=0; SKIP=0\n"
    assert text.count(mark) == 1
    text = text.replace(mark, stubs + mark)
    payload = posix(DIST / BUILD.PAYLOAD_NAME)

    def run():
        (work / "pre").mkdir(exist_ok=True)
        (work / "pre/pre.sh").write_bytes(text.encode())
        return subprocess.run([BASH, "pre.sh", payload], cwd=work / "pre", capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=1200)

    done = run()
    check(done.returncode == 0 and " fail=0 " in done.stdout, "preflight: passes on the unchanged sandbox, with the payload",
          "\n".join(l for l in done.stdout.splitlines() if not l.startswith("PASS")) + done.stderr)
    (paths["app"] / "admin/serve.py").write_bytes(b"# drift\n")
    done = run()
    check(done.returncode != 0, "preflight: fails when a live file drifted")


def main() -> int:
    base = baseline_files()
    check({"admin/serve.py", "admin/admin/admin.js", "admin/order_documents.py"} <= set(base) and len(base) >= 40,
          f"sandbox: {len(base)} live admin files taken from {BUILD.BASE_COMMIT}")
    with tempfile.TemporaryDirectory(prefix="admord-check-") as folder:
        work = Path(folder).resolve()
        if PARTS - set(ALL_PARTS):
            sys.exit(f"unknown part; choose from {ALL_PARTS}")
        if "files" in PARTS:
            check_files()
        with ThreadPoolExecutor(3) as pool:
            jobs = [pool.submit(check_flow, work / "flow", base)] if PARTS & {"clean", "failures", "refused"} else []
            if "preflight" in PARTS:
                jobs.append(pool.submit(check_preflight, work, base))
            if "post" in PARTS:
                jobs.append(pool.submit(check_post_checks, work, base))
            for job in jobs:
                job.result()
    print(f"RESULT {sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
