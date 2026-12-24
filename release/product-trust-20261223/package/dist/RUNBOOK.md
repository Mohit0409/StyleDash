# Runbook: buyer trust on product pages, five phases (V4Y-TRUST-20261223)

For the owner, who runs the root steps on the server. **Nothing here has been run on production.** The deploy script asks for an exact phrase that only the owner types.

**BOTH services restart** (the shop for about a minute, then the admin). Customers may see a short error during that minute. The Cloudflare tunnel follows the shop service, and the script also starts it explicitly and waits until it stays active.

## Read this first
- **Built on the live files after the 23 December WATCHIDS release AND the Stories release** (integrity manifest `226a555f…`, the new manifest of the Stories package; deploy Stories first, the preflight fails until it is live). If anything else has been released since, the preflight fails: stop and have the package rebuilt.
- **Not reviewed by an independent reviewer.** The phases were tested as they were built (server tests, HTTP tests against the real servers, admin browser tests, a 369-check storefront browser test). The deploy and rollback flow was rehearsed offline against a copy of the live layout (see `REHEARSAL.md`); it has not run on the server. The checkout page, order pages and a real signed-in review from a real delivered order were **not** clicked through in a browser.
- **Database change:** two NEW empty tables (`authorised_dealer_settings`, `product_trust_info`) and schema markers 14 and 15. They are tried first on a copy of the fresh backup. No order, invoice, product, review or price row is edited. A rollback restores code only; the two empty tables stay and the old code ignores them.
- **Everything new is hidden until you fill it in.** No product shows warranty, box contents, "authorised dealer", seller details or photo labels until you enter the information in the admin. The two return/problem-order settings that are NOT DECIDED are not shown anywhere.
- **Prices change by under one rupee.** The customer price is now rounded DOWN to a whole rupee (1,739 of 2,727 products change; the largest drop is 99 paise; none goes up). Existing orders, invoices and GST calculations are not touched. The list is in the Phase 5 owner folder.
- **Reviews now need a delivered order.** A signed-in customer can review a product only after receiving it. Old reviews stay as they are.
- **Stories release first.** The "Watch our stories" button needs it, and this package is pinned on the manifest that the Stories release leaves behind. Until Stories is live the preflight fails on purpose.

## What changes
| Where | Change |
|---|---|
| Shop, every product page | Trust box under the buy button, delivery sentence ("Same-day delivery in Neemuch (458441)", COD line), shop name no longer shown, size picker hidden for a single size, empty material/fit/care lines hidden, review form behind "Write a review". |
| Shop, product page | Authorised-dealer line and seller-details link (only where you switch them on), warranty / box contents / originality / GST bill and watch facts (only where you enter them), photo labels (Box, Tag, Warranty card). |
| Shop, prices | Whole-rupee display with Indian commas on cards, product page, cart, checkout and order pages. |
| Shop, reviews | Verified-buyer wording only when the order is linked; only delivered orders can review. |
| Shop, all pages | New page files `…-v4y-trust-r1.*` (56 files). The old files stay, so open browser tabs keep working. The page loads the new main script. The old four-icon row is no longer loaded. |
| Admin | Tabs **Authorised Dealer** and **Missing Trust Info**; button **Trust info** on each product card. |
| Integrity manifest | 9 rows updated, 56 rows added. |
| Orders, payments, customers, credentials, backup setup | Not touched. A fresh backup is taken first. |

## Before you start
0. **The deploy takes its own backup and stops if it fails.** It needs the 4 TB drive mounted and your Windows PC (192.168.1.3) on and awake.
1. `ssh vibe4you-prod "mountpoint /mnt/vibe4you-external-backup; systemctl show vibe4you-backup.service -p ActiveState --value"` prints `... is a mountpoint` and `inactive`.
2. Quiet time, nothing else being deployed. Close admin tabs that have unsaved typing.

## Dry-run checklist (nothing changes on the server)
Do these first. They only read.
1. Copy the three files to the server (step A and B below) and compare the three hashes with the Files table.
2. Run the preflight (end of step B). The last line must be `PREFLIGHT_RESULT pass=N fail=0`. Any `FAIL` means: stop, keep the output.
3. Start the deploy (step C) and read the screen up to the prompt only if you want to stop there: the prompt is the last point where nothing has been touched except the checks.
4. After you type the phrase, the script takes the fresh backup and prints `TRUST_MIGRATION_CHECK=OK role=server …` and `role=admin …` on a COPY of that backup. Nothing live has been stopped or changed until those two lines appear. If either says FAIL the script stops by itself.

## Deploy (about 20 to 30 minutes, mostly the fresh backup)
**A. On your PC** (PowerShell):
```
cd C:\movieXsuggestion\MyProject\StyleDash\.worktrees\product-trust-20261223\release\product-trust-20261223\package\dist
ssh vibe4you-prod "mkdir -p ~/trust"
scp TRUST_PAYLOAD_20261223.zip TRUST_DEPLOY.sh TRUST_PREFLIGHT_READONLY.sh vibe4you-prod:trust/
```
**B. On the server, in a root shell.** Run one line at a time:
```
ssh -t vibe4you-prod
sudo -i
tmux
mkdir -m 0700 /root/trust               # "File exists": stop. Move the old folder away (mv /root/trust /root/trust.old) and run this line again
cd /root/trust
cp /home/vibeadmin/trust/TRUST_PAYLOAD_20261223.zip /home/vibeadmin/trust/TRUST_DEPLOY.sh /home/vibeadmin/trust/TRUST_PREFLIGHT_READONLY.sh /root/trust/
ls -A                                   # exactly those three names and nothing else, otherwise stop
sha256sum TRUST_PAYLOAD_20261223.zip TRUST_DEPLOY.sh TRUST_PREFLIGHT_READONLY.sh
#   compare all three with the Files table ON YOUR PC; any difference: stop
chmod 0700 TRUST_DEPLOY.sh TRUST_PREFLIGHT_READONLY.sh
./TRUST_PREFLIGHT_READONLY.sh /root/trust/TRUST_PAYLOAD_20261223.zip     # last line: PREFLIGHT_RESULT pass=N fail=0 skip=0
```
The preflight only reads. **Any `FAIL`: stop and keep the output.** If the connection drops: `ssh -t vibe4you-prod`, `sudo -i`, `tmux attach`.

**C. Deploy** (same root shell). You type the phrase yourself; do not press Ctrl+C:
```
./TRUST_DEPLOY.sh --deploy /root/trust/TRUST_PAYLOAD_20261223.zip
#   prompt:  Type RELEASE APPROVED 174c7a7151e2fdf9a9299909bee49db37dc8384cd10a1d6e8ad363582d345fba to continue:
```
Success line: `TRUST_DEPLOYMENT=PASS ... rollback_snapshot=... records_lost=no ...`. **Write down `rollback_snapshot=`.** A few `curl: (7)` lines during the restart are normal.

Any other ending: stop and keep the output.
- `TRUST_AUTO_ROLLBACK=PASS`: the code was put back. The two empty tables stay in the database; that is expected, and the deploy can be run again once the cause is understood.
- If a run was killed hard (`kill -9`) the folder `/run/v4y-trust.lock` can be left behind and the next run stops with "another run of this release holds /run/v4y-trust.lock" (a reboot clears it). Check that no `TRUST_DEPLOY.sh` process is running (`pgrep -fa TRUST_DEPLOY`), then `rm -r /run/v4y-trust.lock`. If the earlier run died half-way, follow "If something is wrong" before starting again.
- A known false alarm: the data guard can report a lost `customer_auth_identities` record when a customer signed in or out during the deploy.

**D. Check** (same root shell):
```
systemctl is-active vibe4you-production-admin vibe4you-production-public vibe4you-cloudflared     # active x3
cd /opt/vibe4you-production && sha256sum --quiet -c .migration/artifact-files-remediated.sha256      # no output = all files verify
```

## Browser check (after the deploy)
**Shop** (use a private window and a phone):
1. Open a watch, a shirt and a one-size product: the trust box, delivery text and COD line show; no shop name; no size picker on a one-size item.
2. Prices show whole rupees (for example Rs 1,694, not 1,694.94). Add to cart: the cart and checkout show the same figure. Do **not** place a real order unless you want one.
3. The review form is hidden behind "Write a review"; send is disabled until a star is chosen.
4. A product with nothing entered shows no warranty, box, "authorised" or seller lines.

**Admin** (new tab, sign in):
5. Tab **Authorised Dealer**: pick one shop and brand only if you hold the proof, switch it on, save; the product page of that brand shows the line within a few minutes. Switch it off: the line goes.
6. A product card **Trust info** button: enter a warranty and a box line, save; the product page shows them. Clear them: they go.
7. Tab **Missing Trust Info** lists products with gaps.

## If something is wrong
```
cd /root/trust && ./TRUST_DEPLOY.sh --rollback <rollback_snapshot path from step C>
#   prompt: Type ROLLBACK TRUST RELEASE to continue:
```
It refuses, changing nothing, if a later release has been deployed. Success line: `TRUST_ROLLBACK=PASS ...`. The new page files stay on the server unused; the old page files were never removed, so the shop returns to exactly the previous pages. Anything you entered in Trust info or Authorised Dealer stays in the database and comes back if the release is redeployed.

**If the connection or power drops in the middle of a deploy** and a page does not load, run nothing else: `--rollback` refuses a half-finished install. Keep the output and the newest folder in `/var/backups/vibe4you-production/release-snapshots/`.

## Open owner decisions (nothing is blocked by them)
- Problem-order remedy and report window are NOT DECIDED, so no such wording is shown.
- Store reviews (not product reviews) are still open to any signed-in customer.
- Old reviews with no linked order stay, shown as "Customer Review".
- Return-requested and returned orders still count as delivered for reviews.
- One product (PVC-UPVC solvent cement, shop price Rs 15.75) now sells at Rs 15, about zero commission.

## Files
| File | SHA-256 |
|---|---|
| TRUST_PAYLOAD_20261223.zip | `174c7a7151e2fdf9a9299909bee49db37dc8384cd10a1d6e8ad363582d345fba` |
| TRUST_DEPLOY.sh | `a4aa05d2ed014be9d1ac363300408304dd988cf39136ffa7892a70fcfba8c17d` |
| TRUST_PREFLIGHT_READONLY.sh | `2bea4bf6af471436cf4d8d2232d7366f847f991f0b0bcec89a65d2279872ba98` |

How it was made: the scripts are the 22 December WATCHIDS scripts with exact-match edits (new code and storefront checks, new database step tried on a backup copy, new post-checks), see `derive_templates.py`. Source commit `e51860e`.
