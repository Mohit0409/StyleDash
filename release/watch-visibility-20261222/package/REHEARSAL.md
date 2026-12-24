# What was and was not rehearsed (V4Y-WATCHIDS-20261222)

Run: `.venv/Scripts/python.exe -B release/watch-visibility-20261222/package/check_package.py` (about 3 minutes; parts: files preflight post tunnel clean failures refused).
Last full result, 23 Dec 2026 (revision 5): **53/53 passed** (`REHEARSAL-RUN.txt`).

## Done (offline)
- **Base pins:** the live manifest after the 21 Dec admin release was rebuilt from the 19 Dec manifest plus that release's 5 files; its hash is
  `c7608aab4be9...`, the value recorded after that deploy. Every old file this package replaces equals its row in it.
- **Candidate files** (`make_candidate.py`): built from the commit and the pinned live bytes; the edit functions reproduce the committed admin shop file
  exactly, and the lines added on top of the live admin serve.py and admin.js equal the committed change.
- **The shipped deploy script itself** ran its own `run_deploy`, `run_rollback`, `on_exit`, snapshot, manifest, data-guard and database-check
  functions in a temporary copy of the live layout (admin and shop trees, 98 files, a real SQLite database with two published products):
  - clean deploy: 8 files and the new manifest in place, nothing else changed, order backup -> admin stop -> shop restart -> admin start -> checks, no other unit touched;
  - the two columns tried on the backup copy for both servers (counts printed, no product text), then added to the live database when the new shop code starts;
  - `--rollback`: refused with a wrong phrase, refused when a released file changed later, refused when a later release is live; a real rollback restores files and
    manifest, restarts the shop on the OLD code and that code runs on the database that kept the two columns;
  - automatic rollback after: failed post-checks, an admin that will not start, a shop that will not start, HUP, TERM, INT;
  - refused before anything changes: wrong approval phrase, changed payload, unknown live manifest, changed live module, changed released file, a failed backup;
  - revision 5 (first real server run): a backup with published products in a category the admin code does not know (Toys & Games) passes; before the fix this case failed with the same message the server printed (`role=admin ... Invalid product category`);
  - revision 4 (review findings): the shell check that compiles the new sources was tested by hand outside the harness: a broken first file makes it fail (revision 3 let it through); the unit tests in `server/tests/test_product_identifiers.py` cover the variant rule and the placeholder values;
  - revision 3 (review finding): a second attempt after a rollback is accepted. The deploy used to refuse a backup that already had the columns, which blocked every
    retry after a rollback. Now a backup with one or both columns, and a database holding a saved barcode and model number, pass; the check on the backup copy
    counts the saved values before and after starting the new code and requires them to be equal; a full deploy, rollback, save a barcode, deploy again run keeps it;
    no barcode or model value is printed;
  - the 17 post-checks run for real against the sandbox admin service serving the new files and a shop stand-in; a wrong admin.js, a shop that did not restart, a blank barcode
    in the product list, a short or empty-field feed, a served private data file and a database without the schema marker each fail and are named;
  - the preflight passes on the sandbox with the payload and fails when a live file drifted;
  - revision 2 (review finding): the real `public_restart`, `tunnel_start` and `tunnel_steady` run against a small model of the 16 December systemd behaviour
    (restarting a running shop restarts the tunnel, starting a stopped one does not). A shop that was down gets its tunnel started again; with the new step
    removed the model reproduces the outage (negative control); a tunnel that cannot start fails the restart; post-check 12 now waits for three active checks in
    a row and fails on a tunnel that is down; the rollback verification requires the tunnel. The model is my reading of the 16 December lesson, not the unit files.

## Stand-ins and limits (not hidden)
- systemctl, runuser, flock, the backup run, the configuration digest, fsync, the terminal prompt and install's ownership options are replaced. Nothing here proves
  real systemd behaviour, real file ownership, the real backup drive, or the real tunnel.
- One live file is not in the repository: `server/styledash_security.py` (live `d4f49c7a`). The sandbox holds an older copy and pins that copy.
  Other modules the servers import come from commit e2593e3 and are not exact live bytes, so the import check ran against nearly, not exactly, the live modules.
- The sandbox admin is the repository's test admin with an empty database; the shop is a stand-in that answers only what the post-checks ask. The real
  `/google-merchant-feed.xml` and product list were checked on public data earlier (feed rebuilt offline: 4336 items, 163 watch titles changed, 0 placeholder words left).
- The data guard prints `content_edited_in=shop_product_submissions` after a rollback (the table has two more columns); it does not fail on it.
- Not done: independent Tester and Security review, a preflight on the real server, any run on the real server.
