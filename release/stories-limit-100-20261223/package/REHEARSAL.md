# Offline rehearsal of V4Y-STORIES-20261223

Run: `python -X utf8 -B check_package.py` (parts: files preflight post tunnel clean failures refused). Nothing touches a server.
Result on 23 Dec 2026: 51/51 passed.

What runs for real: the shipped deploy script's own functions (run_deploy, run_rollback, snapshot, manifest, data guard, the story check on a
copy of the story list, post-checks) against a copy of the live layout (99 files, a real SQLite database, a 40-story product-stories.json).
Stand-ins: systemctl, runuser, flock, the backup run, the config digest, fsync, the terminal prompt, install ownership options, the public
service, and `server/styledash_security.py` (live bytes not in the repository).

Covered: clean deploy and rollback; all 8 files and the manifest in place; the story list byte for byte unchanged by deploy and rollback;
a second attempt after a rollback with a story added in between; story check on both servers (counts only); automatic rollback on failed
post-checks, a new admin or shop that does not start, HUP / TERM / INT; refusals (wrong phrase, changed payload, unknown manifest,
changed live module, changed live serve.py, failed backup); 19 post-checks and their negative cases (summary cache header, paged and whole
list, private files, new page and script served as released, old script still served, tunnel); preflight.

Not covered: root, systemd, the real backup, Cloudflare, real traffic, a real iPhone or the installed app, stories with real videos.
