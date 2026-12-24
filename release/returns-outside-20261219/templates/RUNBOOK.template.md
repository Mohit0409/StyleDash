# Runbook: returns rule for orders outside Neemuch (V4Y-OUTPOL-20261219)

For the owner, who runs the root steps on the server. **Nothing here has been run on production.** The deploy script asks for an exact phrase that only the owner types.

## Read this first
- Deploy only if `reviews/TESTER.md` says PASS **for the hashes in the Files table below**.
- Built on the live files after the 18 December release (integrity manifest `d7121076…`). If anything else has been released since, the preflight fails: stop and have the package rebuilt.
- Every shop page file gets a new name, so this also replaces the file that Cloudflare was answering with "not found".
- Do not open any `…v4y-outpol-r1…` address on vibe4you.in before the deploy: Cloudflare would remember "not found" for it.
- The new rule shows on the site for everyone at once, including customers who already ordered. The page's "effective date" line still says 26 September 2026.
- India's e-commerce rules do not let a seller refuse a return for goods that are defective, not as described or delivered late, with or without a video.

## What changes
| Where | Change |
|---|---|
| Returns page (`/returns`) | New "Outside Neemuch" box; the old sections are grouped under "Neemuch orders" and "All orders" (their text is unchanged) |
| Footer and product pages | The size exchange is now marked "in Neemuch" |
| Delivery Requests page | One line under the pay button: damaged, fake or wrong only, unboxing video, within 2 days |
| Server files | `server/index.html` replaced, 56 renamed page files added (old ones stay), manifest rows updated |
| Admin, server programs, database, payments, prices | No change. The admin service restarts once, to prove it starts on the new file list |

## Steps
Keep this PC (192.168.1.3) on and awake and the 4 TB drive connected: the deploy takes a backup first and stops if it fails. Allow 15 to 25 minutes.

**1. PowerShell on this PC**
```
cd C:\movieXsuggestion\MyProject\StyleDash\.worktrees\admin-orders-improvements\release\returns-outside-20261219\dist
ssh vibe4you-prod "mkdir -p ~/outpol"
scp OUTPOL_PAYLOAD_20261219.zip OUTPOL_DEPLOY.sh OUTPOL_PREFLIGHT_READONLY.sh vibe4you-prod:outpol/
```
**2. Root shell on the server**, one line at a time:
```
ssh -t vibe4you-prod
sudo -i
tmux
mkdir -m 0700 /root/outpol
cp /home/vibeadmin/outpol/OUTPOL_* /root/outpol/
cd /root/outpol
chmod 0700 *.sh
sha256sum OUTPOL_*
```
The three hashes must equal the Files table. If `mkdir` says "File exists", stop. If the connection drops: `ssh -t vibe4you-prod`, `sudo -i`, `tmux attach`.

**3. Check, changing nothing**
```
./OUTPOL_PREFLIGHT_READONLY.sh /root/outpol/OUTPOL_PAYLOAD_20261219.zip
```
The last line must show `fail=0 skip=0`.

**4. Deploy**
```
./OUTPOL_DEPLOY.sh --deploy /root/outpol/OUTPOL_PAYLOAD_20261219.zip
```
Type this yourself when asked, and do not press Ctrl+C:
```
RELEASE APPROVED @@PAYLOAD_SHA256@@
```
A couple of `curl: (7)` lines during the restart are normal. `OUTPOL_DEPLOYMENT=PASS`: done, keep the `rollback_snapshot=` path. `OUTPOL_AUTO_ROLLBACK=PASS`: everything was put back; do not run this package again. Anything else: stop and keep the output.

**5. Browser check**
1. Home page, a product and the cart work.
2. `/returns` shows the "Outside Neemuch" box with a numbered list, then "Neemuch orders" and "All orders", on your phone too.
3. The footer and a product page say the size exchange is in Neemuch.
4. Signed in as a test customer with a quoted request, Delivery Requests opens and shows the new line.

## If something is wrong
```
cd /root/outpol
./OUTPOL_DEPLOY.sh --rollback <rollback_snapshot path>
```
Type `ROLLBACK OUTPOL RELEASE` when asked. After any rollback, have the package rebuilt with new file names before deploying again.

## Files
| File | SHA-256 |
|---|---|
| OUTPOL_PAYLOAD_20261219.zip | `@@PAYLOAD_SHA256@@` |
| OUTPOL_DEPLOY.sh | `@@DEPLOY_SHA256@@` |
| OUTPOL_PREFLIGHT_READONLY.sh | `@@PREFLIGHT_SHA256@@` |
