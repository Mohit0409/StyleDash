/* Vibe4You site-wide stories - 2026-11-26.
   One round story icon above the floating WhatsApp / Instagram buttons opens every story the admin published
   (GET /api/stories, newest first). The earlier per-product story icons are hidden: stories are no longer tied to a product.
   Presentation only. No changes to product data, cart, checkout or payments. */
(function () {
  "use strict";
  if (window.__v4yUniversalStories20261126) return;
  window.__v4yUniversalStories20261126 = true;

  var STORIES_URL = "/api/stories";
  var IMAGE_SECONDS = 5;
  var FAILED_SECONDS = 1.5;
  var VIDEO_STALL_SECONDS = 20;
  var MAX_STORIES = 60;
  var REFRESH_MS = 5 * 60 * 1000;
  var ID_PATTERN = /^story_[0-9a-f]{24}$/;
  var MEDIA_PATTERN = {
    image: /^\/media\/product-images\/[0-9a-f]{32}\.(?:webp|jpg|png)$/,
    video: /^\/media\/story-media\/[0-9a-f]{32}\.(?:mp4|webm)$/
  };

  var stories = [];
  var loadedAt = 0;
  var loading = null;
  var button = null;
  var viewer = null;

  // ------------------------------------------------------------------------------------------------ styles
  var style = document.createElement("style");
  style.id = "v4y-stories-universal-20261126-style";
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

  // ------------------------------------------------------------------------------------------------ data
  function clean(list) {
    var out = [];
    if (!Array.isArray(list)) return out;
    for (var i = 0; i < list.length && out.length < MAX_STORIES; i++) {
      var item = list[i];
      if (!item || typeof item !== "object") continue;
      if (typeof item.id !== "string" || !ID_PATTERN.test(item.id)) continue;
      if (item.kind !== "image" && item.kind !== "video") continue;
      if (typeof item.url !== "string" || !MEDIA_PATTERN[item.kind].test(item.url)) continue;
      out.push({
        id: item.id,
        kind: item.kind,
        url: item.url,
        caption: typeof item.caption === "string" ? item.caption.slice(0, 120) : ""
      });
    }
    return out;
  }

  function load(force) {
    if (!force && loadedAt && Date.now() - loadedAt < REFRESH_MS) return Promise.resolve(stories);
    if (loading) return loading;
    loading = fetch(STORIES_URL, { credentials: "same-origin", cache: "no-store", headers: { Accept: "application/json" } })
      .then(function (response) { return response.ok ? response.json() : null; })
      .then(function (body) {
        if (body && body.success === true) {
          stories = clean(body.stories);
          loadedAt = Date.now();
        }
        return stories;
      })
      .catch(function () { return stories; })
      .then(function (result) { loading = null; render(); return result; });
    return loading;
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
    var count = stories.length;
    button.hidden = count === 0;
    var label = count > 0 ? "Watch Vibe4You stories (" + count + ")" : "Watch Vibe4You stories";
    button.setAttribute("aria-label", label);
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

  function openViewer() {
    if (viewer || stories.length === 0) return;
    var opener = button;
    // show what we have now; a quiet refresh in the background updates the next opening
    var list = stories.slice();
    load(true);

    var index = 0;
    var progress = 0;
    var muted = true;
    var failed = false;
    var imageReady = false;
    var timer = 0;
    var watchdog = 0;
    var generation = 0;
    var touchStartX = null;
    var closed = false;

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
    var fills = list.map(function () {
      var bar = document.createElement("span");
      bar.className = "v4y-sv-bar";
      var fill = document.createElement("span");
      bar.appendChild(fill);
      bars.appendChild(bar);
      return fill;
    });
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

    function setMuteIcon() {
      while (muteButton.firstChild) muteButton.removeChild(muteButton.firstChild);
      muteButton.appendChild(icon(muted ? ICON_MUTED : ICON_SOUND));
      muteButton.setAttribute("aria-label", muted ? "Unmute story" : "Mute story");
    }

    function paintBars() {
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
      var old = stage.querySelector("video");
      if (old) { try { old.pause(); old.removeAttribute("src"); old.load(); } catch (_) {} }
      while (stage.firstChild) stage.removeChild(stage.firstChild);
    }

    function show() {
      stopTimer();
      // every story gets its own number: a late event from a story that was already left must not touch the one on screen
      generation += 1;
      var mine = generation;
      var story = list[index];
      progress = 0;
      failed = false;
      imageReady = false;
      clearStage();
      counter.textContent = " " + (index + 1) + "/" + list.length;
      muteButton.hidden = story.kind !== "video";
      if (story.kind === "video") setMuteIcon();
      caption.hidden = !story.caption;
      caption.textContent = story.caption;
      var media;
      if (story.kind === "video") {
        media = document.createElement("video");
        media.src = story.url;
        media.autoplay = true;
        media.muted = muted;
        media.setAttribute("playsinline", "");
        media.preload = "auto";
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
        media = document.createElement("img");
        media.src = story.url;
        media.alt = story.caption || "Vibe4You story";
        media.decoding = "async";
        media.addEventListener("load", function () { if (mine !== generation) return; imageReady = true; startTimer(); });
        media.addEventListener("error", function () { if (mine === generation) showError(); });
      }
      stage.appendChild(media);
      paintBars();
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

    function next() {
      if (closed) return;
      if (index >= list.length - 1) { close(); return; }
      index += 1;
      show();
    }

    function previous() {
      if (closed) return;
      if (index > 0) { index -= 1; show(); return; }
      show(); // first story: start it over
    }

    function close() {
      if (closed) return;
      closed = true;
      stopTimer();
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
      if (start === null || end === null || Math.abs(end - start) < 60) return;
      event.preventDefault();
      if (end < start) next(); else previous();
    });
    overlay.addEventListener("click", function (event) { event.stopPropagation(); });

    viewer = overlay;
    lockPage();
    document.body.appendChild(overlay);
    document.addEventListener("keydown", onKey, true);
    show();
    closeButton.focus();
  }

  // ------------------------------------------------------------------------------------------------- start
  function start() {
    ensureButton();
    load(false);
    // the floating buttons are created by another script a moment after the page starts, and re-created if the page re-renders
    new MutationObserver(function () {
      var box = socialBox();
      if (box && (!button || button.parentNode !== box || box.firstChild !== button)) ensureButton();
    }).observe(document.body, { childList: true });
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "visible") load(false);
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
