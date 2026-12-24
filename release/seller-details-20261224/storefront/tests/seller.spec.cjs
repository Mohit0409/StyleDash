// Browser checks for V4Y-SELLER-20261224.  node seller.spec.cjs [after|control]   env: SHOT_DIR
// A tiny local server serves the patched files from ../out ("after") over the real site; everything else is read from vibe4you.in, GET only.
// Mobile 390x844 and desktop 1280x900 for a watch, a clothing item and a Deals product (a Prime Time watch).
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
const PRODUCTS = [
  { key: "watch", slug: "casio-mrw-200h-1bv-ea10cf87be27" },
  { key: "clothing", slug: "dhoti-uparna-4147eccee64b" },
  { key: "deals", slug: "casio-mdv-107d-3av-analog-watch-4600810e15b3" },
];
const VIEWPORTS = [{ name: "mobile", width: 390, height: 844, mobile: true }, { name: "desktop", width: 1280, height: 900, mobile: false }];
let failures = 0, total = 0;
function check(ok, label, detail) { total += 1; if (!ok) failures += 1; console.log(`${ok ? "PASS" : "FAIL"}  ${label}${ok || detail === undefined ? "" : "  -> " + JSON.stringify(detail).slice(0, 300)}`); }

function live(p) {
  return new Promise((resolve, reject) => {
    https.get("https://vibe4you.in" + p, { headers: { Accept: "*/*" } }, (r) => {
      const chunks = []; r.on("data", (c) => chunks.push(c)); r.on("end", () => resolve({ status: r.statusCode, type: r.headers["content-type"] || "application/octet-stream", body: Buffer.concat(chunks) }));
    }).on("error", reject);
  });
}
function startServer() {
  return new Promise((resolve) => {
    const server = http.createServer(async (req, res) => {
      const url = new URL(req.url, "http://x");
      try {
        if (req.method !== "GET" && req.method !== "HEAD") { res.writeHead(403); res.end("{}"); return; }
        const base = path.basename(url.pathname);
        if (MODE === "after") {   // the single-product and related answers as the CHANGED server sends them (made by the real server function)
          const fx = (kind, slug) => path.join(__dirname, "../fixtures", `${kind}-${slug}.json`);
          if (url.pathname === "/api/shop-products/published" && url.searchParams.get("slug") && fs.existsSync(fx("detail", url.searchParams.get("slug")))) {
            const d = JSON.parse(fs.readFileSync(fx("detail", url.searchParams.get("slug")), "utf8")); if (d.product && d.product.images && d.product.images[0]) d.product.photoLabels = { [d.product.images[0]]: "Box" }; /* the trust release photo label must survive */ res.writeHead(200, { "Content-Type": "application/json" }); res.end(JSON.stringify(d)); return; }
          if (url.pathname === "/api/shop-products/similar" && fs.existsSync(fx("similar", url.searchParams.get("slug")))) {
            res.writeHead(200, { "Content-Type": "application/json" }); res.end(fs.readFileSync(fx("similar", url.searchParams.get("slug")))); return; }
        }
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
  // the names, and the real address and phone of each tested product's shop, from the live data (the seller route is still on live)
  const list = JSON.parse((await live("/api/shop-products/published")).body.toString()).products;
  const SHOPS = [...new Set(list.map((p) => p.storeName).filter((n) => n && n !== "StyleDash"))];
  const bySlug = Object.fromEntries(list.map((p) => [p.slug, p]));
  const secrets = {};
  for (const p of PRODUCTS) {
    const r = JSON.parse((await live("/api/shop-products/seller?slug=" + p.slug)).body.toString());
    const s = r.seller || {};
    secrets[p.key] = { name: bySlug[p.slug].storeName, address: s.address || "", phone: (s.phone || "").replace(/\D/g, "").slice(-10), email: s.email || "" };
    console.log(`INFO  ${p.key}: shop "${secrets[p.key].name}", address ${secrets[p.key].address ? "known" : "n/a"}, phone ${secrets[p.key].phone ? "known" : "n/a"} (mode ${MODE})`);
  }
  const server = await startServer();
  const base = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch();
  const netLeaks = {};
  for (const vp of VIEWPORTS) {
    for (const p of PRODUCTS) {
      const sec = secrets[p.key];
      const context = await browser.newContext({ viewport: { width: vp.width, height: vp.height }, isMobile: vp.mobile, hasTouch: vp.mobile, deviceScaleFactor: 1 });
      await context.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) => route.abort());
      const page = await context.newPage();
      const errors = [], reqs = [], bodies = [];
      page.on("pageerror", (e) => errors.push(e.message));
      page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource|net::/.test(m.text())) errors.push(m.text()); });
      page.on("request", (r) => reqs.push(r.url()));
      page.on("response", async (r) => { try { const ct = r.headers()["content-type"] || ""; if (/json|html/.test(ct)) bodies.push({ url: r.url(), text: await r.text() }); } catch (_) {} });
      await page.goto(`${base}/product/${p.slug}`, { waitUntil: "load" });
      await page.waitForSelector("h1", { timeout: 20000 });
      await page.waitForTimeout(2500);
      const tag = `${p.key}/${vp.name}`;
      // scroll through the page so lazy sections (related products, deals) draw
      await page.evaluate(async () => { for (let y = 0; y < document.body.scrollHeight; y += 500) { window.scrollTo(0, y); await new Promise((r) => setTimeout(r, 120)); } window.scrollTo(0, 0); });
      await page.waitForTimeout(1500);
      const dom = await page.evaluate(() => ({
        text: document.body.innerText, html: document.documentElement.outerHTML,
        aria: [...document.querySelectorAll("[aria-label],[alt],[title]")].map((e) => [e.getAttribute("aria-label"), e.getAttribute("alt"), e.getAttribute("title")].join(" ")).join(" | "),
        ld: [...document.querySelectorAll('script[type="application/ld+json"]')].map((s) => s.textContent),
        head: document.head.outerHTML,
      }));
      const everything = dom.html + " " + dom.aria;
      const lower = everything.toLowerCase();
      // 1. link and panel
      check(!/seller details/i.test(dom.text) && !/seller details/i.test(dom.aria) && !/v4y-seller-panel/.test(dom.html), `${tag}: no "Seller details" link, panel or aria text`);
      check(!reqs.some((u) => /\/api\/shop-products\/seller/.test(u)), `${tag}: the page never asks the seller route`);
      // 2. no shop name / address / phone anywhere in the page (visible text, HTML, aria/alt/title, structured data, head)
      const allNamesFound = SHOPS.filter((n) => lower.includes(n.toLowerCase()));
      check(allNamesFound.length === 0, `${tag}: no shop name (any of ${SHOPS.length}) in page HTML, aria text, JSON-LD or head`, allNamesFound);
      check(!lower.includes(sec.name.toLowerCase()) || sec.name === "StyleDash", `${tag}: own shop "${sec.name}" absent`);
      if (sec.address) check(!lower.includes(sec.address.toLowerCase().split(",")[0].trim()), `${tag}: shop address absent`, sec.address.slice(0, 20));
      if (sec.phone) check(!dom.html.replace(/\D/g, "").includes(sec.phone), `${tag}: shop phone absent`);
      const phones = (dom.text.match(/(?<!\d)[6-9]\d{4}[\s-]?\d{5}(?!\d)/g) || []).map((x) => x.replace(/\D/g, "")).filter((x) => x !== "8085810758");
      check(phones.length === 0, `${tag}: no other 10-digit phone in the visible text`, phones);
      // 3. trust box line, badge, JSON-LD
      check(/Sold and supported by Vibe4You, Neemuch/.test(dom.text), `${tag}: trust box says "Sold and supported by Vibe4You, Neemuch"`);
      if (MODE === "after") check(await page.locator('[data-testid="photo-label"]').count() >= 1, `${tag}: the photo label (Box / Tag / Warranty card) still shows on the main photo`);
      check(!/local shop/i.test(dom.text) && !/Local Shop/.test(dom.html), `${tag}: no "Local Shop" badge (main photo, related products)`);
      const ld = dom.ld.map((t) => { try { return JSON.parse(t); } catch (_) { return null; } }).filter(Boolean);
      const nodes = ld.flatMap((d) => (d["@graph"] ? d["@graph"] : [d]));
      const prod = nodes.filter((n) => n["@type"] === "Product");
      check(prod.length >= 1 && prod.every((n) => n.offers && (Array.isArray(n.offers) ? n.offers : [n.offers]).every((o) => o.seller && o.seller.name === "Vibe4You")), `${tag}: structured data Product seller is Vibe4You`, prod.map((n) => n.offers));
      // 4. footer keeps Vibe4You's own details
      const footer = await page.evaluate(() => (document.querySelector("footer") || {}).innerText || "");
      check(/Vibe4You/i.test(footer) && /8085810758|80858 10758/.test(footer.replace(/[^\d]/g, "") + " " + footer), `${tag}: footer keeps Vibe4You name and phone`, footer.slice(0, 120));
      check(errors.length === 0, `${tag}: no page or console errors`, errors);
      // 5. Deals box (the Prime Time product)
      if (p.key === "deals") {
        const deals = await page.evaluate(() => { const e = document.querySelector(".v4y-deals"); return e ? e.innerText : null; });
        console.log(`INFO  ${tag}: deals box ${deals === null ? "NOT SHOWN" : "shown: " + deals.replace(/\s+/g, " ").slice(0, 160)}`);
        check(deals !== null, `${tag}: "Deals you may like" box is shown`);
        if (deals !== null) check(!SHOPS.some((n) => deals.toLowerCase().includes(n.toLowerCase())), `${tag}: Deals box names no shop`);
        const recoBodies = bodies.filter((b) => /\/api\/recommendations/.test(b.url));
        // the real site still runs the OLD server here; the server change is proved by the Python tests (server/tests/test_seller_details_removed.py)
        console.log(`INFO  ${tag}: /api/recommendations from the live server still carries storeName: ${recoBodies.some((b) => /storeName/.test(b.text))} (fixed in the server change, not in this browser run)`);
      }
      // 6. network responses: where does a shop name still come from?  (informational: the product API is NOT changed in this build)
      for (const b of bodies) {
        const hit = SHOPS.filter((n) => b.text.toLowerCase().includes(n.toLowerCase()));
        const endpoint = b.url.replace(base, "").split("?")[0] + (b.url.includes("slug=") ? "?slug=" : b.url.includes("vendorId=") ? "?vendorId=" : "");
        if (hit.length || /"storeName"|"storeSlug"|"vendorId"/.test(b.text)) { (netLeaks[endpoint] = netLeaks[endpoint] || new Set()).add(`${tag}`); }
      }
      const api = bodies.filter((b) => /\/api\/shop-products\/(published\?slug=|similar)/.test(b.url));
      if (MODE === "after") check(api.length >= 2 && api.every((b) => !/"storeName"|"storeSlug"|"vendorId"|"badge"/.test(b.text)), `${tag}: single-product and related responses carry no storeName/storeSlug/vendorId/badge`, api.length);
      const listCalls = reqs.filter((u) => /\/api\/shop-products\/published(\?(?!slug=).*)?$/.test(u.replace(base, "")) && !/slug=/.test(u));
      console.log(`INFO  ${tag}: product page requests of the full list or a shop list: ${listCalls.length ? listCalls.map((u) => u.replace(base, "")).join(", ") : "none"}`);
      if (MODE === "after") check(listCalls.length === 0, `${tag}: the product page does not load the full product list`, listCalls);
      if (vp.name === "desktop" && MODE === "after") {   // Add to Cart and Buy Now with the shop-free product object
        const add = page.getByRole("button", { name: /add to cart/i }).first();
        const sizes = page.locator('button[aria-pressed], [role="radio"]');
        await add.scrollIntoViewIfNeeded();
        await add.click(); await page.waitForTimeout(1200);
        if (!/added|cart/i.test(await page.evaluate(() => document.body.innerText)) ) console.log(`INFO  ${tag}: add to cart gave no visible message`);
        const stored = await page.evaluate(() => JSON.stringify(Object.fromEntries(Object.entries(localStorage))));
        const cartOk = /"sd_cart_v2":"[^"]*productId/.test(stored) || (await page.evaluate(() => document.body.innerText)).match(/Cart\s*\n?\s*[1-9]/);
        console.log(`INFO  ${tag}: cart storage ${/sd_cart_v2/.test(stored) ? "written" : "not written (needs a size?)"}`);
        await page.goto(`${base}/cart`, { waitUntil: "domcontentloaded" }); await page.waitForTimeout(2500);
        const cartText = await page.evaluate(() => document.body.innerText + " " + document.documentElement.outerHTML);
        check(!SHOPS.some((n) => cartText.toLowerCase().includes(n.toLowerCase())) && !/urban style/i.test(cartText), `${tag}: cart page names no shop and no default shop`);
        await page.goto(`${base}/checkout`, { waitUntil: "domcontentloaded" }); await page.waitForTimeout(2500);
        const coText = await page.evaluate(() => document.body.innerText + " " + document.documentElement.outerHTML);
        check(!SHOPS.some((n) => coText.toLowerCase().includes(n.toLowerCase())) && !/urban style/i.test(coText), `${tag}: checkout page names no shop and no default shop`);
        check(errors.length === 0, `${tag}: no errors on cart and checkout`, errors);
      }
      if (process.env.SHOTS !== "0") await page.screenshot({ path: path.join(SHOT_DIR, `${MODE}-${p.key}-${vp.name}.png`), fullPage: false });
      await context.close();
    }
  }
  console.log("INFO  network responses that still carry shop fields (name/vendorId/storeSlug):", Object.fromEntries(Object.entries(netLeaks).map(([k, v]) => [k, [...v].length + " page loads"])));
  await browser.close(); server.close();
  console.log(`\n${MODE}: ${total - failures}/${total} passed, ${failures} failed`);
  process.exit(failures ? 1 : 0);
})().catch((e) => { console.error("TEST CRASH", e); process.exit(2); });
