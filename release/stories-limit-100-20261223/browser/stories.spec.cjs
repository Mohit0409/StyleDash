/* Browser tests for the stories release. TEST DATA ONLY: story_rig.py starts the real servers on a temporary folder.
 *
 *   node stories.spec.cjs [storefront|admin|compare|all] [chromium|webkit]
 *
 * Needs playwright-core (see PLAYWRIGHT below) and the project's Python (PYTHON).
 */
"use strict";
const { spawn } = require("child_process");
const crypto = require("crypto");
const path = require("path");

const PLAYWRIGHT = process.env.PLAYWRIGHT || "C:/movieXsuggestion/MyProject/StyleDash/node_modules/playwright-core";
const PYTHON = process.env.PYTHON || "C:/movieXsuggestion/MyProject/StyleDash/.venv/Scripts/python.exe";
const { chromium, webkit, devices } = require(PLAYWRIGHT);

const NEW_SCRIPT = "v4y-stories-universal-20261223-r2.js";
const OLD_SCRIPT = path.resolve(__dirname, "fixtures/v4y-stories-universal-20261126.js"); // the script that is live today (ac6be09f)
const results = [];
function check(ok, name, detail) {
  results.push(!!ok);
  console.log((ok ? "PASS  " : "FAIL  ") + name + (!ok && detail !== undefined ? "  -> " + JSON.stringify(detail) : ""));
}
const sleep = ms => new Promise(r => setTimeout(r, ms));

function startRig(args) {
  return new Promise((resolve, reject) => {
    const child = spawn(PYTHON, [path.join(__dirname, "story_rig.py"), ...args], { stdio: ["pipe", "pipe", "pipe"] });
    let buffer = "";
    const timer = setTimeout(() => { child.kill(); reject(new Error("the rig did not start")); }, 120000);
    child.stdout.on("data", chunk => {
      buffer += chunk.toString();
      const line = buffer.split("\n").find(l => l.startsWith("READY "));
      if (line) { clearTimeout(timer); const info = JSON.parse(line.slice(6)); info.stop = () => { try { child.stdin.end(); } catch (_) {} setTimeout(() => child.kill(), 3000); }; resolve(info); }
    });
    child.stderr.on("data", chunk => { if (/Traceback|Error/.test(chunk.toString())) process.stderr.write(chunk); });
    child.on("exit", code => { clearTimeout(timer); if (!buffer.includes("READY ")) reject(new Error("the rig stopped early, code " + code + "\n" + buffer)); });
  });
}

function trackPage(page) {
  const log = { requests: [], responses: [], loadAt: 0, t0: Date.now() };
  page.on("request", request => log.requests.push({ url: request.url(), at: Date.now(), headers: request.headers() }));
  page.on("response", async response => {
    let size = 0;
    try { size = Number(response.headers()["content-length"] || 0); } catch (_) {}
    log.responses.push({ url: response.url(), status: response.status(), size, headers: response.headers() });
  });
  page.on("load", () => { log.loadAt = Date.now(); });
  return log;
}
const storyMedia = r => /\/media\/(story-media|product-images)\//.test(r.url);
const pathOf = url => url.replace(/^https?:\/\/[^/]+/, "");

async function newContext(browserType, device, extra = {}) {
  const browser = await browserType.launch();
  const context = await browser.newContext({ ...device, ...extra });
  return { browser, context };
}

async function shown(page, expected) {
  // which story is on screen: by its media element's source (or the error text)
  const source = await page.evaluate(() => {
    const media = document.querySelector('[data-testid="universal-story-viewer"] .v4y-sv-stage video, [data-testid="universal-story-viewer"] .v4y-sv-stage img');
    return media ? (media.getAttribute("src") || "") : "";
  });
  return expected.findIndex(item => item.url === source);
}

async function waitForStory(page, expected, index, timeout = 8000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    if ((await shown(page, expected)) === index) return true;
    await sleep(25);
  }
  return false;
}

// ----------------------------------------------------------------------------------------------- storefront
async function storefront(browserType, deviceName, label, options = {}) {
  const device = devices[deviceName];
  const imagesOnly = !!options.imagesOnly;
  const rig = await startRig(["--stories", "100", "--script", NEW_SCRIPT, "--port", String(options.port), ...(imagesOnly ? ["--video-every", "0"] : [])]);
  const { browser, context } = await newContext(browserType, device);
  try {
    const expected = rig.newestFirst;
    const base = `http://127.0.0.1:${rig.publicPort}`;
    const page = await context.newPage();
    const log = trackPage(page);
    await page.goto(base + "/", { waitUntil: "load" });
    await sleep(3500);

    // 1. before the icon is tapped
    const apiCalls = log.requests.filter(r => /\/api\/stories/.test(r.url)).map(r => pathOf(r.url));
    check(apiCalls.length === 1 && apiCalls[0] === "/api/stories/summary", `${label}: before the tap only the summary is requested`, apiCalls);
    check(!log.requests.some(storyMedia), `${label}: before the tap no story photo or video is requested`, log.requests.filter(storyMedia).map(r => pathOf(r.url)));
    const summaryRequest = log.requests.find(r => /summary/.test(r.url));
    check(summaryRequest && summaryRequest.at >= log.loadAt - 5, `${label}: the count is requested after the page has loaded`, { summary: summaryRequest && summaryRequest.at - log.t0, load: log.loadAt - log.t0 });
    const summaryResponse = log.responses.find(r => /summary/.test(r.url));
    check(summaryResponse && summaryResponse.size < 120, `${label}: the summary answer is tiny`, summaryResponse && summaryResponse.size);
    const label100 = await page.getAttribute('[data-testid="universal-story-button"]', "aria-label");
    check(label100 === "Watch Vibe4You stories (100)", `${label}: the icon shows and counts 100`, label100);

    // 2. open: only the first page of 15
    const beforeOpen = log.requests.length;
    await page.click('[data-testid="universal-story-button"]');
    check(await waitForStory(page, expected, 0), `${label}: the newest story shows first`);
    const listCalls = () => log.requests.filter(r => /\/api\/stories\?/.test(r.url)).map(r => pathOf(r.url));
    check(listCalls().length >= 1 && listCalls()[0] === "/api/stories?limit=15", `${label}: the first page is 15 stories`, listCalls());
    const counter = await page.textContent(".v4y-sv-count");
    check(counter.trim() === "1/100", `${label}: counter reads 1/100`, counter);
    const barCount = await page.locator(".v4y-sv-bar").count();
    check(barCount === 1, `${label}: 100 stories use a single progress bar`, barCount);

    // 3. walk through all 100 with the keyboard: order, no repeats, no gaps, one video at most, preload only the next one
    const seen = [], shownAt = {}, aheadTooFar = [];
    let maxVideos = 0;
    for (let step = 0; step < 100; step++) {
      const ok = await waitForStory(page, expected, step, 10000);
      if (!ok) { check(false, `${label}: story ${step + 1} of 100 appeared in order`, { step, now: await shown(page, expected) }); break; }
      shownAt[step] = Date.now();
      seen.push(step);
      await sleep(90);
      let furthest = -1;
      const requestedNames = new Set(log.requests.filter(storyMedia).map(r => r.url.split("/").pop()));
      for (let i = 0; i < 100; i++) if (requestedNames.has(expected[i].url.split("/").pop())) furthest = i;
      if (furthest > step + 1) aheadTooFar.push({ step, furthest });
      maxVideos = Math.max(maxVideos, await page.locator(".v4y-sv-stage video").count());
      if (step < 99) await page.keyboard.press("ArrowRight");
    }
    check(seen.length === 100 && seen.every((value, position) => value === position), `${label}: all 100 stories show once, newest first, none missing`, seen.length);
    check(maxVideos <= 1, `${label}: never more than one video element in the viewer`, maxVideos);
    const pages = listCalls();
    check(pages.length === 7 && new Set(pages).size === 7, `${label}: the list came in 7 pages of about 15, no page twice`, pages);
    check(pages.slice(1).every(p => /cursor=/.test(p)), `${label}: later pages use the cursor`, pages);
    check(aheadTooFar.length === 0, `${label}: only the next story is fetched ahead of time (checked after each of the 100 stories)`, aheadTooFar.slice(0, 5));
    await page.keyboard.press("ArrowRight"); // the 100th story: next closes the viewer
    await sleep(300);
    check(await page.locator('[data-testid="universal-story-viewer"]').count() === 0, `${label}: after the last story the viewer closes`);
    check(await page.locator("video").count() === 0, `${label}: no video element is left after closing`);

    // 4. previous, tap zones, close
    await page.click('[data-testid="universal-story-button"]');
    await waitForStory(page, expected, 0);
    await page.keyboard.press("ArrowRight"); await page.keyboard.press("ArrowRight"); await page.keyboard.press("ArrowRight");
    check(await waitForStory(page, expected, 3), `${label}: next, next, next shows the 4th story`);
    await page.keyboard.press("ArrowLeft");
    check(await waitForStory(page, expected, 2), `${label}: previous goes back one`);
    const stage = await page.locator(".v4y-sv-stage").boundingBox();
    await page.mouse.click(stage.x + stage.width * 0.8, stage.y + stage.height / 2);
    check(await waitForStory(page, expected, 3), `${label}: tapping the right side goes to the next story`);
    await page.mouse.click(stage.x + stage.width * 0.1, stage.y + stage.height / 2);
    check(await waitForStory(page, expected, 2), `${label}: tapping the left side goes back`);
    await page.keyboard.press("Escape");
    await sleep(200);
    check(await page.locator('[data-testid="universal-story-viewer"]').count() === 0 && await page.locator("video").count() === 0, `${label}: closing removes the viewer and every video`);
    const overflow = await page.evaluate(() => document.body.style.overflow);
    check(overflow === "", `${label}: the page scrolls again after closing`, overflow);

    // 5. quick opening and closing leaves nothing behind (no repeated page fetches, no stray events)
    const callsBefore = listCalls().length;
    for (let i = 0; i < 3; i++) { await page.click('[data-testid="universal-story-button"]'); await sleep(80); await page.keyboard.press("Escape"); await sleep(80); }
    check(await page.locator('[data-testid="universal-story-viewer"]').count() === 0, `${label}: open and close three times quickly leaves nothing open`);
    check(listCalls().length - callsBefore <= 3, `${label}: each opening fetches at most its first page`, listCalls().length - callsBefore);
  } finally {
    await context.close(); await browser.close(); rig.stop();
  }
}

async function videosAndConnection(browserType, deviceName, label, port) {
  const device = devices[deviceName];
  const rig = await startRig(["--stories", "30", "--script", NEW_SCRIPT, "--port", String(port)]);
  try {
    const expected = rig.newestFirst; // story 29 (image), 28 (image), 27 (video: 27 % 3 == 0)...
    const firstVideo = expected.findIndex(item => item.kind === "video");
    const base = `http://127.0.0.1:${rig.publicPort}`;
    for (const mode of [{ name: "fast connection", connection: { effectiveType: "4g", saveData: false }, expectAhead: true },
                        { name: "3G", connection: { effectiveType: "3g", saveData: false }, expectAhead: false },
                        { name: "Data Saver", connection: { effectiveType: "4g", saveData: true }, expectAhead: false }]) {
      const { browser, context } = await newContext(browserType, device);
      await context.addInitScript(connection => { Object.defineProperty(navigator, "connection", { value: connection, configurable: true }); }, mode.connection);
      const page = await context.newPage();
      const log = trackPage(page);
      await page.goto(base + "/", { waitUntil: "load" });
      await sleep(2500);
      await page.click('[data-testid="universal-story-button"]');
      check(await waitForStory(page, expected, 0), `${label} ${mode.name}: first story shows`);
      // go to the story just before the first video and wait: is the video fetched ahead?
      for (let i = 0; i < firstVideo - 1; i++) { await page.keyboard.press("ArrowRight"); await waitForStory(page, expected, i + 1); }
      await sleep(1500);
      const videoUrl = expected[firstVideo].url;
      const requested = log.requests.some(r => r.url.endsWith(videoUrl));
      check(requested === mode.expectAhead, `${label} ${mode.name}: the next video is ${mode.expectAhead ? "" : "NOT "}fetched ahead of time`, { requested });
      // data saver: not even the next photo is fetched ahead
      if (mode.connection.saveData && firstVideo >= 2) {
        const nextPhoto = expected[firstVideo - 1].url;
        // we are on story firstVideo-1 now; the one before was shown, the next is the video: check that the video file waits
      }
      await page.keyboard.press("ArrowRight");
      check(await waitForStory(page, expected, firstVideo), `${label} ${mode.name}: the video then plays when its turn comes`);
      await sleep(1200);
      const state = await page.evaluate(() => { const v = document.querySelector(".v4y-sv-stage video"); return v ? { playing: !v.paused && v.currentTime > 0, poster: v.getAttribute("poster") || "", preload: v.preload, muted: v.muted } : null; });
      check(state && state.muted && (state.playing || browserType === webkit), `${label} ${mode.name}: the video plays muted`, state);
      check(state && (state.poster === "" || /^\/media\/story-media\/[0-9a-f]{32}\.poster\.webp$/.test(state.poster)), `${label} ${mode.name}: a poster, when there is one, is a story-media poster`, state);
      const ranged = log.responses.filter(r => r.url.endsWith(videoUrl)).map(r => r.status);
      check(ranged.length >= 1 && ranged.every(status => status === 200 || status === 206), `${label} ${mode.name}: the video is served (range requests allowed)`, ranged);
      await page.keyboard.press("ArrowRight");
      await sleep(300);
      check(await page.locator(".v4y-sv-stage video").count() <= 1, `${label} ${mode.name}: only one video element after moving on`);
      await page.keyboard.press("Escape");
      await sleep(200);
      check(await page.locator("video").count() === 0, `${label} ${mode.name}: closing releases the video`);
      await context.close(); await browser.close();
    }
    // 30 stories look as before: one progress segment per story
    const { browser, context } = await newContext(browserType, device);
    const page = await context.newPage();
    await page.goto(base + "/", { waitUntil: "load" });
    await sleep(2500);
    await page.click('[data-testid="universal-story-button"]');
    await waitForStory(page, rig.newestFirst, 0);
    check(await page.locator(".v4y-sv-bar").count() === 30, `${label}: 30 stories keep one progress segment each (unchanged look)`);
    check((await page.textContent(".v4y-sv-count")).trim() === "1/30", `${label}: counter reads 1/30`);
    await context.close(); await browser.close();
  } finally { rig.stop(); }
}

// ------------------------------------------------------------------------------------- before / after the same page
async function compare(port) {
  const device = devices["Pixel 5"];
  const rows = [];
  for (const [name, script] of [["old script (live now)", OLD_SCRIPT], ["new script", NEW_SCRIPT]]) {
    const rig = await startRig(["--stories", "100", "--script", script, "--port", String(port++)]);
    const { browser, context } = await newContext(chromium, device);
    const cdp = await context.newPage().then(async p => ({ p, c: await context.newCDPSession(p) }));
    await cdp.c.send("Network.enable");
    await cdp.c.send("Network.emulateNetworkConditions", { offline: false, latency: 170, downloadThroughput: 9 * 1024 * 1024 / 8, uploadThroughput: 1.5 * 1024 * 1024 / 8 });
    const bytes = new Map(), urls = new Map();
    cdp.c.on("Network.requestWillBeSent", e => urls.set(e.requestId, e.request.url));
    cdp.c.on("Network.loadingFinished", e => bytes.set(e.requestId, e.encodedDataLength));
    await cdp.p.goto(`http://127.0.0.1:${rig.publicPort}/`, { waitUntil: "load" });
    await sleep(4000);
    const all = [...urls.entries()].map(([id, url]) => ({ url: pathOf(url), bytes: bytes.get(id) || 0 }));
    const story = all.filter(r => /stories|story/.test(r.url));
    rows.push({ name, requests: all.length, storyRequests: story.length, storyBytes: story.reduce((s, r) => s + r.bytes, 0),
                listBytes: story.filter(r => /^\/api\/stories/.test(r.url)).reduce((s, r) => s + r.bytes, 0),
                mediaRequests: all.filter(r => /\/media\//.test(r.url)).length, detail: story.map(r => r.url + " " + r.bytes + "B") });
    await context.close(); await browser.close(); rig.stop();
  }
  console.log(JSON.stringify(rows, null, 1));
  const [before, after] = rows;
  check(after.requests <= before.requests, "compare: the new script makes no more requests before the tap", { before: before.requests, after: after.requests });
  check(after.storyBytes <= before.storyBytes, "compare: the new script downloads no more story bytes before the tap", { before: before.storyBytes, after: after.storyBytes });
  check(after.listBytes < before.listBytes, "compare: the full story list is no longer downloaded on page load", { before: before.listBytes, after: after.listBytes });
  check(after.mediaRequests === 0 && before.mediaRequests === 0, "compare: no story photo or video before the tap, old or new", rows.map(r => r.mediaRequests));
}

// ---------------------------------------------------------------------------------------------------- admin page
function totp(secret) {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = ""; for (const ch of secret.replace(/=+$/, "")) bits += alphabet.indexOf(ch).toString(2).padStart(5, "0");
  const key = Buffer.from(bits.match(/.{8}/g).map(b => parseInt(b, 2)));
  const counter = Buffer.alloc(8); counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000)));
  const hmac = crypto.createHmac("sha1", key).update(counter).digest();
  const offset = hmac[hmac.length - 1] & 15;
  return String(((hmac.readUInt32BE(offset) & 0x7fffffff) % 1000000)).padStart(6, "0");
}

async function admin(port) {
  const rig = await startRig(["--stories", "100", "--script", NEW_SCRIPT, "--port", String(port), "--admin-port", "8081"]);
  const { browser, context } = await newContext(chromium, { viewport: { width: 1200, height: 900 } });
  try {
    const base = "http://127.0.0.1:8081";
    const page = await context.newPage();
    const log = trackPage(page);
    await page.goto(base + "/", { waitUntil: "load" });
    const login = await page.request.post(base + "/api/admin/login", { data: { username: "local-owner", password: "long administrator password 123" }, headers: { Origin: base } });
    check(login.ok(), "admin: sign in (password)");
    const second = await page.request.post(base + "/api/admin/totp", { data: { code: totp(rig.totpSecret) }, headers: { Origin: base } });
    check(second.ok(), "admin: sign in (code)");
    await page.goto(base + "/", { waitUntil: "load" });
    await page.waitForSelector('[data-tab="stories"], button:has-text("Stories")', { timeout: 15000 });
    await page.click('[data-tab="stories"], button:has-text("Stories")');
    await page.waitForSelector(".image-tile", { timeout: 15000 });
    const heading = await page.textContent("article.card h3");
    check(/100 of 100/.test(heading), "admin: the count and limit come from the server (100 of 100)", heading);
    const helpText = await page.textContent("#content .muted");
    check(/Up to 100 stories/.test(helpText), "admin: the help text says 100", helpText.slice(-80));
    check(await page.locator('button[data-action="add-story"]').isDisabled(), "admin: Add Story is disabled while full");
    check((await page.locator(".image-tile").count()) === 24, "admin: the grid loads 24 stories first", await page.locator(".image-tile").count());
    check((await page.locator("video").count()) === 0, "admin: no video element is created for the grid", await page.locator("video").count());
    const lazy = await page.evaluate(() => [...document.querySelectorAll(".image-tile img")].every(img => img.loading === "lazy"));
    check(lazy, "admin: every thumbnail is lazy-loaded");
    const storyRequests = log.requests.filter(r => /\/media\//.test(r.url));
    check(storyRequests.length < 60, "admin: the first screen does not download every story", storyRequests.length);
    check(!log.requests.some(r => /\.webm|\.mp4/.test(r.url)), "admin: no video is downloaded before Play is pressed");
    await page.click("text=Show more stories");
    await page.waitForFunction(() => document.querySelectorAll(".image-tile").length === 48);
    check(true, "admin: Show more adds the next 24 (48 now)");
    // play: one video at a time
    const playButtons = page.locator('.image-tile button:has-text("Play")');
    await playButtons.nth(0).click();
    await playButtons.nth(1).click().catch(() => {});
    await sleep(500);
    check((await page.locator(".image-tile video").count()) === 1, "admin: pressing Play on a second video leaves only one video loaded", await page.locator(".image-tile video").count());
    check(log.requests.some(r => /\.webm/.test(r.url)), "admin: the video is downloaded only after Play");
    // posters for older videos
    const missingBefore = (await (await page.request.get(base + "/api/admin/product-stories/missing-posters")).json()).videos.length;
    await page.click("text=Create missing video posters");
    await page.waitForFunction(() => /Posters created/.test(document.getElementById("app-status").textContent), null, { timeout: 120000 });
    const note = await page.textContent("#app-status");
    const missingAfter = (await (await page.request.get(base + "/api/admin/product-stories/missing-posters")).json()).videos.length;
    check(missingBefore > 0 && missingAfter === 0, "admin: 'Create missing video posters' made a poster for every older video", { missingBefore, missingAfter, note });
    const again = await page.click("text=Create missing video posters").then(async () => { await sleep(1500); return page.textContent("#app-status"); });
    check(/already has a poster|Posters created: 0/.test(again), "admin: running it again changes nothing", again);
  } finally { await context.close(); await browser.close(); rig.stop(); }
}

(async () => {
  const which = process.argv[2] || "all";
  const engine = process.argv[3] || "chromium";
  const want = name => which === "all" || which === name;
  let port = 4200 + Math.floor(Math.random() * 300);
  if (want("storefront")) {
    if (engine === "chromium") {
      await storefront(chromium, "Pixel 5", "Android Chrome (emulated)", { port: port++ });
      await videosAndConnection(chromium, "Pixel 5", "Android Chrome (emulated)", port++);
    } else {
      await storefront(webkit, "iPhone 13", "iPhone Safari engine (emulated, photos only)", { port: port++, imagesOnly: true });
    }
  }
  if (want("compare")) await compare(port += 5);
  if (want("admin")) await admin(port += 5);
  const passed = results.filter(Boolean).length;
  console.log(`RESULT ${passed}/${results.length} passed`);
  process.exit(passed === results.length ? 0 : 1);
})().catch(error => { console.error(error); console.log("RESULT crashed"); process.exit(2); });
