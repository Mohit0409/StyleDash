# Offline rehearsal of V4Y-TRUST-20261223

Run: `python -X utf8 -B check_package.py` (parts: files preflight post tunnel clean failures refused). Nothing touches a server.
Result on 23 Dec 2026 (rebuilt on the post-Stories manifest 226a555f): files+preflight 10/10, the other five parts 44/44.

What runs for real: the shipped deploy script's own functions (run_deploy, run_rollback, snapshot, manifest, data guard, migration check,
post-checks) against a copy of the live layout (156 files, the 56 live shop page files, a real SQLite database with two published products).
Stand-ins: systemctl, runuser, flock, the backup run, the config digest, fsync, the terminal prompt, install ownership options, the
public service (it starts the NEW or, after a rollback, the OLD shop code against the sandbox database) and `server/styledash_security.py`
(the live bytes are not in the repository).

Covered: clean deploy; all 65 files and the manifest in place; nothing else changed; order of steps; two new tables created and tried on a
backup copy for both servers with counts only; rollback (wrong phrase, drifted file, later release, restore); second attempt after a rollback
with a row saved in between; database that already has the tables; published products in an unknown category; failed post-checks, a new admin
or shop that does not start, HUP / TERM / INT mid-deploy (each rolled back); wrong phrase, changed payload, unknown manifest, changed live
module, changed live serve.py, failed backup (each stops with nothing changed); 21 post-checks and their negative cases; tunnel model; preflight.

Not covered: root, systemd, the real backup, Cloudflare, real traffic, the real database size, the checkout / order pages in a browser,
a real signed-in review from a real delivered order. The public shop stand-in is a stub, so the storefront post-checks prove the script's
comparison, not the live server.
