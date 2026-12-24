#!/usr/bin/env python3
"""Offline rehearsal of V4Y-TRUST-20261223.  Nothing here touches a server.

    <the project's python> -B release/product-trust-20261223/package/check_package.py
    ... check_package.py files preflight post | clean | failures refused   (separate processes run side by side)

Ported from the V4Y-ADMR2 harness.  The shipped deploy script is copied into a temporary folder with its paths pointed at a
copy of the live layout (admin AND public trees, a real SQLite database with published products), and its own run_deploy /
run_rollback / on_exit / snapshot / manifest / data-guard / migration-check functions run there for real.  Only what needs
root or a Linux host is replaced by a stand-in: systemctl, runuser, flock, the backup run, the configuration digest, fsync,
the terminal prompt and install's ownership options.  The stand-in for restarting the public service starts the NEW (or,
after a rollback, the OLD) shop code against the sandbox database, as the real service would.  The post-checks run against
a sandbox admin service serving the new files and a stand-in public service.  Needs bash, curl, sha256sum (Git for Windows).

Stand-ins for live bytes that this repository does not hold: server/styledash_security.py (the live file differs from the
repository copy).  Modules the servers import but the release does not touch come from commit e2593e3 and are not rows
of the sandbox manifest unless the live file is the same bytes.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO))
import build_package as BUILD  # noqa: E402
import make_candidate as MAKE  # noqa: E402

DIST = HERE / "dist"
BASE = HERE / "base"
BASH = shutil.which("bash") or "bash"
PY = Path(sys.executable).as_posix()
results: list[bool] = []
ALL_PARTS = ("files", "preflight", "post", "tunnel", "clean", "failures", "refused")
PARTS = set(sys.argv[1:]) or set(ALL_PARTS)
FILES = BUILD.load()[0]
sha = BUILD.sha
BASE_COMMIT = MAKE.BASE_COMMIT   # repository version the live server code equals
WATCH_COMMIT = "638e9f6"
LIVE_NOT_HELD = {"server/styledash_security.py"}  # sandbox holds a stand-in with other bytes


def check(ok: bool, message: str, detail: str = "") -> None:
    results.append(bool(ok))
    print(("PASS  " if ok else "FAIL  ") + message + ("" if ok or not detail else "\n" + detail[-1800:]), flush=True)


def posix(path: Path) -> str:
    text = path.as_posix()
    return f"/{text[0].lower()}{text[2:]}" if len(text) > 2 and text[1] == ":" else text


def git_show(commit: str, path: str) -> bytes | None:
    done = subprocess.run(["git", "show", f"{commit}:{path}"], cwd=REPO, capture_output=True)
    return done.stdout if done.returncode == 0 else None


# ------------------------------------------------------------------------------------------ the sandbox contents
def baseline_files() -> tuple[dict[str, bytes], dict[str, str]]:
    """(sandbox files by server path, standing-in files -> the live hash they stand in for)."""
    rows = dict(BUILD.live_rows())
    held: dict[str, bytes] = {}
    pinned = {
        "server/serve.py": "live-server-serve.py", "server/seo_catalog.py": "live-server-seo_catalog.py",
        "server/styledash_shops.py": "live-server-styledash_shops.py", "server/watch_seo_titles.json": "live-server-watch_seo_titles.json",
        "server/styledash_reviews.py": "live-styledash_reviews.py", "admin/styledash_reviews.py": "live-styledash_reviews.py",
        "admin/serve.py": "live-admin-serve.py", "admin/styledash_shops.py": "live-admin-styledash_shops.py",
        "admin/admin/admin.js": "live-admin-admin.js", "admin/admin/index.html": "live-admin-index.html",
        "admin/order_list.py": "admin-order_list.py", "server/product_stories.py": "live-product_stories.py", "admin/product_stories.py": "live-product_stories.py", "server/catalog_normalization.py": "server-catalog_normalization.py",
        "server/store_categories.py": "server-store_categories.py",
    }
    pages = BASE / "storefront-live"
    for page in sorted(pages.iterdir()):
        live = "server/index.html" if page.name == "index.html" else f"server/assets/{page.name}"
        data = page.read_bytes()
        assert sha(data) == rows[live], f"{page.name} is not the live file"
        held[live] = data
    held["server/assets/v4y-stories-universal-20261223-r2.js"] = (BASE / "live-stories-script.js").read_bytes()
    assert sha(held["server/assets/v4y-stories-universal-20261223-r2.js"]) == rows["server/assets/v4y-stories-universal-20261223-r2.js"]
    for live, name in pinned.items():
        data = (BASE / name).read_bytes()
        assert sha(data) == rows[live], f"{name} is not the live file"
        held[live] = data
    # every other module of the repository, for both trees
    listing = subprocess.run(["git", "ls-tree", "--name-only", BASE_COMMIT, "scripts/"], cwd=REPO, capture_output=True, text=True, check=True).stdout
    standing: dict[str, str] = {}
    for repo_path in listing.split():
        if not repo_path.endswith(".py"):
            continue
        name = repo_path.split("/", 1)[1]
        if name in ("termux-admin-server.py", "termux-spa-server.py"):
            continue
        data = git_show(BASE_COMMIT, repo_path)
        for tree in ("admin", "server"):
            live = f"{tree}/{name}"
            if live in held:
                continue
            held[live] = data
    for name in ("watch_merchant_fields.py", "watch_seo_titles.py"):
        assert sha(held[f"server/{name}"]) == rows[f"server/{name}"]
    edits = git_show(WATCH_COMMIT, "scripts/merchant_field_edits.json")
    assert sha(edits) == rows["server/merchant_field_edits.json"]
    held["server/merchant_field_edits.json"] = edits
    # the live files this release reads must be exactly the live bytes, except the declared stand-ins
    for live in BUILD.UNCHANGED:
        assert live in held, live
        if sha(held[live]) != rows[live]:
            assert live in LIVE_NOT_HELD, f"{live} differs from live and is not a declared stand-in"
            standing[live] = rows[live]
    return held, standing


def manifest_of(files: dict[str, bytes]) -> bytes:
    """Live row order first (with the sandbox file's own hash), then files the live manifest does not list."""
    live_order = [p for p, _ in BUILD.live_rows() if p in files]
    rest = sorted(p for p in files if p not in set(live_order))
    return "".join(f"{sha(files[p])}  {p}\n" for p in live_order + rest).encode()


def new_manifest_of(base: dict[str, bytes]) -> bytes:
    out = []
    for line in manifest_of(base).decode().splitlines():
        digest, path = line.split("  ", 1)
        out.append(f"{sha(FILES[path]) if path in FILES else digest}  {path}")
    out += [f"{sha(FILES[path])}  {path}" for path in sorted(BUILD.ADDED)]
    return ("\n".join(out) + "\n").encode()


_DB_TEMPLATE: Path | None = None


def database_template(folder: Path) -> Path:
    """A database from before this release: shop tables with two published products, an admin, no trust tables."""
    global _DB_TEMPLATE
    if _DB_TEMPLATE is not None:
        return _DB_TEMPLATE
    from scripts.styledash_shops import ShopWorkflow
    from server.tests import test_shop_workflow as fx
    path = folder / "template.db"
    fx.create_base_database(path)
    store = ShopWorkflow(path)
    store.create_draft("user-a", fx.ShopWorkflowTests.complete_application("Rehearsal Shop"))
    application = store.submit_application("user-a")
    for target in ("UNDER_REVIEW", "APPROVED", "ACTIVE"):
        application = store.admin_transition_application("admin-a", application["id"], target)
    for name in ("Casio Rehearsal A", "Casio Rehearsal B"):
        product = store.create_product_draft("user-a", fx.ShopWorkflowTests.complete_product(name))
        product = store.submit_product("user-a", product["id"])
        for target in ("UNDER_REVIEW", "APPROVED", "PUBLISHED"):
            product = store.admin_transition_product("admin-a", product["id"], target)
    db = sqlite3.connect(path)
    # the database as it is before this release: the two new tables and their markers do not exist yet
    db.execute("DROP TABLE product_trust_info")
    db.execute("DROP TABLE authorised_dealer_settings")
    db.execute("DELETE FROM shop_schema_migrations WHERE version IN (14, 15)")
    db.execute("CREATE TABLE customer_auth_identities(id TEXT PRIMARY KEY)")
    db.execute("INSERT INTO customer_auth_identities VALUES('i1')")
    db.commit()
    db.close()
    _DB_TEMPLATE = path
    return path


def make_sandbox(root: Path, base: dict[str, bytes], db_template: Path) -> dict[str, Path]:
    shutil.rmtree(root, ignore_errors=True)
    paths = {name: root / name for name in ("app", "data", "backups", "snapshots", "tmp", "package", "shim")}
    for path in paths.values():
        path.mkdir(parents=True)
    app, data = paths["app"], paths["data"]
    for live, content in base.items():
        (app / live).parent.mkdir(parents=True, exist_ok=True)
        (app / live).write_bytes(content)
    (app / ".migration").mkdir()
    (app / ".migration/artifact-files-remediated.sha256").write_bytes(manifest_of(base))
    (app / "venv/bin").mkdir(parents=True)
    (app / "venv/bin/python").write_bytes(f'#!/usr/bin/env bash\nexec "{PY}" "$@"\n'.encode())
    (data / "runtime").mkdir()
    (data / "runtime/orders.json").write_bytes(json.dumps({"orders": {"SD-1": {"id": "SD-1", "status": "placed"}},
                                                           "processedPayments": {}, "externalPayments": {},
                                                           "processedRefunds": {}, "processedWebhookEvents": {}}).encode())
    shutil.copy(db_template, data / "styledash.db")
    (root / "self-heal.lock").write_bytes(b"")
    return paths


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
        *MainPID*) case "$2" in *public*) cat "@ROOT@/public.pid" 2>/dev/null || echo 111 ;; *cloudflared*) echo 222 ;; *) echo 333 ;; esac ;;
        *ActiveState*) echo inactive ;;
        *) echo success ;;
      esac ;;
    is-active) return 0 ;;
    *) note "systemctl $*" ;;
  esac
}
config_digest() { echo cfg; }
fresh_backup() {
  note backup
  [ -z "${BACKUP_FAILS:-}" ] || { die "fresh backup failed"; return 1; }
  fresh_backup_stamp=20261222T000000Z
  mkdir -p "$BACKUP_ROOT/$fresh_backup_stamp"
  cp "$DATA_ROOT/styledash.db" "$BACKUP_ROOT/$fresh_backup_stamp/styledash.db"
  [ -z "${BACKUP_HAS_COLUMN:-}" ] || python3 -c 'import sqlite3,sys;d=sqlite3.connect(sys.argv[1]);d.execute("ALTER TABLE shop_product_submissions ADD COLUMN gtin TEXT");d.commit()' "$BACKUP_ROOT/$fresh_backup_stamp/styledash.db"
}
admin_stop() { note admin_stop; admin_stopped=1; }
admin_start() {
  note admin_start
  if [ -n "${ADMIN_FAILS:-}" ] && [ ! -e "@ROOT@/admin-failed-once" ]; then : > "@ROOT@/admin-failed-once"; return 1; fi
  admin_stopped=0
}
# The public service starting: the shop code now installed opens the database (this is when the two columns appear) and lists products.
public_restart() {
  note public_restart
  if [ -n "${PUBLIC_FAILS:-}" ] && [ ! -e "@ROOT@/public-failed-once" ]; then : > "@ROOT@/public-failed-once"; return 1; fi
  "$APP_ROOT/venv/bin/python" -I -B -c 'import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1] + "/server")
import styledash_shops
store = styledash_shops.ShopWorkflow(Path(sys.argv[2]) / "styledash.db")
assert len(store.list_published_products()) == 2' "$APP_ROOT" "$DATA_ROOT" || return 1
  echo "$((RANDOM + 1000))" > "@ROOT@/public.pid"
}
wait_code() { return 0; }
post_checks() { note post_checks; [ -z "${CHECKS_SIGNAL:-}" ] || kill -"$CHECKS_SIGNAL" $$; [ -z "${CHECKS_FAIL:-}" ]; }
'''


def sandbox_script(paths: dict[str, Path], manifest_sha: str, new_manifest_sha: str, stubs: str, standing: dict[str, str],
                   base: dict[str, bytes]) -> str:
    """The shipped script with its paths redirected and the final command dispatch removed."""
    text = (DIST / BUILD.DEPLOY_NAME).read_text(encoding="utf-8")
    root = paths["app"].parent
    swaps = {
        'readonly APP_ROOT="/opt/vibe4you-production"': f'readonly APP_ROOT="{posix(paths["app"])}"',
        'readonly DATA_ROOT="/var/lib/vibe4you-production"': f'readonly DATA_ROOT="{posix(paths["data"])}"',
        'readonly BACKUP_ROOT="/var/backups/vibe4you-production/data"': f'readonly BACKUP_ROOT="{posix(paths["backups"])}"',
        'readonly SNAPSHOT_ROOT="/var/backups/vibe4you-production/release-snapshots"': f'readonly SNAPSHOT_ROOT="{posix(paths["snapshots"])}"',
        'readonly LOCK_DIR="/run/v4y-trust.lock"': f'readonly LOCK_DIR="{posix(root)}/release.lock"',
        'readonly SELF_HEAL_LOCK="/tmp/vibe4you-self-heal.lock"': f'readonly SELF_HEAL_LOCK="{posix(root)}/self-heal.lock"',
        f'readonly KNOWN_MANIFESTS=("{BUILD.BASE_MANIFEST_SHA256}")': f'readonly KNOWN_MANIFESTS=("{manifest_sha}")',
    }
    for old, new in swaps.items():
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    real_new = sha(BUILD.new_manifest({p: sha(d) for p, d in FILES.items()}))
    assert text.count(f'EXPECTED_NEW_MANIFEST="{real_new}"') == 1
    text = text.replace(real_new, new_manifest_sha)
    for live, live_hash in standing.items():  # the declared stand-ins: pin the stand-in's own bytes
        assert text.count(f'[{live}]="{live_hash}"') == 1, live
        text = text.replace(f'[{live}]="{live_hash}"', f'[{live}]="{sha(base[live])}"')
    assert text.count('[ "${EUID:-$(id -u)}" -eq 0 ] || die "run from an interactive sudo terminal"') == 2
    text = text.replace('[ "${EUID:-$(id -u)}" -eq 0 ] || die "run from an interactive sudo terminal"', ":")
    assert text.count(" </dev/tty\n") == 2
    text = text.replace(" </dev/tty\n", "\n")
    text = text.replace("/var/tmp/v4y-trust-", f"{posix(paths['tmp'])}/v4y-trust-")
    head, mark, _ = text.partition('\n[ "$#" -eq 2 ] ||')
    assert mark
    return head + "\n" + stubs


def run_bash(text: str, work: Path, **env: str) -> subprocess.CompletedProcess:
    work.mkdir(parents=True, exist_ok=True)
    (work / "run.sh").write_bytes(text.encode("utf-8"))
    return subprocess.run([BASH, "run.sh"], cwd=work, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=1500, env=dict(os.environ, **env))


def tree_state(app: Path) -> dict[str, str]:
    return {p.relative_to(app).as_posix(): sha(p.read_bytes())
            for p in app.rglob("*") if p.is_file() and "__pycache__" not in p.parts}


TRUST_TABLES = {"authorised_dealer_settings", "product_trust_info"}


def tables(data: Path) -> set[str]:
    db = sqlite3.connect(data / "styledash.db")
    try:
        return TRUST_TABLES & {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        db.close()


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
          and sums[BUILD.PAYLOAD_NAME] in (DIST / BUILD.PREFLIGHT_NAME).read_text(encoding="utf-8")
          and sums[BUILD.PAYLOAD_NAME] in (DIST / "RUNBOOK.md").read_text(encoding="utf-8"),
          "package: the scripts and the runbook pin this payload and this preflight")
    with zipfile.ZipFile(DIST / BUILD.PAYLOAD_NAME) as archive:
        members = {i.filename: archive.read(i) for i in archive.infolist()}
    check(set(members) == set(FILES) | {"candidate.sha256", "RELEASE_MANIFEST.json"} and all(members[p] == d for p, d in FILES.items()),
          "package: the payload holds exactly the built files (9 replaced, 56 added)")
    check(subprocess.run(["git", "diff", "--quiet", MAKE.TIP, "HEAD", "--", "scripts", "server/admin", "release/product-trust-20261223/storefront/trust_block.js", "release/product-trust-20261223/storefront/build_frontend.py"], cwd=REPO).returncode == 0,
          "package: the branch has no later change to the released sources")
    check(all(sha(members[p]) == sha(d) for p, d in FILES.items()) and not any(b"\x00" in d for d in FILES.values()),
          "package: files carry no NUL byte")


# -------------------------------------------------------------------------------------------------------- flow
def check_flow(work: Path, base: dict[str, bytes], standing: dict[str, str], db_template: Path) -> None:
    payload_name = BUILD.PAYLOAD_NAME
    old_manifest = manifest_of(base)
    new_manifest = new_manifest_of(base)
    payload_sha = sha((DIST / payload_name).read_bytes())
    phrase = f"RELEASE APPROVED {payload_sha}"

    def prepare(name: str, mutate=None):
        root = work / name
        paths = make_sandbox(root, base, db_template)
        shutil.copy(DIST / payload_name, paths["package"] / payload_name)
        shutil.copy(DIST / BUILD.PREFLIGHT_NAME, paths["package"] / BUILD.PREFLIGHT_NAME)
        stubs = STUBS.replace("@LOG@", posix(root / "log")).replace("@PY@", PY).replace("@ROOT@", posix(root))
        script = sandbox_script(paths, sha(old_manifest), sha(new_manifest), stubs, standing, base)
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
        done = subprocess.run([BASH, "run.sh"], cwd=paths["package"], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=1500, env=dict(os.environ, **env))
        log = (root / "log").read_text().splitlines() if (root / "log").exists() else []
        return done, log, done.stdout + done.stderr

    def clean_run_and_rollback():
        root, paths = prepare("ok")
        before = tree_state(paths["app"])
        done, log, out = deploy(root, paths)
        check(done.returncode == 0 and "TRUST_DEPLOYMENT=PASS" in out, "deploy: a clean run passes", out)
        app = paths["app"]
        check(all((app / p).read_bytes() == data for p, data in FILES.items())
              and (app / ".migration/artifact-files-remediated.sha256").read_bytes() == new_manifest,
              f"deploy: all {len(FILES)} released files and the new manifest are in place")
        changed = {p for p, h in tree_state(app).items() if before.get(p) != h}
        check(changed == set(FILES) | {".migration/artifact-files-remediated.sha256"}, "deploy: nothing else in the app folder changed", str(changed))
        order = [log.index(s) for s in ("backup", "admin_stop", "public_restart", "admin_start", "post_checks") if s in log]
        check(len(order) == 5 and order == sorted(order) and not [l for l in log if l.startswith("systemctl")],
              "deploy: backup, admin stop, public restart, admin start, checks in order; no other unit is stopped or restarted", str(log))
        check("TRUST_MIGRATION_CHECK=OK role=server products=2" in out and "TRUST_MIGRATION_CHECK=OK role=admin products=2" in out
              and "Casio Rehearsal" not in out and "6 months" not in out and "Box and manual" not in out,
              "deploy: the database change was tried on the backup copy for both servers and printed counts only", out)
        check(tables(paths["data"]) == TRUST_TABLES,
              "deploy: the live database gained the two tables when the new shop code started")
        snapshot = next(paths["snapshots"].iterdir())

        def rollback(answer: str = "ROLLBACK TRUST RELEASE"):
            (paths["package"] / "answer.txt").write_bytes((answer + "\n").encode())
            text = (paths["package"] / BUILD.DEPLOY_NAME).read_text() + f'\nrun_rollback "{posix(snapshot)}" < answer.txt\n'
            (paths["package"] / "rb.sh").write_bytes(text.encode())
            return subprocess.run([BASH, "rb.sh"], cwd=paths["package"], capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=1500)

        deployed = tree_state(app)
        done = rollback("yes")
        check(done.returncode != 0 and tree_state(app) == deployed, "rollback: a wrong phrase changes nothing")
        original = (app / "server/serve.py").read_bytes()
        (app / "server/serve.py").write_bytes(original + b"# later\n")
        drifted = tree_state(app)
        done = rollback()
        check(done.returncode != 0 and tree_state(app) == drifted, "rollback: refused when a released file changed later")
        (app / "server/serve.py").write_bytes(original)
        manifest = app / ".migration/artifact-files-remediated.sha256"
        manifest.write_bytes(new_manifest.replace(b"  admin/gst_engine.py", b"  admin/gst_engine2.py"))
        done = rollback()
        check(done.returncode != 0 and (app / "server/serve.py").read_bytes() == original, "rollback: refused when a later release is live")
        manifest.write_bytes(new_manifest)
        log_before = len((root / "log").read_text().splitlines())
        done = rollback()
        log_after = (root / "log").read_text().splitlines()[log_before:]
        check(done.returncode == 0 and "TRUST_ROLLBACK=PASS" in done.stdout and tree_state(app) == before,
              "rollback: restores the old files and manifest", done.stdout + done.stderr)
        check("public_restart" in log_after and tables(paths["data"]) == TRUST_TABLES,
              "rollback: the shop restarted on the old code, which runs on the database that kept the two tables")
        # the second attempt after that rollback: the tables stay, and an admin has saved trust information meanwhile
        db = sqlite3.connect(paths["data"] / "styledash.db")
        pid = db.execute("SELECT id FROM shop_product_submissions WHERE status='PUBLISHED' ORDER BY id").fetchone()[0]
        db.execute("INSERT INTO product_trust_info(product_id, warranty_period, warranty_type, updated_at) VALUES(?, '6 months', 'seller', '2026-12-23T00:00:00Z')", (pid,))
        db.commit()
        db.close()
        done, _log, out = deploy(root, paths)
        db = sqlite3.connect(paths["data"] / "styledash.db")
        kept = db.execute("SELECT warranty_period, warranty_type FROM product_trust_info WHERE product_id=?", (pid,)).fetchone()
        db.close()
        check(done.returncode == 0 and "TRUST_DEPLOYMENT=PASS" in out and kept == ("6 months", "seller")
              and all((app / p).read_bytes() == data for p, data in FILES.items())
              and "6 months" not in out and "trust_rows_kept=1" in out,
              "deploy: a second attempt after a rollback passes and keeps the information saved in between", out)

    def failing(case):
        name, label, env = case
        root, paths = prepare(name)
        before = tree_state(paths["app"])
        done, log, out = deploy(root, paths, **env)
        check(done.returncode != 0 and "TRUST_AUTO_ROLLBACK=PASS" in out and tree_state(paths["app"]) == before
              and log[-2:] == ["admin_start", "public_restart"] and log.count("public_restart") == 2,
              f"deploy: {label} is rolled back, the shop and the admin run the old code again", out + "\n" + str(log))

    def failures():
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(failing, (("checks", "failed post-checks", {"CHECKS_FAIL": "1"}),
                                    ("start", "a new admin that does not start", {"ADMIN_FAILS": "1"}),
                                    ("public", "a new shop that does not start", {"PUBLIC_FAILS": "1"}),
                                    ("hup", "a dropped connection (HUP) mid-deploy", {"CHECKS_SIGNAL": "HUP"}),
                                    ("term", "a kill (TERM) mid-deploy", {"CHECKS_SIGNAL": "TERM"}),
                                    ("int", "Ctrl+C (INT) mid-deploy", {"CHECKS_SIGNAL": "INT"}))))

    def change_replaced(paths):
        (paths["app"] / "server/serve.py").write_bytes(b"# changed by someone else\n")

    def change_live(paths):
        (paths["app"] / "server/watch_seo_titles.py").write_bytes(b"# changed\n")

    def change_manifest(paths):
        path = paths["app"] / ".migration/artifact-files-remediated.sha256"
        path.write_bytes(path.read_bytes() + b"0" * 64 + b"  server/other\n")

    def tamper_payload(paths):
        with (paths["package"] / payload_name).open("ab") as handle:
            handle.write(b"x")

    def refused(case):
        name, label, mutate, answer, env = case
        root, paths = prepare(name, mutate)
        before = tree_state(paths["app"])
        done, log, out = deploy(root, paths, answer, **env)
        check(done.returncode != 0 and "admin_stop" not in log and "public_restart" not in log and tree_state(paths["app"]) == before
              and not tables(paths["data"]), f"deploy: {label} stops it with nothing changed", out)

    cases = (
        ("phrase", "a wrong approval phrase", None, "yes", {}),
        ("payload", "a changed payload", tamper_payload, phrase, {}),
        ("manifest", "an unknown live manifest", change_manifest, phrase, {}),
        ("module", "a changed live module", change_live, phrase, {}),
        ("replaced", "a changed live server/serve.py", change_replaced, phrase, {}),
        ("backup", "a failed backup", None, phrase, {"BACKUP_FAILS": "1"}))

    def refusals():
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(refused, cases))

    def retry_cases():
        """A second attempt after a rollback: the database already has the columns, and may hold saved values."""
        def saved_values(paths):
            # a database that an earlier attempt (rolled back) already gave the two tables, with one saved row
            db = sqlite3.connect(paths["data"] / "styledash.db")
            db.close()
            subprocess.run([sys.executable, "-B", "-c",
                            "import sys;from pathlib import Path;sys.path.insert(0, sys.argv[1]);"
                            "from scripts.styledash_shops import ShopWorkflow;ShopWorkflow(Path(sys.argv[2]) / 'styledash.db')",
                            str(REPO), str(paths["data"])], check=True)
            db = sqlite3.connect(paths["data"] / "styledash.db")
            pid = db.execute("SELECT id FROM shop_product_submissions WHERE status='PUBLISHED' ORDER BY id").fetchone()[0]
            db.execute("INSERT INTO product_trust_info(product_id, warranty_period, warranty_type, updated_at) VALUES(?, '6 months', 'seller', '2026-12-23T00:00:00Z')", (pid,))
            db.commit()
            db.close()

        def odd_category(paths):
            # live has published products in a category the admin code does not know (Toys & Games); the live admin never loads them
            db = sqlite3.connect(paths["data"] / "styledash.db")
            db.execute("UPDATE shop_product_submissions SET category='Toys & Games', name='Rehearsal Playset', description='Rehearsal playset' WHERE status='PUBLISHED'")
            db.commit()
            db.close()

        for name, label, mutate, expect in (
                ("category", "a backup with published products in a category the admin code does not know", odd_category, None),
                ("values", "a database that already has the two tables and a saved row", saved_values, "trust_rows_kept=1")):
            root, paths = prepare(name, mutate)
            done, log, out = deploy(root, paths)
            check(done.returncode == 0 and "TRUST_DEPLOYMENT=PASS" in out and tables(paths["data"]) == TRUST_TABLES
                  and "6 months" not in out and (expect is None or expect in out),
                  f"deploy: {label} passes, keeps every saved row and prints no value", out)

    def clean_all():
        clean_run_and_rollback()
        retry_cases()

    for name, part in (("clean", clean_all), ("failures", failures), ("refused", refusals)):
        if name in PARTS:
            part()


# ------------------------------------------------------------------------------- the real post-checks, sandboxed
class PublicStub(BaseHTTPRequestHandler):
    """The shop, as far as the post-checks look at it. Class attributes are changed per case."""
    products = b'{"success":true,"products":[{"id":"p1","name":"Watch"}]}'
    feed_items = 1200
    leak_private = False
    bad_asset = False
    no_seller_route = False

    def _send(self, code: int, body: bytes = b"{}") -> None:
        self.send_response(code)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path == "/api/health":
            self._send(200, b'{"status":"ok"}')
        elif path == "/api/shop-products/published":
            self._send(200, self.products)
        elif path == "/google-merchant-feed.xml":
            self._send(200, b"<rss><channel>" + b"<item><g:id>x</g:id></item>" * self.feed_items + b"</channel></rss>")
        elif path == "/api/shop-products/seller":
            self._send(404, b"{}" if self.no_seller_route else b'{"success":false,"code":"product_not_found"}')
        elif path in ("/delivery-requests", "/"):
            index = FILES["server/index.html"]
            self._send(200, index)
        elif path.startswith("/assets/") and "server" + path in FILES:
            self._send(200, b"x" if self.bad_asset else FILES["server" + path])
        elif self.leak_private and path == "/watch_seo_titles.json":
            self._send(200, b"{}")
        else:
            self._send(404)

    def do_PATCH(self):  # noqa: N802
        self._send(404)

    def log_message(self, *args):
        pass


def check_post_checks(work: Path, base: dict[str, bytes], standing: dict[str, str], db_template: Path) -> None:
    tree = work / "candidate-tree"
    tree.mkdir(parents=True)
    archive = subprocess.run(["git", "archive", BASE_COMMIT, "server", "scripts"], cwd=REPO, check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(tree, filter="data")
    # the sandbox admin serves the released files: the live admin after the Stories release plus this release's changes
    overlay = {"scripts/termux-admin-server.py": "admin/serve.py", "scripts/styledash_shops.py": "admin/styledash_shops.py",
               "scripts/styledash_reviews.py": "admin/styledash_reviews.py", "server/admin/admin.js": "admin/admin/admin.js", "server/admin/index.html": "admin/admin/index.html"}
    for repo_path, live in overlay.items():
        (tree / repo_path).write_bytes(FILES[live])
    (tree / "scripts/product_stories.py").write_bytes((BASE / "live-product_stories.py").read_bytes())
    (tree / "scripts/order_list.py").write_bytes((BASE / "admin-order_list.py").read_bytes())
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
        paths = make_sandbox(work / "post", base, db_template)
        new = {p: sha(data) for p, data in FILES.items()}
        # the database as it is after the new shop code started
        migrate = subprocess.run([sys.executable, "-B", "-c",
                                  "import sys;from pathlib import Path;sys.path.insert(0, sys.argv[1]);"
                                  "from scripts.styledash_shops import ShopWorkflow;ShopWorkflow(Path(sys.argv[2]) / 'styledash.db')",
                                  str(REPO), str(paths["data"])], capture_output=True, text=True)
        check(migrate.returncode == 0 and tables(paths["data"]) == TRUST_TABLES, "post-checks: sandbox database has the new tables", migrate.stderr)
        stubs = ('\nexport PATH="$PATH:/mingw64/bin"\n'
                 f'ss() {{ printf "State R S Local Peer\\nLISTEN 0 5 127.0.0.1:{admin_port} 0.0.0.0:*\\n"; }}\n'
                 'systemctl() { case "$1" in show) echo "${PID_NOW:-999}" ;; is-active) case "$*" in *cloudflared*) [ -z "${TUNNEL_DOWN:-}" ] ;; *) return 0 ;; esac ;; *) return 0 ;; esac; }\n'
                 'sleep() { :; }\n'
                 'python3() { "' + PY + '" "$@"; }\n'
                 'public_pid_before=111\ntunnel_pid_before=222\n')
        script = sandbox_script(paths, "0" * 64, "1" * 64, stubs, standing, base)
        script = script.replace("127.0.0.1:8081", f"127.0.0.1:{admin_port}").replace(":8081$", f":{admin_port}$")
        script = script.replace("127.0.0.1:8080", f"127.0.0.1:{public.server_address[1]}")
        script = script.replace("  for attempt in $(seq 1 30); do\n    code=", "  for attempt in $(seq 1 2); do\n    code=")
        tail = "\npost_checks && echo CHECKS_OK\n"

        def run(text: str = script, **env: str):
            return run_bash(text + tail, work / "post-run", **env)

        done = run()
        check("CHECKS_OK" in done.stdout, "post-checks: all 21 pass against the new admin service and the shop stand-in", done.stdout + done.stderr)
        wrong = script.replace(new["admin/admin/admin.js"], "f" * 64)
        done = run(TUNNEL_DOWN="1")
        check("CHECKS_OK" not in done.stdout and "TRUST_POSTCHECK_FAILED 12" in done.stderr, "post-checks: a tunnel that is not active fails", done.stderr)
        done = run(wrong)
        check("CHECKS_OK" not in done.stdout and "TRUST_POSTCHECK_FAILED 5" in done.stderr, "post-checks: a different served admin.js fails and is named", done.stderr)
        done = run(PID_NOW="111")
        check("CHECKS_OK" not in done.stdout and "TRUST_POSTCHECK_FAILED 13" in done.stderr, "post-checks: a shop that did not restart fails", done.stderr)
        original = (PublicStub.products, PublicStub.feed_items, PublicStub.leak_private)
        try:
            PublicStub.products = b'{"success":true,"products":[{"id":"p1","gtin":"","mpn":null}]}'
            done = run()
            check("CHECKS_OK" not in done.stdout and "TRUST_POSTCHECK_FAILED 15" in done.stderr, "post-checks: a blank barcode in the public product list fails", done.stderr)
            PublicStub.products = original[0]
            PublicStub.feed_items = 10
            done = run()
            check("CHECKS_OK" not in done.stdout and "TRUST_POSTCHECK_FAILED 16" in done.stderr, "post-checks: a short Merchant feed fails", done.stderr)
            PublicStub.feed_items = original[1]
            PublicStub.leak_private = True
            done = run()
            check("CHECKS_OK" not in done.stdout and "TRUST_POSTCHECK_FAILED 17" in done.stderr, "post-checks: a served private data file fails", done.stderr)
        finally:
            PublicStub.products, PublicStub.feed_items, PublicStub.leak_private = original
        PublicStub.bad_asset = True
        done = run()
        check("CHECKS_OK" not in done.stdout and "TRUST_POSTCHECK_FAILED" in done.stderr, "post-checks: a shop page file that is not served as released fails", done.stderr)
        PublicStub.bad_asset = False
        PublicStub.no_seller_route = True
        done = run()
        check("CHECKS_OK" not in done.stdout and "TRUST_POSTCHECK_FAILED 19" in done.stderr, "post-checks: a shop without the seller route fails", done.stderr)
        PublicStub.no_seller_route = False
        db = sqlite3.connect(paths["data"] / "styledash.db")
        db.execute("DELETE FROM shop_schema_migrations WHERE version=15")
        db.commit()
        db.close()
        done = run()
        check("CHECKS_OK" not in done.stdout and "TRUST_POSTCHECK_FAILED 14" in done.stderr, "post-checks: a database without the schema marker fails", done.stderr)
    finally:
        public.shutdown()
        try:
            admin.communicate("STOP\n", timeout=20)
        except subprocess.TimeoutExpired:
            admin.kill()


# ------------------------------------------------------------------------------------------------ tunnel (r2)
TUNNEL_STUBS = r'''
SVC="@SVC@"
systemctl() {
  local f=public
  case "$*" in *cloudflared*) f=tunnel ;; esac
  case "$1" in
    is-active) [ "$(cat "$SVC/$f" 2>/dev/null)" = active ] ;;
    restart)  # restarting a RUNNING public service restarts the tunnel with it; a stopped or failed one does not
      if [ "$(cat "$SVC/public")" = active ]; then echo active > "$SVC/tunnel"; fi
      echo active > "$SVC/public"; return 0 ;;
    start)
      [ "$f" != tunnel ] || [ -z "${TUNNEL_CANT_START:-}" ] || return 1
      echo active > "$SVC/$f"; return 0 ;;
    show) echo 999 ;;
    *) return 0 ;;
  esac
}
wait_code() { return 0; }
sleep() { :; }
'''


def check_tunnel(work: Path, base: dict[str, bytes], standing: dict[str, str], db_template: Path) -> None:
    """The real public_restart, tunnel_start and tunnel_steady against a model of the 16 December systemd behaviour."""
    paths = make_sandbox(work / "tunnel", base, db_template)
    svc = work / "tunnel-svc"
    svc.mkdir(exist_ok=True)

    def run(public: str, tunnel: str, tail: str, **env: str) -> subprocess.CompletedProcess:
        (svc / "public").write_text(public)
        (svc / "tunnel").write_text(tunnel)
        script = sandbox_script(paths, "0" * 64, "1" * 64, TUNNEL_STUBS.replace("@SVC@", posix(svc)), standing, base)
        return run_bash(script + "\n" + tail, work / "tunnel-run", **env)

    show = 'echo "TUNNEL=$(cat "$SVC/tunnel")"\n'
    done = run("active", "active", "public_restart && echo RC=0 || echo RC=1; " + show)
    check("RC=0" in done.stdout and "TUNNEL=active" in done.stdout, "tunnel: a running shop restarts and the tunnel stays up", done.stdout + done.stderr)
    done = run("inactive", "inactive", "public_restart && echo RC=0 || echo RC=1; " + show)
    check("RC=0" in done.stdout and "TUNNEL=active" in done.stdout, "tunnel: a shop that was down comes back and the tunnel is started again", done.stdout + done.stderr)
    done = run("inactive", "inactive", "tunnel_start() { :; }; public_restart && echo RC=0 || echo RC=1; " + show)
    check("TUNNEL=inactive" in done.stdout, "tunnel: without the new step the model reproduces the 16 December outage (negative control)", done.stdout + done.stderr)
    done = run("inactive", "inactive", "public_restart && echo RC=0 || echo RC=1; " + show, TUNNEL_CANT_START="1")
    check("RC=1" in done.stdout and "TUNNEL_START_FAILED" in done.stderr, "tunnel: a tunnel that cannot start fails the restart, and says so", done.stdout + done.stderr)
    done = run("active", "inactive", "tunnel_steady && echo RC=0 || echo RC=1; " + show)
    check("RC=1" in done.stdout, "tunnel: a tunnel that is not active is not accepted as steady", done.stdout + done.stderr)
    text = (DIST / BUILD.DEPLOY_NAME).read_text(encoding="utf-8")
    body = text.split("verify_restored_snapshot() {", 1)[1].split("\n}\n", 1)[0]
    check("tunnel_steady" in body, "tunnel: the rollback verification also requires the tunnel")


# ------------------------------------------------------------------------------------------- preflight (read only)
def check_preflight(work: Path, base: dict[str, bytes], standing: dict[str, str], db_template: Path) -> None:
    paths = make_sandbox(work / "preflight", base, db_template)
    text = (DIST / BUILD.PREFLIGHT_NAME).read_text(encoding="utf-8")
    swaps = {"APP=/opt/vibe4you-production\n": f"APP={posix(paths['app'])}\n",
             "DATA=/var/lib/vibe4you-production\n": f"DATA={posix(paths['data'])}\n",
             f'EXPECTED_MANIFESTS="{BUILD.BASE_MANIFEST_SHA256}"': f'EXPECTED_MANIFESTS="{sha(manifest_of(base))}"'}
    for live, live_hash in standing.items():
        swaps[f'[{live}]="{live_hash}"'] = f'[{live}]="{sha(base[live])}"'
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
                              encoding="utf-8", errors="replace", timeout=1500)

    done = run()
    check(done.returncode == 0 and " fail=0 " in done.stdout, "preflight: passes on the unchanged sandbox, with the payload",
          "\n".join(l for l in done.stdout.splitlines() if not l.startswith("PASS")) + done.stderr)
    (paths["app"] / "server/serve.py").write_bytes(b"# drift\n")
    done = run()
    check(done.returncode != 0, "preflight: fails when a live file drifted")


def main() -> int:
    base, standing = baseline_files()
    check({"server/serve.py", "admin/serve.py", "admin/admin/admin.js", "server/styledash_shops.py"} <= set(base),
          f"sandbox: {len(base)} files held, {len(standing)} stand-in(s) for live bytes that are not in the repository: {sorted(standing)}")
    with tempfile.TemporaryDirectory(prefix="trust-check-") as folder:
        work = Path(folder).resolve()
        if PARTS - set(ALL_PARTS):
            sys.exit(f"unknown part; choose from {ALL_PARTS}")
        db_template = database_template(work)
        if "files" in PARTS:
            check_files()
        with ThreadPoolExecutor(3) as pool:
            jobs = [pool.submit(check_flow, work / "flow", base, standing, db_template)] if PARTS & {"clean", "failures", "refused"} else []
            if "preflight" in PARTS:
                jobs.append(pool.submit(check_preflight, work, base, standing, db_template))
            if "post" in PARTS:
                jobs.append(pool.submit(check_post_checks, work, base, standing, db_template))
            if "tunnel" in PARTS:
                jobs.append(pool.submit(check_tunnel, work, base, standing, db_template))
            for job in jobs:
                job.result()
    print(f"RESULT {sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
