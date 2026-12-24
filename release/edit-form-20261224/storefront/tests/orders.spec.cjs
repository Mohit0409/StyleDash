// Browser check for the customer's order pages.  node orders.spec.cjs [after|control]   env: SHOT_DIR
// A tiny local server serves the patched chunks from ../out ("after") over the real site (GET only from vibe4you.in);
// the signed-in customer and the orders are made up here, so nothing real is read or written.
"use strict";
const http = require("http");
const fs = require("fs");
const path = require("path");
const https = require("https");
const { chromium } = require("C:/movieXsuggestion/MyProject/StyleDash/node_modules/playwright-core");

const MODE = process.argv[2] || "after";
const OUT = path.resolve(__dirname, "../out");
const SHOT_DIR = process.env.SHOT_DIR || path.resolve(__dirname, "../shots");
fs.mkdirSync(SHOT_DIR, { recursive: true });
let failures = 0;
function check(ok, label, detail) { if (!ok) failures += 1; console.log(`${ok ? "PASS" : "FAIL"}  ${label}${ok || detail === undefined ? "" : "  -> " + JSON.stringify(detail).slice(0, 300)}`); }

const item = (name, price) => ({ productId: "p1", variantId: "v1", productName: name, size: "S", colourName: "Black", quantity: 1, unitPrice: price, lineTotal: price, storeName: "Vibe4You", imageUrl: "" });
const order = (id, total, summary, extra = {}) => ({
  id, createdAt: "2026-12-20T08:40:00.000Z", status: "placed", paymentStatus: "paid", paymentMethod: "external_upi",
  items: [item("CASIO F-91W-1", total - 1)], subtotal: total - 1, taxes: 0, deliveryFee: 1, discount: 0, grandTotal: total,
  address: { name: "Test Customer", phone: "9876543210", street: "12 Main Road", city: "Alote", state: "Madhya Pradesh", pincode: "457114" },
  statusHistory: [{ status: "placed", timestamp: "2026-12-20T08:40:00.000Z" }], ...(summary ? { paymentSummary: summary } : {}), ...extra,
});
const ORDERS = [
  order("SD-20261220-PENDNG", 1296, { totalPaise: 129600, paidPaise: 119600, pendingPaise: 10000, toReturnPaise: 0 }),
  order("SD-20261220-RETURN", 1000, { totalPaise: 100000, paidPaise: 119600, pendingPaise: 0, toReturnPaise: 19600 }),
  order("SD-20261220-PLAINN", 1196, null),
];

function live(p) {
  return new Promise((resolve, reject) => {
    https.get("https://vibe4you.in" + p, { headers: { Accept: "*/*", "User-Agent": "Mozilla/5.0" } }, (r) => {
      const chunks = []; r.on("data", (c) => chunks.push(c)); r.on("end", () => resolve({ status: r.statusCode, type: r.headers["content-type"] || "application/octet-stream", body: Buffer.concat(chunks) }));
    }).on("error", reject);
  });
}
const json = (res, body) => { res.writeHead(200, { "Content-Type": "application/json" }); res.end(JSON.stringify(body)); };
function startServer() {
  return new Promise((resolve) => {
    const server = http.createServer(async (req, res) => {
      const url = new URL(req.url, "http://x");
      try {
        if (req.method !== "GET" && req.method !== "HEAD") { res.writeHead(403); res.end("{}"); return; }
        if (url.pathname === "/api/auth/me") return json(res, { user: { id: "u1", name: "Test Customer", email: "test@example.test", role: "customer", phone: "9876543210" }, csrfToken: "x" });
        if (url.pathname === "/api/orders") return json(res, { orders: ORDERS });
        const one = url.pathname.match(/^\/api\/orders\/([^/]+)$/);
        if (one) { const found = ORDERS.find((o) => o.id === decodeURIComponent(one[1])); if (found) return json(res, { order: found }); }
        const base = path.basename(url.pathname);
        if (MODE === "after" && url.pathname.startsWith("/assets/") && fs.existsSync(path.join(OUT, base))) {
          res.writeHead(200, { "Content-Type": "text/javascript", "Cache-Control": "no-store" }); res.end(fs.readFileSync(path.join(OUT, base))); return;
        }
        const r = await live(url.pathname + url.search);
        res.writeHead(r.status, { "Content-Type": r.type, "Cache-Control": "no-store" }); res.end(r.body);
      } catch (e) { res.writeHead(502); res.end(String(e)); }
    });
    server.listen(0, "127.0.0.1", () => resolve(server));
  });
}

(async () => {
  const server = await startServer();
  const base = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch();
  for (const vp of [{ name: "mobile", width: 390, height: 844, mobile: true }, { name: "desktop", width: 1280, height: 900, mobile: false }]) {
    const context = await browser.newContext({ viewport: { width: vp.width, height: vp.height }, isMobile: vp.mobile, hasTouch: vp.mobile, deviceScaleFactor: 1 });
    await context.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) => route.abort());
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(base + "/orders", { waitUntil: "networkidle" });
    await page.waitForSelector("article", { timeout: 20000 });
    const card = (id) => page.locator("article", { hasText: id });
    const pending = await card("PENDNG").innerText(), back = await card("RETURN").innerText(), plain = await card("PLAINN").innerText();
    if (MODE === "after") {
      check(/₹1,296/.test(pending) && /Paid so far: ₹1,196/.test(pending) && /Still to pay: ₹100/.test(pending), `${vp.name} orders: new total, paid and pending`, pending);
      check(/Paid so far: ₹1,196/.test(back) && /Will be returned to you: ₹196/.test(back), `${vp.name} orders: price went down shows the amount to be returned`, back);
      check(!/Paid so far|Still to pay|returned to you/.test(plain), `${vp.name} orders: an order that was never repriced is unchanged`, plain);
      check(!/reason|reference|UPI|cash|balancePayments|customerReturns/i.test(pending + back), `${vp.name} orders: no private words in the order cards`, pending + back);
    } else check(!/Still to pay/.test(pending), `${vp.name} control: the live page shows nothing extra`);
    await page.screenshot({ path: path.join(SHOT_DIR, `${MODE}-orders-${vp.name}.png`), fullPage: true });
    await page.goto(base + "/orders/SD-20261220-PENDNG/track", { waitUntil: "networkidle" });
    await page.waitForTimeout(800);
    const text = await page.locator("body").innerText();
    if (MODE === "after") check(/Total/.test(text) && /Paid so far/.test(text) && /Still to pay/.test(text) && /₹1,?296/.test(text), `${vp.name} track page: total, paid, pending`, text.slice(0, 200));
    await page.screenshot({ path: path.join(SHOT_DIR, `${MODE}-track-${vp.name}.png`), fullPage: true });
    check(errors.length === 0, `${vp.name}: no script errors`, errors);
    await context.close();
  }
  await browser.close(); server.close();
  console.log(failures ? `FAILURES: ${failures}` : "ALL PASS");
  process.exit(failures ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
