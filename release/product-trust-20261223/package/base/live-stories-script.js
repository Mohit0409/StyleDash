/* Vibe4You site-wide stories - 2026-12-23 (r2: up to 100 stories, paged, light on first load).
   One round story icon above the floating WhatsApp / Instagram buttons opens every story the admin published, newest first.
   Before the icon is tapped this script downloads ONLY GET /api/stories/summary (a count). No story photo, video or list.
   The list comes in pages (GET /api/stories?limit=15&cursor=...) when the icon is tapped and again as the customer nears the end.
   Presentation only. No changes to product data, cart, checkout or payments. */
(function () {
  "use strict";
  if (window.__v4yUniversalStories20261223) return;
  window.__v4yUniversalStories20261223 = true;

  var SUMMARY_URL = "/api/stories/summary";
  var STORIES_URL = "/api/stories";
  var PAGE_SIZE = 15;
  var FETCH_AHEAD = 4;          // fetch the next page when this few stories are left
  var SEGMENT_LIMIT = 30;       // up to this many stories: one progress segment each (as before); more: one bar
  var IMAGE_SECONDS = 5;
  var FAILED_SECONDS = 1.5;
  var VIDEO_STALL_SECONDS = 20;
  var REFRESH_MS = 5 * 60 * 1000;
  var ID_PATTERN = /^story_[0-9a-f]{24}$/;
  var MEDIA_PATTERN = {
    image: /^\/media\/product-images\/[0-9a-f]{32}\.(?:webp|jpg|png)$/,
    video: /^\/media\/story-media\/[0-9a-f]{32}\.(?:mp4|webm)$/
  };
  var POSTER_PATTERN = /^\/media\/story-media\/[0-9a-f]{32}\.poster\.webp$/;

  var count = 0;
  var summaryAt = 0;
  var summaryLoading = null;
  var button = null;
  var viewer = null;

  // ------------------------------------------------------------------------------------------------ styles
  var style = document.createElement("style");
  style.id = "v4y-stories-universal-20261223-style";
  style.textContent = [
    // stories are no longer tied to a product: hide the earlier per-product icons and buttons
    '[data-testid="product-story-button"]{display:none!important}',
    ".v4y-stories-btn{display:flex;align-items:center;justify-content:center;width:48px;height:48px;padding:0;border:0;border-radius:9999px;color:#fff;cursor:pointer;",
    "background:linear-gradient(45deg,#f59e0b,#f43f5e 55%,#c026d3);box-shadow:0 4px 14px rgba(0,0,0,.28);transition:transform .15s ease,box-shadow .15s ease;-webkit-tap-highlight-color:transparent}",
    ".v4y-stories-btn[hidden]{display:none!important}",
    ".v4y-stories-btn:hover,.v4y-stories-btn:focus-visible{transform:scale(1.08);box-shadow:0 6px 18px rgba(0,0,0,.34)}",
    ".v4y-stories-btn:focus-visible{outline:3px solid #a3e635;outline-offset:2px}",
    ".v4y-stories-btn svg{width:24px;height:24px;fill:currentColor;display:block}",
    ".v4y-sv{position:fixed;inset:0;z-index:200;display:flex;align-items:center;justify-content:center;background:#000;font-family:inherit}",
    ".v4y-sv *{box-sizing:border-box}",
    ".v4y-sv-frame{position:relative;width:100%;height:100%;max-width:448px;background:#000;overflow:hidden}",
    "@media (min-width:640px){.v4y-sv-frame{height:92vh;border-radius:24px}}",
    ".v4y-sv-bars{position:absolute;left:0;right:0;top:0;z-index:20;display:flex;gap:4px;padding:12px;pointer-events:none}",
    ".v4y-sv-bar{flex:1;height:4px;border-radius:9999px;background:rgba(255,255,255,.3);overflow:hidden}",
    ".v4y-sv-bar>span{display:block;height:100%;width:0;background:#fff}",
    ".v4y-sv-top{position:absolute;left:0;right:0;top:20px;z-index:20;display:flex;align-items:center;justify-content:space-between;padding:8px 16px 0;pointer-events:none}",
    ".v4y-sv-title{margin:0;max-width:60%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#fff;font-size:14px;font-weight:900;text-shadow:0 1px 3px rgba(0,0,0,.6)}",
    ".v4y-sv-count{margin-left:8px;font-weight:700;opacity:.8}",
    ".v4y-sv-actions{display:flex;align-items:center;gap:8px;pointer-events:auto}",
    ".v4y-sv-btn{display:flex;align-items:center;justify-content:center;width:44px;height:44px;padding:0;border:0;border-radius:9999px;background:rgba(0,0,0,.5);color:#fff;cursor:pointer}",
    ".v4y-sv-btn[hidden]{display:none!important}",
    ".v4y-sv-btn:focus-visible{outline:3px solid #a3e635;outline-offset:2px}",
    ".v4y-sv-btn svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}",
    ".v4y-sv-stage{position:absolute;inset:0;z-index:10;display:flex;align-items:center;justify-content:center;touch-action:pan-y}",
    ".v4y-sv-stage img,.v4y-sv-stage video{width:100%;height:100%;object-fit:contain;display:block}",
    ".v4y-sv-error{margin:0;padding:0 32px;text-align:center;color:rgba(255,255,255,.8);font-size:14px;font-weight:700}",
    ".v4y-sv-caption{position:absolute;left:0;right:0;bottom:0;z-index:20;margin:0;padding:20px 20px 32px;pointer-events:none;text-align:center;color:#fff;font-size:14px;font-weight:700;",
    "word-break:break-word;background:linear-gradient(to top,rgba(0,0,0,.8),transparent)}",
    "@media (prefers-reduced-motion:reduce){.v4y-stories-btn{transition:none}}",
    "@media print{.v4y-stories-btn,.v4y-sv{display:none!important}}"
  ].join("");
  document.head.appendChild(style);

  var SVG_NS = "http://www.w3.org/2000/svg";
  function icon(pathData, extraClass) {
    var svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    if (extraClass) svg.setAttribute("class", extraClass);
    pathData.forEach(function (d) {
      var path = document.createElementNS(SVG_NS, "path");
      path.setAttribute("d", d);
      svg.appendChild(path);
    });
    return svg;
  }
  var ICON_PLAY = ["M8 5.14v13.72a1 1 0 0 0 1.53.85l10.9-6.86a1 1 0 0 0 0-1.7L9.53 4.29A1 1 0 0 0 8 5.14z"];
  var ICON_CLOSE = ["M18 6 6 18", "m6 6 12 12"];
  var ICON_MUTED = ["M11 5 6 9H2v6h4l5 4V5z", "m22 9-6 6", "m16 9 6 6"];
  var ICON_SOUND = ["M11 5 6 9H2v6h4l5 4V5z", "M15.54 8.46a5 5 0 0 1 0 7.07", "M19.07 4.93a10 10 0 0 1 0 14.14"];

  // On a slow connection or with Data Saver on, nothing is fetched ahead of time (and no video at all before it is shown).
  function saveData() {
    var connection = navigator.connection;
    return !!connection && connection.saveData === true;
  }
  function slowConnection() {
    var connection = navigator.connection;
    if (!connection) return false;
    if (connection.saveData === true) return true;
    var type = String(connection.effectiveType || "");
    return type === "slow-2g" || type === "2g" || type === "3g";
  }

  // ------------------------------------------------------------------------------------------------ data
  function clean(list) {
    var out = [];
    if (!Array.isArray(list)) return out;
    for (var i = 0; i < list.length; i++) {
      var item = list[i];
      if (!item || typeof item !== "object") continue;
      if (typeof item.id !== "string" || !ID_PATTERN.test(item.id)) continue;
      if (item.kind !== "image" && item.kind !== "video") continue;
      if (typeof item.url !== "string" || !MEDIA_PATTERN[item.kind].test(item.url)) continue;
      out.push({
        id: item.id,
        kind: item.kind,
        url: item.url,
        poster: item.kind === "video" && typeof item.poster === "string" && POSTER_PATTERN.test(item.poster) ? item.poster : "",
        caption: typeof item.caption === "string" ? item.caption.slice(0, 120) : ""
      });
    }
    return out;
  }

  // The icon needs one number. Nothing else is downloaded before the icon is tapped.
  function loadSummary(force) {
    if (!force && summaryAt && Date.now() - summaryAt < REFRESH_MS) return Promise.resolve(count);
    if (summaryLoading) return summaryLoading;
    summaryLoading = fetch(SUMMARY_URL, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (response) { return response.ok ? response.json() : null; })
      .then(function (body) {
        if (body && body.success === true && typeof body.count === "number" && body.count >= 0) {
          count = Math.floor(body.count);
          summaryAt = Date.now();
        }
        return count;
      })
      .catch(function () { return count; })
      .then(function (result) { summaryLoading = null; render(); return result; });
    return summaryLoading;
  }

  function fetchPage(cursor) {
    var url = STORIES_URL + "?limit=" + PAGE_SIZE + (cursor ? "&cursor=" + encodeURIComponent(cursor) : "");
    return fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (response) { return response.ok ? response.json() : null; })
      .then(function (body) {
        if (!body || body.success !== true) return null;
        return {
          stories: clean(body.stories),
          next: typeof body.nextCursor === "string" && body.nextCursor ? body.nextCursor : null,
          total: typeof body.total === "number" ? Math.floor(body.total) : 0
        };
      })
      .catch(function () { return null; });
  }

  // ------------------------------------------------------------------------------- the icon above WhatsApp
  function socialBox() {
    return document.querySelector("[data-v4y-social]");
  }

  function ensureButton() {
    var box = socialBox();
    if (!box) return;
    if (!button) {
      button = document.createElement("button");
      button.type = "button";
      button.className = "v4y-stories-btn";
      button.setAttribute("data-testid", "universal-story-button");
      button.hidden = true;
      button.appendChild(icon(ICON_PLAY));
      button.addEventListener("click", openViewer);
    }
    // first child = visually above the WhatsApp and Instagram buttons (the box is a column)
    if (button.parentNode !== box || box.firstChild !== button) box.insertBefore(button, box.firstChild);
    render();
  }

  function render() {
    if (!button) return;
    button.hidden = count === 0;
    button.setAttribute("aria-label", count > 0 ? "Watch Vibe4You stories (" + count + ")" : "Watch Vibe4You stories");
    button.title = "Watch our stories";
  }

  // --------------------------------------------------------------------------------------------- the viewer
  var activeLocks = 0;
  var savedOverflow = "";
  function lockPage() {
    if (activeLocks === 0) {
      savedOverflow = document.body.style.overflow;
      document.body.style.overflow = "hidden";
      var root = document.getElementById("root");
      if (root) root.inert = true;
      var box = socialBox();
      if (box) box.inert = true;
    }
    activeLocks += 1;
  }
  function unlockPage() {
    activeLocks = Math.max(0, activeLocks - 1);
    if (activeLocks === 0) {
      document.body.style.overflow = savedOverflow;
      var root = document.getElementById("root");
      if (root) root.inert = false;
      var box = socialBox();
      if (box) box.inert = false;
    }
  }

  // Give a video element back to the browser: stop the download, drop the decoder.
  function releaseVideo(element) {
    if (!element) return;
    try { element.pause(); element.removeAttribute("src"); element.removeAttribute("poster"); element.load(); } catch (_) {}
  }

  function openViewer() {
    if (viewer || count === 0) return;
    var opener = button;
    loadSummary(true); // a quiet refresh of the count for next time

    var list = [];
    var seen = {};
    var nextCursor = null;
    var total = 0;
    var loadingPage = false;
    var waitingForPage = false;
    var firstPageFailed = false;
    var index = 0;
    var progress = 0;
    var muted = true;
    var failed = false;
    var timer = 0;
    var watchdog = 0;
    var generation = 0;
    var touchStartX = null;
    var closed = false;
    var fills = [];
    var segmented = true;
    var prepared = null; // the NEXT story's element, made ahead of time (never a video on a slow connection)

    var overlay = document.createElement("div");
    overlay.className = "v4y-sv";
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.setAttribute("aria-label", "Vibe4You stories");
    overlay.setAttribute("data-testid", "universal-story-viewer");
    var frame = document.createElement("div");
    frame.className = "v4y-sv-frame";
    var bars = document.createElement("div");
    bars.className = "v4y-sv-bars";
    bars.setAttribute("aria-hidden", "true");
    var top = document.createElement("div");
    top.className = "v4y-sv-top";
    var title = document.createElement("p");
    title.className = "v4y-sv-title";
    title.appendChild(document.createTextNode("Vibe4You stories"));
    var counter = document.createElement("span");
    counter.className = "v4y-sv-count";
    title.appendChild(counter);
    var actions = document.createElement("div");
    actions.className = "v4y-sv-actions";
    var muteButton = document.createElement("button");
    muteButton.type = "button";
    muteButton.className = "v4y-sv-btn";
    muteButton.hidden = true;
    var closeButton = document.createElement("button");
    closeButton.type = "button";
    closeButton.className = "v4y-sv-btn";
    closeButton.setAttribute("aria-label", "Close stories");
    closeButton.appendChild(icon(ICON_CLOSE));
    actions.appendChild(muteButton);
    actions.appendChild(closeButton);
    top.appendChild(title);
    top.appendChild(actions);
    var stage = document.createElement("div");
    stage.className = "v4y-sv-stage";
    var caption = document.createElement("p");
    caption.className = "v4y-sv-caption";
    caption.hidden = true;
    frame.appendChild(bars);
    frame.appendChild(top);
    frame.appendChild(stage);
    frame.appendChild(caption);
    overlay.appendChild(frame);

    function buildBars(howMany) {
      while (bars.firstChild) bars.removeChild(bars.firstChild);
      fills = [];
      segmented = howMany <= SEGMENT_LIMIT;
      var segments = segmented ? howMany : 1; // many stories do not fit as separate segments: one bar, and the n/total counter
      for (var i = 0; i < segments; i++) {
        var bar = document.createElement("span");
        bar.className = "v4y-sv-bar";
        var fill = document.createElement("span");
        bar.appendChild(fill);
        bars.appendChild(bar);
        fills.push(fill);
      }
    }

    function setMuteIcon() {
      while (muteButton.firstChild) muteButton.removeChild(muteButton.firstChild);
      muteButton.appendChild(icon(muted ? ICON_MUTED : ICON_SOUND));
      muteButton.setAttribute("aria-label", muted ? "Unmute story" : "Mute story");
    }

    function paintBars() {
      if (!segmented) {
        if (fills[0]) fills[0].style.width = Math.round(progress * 100) + "%";
        return;
      }
      for (var i = 0; i < fills.length; i++) {
        fills[i].style.width = (i < index ? 100 : i === index ? Math.round(progress * 100) : 0) + "%";
      }
    }

    function stopTimer() {
      if (timer) { window.clearInterval(timer); timer = 0; }
      if (watchdog) { window.clearInterval(watchdog); watchdog = 0; }
    }

    function startTimer() {
      stopTimer();
      var started = performance.now();
      var duration = (failed ? FAILED_SECONDS : IMAGE_SECONDS) * 1000;
      timer = window.setInterval(function () {
        var elapsed = performance.now() - started;
        progress = Math.min(1, elapsed / duration);
        paintBars();
        if (elapsed >= duration) { stopTimer(); next(); }
      }, 80);
    }

    function clearStage() {
      // a removed video could otherwise keep downloading and playing sound in the background
      releaseVideo(stage.querySelector("video"));
      while (stage.firstChild) stage.removeChild(stage.firstChild);
    }

    function discardPrepared() {
      if (!prepared) return;
      if (prepared.el.tagName === "VIDEO") releaseVideo(prepared.el);
      prepared = null;
    }

    function makeMedia(story, ahead) {
      var media;
      if (story.kind === "video") {
        media = document.createElement("video");
        media.muted = muted;
        media.setAttribute("playsinline", "");
        // metadata only until it plays; ahead of time a video is allowed to buffer, but never on a slow connection (see prepareNext)
        media.preload = ahead ? "auto" : "metadata";
        if (story.poster) media.poster = story.poster;
        media.src = story.url;
      } else {
        media = document.createElement("img");
        media.alt = story.caption || "Vibe4You story";
        media.decoding = "async";
        media.src = story.url;
      }
      return media;
    }

    // Only the NEXT story is made ahead of time. Nothing at all with Data Saver; no video on a slow connection.
    function prepareNext() {
      discardPrepared();
      var story = list[index + 1];
      if (!story || closed || saveData()) return;
      if (story.kind === "video") {
        if (slowConnection()) { if (story.poster) { (new Image()).src = story.poster; } return; }
        prepared = { id: story.id, el: makeMedia(story, true) };
      } else {
        prepared = { id: story.id, el: makeMedia(story, true) };
      }
    }

    function show() {
      stopTimer();
      // every story gets its own number: a late event from a story that was already left must not touch the one on screen
      generation += 1;
      var mine = generation;
      var story = list[index];
      progress = 0;
      failed = false;
      clearStage();
      counter.textContent = " " + (index + 1) + "/" + Math.max(total, list.length);
      muteButton.hidden = story.kind !== "video";
      if (story.kind === "video") setMuteIcon();
      caption.hidden = !story.caption;
      caption.textContent = story.caption;
      var media;
      if (prepared && prepared.id === story.id) { media = prepared.el; prepared = null; } else { discardPrepared(); media = makeMedia(story, false); }
      if (story.kind === "video") {
        media.muted = muted;
        media.autoplay = true;
        media.preload = "metadata";
        media.addEventListener("timeupdate", function () {
          if (mine !== generation) return;
          if (media.duration > 0) { progress = media.currentTime / media.duration; paintBars(); }
        });
        media.addEventListener("ended", function () { if (mine === generation) next(); });
        media.addEventListener("error", function () { if (mine === generation) showError(); });
        var played = media.play();
        if (played && typeof played.catch === "function") played.catch(function () {});
        // a video that neither plays nor fails (dead connection) is given up after a while instead of freezing the viewer
        var lastTime = -1;
        var lastMove = performance.now();
        watchdog = window.setInterval(function () {
          if (mine !== generation) return;
          var now = performance.now();
          if (media.currentTime !== lastTime) { lastTime = media.currentTime; lastMove = now; return; }
          if (now - lastMove >= VIDEO_STALL_SECONDS * 1000) showError();
        }, 1000);
      } else {
        media.addEventListener("load", function () { if (mine !== generation) return; startTimer(); });
        media.addEventListener("error", function () { if (mine === generation) showError(); });
        // an image made ahead of time may already be complete: its load event has come and gone
        if (media.complete && media.naturalWidth > 0) startTimer();
      }
      stage.appendChild(media);
      paintBars();
      ensureAhead();
      prepareNext();
    }

    function showError() {
      if (closed) return;
      failed = true;
      clearStage();
      var message = document.createElement("p");
      message.className = "v4y-sv-error";
      message.textContent = "This story could not be loaded.";
      stage.appendChild(message);
      startTimer();
    }

    function showMessage(text) {
      stopTimer();
      generation += 1;
      clearStage();
      var message = document.createElement("p");
      message.className = "v4y-sv-error";
      message.textContent = text;
      stage.appendChild(message);
    }

    // Pages are added to the end of the list; a story already in the list is never added twice.
    function addPage(page) {
      for (var i = 0; i < page.stories.length; i++) {
        if (!seen[page.stories[i].id]) { seen[page.stories[i].id] = true; list.push(page.stories[i]); }
      }
      nextCursor = page.next;
    }

    function loadMore(afterLoad) {
      if (loadingPage || !nextCursor || closed) return;
      loadingPage = true;
      fetchPage(nextCursor).then(function (page) {
        loadingPage = false;
        if (closed) return;
        if (page) { addPage(page); if (!prepared && list[index + 1]) prepareNext(); }
        else if (waitingForPage) { waitingForPage = false; close(); return; } // the rest could not be fetched: end of the list
        if (afterLoad) afterLoad();
        if (waitingForPage) { waitingForPage = false; if (index < list.length - 1) { index += 1; show(); } else close(); }
      });
    }

    function ensureAhead() {
      if (nextCursor && !loadingPage && list.length - index <= FETCH_AHEAD) loadMore();
    }

    function next() {
      if (closed) return;
      if (index >= list.length - 1) {
        if (nextCursor) {
          // the next page is still on its way: wait for it, without moving on
          stopTimer();
          waitingForPage = true;
          if (!loadingPage) loadMore();
          return;
        }
        close();
        return;
      }
      index += 1;
      show();
    }

    function previous() {
      if (closed) return;
      if (waitingForPage) { waitingForPage = false; show(); return; }
      if (index > 0) { index -= 1; show(); return; }
      show(); // first story: start it over
    }

    function close() {
      if (closed) return;
      closed = true;
      stopTimer();
      releaseVideo(stage.querySelector("video"));
      discardPrepared();
      document.removeEventListener("keydown", onKey, true);
      if (overlay.parentNode) overlay.parentNode.removeChild(overlay);
      unlockPage();
      viewer = null;
      if (opener && typeof opener.focus === "function") opener.focus();
    }

    function onKey(event) {
      if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); close(); }
      else if (event.key === "ArrowRight") { event.preventDefault(); next(); }
      else if (event.key === "ArrowLeft") { event.preventDefault(); previous(); }
      else if (event.key === "Tab") {
        var controls = Array.prototype.filter.call(overlay.querySelectorAll("button"), function (control) { return !control.hidden; });
        if (controls.length === 0) return;
        var position = controls.indexOf(document.activeElement);
        if (event.shiftKey && position <= 0) { event.preventDefault(); controls[controls.length - 1].focus(); }
        else if (!event.shiftKey && (position === -1 || position === controls.length - 1)) { event.preventDefault(); controls[0].focus(); }
      }
    }

    muteButton.addEventListener("click", function () {
      muted = !muted;
      setMuteIcon();
      var video = stage.querySelector("video");
      if (video) video.muted = muted;
    });
    closeButton.addEventListener("click", close);
    // left third = previous, the rest = next; a horizontal swipe also navigates
    stage.addEventListener("click", function (event) {
      if (list.length === 0) return;
      var box = stage.getBoundingClientRect();
      if (event.clientX - box.left < box.width / 3) previous(); else next();
    });
    stage.addEventListener("touchstart", function (event) {
      touchStartX = event.touches[0] ? event.touches[0].clientX : null;
    }, { passive: true });
    stage.addEventListener("touchend", function (event) {
      var start = touchStartX;
      touchStartX = null;
      var end = event.changedTouches[0] ? event.changedTouches[0].clientX : null;
      if (start === null || end === null || Math.abs(end - start) < 60 || list.length === 0) return;
      event.preventDefault();
      if (end < start) next(); else previous();
    });
    overlay.addEventListener("click", function (event) { event.stopPropagation(); });

    viewer = overlay;
    lockPage();
    document.body.appendChild(overlay);
    document.addEventListener("keydown", onKey, true);
    buildBars(Math.min(count, SEGMENT_LIMIT + 1));
    counter.textContent = " ...";
    closeButton.focus();

    // the first page: the first story shows as soon as it arrives
    fetchPage(null).then(function (page) {
      if (closed) return;
      if (!page || page.stories.length === 0) {
        firstPageFailed = true;
        showMessage(page ? "There are no stories right now." : "Stories could not be loaded. Try again later.");
        return;
      }
      total = Math.max(page.total, page.stories.length);
      count = total;
      render();
      buildBars(total);
      addPage(page);
      show();
    });
  }

  // ------------------------------------------------------------------------------------------------- start
  function start() {
    ensureButton();
    // the count is fetched once the page has settled, so it never competes with what the customer is looking at
    var go = function () { loadSummary(false); };
    var settle = function () {
      if (typeof window.requestIdleCallback === "function") window.requestIdleCallback(go, { timeout: 2500 });
      else window.setTimeout(go, 1200);
    };
    if (document.readyState === "complete") settle(); else window.addEventListener("load", settle);
    // the floating buttons are created by another script a moment after the page starts, and re-created if the page re-renders
    new MutationObserver(function () {
      var box = socialBox();
      if (box && (!button || button.parentNode !== box || box.firstChild !== button)) ensureButton();
    }).observe(document.body, { childList: true });
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "visible") loadSummary(false);
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
