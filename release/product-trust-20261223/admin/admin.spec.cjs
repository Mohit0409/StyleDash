// Admin browser check for the Authorised Dealer tab.  node admin.spec.cjs   (starts dealer_rig.py itself, test data only)
"use strict";
const { spawn } = require("child_process");
const path = require("path");
const crypto = require("crypto");
const { chromium } = require("C:/movieXsuggestion/MyProject/StyleDash/node_modules/playwright-core");
let failures = 0, total = 0;
const check = (ok, label, detail) => { total += 1; if (!ok) failures += 1; console.log(`${ok ? "PASS" : "FAIL"}  ${label}${ok || detail === undefined ? "" : "  -> " + JSON.stringify(detail).slice(0, 300)}`); };
function totp(secret) {
  const A = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"; let bits = ""; for (const c of secret) bits += A.indexOf(c).toString(2).padStart(5, "0");
  const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8); counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000)));
  const h = crypto.createHmac("sha1", key).update(counter).digest(); const o = h[19] & 15;
  return String(((h.readUInt32BE(o) & 0x7fffffff) % 1000000)).padStart(6, "0");
}
(async () => {
  const py = spawn("C:/movieXsuggestion/MyProject/StyleDash/.venv/Scripts/python.exe", ["-I", "-B", path.join(__dirname, "dealer_rig.py")], { stdio: ["pipe", "pipe", "inherit"], cwd: path.resolve(__dirname, "../../..") });
  const ready = await new Promise((resolve, reject) => { let buf = ""; py.stdout.on("data", (d) => { buf += d; const m = buf.match(/READY (\{.*\})/); if (m) resolve(JSON.parse(m[1])); }); py.on("exit", () => reject(new Error("rig stopped"))); });
  const browser = await chromium.launch(); const page = await browser.newPage({ viewport: { width: 1200, height: 900 } });
  const errors = []; page.on("pageerror", (e) => errors.push(e.message));
  try {
    const base = "http://127.0.0.1:8081";
    await page.goto(base + "/", { waitUntil: "load" });
    const login = await page.request.post(base + "/api/admin/login", { data: { username: "local-owner", password: "long administrator password 123" }, headers: { Origin: base } });
    const second = await page.request.post(base + "/api/admin/totp", { data: { code: totp(ready.totpSecret) }, headers: { Origin: base } });
    check(login.ok() && second.ok(), "sign in (password and code)");
    await page.goto(base + "/", { waitUntil: "load" });
    try { await page.waitForSelector('[data-tab="dealers"]', { state: "visible", timeout: 10000 }); } catch (e) { console.log("PAGE:", (await page.innerText("body")).slice(0, 400)); throw e; }
    await page.click('[data-tab="dealers"]');
    await page.waitForSelector("#content article.card", { timeout: 8000 });
    const body = await page.innerText("#content");
    check(/Casio/.test(body) && /Time Shop/.test(body) && /OFF/.test(body) && !/ON: shown/.test(body), "tab lists shop + brand rows, all OFF by default");
    check(/same as the shop name/.test(body), "a brand equal to the shop name is flagged");
    check(/Cover Corner: missing phone or email/.test(body) && /1 of 2 active shops are complete/.test(body), "the seller details gaps are reported", body.slice(-400));
    await page.locator("article.card", { hasText: "Casio" }).getByRole("button", { name: "Set up" }).click();
    await page.waitForSelector("#admin-dialog[open]");
    // try to turn on without proof: the server refuses and says why
    await page.selectOption('#admin-dialog select[name=enabled]', "yes"); await page.selectOption('#admin-dialog select[name=fixed]', "yes");
    await page.click("#admin-dialog-submit");
    await page.waitForTimeout(800);
    const still = await (await page.request.get(base + "/api/admin/authorised-dealers")).json();
    check(still.dealers.find((d) => d.brand === "Casio").enabled === false, "turning ON without a private proof is refused (the row stays OFF)");
    if (await page.locator("#admin-dialog[open]").count() === 0) await page.locator("article.card", { hasText: "Casio" }).getByRole("button", { name: "Set up" }).click();
    await page.waitForSelector("#admin-dialog[open]");
    await page.selectOption('#admin-dialog select[name=enabled]', "yes"); await page.selectOption('#admin-dialog select[name=fixed]', "yes");
    await page.fill('#admin-dialog textarea[name=proof]', "Dealer letter 2026-12 folder A");
    await page.click("#admin-dialog-submit");
    await page.waitForFunction(() => /ON: shown to customers/.test(document.querySelector("#content").innerText), null, { timeout: 8000 });
    check(/Private reference: Dealer letter/.test(await page.innerText("#content")), "saved: the row shows ON and the private reference (admin only)");
    const slug = await (await fetch(`http://127.0.0.1:${ready.publicPort}/api/shop-products/published`)).json();
    const casio = slug.products.find((p) => p.brand === "Casio");
    check(casio && casio.authorisedDealer === true && !JSON.stringify(slug).includes("Dealer letter"), "the public catalogue now flags it, without the proof");
    check(errors.length === 0, "no script errors in the admin page", errors);
  } finally { await browser.close(); py.stdin.end(); }
  console.log(`RESULT ${total - failures}/${total} passed`);
  process.exit(failures ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
