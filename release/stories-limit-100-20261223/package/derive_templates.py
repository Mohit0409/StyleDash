#!/usr/bin/env python3
"""Derives the STORIES deploy and preflight templates from the WATCHIDS ones in base/ by exact-match edits.

    python -I -B derive_templates.py        (called by build_package.py; prints nothing)

The pinned base files are the 22 December WATCHIDS scripts, reviewed and run on the real server. Every edit must match once.
Only what is specific to this release changes: the header, the code and migration checks, the post-checks, the install of
the renamed shop page files (borrowed from the 19 December OUTPOL script) and the names.
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE / "base"
PINS = {
    "WATCHIDS_DEPLOY.template.sh": "43f394864d068fc3",
    "WATCHIDS_PREFLIGHT.template.sh": "cb414a3dd4b624dc",
}


def stop(message: str) -> None:
    sys.exit(f"STOP: {message}")


def read(name: str) -> str:
    raw = (BASE / name).read_bytes()
    if hashlib.sha256(raw).hexdigest()[:16] != PINS[name] or b"\r" in raw:
        stop(f"base/{name} is not the pinned file")
    return raw.decode("utf-8")


def once(text: str, old: str, new: str, label: str) -> str:
    if text.count(old) != 1:
        stop(f"edit '{label}': anchor found {text.count(old)} times")
    return text.replace(old, new)


def between(text: str, start: str, end: str, new: str, label: str) -> str:
    if text.count(start) != 1 or text.count(end) != 1:
        stop(f"edit '{label}': markers not unique ({text.count(start)}, {text.count(end)})")
    a, b = text.index(start), text.index(end)
    if a >= b:
        stop(f"edit '{label}': markers out of order")
    return text[:a] + new + text[b:]


HEADER = """# Vibe4You stories up to 100, light on first load (V4Y-STORIES-20261223): guarded deploy and rollback.
# Derived by exact-match edits from the 22 December WATCHIDS release script. Installs on top of that release.
# Replaces 7 files with their manifest rows: public serve.py, product_stories.py and index.html; admin serve.py,
# product_stories.py, admin.js and the admin page. ADDS one file: server/assets/v4y-stories-universal-20261223-r2.js (the old
# stories script stays on the server, so a browser that still has the old page keeps working).
# BOTH services restart: public first, then admin. The tunnel restarts with the public service and is also started explicitly
# afterwards, so a rollback after a crashed public service cannot leave the tunnel down.
# NO database change and NO change to stories, story photos or story videos: product-stories.json and the story media are
# only read, on a COPY, by the check below. A rollback restores code only.
# Never reads or writes any payment credential or setting, never touches the backup script/units/timer.
"""

CHECKS = r"""syntax_check_candidate() {
  local extracted="$1"
  # production Python compiles the new sources in memory; nothing is written
  "$APP_ROOT/venv/bin/python" -I -B -c 'import sys
for path in sys.argv[1:]:
    compile(open(path, "rb").read(), path, "exec")' \
    "$extracted/admin/serve.py" "$extracted/admin/product_stories.py" "$extracted/server/serve.py" "$extracted/server/product_stories.py"
}
import_check_candidate() {
  local extracted="$1" marker role
  # both candidate servers import with the candidate story code against the LIVE modules. Reads only (-B).
  for role in server admin; do
  "$APP_ROOT/venv/bin/python" -I -B -c 'import importlib.util, os, sys
extracted, app, role = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, extracted + "/" + role)
sys.path.append(app + "/" + role)
spec = importlib.util.spec_from_file_location("v4y_candidate_" + role, extracted + "/" + role + "/serve.py")
server = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = server
spec.loader.exec_module(server)
import product_stories
assert os.path.realpath(product_stories.__file__).startswith(os.path.realpath(extracted) + os.sep), product_stories.__file__
store = product_stories.ProductStoryStore
assert all(callable(getattr(store, name)) for name in ("public_page", "public_all", "summary", "admin_page", "missing_posters", "set_poster"))' "$extracted" "$APP_ROOT" "$role" || return 1
  done
  for marker in 'missing-posters' 'product-stories' ; do
    grep -qF -- "$marker" "$extracted/admin/admin/admin.js" || { printf 'STORIES_IMPORT_CHECK=FAIL admin.js lacks %s\n' "$marker" >&2; return 1; }
  done
  grep -qF -- '/admin.js?v=stories-limit-100-20261223-r1' "$extracted/admin/admin/index.html" || { printf 'STORIES_IMPORT_CHECK=FAIL the admin page does not name the new admin.js\n' >&2; return 1; }
  grep -qF -- '/api/admin/product-stories/poster' "$extracted/admin/serve.py" || { printf 'STORIES_IMPORT_CHECK=FAIL admin serve.py lacks the poster route\n' >&2; return 1; }
  grep -qF -- '/api/stories/summary' "$extracted/server/serve.py" || { printf 'STORIES_IMPORT_CHECK=FAIL public serve.py lacks the summary route\n' >&2; return 1; }
  grep -qF -- '/api/stories/summary' "$extracted/server/assets/@@MAIN_SCRIPT@@" || { printf 'STORIES_IMPORT_CHECK=FAIL the new script does not use the summary route\n' >&2; return 1; }
  grep -qF -- 'src="/assets/@@MAIN_SCRIPT@@"' "$extracted/server/index.html" && ! grep -qF -- 'v4y-stories-universal-20261126.js' "$extracted/server/index.html" || { printf 'STORIES_IMPORT_CHECK=FAIL the shop page does not load only the new stories script\n' >&2; return 1; }
}
# STORIES: the new story code reads a COPY of the live story list (nothing is written to the live files). It must list the same
# stories whole, by summary and page by page. Prints counts only, never a caption, address or story id.
migration_check() {
  local extracted="$1" source="$2" role copy
  copy="$extracted/story-copy"
  for role in server admin; do
    rm -rf -- "$copy"; mkdir -- "$copy" && chmod 0700 -- "$copy" || return 1
    if [ -f "$DATA_ROOT/product-stories.json" ]; then install -m 0600 -- "$DATA_ROOT/product-stories.json" "$copy/product-stories.json" || return 1; fi
    "$APP_ROOT/venv/bin/python" -I -B -c 'import os, sys
from pathlib import Path
extracted, app, copy, role = sys.argv[1:5]
sys.path.insert(0, extracted + "/" + role)
sys.path.append(app + "/" + role)
try:
    import product_stories
    assert os.path.realpath(product_stories.__file__).startswith(os.path.realpath(extracted) + os.sep)
    store = product_stories.ProductStoryStore(Path(copy))
    raw = store._read()
    live = {story["productId"] for story in raw if story["productId"]}
    everything = store.public_all(live)
    summary = store.summary(live)
    assert summary["count"] == len(everything) == len(raw), "summary and whole list disagree"
    seen, cursor, pages = [], None, 0
    while True:
        page = store.public_page(15, cursor, live)
        seen += [story["id"] for story in page["stories"]]
        pages += 1
        cursor = page["nextCursor"]
        assert page["total"] == len(everything)
        if not cursor:
            break
        assert pages < 50, "paging did not end"
    assert seen == [story["id"] for story in everything], "pages and whole list disagree"
    admin_seen = 0
    cursor = None
    while role == "admin":
        page = store.admin_page(15, cursor)
        admin_seen += len(page["stories"])
        cursor = page.get("nextCursor")
        if not cursor:
            break
    assert role != "admin" or admin_seen == len(raw), "admin pages and the story list disagree"
    store.missing_posters()
except Exception as error:
    print("STORIES_CHECK=FAIL role=" + role + " " + type(error).__name__ + " " + str(error)[:120])
    raise SystemExit(1)
print(f"STORIES_CHECK=OK role={role} stories={len(raw)} pages={pages} limit_in_code={product_stories.MAX_UNIVERSAL_STORIES}")' \
      "$extracted" "$APP_ROOT" "$copy" "$role" || { rm -rf -- "$copy"; return 1; }
    rm -rf -- "$copy"
  done
}
"""

POST_HELPERS = r"""# All loopback, all read-only: every admin API request here is refused before anything is read.
public_get() {
  curl -sS --connect-timeout 2 --max-time 30 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' "http://127.0.0.1:8080$1" 2>/dev/null
}
stories_summary_ok() {
  local body headers
  body="$(public_get /api/stories/summary)" || return 1
  case "$body" in *'"success":true'*'"count"'*|*'"count"'*'"success":true'*) ;; *) return 1 ;; esac
  headers="$(curl -sS -D - -o /dev/null --connect-timeout 2 --max-time 30 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/stories/summary 2>/dev/null)" || return 1
  grep -qi '^cache-control: public, max-age=30' <<<"$headers"
}
stories_page_ok() {
  local body
  body="$(public_get '/api/stories?limit=15')" || return 1
  case "$body" in *'"success":true'*) ;; *) return 1 ;; esac
  case "$body" in *'"nextCursor"'*'"total"'*|*'"total"'*'"nextCursor"'*) return 0 ;; esac
  return 1
}
stories_whole_list_ok() {
  local body
  body="$(public_get /api/stories)" || return 1
  case "$body" in *'"success":true'*'"stories"'*|*'"stories"'*'"success":true'*) return 0 ;; esac
  return 1
}
public_hash() {
  curl -sS --connect-timeout 2 --max-time 15 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' "http://127.0.0.1:8080$1" 2>/dev/null | sha256sum | cut -d' ' -f1
}
# The shop serves the new page and the new script byte for byte; the old script is still served (old open tabs keep working).
storefront_checks() {
  local relative
  [ "$(public_hash /delivery-requests)" = "${NEW[server/index.html]}" ] || { printf 'STORIES_POSTCHECK_FAILED: the shop does not serve the new page\n' >&2; return 1; }
  grep -q -- "src=\"/assets/@@MAIN_SCRIPT@@\"" <<<"$(public_get /)" || { printf 'STORIES_POSTCHECK_FAILED: the home page does not load the new stories script\n' >&2; return 1; }
  for relative in "${ADDED[@]}"; do
    [ "$(public_hash "/${relative#server/}")" = "${NEW[$relative]}" ] || { printf 'STORIES_POSTCHECK_FAILED: %s is not served as released\n' "$relative" >&2; return 1; }
  done
  [ "$(http_code -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/assets/v4y-stories-universal-20261126.js)" = 200 ] || { printf 'STORIES_POSTCHECK_FAILED: the old stories script is no longer served\n' >&2; return 1; }
}
"""

PRIVATE_OLD = "for relative in watch_seo_titles.json merchant_field_edits.json watch_seo_titles.py seo_catalog.py styledash_shops.py; do"
PRIVATE_NEW = "for relative in watch_seo_titles.json merchant_field_edits.json watch_seo_titles.py seo_catalog.py styledash_shops.py product_stories.py product-stories.json; do"

POST_CHECKS_TAIL = (
    "  pc 14 \"the story summary route did not answer correctly (or lacks its 30 second cache)\" stories_summary_ok || return 1\n"
    "  pc 15 \"the paged story list did not answer correctly\" stories_page_ok || return 1\n"
    "  pc 16 \"the whole story list (older page scripts) did not answer correctly\" stories_whole_list_ok || return 1\n"
    "  pc 17 \"a private file or the download guard changed\" private_files_stay_private || return 1\n"
    "  pc 18 \"the shop page or the new stories script is not served as released\" storefront_checks || return 1\n"
    "  pc 19 \"the poster route did not answer 401 without a session\" wait_code 401 http://127.0.0.1:8081/api/admin/product-stories/missing-posters || return 1\n"
)


def derive_deploy() -> str:
    t = read("WATCHIDS_DEPLOY.template.sh")
    t = between(t, "# Vibe4You barcode and model number for products", "# Run only with the owner's exact", HEADER, "header")
    t = between(t, "syntax_check_candidate() {", "reference_check_candidate() {", CHECKS, "checks")
    t = between(t, "# All loopback, all read-only: every admin API request here is refused before anything is read.",
                "private_files_stay_private() {", POST_HELPERS, "post helpers")
    t = once(t, PRIVATE_OLD, PRIVATE_NEW, "private files")
    t = once(t, 'pc 3 "the barcode route did not answer 401 without a session" wait_code 401 -X PATCH -H \'Origin: http://127.0.0.1:8081\' -H \'Content-Type: application/json\' --data \'{}\' http://127.0.0.1:8081/api/admin/shop-products/check/identifiers',
             'pc 3 "the story list route did not answer 401 without a session" wait_code 401 http://127.0.0.1:8081/api/admin/product-stories', "pc 3")
    t = once(t, 'pc 10 "public site exposed the barcode route (expected 404)" wait_code 404 -X PATCH -H \'Host: vibe4you.in\' -H \'X-Forwarded-Proto: https\' -H \'Content-Type: application/json\' --data \'{}\' http://127.0.0.1:8080/api/admin/shop-products/check/identifiers',
             'pc 10 "public site exposed the admin story route (expected 404)" wait_code 404 -H \'Host: vibe4you.in\' -H \'X-Forwarded-Proto: https\' http://127.0.0.1:8080/api/admin/product-stories', "pc 10")
    start = t.index('  pc 14 "the product table lacks')
    end = t.index('}\nrestore_snapshot() {')
    t = t[:start] + POST_CHECKS_TAIL + t[end:]
    t = once(t, 'atomic_replace "$tmp/$relative" "$APP_ROOT/$relative" "$snapshot/admin/serve.py" # a new file copies its neighbour',
             '# a new file gets the owner and mode of its neighbour\n    case "$relative" in server/*) reference="$snapshot/server/index.html" ;; *) reference="$snapshot/admin/serve.py" ;; esac\n    atomic_replace "$tmp/$relative" "$APP_ROOT/$relative" "$reference"', "install added files")
    t = once(t, '  fsync_path "$APP_ROOT/server" || return 1\n}\nverify_restored_snapshot() {',
             '  fsync_path "$APP_ROOT/server" || return 1\n  fsync_path "$APP_ROOT/server/assets" || return 1\n}\nverify_restored_snapshot() {', "fsync assets")
    t = once(t, 'pass "the product columns and the barcode round trip worked on a copy of backup $backup_stamp"',
             'pass "the new story code listed the live stories whole, by summary and page by page (read-only copy)"', "pass text")
    t = once(t, "database_columns_added=gtin,mpn", "database_changed=no stories_changed=no", "pass line")
    t = t.replace("the new product code failed on a copy of the backup", "the new story code failed on a copy of the live story list")
    t = t.replace("WATCHIDS", "STORIES").replace("watchids", "stories")
    return t


def derive_preflight() -> str:
    t = read("WATCHIDS_PREFLIGHT.template.sh")
    t = once(t, "# Vibe4You barcode and model number, watch titles (V4Y-WATCHIDS-20261222): READ-ONLY production preflight.",
             "# Vibe4You stories up to 100 (V4Y-STORIES-20261223): READ-ONLY production preflight.", "header")
    t = once(t, 'echo "INFO  the deploy adds two empty columns (gtin, mpn) to the product table, tried first on a copy of the fresh backup"',
             'echo "INFO  no database change; the new story code is tried first on a read-only copy of the live story list"', "info db")
    t = once(t, 'echo "INFO  8 replaced files (public: serve.py, seo_catalog.py, styledash_shops.py, watch_seo_titles.json; admin: serve.py, styledash_shops.py, admin.js, index.html); nothing added"',
             'echo "INFO  7 replaced files (public: serve.py, product_stories.py, index.html; admin: serve.py, product_stories.py, admin.js, index.html); 1 added (the new stories script)"', "info files")
    t = t.replace("WATCHIDS", "STORIES").replace("watchids", "stories")
    return t


if __name__ == "__main__":
    derive_deploy()
    derive_preflight()
