# Runbook: barcode and model number for products, cleaner watch titles (V4Y-WATCHIDS-20261222)

For the owner, who runs the root steps on the server. **Nothing here has been run on production.** The deploy script asks for an exact phrase that only the owner types.

**BOTH services restart** (the shop for about a minute, then the admin). Customers may see a short error during that minute. The Cloudflare tunnel follows the shop service, and the script also starts it explicitly and waits until it stays active (revision 2).

## Read this first
- **Reviewed once, offline, and fixed afterwards.** A Tester review (PASS WITH CONDITIONS) and a Security review (PASS) were done on revision 3. This revision 4 fixes what they found (the barcode repeated on variant items, placeholder values, a syntax check that could fail open, the notes below). The fixes themselves had a second Tester and Security review (both PASS) on revision 4. **Revision 5** changes only the deploy script: on the real server the first run of revision 4 stopped, before anything was changed, because its test on the backup copy asked the admin code to build public products and the admin code refuses 4 live "Toys & Games" products that the live admin never loads. The test now exercises the admin on its own setter. The payload is the same as in revision 4. The deploy and rollback flow was rehearsed offline against a copy of the live layout with stand-ins for systemctl and the backup (see `package/REHEARSAL.md` for every check and its limits). It has not run on the server.
- **Built on the live files after the 21 December admin release** (integrity manifest `c7608aab…`, rebuilt offline from the 19 December manifest plus that release's five files; its hash matches the one recorded after that deploy). If anything else has been released since, the preflight fails: stop and have the package rebuilt.
- **One database change:** two empty columns, `gtin` and `mpn`, are added to the product table. They are tried first on a copy of the fresh backup. No order, invoice, price or product value is edited. A rollback restores code only; the two columns stay and the old code ignores them.
- **Google Merchant Center is not told anything by the deploy.** The feed only starts carrying a barcode or model number after you save one on a product.

## What changes
| Where | Change |
|---|---|
| Admin, each product card | New button **Barcode / model**: you type the barcode (8, 12, 13 or 14 digits, checked) and the model number from the box. Blank clears it. A wrong barcode is refused. |
| Shop, Google feed and product pages | A saved barcode appears as `g:gtin` and in the product data for Google; a saved model number as `g:mpn`. Nothing is sent for a product without them. **A product with more than one colour or size is sent without them in the feed** (the product page still carries them), because the feed has one item per variant and one barcode must not sit on all of them. |
| Admin, barcode and model checks | An all-zero barcode, and model numbers such as `N/A`, `None`, `Default`, `Unknown`, `TBD` or only zeros, are refused. |
| Shop, Google feed titles of watches | "Default", "One Size", "As shown", "As pictured", "Standard", "Free", "Not specified" and "M" are no longer added to a watch title. Other products are unchanged. |
| Shop, watch names | 92 more watches get a clean Google title (135 in all). Each is guarded by the product's name, brand, description and colours: if the shop edits one of those the old title is used again. Page titles of those watches change too. |
| Integrity manifest | 8 rows updated. |
| Orders, payments, customers, prices, credentials, backup setup | Not touched. A fresh backup is taken first. |

## Before you start
0. **The deploy takes its own backup and stops if it fails.** It needs the 4 TB drive mounted and your Windows PC (192.168.1.3) on and awake.
1. `ssh vibe4you-prod "mountpoint /mnt/vibe4you-external-backup; systemctl show vibe4you-backup.service -p ActiveState --value"` prints `... is a mountpoint` and `inactive`.
2. Quiet time, nothing else being deployed. Close admin tabs that have unsaved typing.

## Deploy (about 20 to 30 minutes, mostly the fresh backup)
**A. On your PC** (PowerShell):
```
cd C:\movieXsuggestion\MyProject\StyleDash\.worktrees\watch-visibility-20261222\release\watch-visibility-20261222\package\dist
ssh vibe4you-prod "mkdir -p ~/watchids"
scp WATCHIDS_PAYLOAD_20261222.zip WATCHIDS_DEPLOY.sh WATCHIDS_PREFLIGHT_READONLY.sh vibe4you-prod:watchids/
```
**B. On the server, in a root shell.** Run one line at a time:
```
ssh -t vibe4you-prod
sudo -i
tmux
mkdir -m 0700 /root/watchids            # "File exists": stop. Move the old folder away (mv /root/watchids /root/watchids.old) and run this line again
cd /root/watchids
cp /home/vibeadmin/watchids/WATCHIDS_PAYLOAD_20261222.zip /home/vibeadmin/watchids/WATCHIDS_DEPLOY.sh /home/vibeadmin/watchids/WATCHIDS_PREFLIGHT_READONLY.sh /root/watchids/
ls -A                                   # exactly those three names and nothing else, otherwise stop
sha256sum WATCHIDS_PAYLOAD_20261222.zip WATCHIDS_DEPLOY.sh WATCHIDS_PREFLIGHT_READONLY.sh
#   compare all three with the Files table ON YOUR PC; any difference: stop
chmod 0700 WATCHIDS_DEPLOY.sh WATCHIDS_PREFLIGHT_READONLY.sh
./WATCHIDS_PREFLIGHT_READONLY.sh /root/watchids/WATCHIDS_PAYLOAD_20261222.zip     # last line: PREFLIGHT_RESULT pass=N fail=0 skip=0
```
The preflight only reads. **Any `FAIL`: stop and keep the output.** If the connection drops: `ssh -t vibe4you-prod`, `sudo -i`, `tmux attach`.

**C. Deploy** (same root shell). You type the phrase yourself; do not press Ctrl+C:
```
./WATCHIDS_DEPLOY.sh --deploy /root/watchids/WATCHIDS_PAYLOAD_20261222.zip
#   prompt:  Type RELEASE APPROVED 7aeae3f4a92a4cd1f0d80cde4b155f5beaaf938295aa751de20e101e86148289 to continue:
```
After the fresh backup it tries the new code on a copy of that backup and prints two lines `WATCHIDS_MIGRATION_CHECK=OK role=server ...` and `role=admin ...` with product counts. Nothing live has been stopped or changed at that point.

Success line: `WATCHIDS_DEPLOYMENT=PASS ... rollback_snapshot=... records_lost=no ...`. **Write down `rollback_snapshot=`.** A few `curl: (7)` lines during the restart are normal.

Any other ending: stop and keep the output.
- `WATCHIDS_AUTO_ROLLBACK=PASS`: the code was put back. The two empty columns (and any barcode you saved) stay in the database; that is expected, and the deploy can be run again once the cause is understood.
- If a run was killed hard (`kill -9`) the folder `/run/v4y-watchids.lock` can be left behind and the next run stops with "another run of this release holds /run/v4y-watchids.lock" (a reboot clears it, because `/run` is temporary). Check that no `WATCHIDS_DEPLOY.sh` process is running (`pgrep -fa WATCHIDS_DEPLOY`; `cat /run/v4y-watchids.lock/pid` shows the old process number), then `rm -r /run/v4y-watchids.lock`. If the earlier run died half-way, follow the paragraph under "If something is wrong" before starting again.
- A known false alarm: the data guard can report a lost `customer_auth_identities` record when a customer signed in or out during the deploy.

**D. Check** (same root shell):
```
systemctl is-active vibe4you-production-admin vibe4you-production-public vibe4you-cloudflared     # active x3
cd /opt/vibe4you-production && sha256sum --quiet -c .migration/artifact-files-remediated.sha256      # no output = all files verify
```

## Browser check (admin)
Close old admin tabs, open a new one and sign in.
1. Shop products: every card has a **Barcode / model** button.
2. On ONE product whose box you hold, type the barcode and model, save. The card shows "Model ... | Barcode ...".
3. Try a barcode with one digit changed: it must be refused.
4. Open the product page (view source, search for `gtin`) and the feed `https://vibe4you.in/google-merchant-feed.xml` (search for `g:gtin`): the value appears for that product only.
5. Clear both values on a test product: they disappear everywhere.
6. Do not fill barcodes or model numbers from the list in the reports until you have checked each against the box.
7. Fill a barcode only on a product with ONE colour and size. On a product with several, the feed carries none (see "What changes"); a per-variant barcode needs a later change.

## If something is wrong
```
cd /root/watchids && ./WATCHIDS_DEPLOY.sh --rollback <rollback_snapshot path from step C>
#   prompt: Type ROLLBACK WATCHIDS RELEASE to continue:
```
It refuses, changing nothing, if a later release has been deployed. Success line: `WATCHIDS_ROLLBACK=PASS ...`. Barcodes and model numbers you saved stay in the database and are used again if the release is redeployed: the deploy accepts a database that already has the two columns and saved values, and checks on the copy of the backup that starting the new code leaves every saved value as it was.

**If the connection or power drops in the middle of a deploy** and a page does not load, run nothing else: `--rollback` refuses a half-finished install. Keep the output and the newest folder in `/var/backups/vibe4you-production/release-snapshots/`.

## Files
| File | SHA-256 |
|---|---|
| WATCHIDS_PAYLOAD_20261222.zip | `7aeae3f4a92a4cd1f0d80cde4b155f5beaaf938295aa751de20e101e86148289` |
| WATCHIDS_DEPLOY.sh | `807cf2c51828daa08f0cf8cff94295e0cf04e9054abd48ccb2748e197f7c4b05` |
| WATCHIDS_PREFLIGHT_READONLY.sh | `a7f826dee1a6f618c5d72eac4de6e7184affd829781020543b86c4202e967b10` |

How it was made: the scripts are the 21 December admin release scripts with exact-match edits (public restart, the database column step tried on a backup copy, new post-checks), see `derive_templates.py`. Source commit `638e9f6`.
