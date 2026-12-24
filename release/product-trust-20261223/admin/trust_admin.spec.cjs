// Admin browser check for Phase 3: the "Trust info" dialog and the "Missing Trust Info" tab.  node trust_admin.spec.cjs (starts dealer_rig.py, test data only)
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
    await page.waitForSelector('[data-tab="trust-gaps"]', { state: "visible", timeout: 10000 });
    await page.click('[data-tab="trust-gaps"]');
    await page.waitForSelector("#content article.card", { timeout: 8000 });
    let body = await page.innerText("#content");
    check(/Missing trust information/.test(body) && /Casio Watch One/.test(body) && /no warranty information/.test(body) && /no box contents/.test(body), "missing-info tab lists the products and what they lack", body.slice(0, 400));
    await page.selectOption('[data-trust-filter="gap"]', "noWarranty"); await page.waitForTimeout(700);
    check(/Phone Cover One/.test(await page.innerText("#content")), "the filter by gap works");
    // open the dialog from the list
    await page.locator("article.card", { hasText: "Casio Watch One" }).getByRole("button", { name: "Add trust info" }).click();
    await page.waitForSelector("#admin-dialog[open]");
    const dialog = await page.innerText("#admin-dialog");
    check(/Warranty period/.test(dialog) && /What is in the box/.test(dialog) && /Original product confirmed/.test(dialog) && /GST bill available/.test(dialog) && /Photo labels/.test(dialog), "dialog shows the general fields and the photo labels", dialog.slice(0, 300));
    check(!/Case size/.test(dialog), "watch fields are not offered on a product that is not a watch");
    await page.fill('#admin-dialog [name=warrantyPeriod]', "1 year");
    await page.selectOption('#admin-dialog [name=warrantyType]', "brand");
    await page.fill('#admin-dialog [name=boxContents]', "Watch\nBox");
    await page.selectOption('#admin-dialog [name=originalityConfirmed]', "yes");
    if (await page.locator('#admin-dialog select[name=photoLabel0]').count()) await page.selectOption('#admin-dialog select[name=photoLabel0]', "Box");
    await page.click("#admin-dialog-submit");
    await page.waitForTimeout(1200);
    const product = (await (await fetch(`http://127.0.0.1:${ready.publicPort}/api/shop-products/published`)).json()).products.find((p) => /Casio Watch One/.test(p.name));
    check(product && product.warrantyPeriod === "1 year" && product.warrantyType === "brand" && product.boxContents === "Watch\nBox" && product.originalityConfirmed === true && !("gstBillAvailable" in product), "saved: the public product has exactly the filled fields", product && { w: product.warrantyPeriod, t: product.warrantyType, b: product.boxContents });
    check(product && product.photoLabels && Object.values(product.photoLabels).join() === "Box", "photo label saved", product && product.photoLabels);
    // from the Shop Products list
    await page.click('[data-tab="shop-products"]');
    await page.waitForSelector("#content article.card", { timeout: 8000 });
    await page.locator("article.card", { hasText: "Casio Watch One" }).getByRole("button", { name: "Trust info" }).click();
    await page.waitForSelector("#admin-dialog[open]");
    check((await page.inputValue('#admin-dialog [name=warrantyPeriod]')) === "1 year" && (await page.inputValue('#admin-dialog [name=originalityConfirmed]')) === "yes", "the Trust info button on a product card opens the saved values");
    await page.keyboard.press("Escape");
    await page.waitForTimeout(300);
    await page.click('[data-tab="trust-gaps"]'); await page.waitForSelector("#content article.card");
    await page.selectOption('[data-trust-filter="gap"]', "noWarranty"); await page.waitForTimeout(700);
    check(!/Casio Watch One/.test(await page.innerText("#content")), "after saving a warranty the product leaves the 'no warranty' list");
    check(errors.length === 0, "no script errors in the admin page", errors);
  } finally { await browser.close(); py.stdin.end(); }
  console.log(`RESULT ${total - failures}/${total} passed`);
  process.exit(failures ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
