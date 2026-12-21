# Security re-check, admin-orders-round2, HEAD 3b833f7

Scope: `git diff 2c56e69 HEAD` only (commits 3af3d4a and 3b833f7). Read-only; no edits, no server access.

VERDICT: **PASS** for HEAD 3b833f7 (package payload sha256 `e82da3ea0b3d401cfd97145c5f9e6b60e923306d0ed5c83cc7043181dcbd7213`).
SF-1 and SF-2 from `SECURITY.md` are both closed. No new finding blocks release. One optional hardening (L-1) and one manager action (M-1).

## Findings, ranked

**M-1 (manager action, not a code flaw): `reviews/RECHECK.md` does not exist yet.** `dist/RUNBOOK.md` line 8 says the re-check "is recorded in `reviews/RECHECK.md`". Only `SECURITY.md`, `TESTER.md` and this file are in `reviews/`. Write RECHECK.md from the Tester and Security re-check reports before the owner is handed the package, or change the sentence. If RECHECK.md is added or the runbook text is edited, rebuild/re-run `SHA256SUMS`, because RUNBOOK.md is hashed.

**L-1 (optional hardening, not a regression): a second signal during the rollback aborts it half-way.** Inside `on_exit` a further HUP/INT/TERM runs `exit N`. Bash clears the EXIT trap while it runs, so the script exits at once with no second rollback, and the lock and tmp cleanup are skipped. I ran this: with the new traps and with no traps, a second TERM inside the EXIT handler stops it at the same point (no "cleanup done" in either run). So it is no worse than before. Cheap fix if the package is rebuilt anyway: `trap '' HUP INT TERM` as the first line of `on_exit`. The runbook's "deploy inside tmux" advice already covers the HUP case. Not needed for release.

## Checks

**SF-2 trap semantics (verified by running bash, not just reading).** A test script with the same structure (`set -Eeuo pipefail`, EXIT trap that reads `$?`, then `kill -TERM $$`):
- No signal traps: on_exit sees `status=0`. This is the original flaw (rollback skipped).
- With `trap 'exit 143' TERM` and the same for HUP/INT: on_exit sees `status=143`, runs exactly once (no double run), prints cleanup, and the script exits 143.
- `exit` inside a signal trap triggers the EXIT trap once. The EXIT trap is cleared while it runs, so there is no recursion.

Reading the real script, `on_exit` (line 585) with status != 0, `writes_started=1` and a snapshot runs the rollback. If it is `admin_stopped=1` without writes, it restarts the admin. In both cases the tmp dir and `LOCK_DIR` are removed afterwards, and it exits with the original status.

Read-only/preflight phase:
- Before `writes_started=1`, a signal gives status 129/130/143 → on_exit takes neither rollback branch (writes_started=0, admin_stopped=0), removes tmp and the lock, exits non-zero. Correct.
- Ctrl+C at the `read -r -p ... </dev/tty` prompt interrupts the builtin, the INT trap runs, same clean exit.
- The preflight child, `"$preflight" ... || die`: a signal while it runs is handled after the child ends, then the trap exits. Nothing is written in this phase.
- After `writes_started=0; completed=1`, a late signal exits non-zero with no rollback of a finished deploy. Correct.
- Traps are placed straight after `trap on_exit EXIT`, before any write. Subshells and `$(...)` reset traps by bash rules; unchanged.
- Residual, pre-existing, unchanged: a signal between `mkdir LOCK_DIR` and `lock_held=1` can leave a stale lock dir (the runbook's lock-dir remedy applies). TERM sent only to the script is delayed until a foreground child (e.g. the backup) finishes, so the rollback starts late, not skipped.
- `check_package.py` now has HUP/TERM/INT cases in its flow test (`CHECKS_SIGNAL`); that only changes the rehearsal stub, not shipped code.

**SF-1 chip/tile.** `needs_resolution` is read-only logic over order fields. `cancel_refund` was added to `QUICK_FILTERS`, which is the allowlist `choice("quick", ...)` uses, so unknown quick values are still rejected. `counts` is built from `QUICK_FILTERS`, so the new count is an int. JS adds a constant label and key only, passed through `escapeText`/fixed strings. CSS changes layout only (8 columns, one media query). index.html changes only the cache-bust query (`r2` → `r3`), which is needed so browsers load the new JS/CSS.

**Paid-line change.** `orderPaidMarkup` only adds an early `return ''` for COD or `externalPayment`. The output line is unchanged: `escapeText(value)` in the title and `escapeText(text)` in the body. Fewer cases render, with no new injection path.

**ADMR2_COUNTS.** `cancel_refund={counts['cancel_refund']}` prints an integer count only. No order id, name or other customer data.

**Package.** `cd dist && sha256sum -c SHA256SUMS`: all four files OK (payload zip, ADMR2_DEPLOY.sh, ADMR2_PREFLIGHT_READONLY.sh, RUNBOOK.md). The zip holds exactly `RELEASE_MANIFEST.json`, `candidate.sha256` and the 5 admin files (`serve.py`, `order_list.py`, `admin.js`, `admin.css`, `index.html`); `added` is empty, nothing else. All 5 admin files are byte-identical to `git show 3af3d4a:<path>` (serve.py, which this diff did not touch, included). `source_commit` is `3af3d4a`. The deploy script's embedded payload and preflight hashes equal the actual files. No `@@` placeholders are left in ADMR2_DEPLOY.sh or RUNBOOK.md. The built script contains the three new traps.

**Secrets.** Scanned the added lines of the diff for secret/password/token/api-key/private-key/Razorpay-style/email/long-digit patterns: no hits.

**Runbook edits.** Text only, apart from the RECHECK.md reference (M-1). It now describes the Cancel / refund chip, the Paid-line rule and `cancel_refund=N`, matching the code. Its "Reviewed" line claims both earlier reviews "passed"; they were PASS WITH CONDITIONS, and the conditions are what this build fixes, so the wording is acceptable.

## What I ran
- `git diff 2c56e69 HEAD` (full read of the release, scripts, admin files).
- Bash experiments for the trap semantics (no-trap, trap, second-signal-in-handler, with and without traps) in the temp directory.
- `sha256sum -c SHA256SUMS`; a Python zip listing and byte comparison of the 5 payload files against `git show 3af3d4a:<path>`.
- grep scans for secrets, `@@` placeholders and trap lines in the built script.

Not run: the Python or JS test suites (Tester's scope). My unittest attempt used the wrong runner for that layout and I did not pursue it.
