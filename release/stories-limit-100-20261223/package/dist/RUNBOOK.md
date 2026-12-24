# Runbook: site-wide stories up to 100, light on first load (V4Y-STORIES-20261223)

For the owner, who runs the root steps on the server. **Nothing here has been run on production.** The deploy script asks for an exact phrase that only the owner types.

**BOTH services restart** (the shop for about a minute, then the admin). Customers may see a short error during that minute. The Cloudflare tunnel follows the shop service, and the script also starts it explicitly and waits until it stays active.

## Read this first
- **Built on the live files after the 23 December WATCHIDS release** (integrity manifest `60fdd77e…`). If anything else has been released since, the preflight fails: stop and have the package rebuilt.
- **Release order:** this release goes FIRST. The product-trust release (its "Watch our stories" button needs it) is rebuilt on top of this one afterwards.
- **No database change, no change to any story.** `product-stories.json` and the story photos and videos are not written. Before anything is stopped, the new story code is tried on a read-only COPY of the live story list and must list the same stories whole, by summary and page by page.
- **Not independently reviewed.** Tested as built: 27 server tests, browser tests on emulated Android Chrome (50/50) and an emulated iPhone (photos only, 24/24), an old-versus-new comparison (4/4) and the admin page (15/15), plus an offline rehearsal of this deploy and rollback (see `REHEARSAL.md`). A real iPhone and the installed app were NOT tested.

## What changes
| Where | Change |
|---|---|
| Shop, stories icon | Up to 100 stories (was 30). Before the icon is tapped the page downloads only a count (`/api/stories/summary`), no photo or video. A tap loads the first 15; more load as the customer nears the end; only the next story is preloaded; no video preload on a slow connection or Data Saver; one video player. Above 30 stories the progress shows one bar instead of one segment per story. |
| Shop, story videos | Cached by browsers for a year (the file names are hashes, so a changed video has a new name). Photos for video stories ("posters") are used when they exist. |
| Shop, page | Loads the new stories script `v4y-stories-universal-20261223-r2.js`. The old script file stays on the server, so a page that is already open keeps working. |
| Admin, Stories | Paged, lazy list; the limit is read from the server; 1080 px photos; button **Create missing video posters** (made in your browser). |
| Integrity manifest | 7 rows updated, 1 row added. |
| Orders, payments, customers, credentials, backup setup | Not touched. A fresh backup is taken first. |

## Before you start
0. **The deploy takes its own backup and stops if it fails.** It needs the 4 TB drive mounted and your Windows PC (192.168.1.3) on and awake.
1. `ssh vibe4you-prod "mountpoint /mnt/vibe4you-external-backup; systemctl show vibe4you-backup.service -p ActiveState --value"` prints `... is a mountpoint` and `inactive`.
2. Quiet time, nothing else being deployed. Close admin tabs that have unsaved typing.

## Dry-run checklist (nothing changes on the server)
1. Copy the three files to the server (steps A and B) and compare the three hashes with the Files table.
2. Run the preflight (end of step B). The last line must be `PREFLIGHT_RESULT pass=N fail=0`. Any `FAIL`: stop, keep the output.
3. After you type the phrase the script takes the fresh backup and prints `STORIES_CHECK=OK role=server ...` and `role=admin ...` (counts only) from a copy of the live story list. Nothing live has been stopped or changed until those two lines appear; a FAIL stops the script by itself.

## Deploy (about 20 to 30 minutes, mostly the fresh backup)
**A. On your PC** (PowerShell):
```
cd C:\movieXsuggestion\MyProject\StyleDash\.worktrees\stories-limit-100-20261223\release\stories-limit-100-20261223\package\dist
ssh vibe4you-prod "mkdir -p ~/stories"
scp STORIES_PAYLOAD_20261223.zip STORIES_DEPLOY.sh STORIES_PREFLIGHT_READONLY.sh vibe4you-prod:stories/
```
**B. On the server, in a root shell.** Run one line at a time:
```
ssh -t vibe4you-prod
sudo -i
tmux
mkdir -m 0700 /root/stories             # "File exists": stop. Move the old folder away (mv /root/stories /root/stories.old) and run this line again
cd /root/stories
cp /home/vibeadmin/stories/STORIES_PAYLOAD_20261223.zip /home/vibeadmin/stories/STORIES_DEPLOY.sh /home/vibeadmin/stories/STORIES_PREFLIGHT_READONLY.sh /root/stories/
ls -A                                   # exactly those three names and nothing else, otherwise stop
sha256sum STORIES_PAYLOAD_20261223.zip STORIES_DEPLOY.sh STORIES_PREFLIGHT_READONLY.sh
#   compare all three with the Files table ON YOUR PC; any difference: stop
chmod 0700 STORIES_DEPLOY.sh STORIES_PREFLIGHT_READONLY.sh
./STORIES_PREFLIGHT_READONLY.sh /root/stories/STORIES_PAYLOAD_20261223.zip     # last line: PREFLIGHT_RESULT pass=N fail=0 skip=0
```
The preflight only reads. **Any `FAIL`: stop and keep the output.** If the connection drops: `ssh -t vibe4you-prod`, `sudo -i`, `tmux attach`.

**C. Deploy** (same root shell). You type the phrase yourself; do not press Ctrl+C:
```
./STORIES_DEPLOY.sh --deploy /root/stories/STORIES_PAYLOAD_20261223.zip
#   prompt:  Type RELEASE APPROVED a7a0f150d8a097d2879647410c55ad777d3d433731a15d84f0a5a7f4c12f7c6d to continue:
```
Success line: `STORIES_DEPLOYMENT=PASS ... rollback_snapshot=... records_lost=no ...`. **Write down `rollback_snapshot=`.** A few `curl: (7)` lines during the restart are normal.

Any other ending: stop and keep the output.
- `STORIES_AUTO_ROLLBACK=PASS`: the code was put back; the deploy can be run again once the cause is understood.
- If a run was killed hard (`kill -9`) the folder `/run/v4y-stories.lock` can be left behind and the next run stops with "another run of this release holds /run/v4y-stories.lock" (a reboot clears it). Check that no `STORIES_DEPLOY.sh` process is running (`pgrep -fa STORIES_DEPLOY`), then `rm -r /run/v4y-stories.lock`. If the earlier run died half-way, follow "If something is wrong" before starting again.
- A known false alarm: the data guard can report a lost `customer_auth_identities` record when a customer signed in or out during the deploy.

**D. Check** (same root shell):
```
systemctl is-active vibe4you-production-admin vibe4you-production-public vibe4you-cloudflared     # active x3
cd /opt/vibe4you-production && sha256sum --quiet -c .migration/artifact-files-remediated.sha256      # no output = all files verify
```

## Browser check (after the deploy)
**Shop** (private window, then a phone; on the phone clear the site data once if the old icon still shows):
1. The round story icon shows above the WhatsApp button. Tap it: the stories open newest first, tap or swipe moves on, a video plays with sound controls as before.
2. Open the browser's network tab before tapping: before the tap only `/api/stories/summary` is fetched.
3. Reload an old open tab that still has the old script: stories still open.

**Admin** (new tab, sign in):
4. **Stories** tab loads quickly and shows the limit and counts; add one test story (photo), see it in the shop within about 30 seconds, remove it again.
5. If some video stories have no poster, press **Create missing video posters**.

## If something is wrong
```
cd /root/stories && ./STORIES_DEPLOY.sh --rollback <rollback_snapshot path from step C>
#   prompt: Type ROLLBACK STORIES RELEASE to continue:
```
It refuses, changing nothing, if a later release has been deployed. Success line: `STORIES_ROLLBACK=PASS ...`. The new script file stays on the server unused. No story, photo or video is touched by a rollback.

**If the connection or power drops in the middle of a deploy** and a page does not load, run nothing else: `--rollback` refuses a half-finished install. Keep the output and the newest folder in `/var/backups/vibe4you-production/release-snapshots/`.

## Files
| File | SHA-256 |
|---|---|
| STORIES_PAYLOAD_20261223.zip | `a7a0f150d8a097d2879647410c55ad777d3d433731a15d84f0a5a7f4c12f7c6d` |
| STORIES_DEPLOY.sh | `ec201b5aca5767c9cd1e6e6ab5787c6d21c96dfb51076d5f025f2a4fed27abc9` |
| STORIES_PREFLIGHT_READONLY.sh | `1cf9661338f8d335bf0a21ce65f6b4a2aee4b720043a687efa0d75aac99cc7a4` |

How it was made: the scripts are the 22 December WATCHIDS scripts with exact-match edits, see `derive_templates.py`. Source commit `228aecf`.
