/* Vibe4You deals (V4Y-RECO-20261128). A plain add-on script, like the stories script: it only ADDS its own boxes to the
   product page, the cart and the checkout, and never moves, wraps or changes anything the shop draws itself.
   Offers are the shop's real current prices from GET /api/recommendations. "Add" uses the live cart's own addItem,
   so stock checks, signed-in cart saving and analytics behave exactly like the shop's Add to Cart button.
   If anything it relies on is missing, it draws nothing or falls back to opening the product page. */
(function () {
  "use strict";
  if (window.__v4yDeals) return;
  window.__v4yDeals = true;

  var API = "/api/recommendations";
  var KEEP_MS = 60000;
  var LOOKUP_MS = 10000;      // give up on reading the product: nothing is added after this
  var HOLD_MS = 15000;        // the longest a product lookup that never ends may hold back the order button
  var LIMITS = { product: 6, cart: 4, checkout: 3 };
  var cache = new Map();      // request address -> { at, data, loading }
  var added = new Set();      // products added from these boxes that are still in the cart
  var pending = new Set();    // products being added right now
  var adding = 0;             // product lookups that hold back the order button
  var saving = 0;             // adds the shop's cart has not finished: the order and the cart's buttons wait for them
  var freeFrom = 0;           // the free delivery amount, as last told by the server
  var holdUntil = 0;          // checkout boxes stay away right after "place order" is pressed
  var path = "";
  var timer = 0;

  // ------------------------------------------------------------------------------------------------ the live cart
  // The shop keeps its cart in a React provider. It is found by shape (items, addItem, subtotal), never changed.
  function cart() {
    try {
      var root = document.getElementById("root");
      var key = root && Object.keys(root).filter(function (name) { return name.indexOf("__reactContainer$") === 0; })[0];
      if (!key) return null;
      var host = root[key];
      var stack = [(host.stateNode && host.stateNode.current) || host];
      for (var seen = 0; stack.length && seen < 5000; seen++) {
        var fiber = stack.pop();
        var value = fiber.memoizedProps && fiber.memoizedProps.value;
        if (value && typeof value.addItem === "function" && Array.isArray(value.items) && "subtotal" in value) return value;
        if (fiber.sibling) stack.push(fiber.sibling);
        if (fiber.child) stack.push(fiber.child);
      }
    } catch (error) { /* a changed shop build: the boxes then only link to products */ }
    return null;
  }

  function cartIds(live) {
    var ids = [];
    if (live) live.items.forEach(function (item) {
      var id = item && item.productId;
      if (typeof id === "string" && /^[A-Za-z0-9_-]{1,200}$/.test(id) && ids.indexOf(id) < 0) ids.push(id);
    });
    return ids.slice(0, 30);
  }

  // ------------------------------------------------------------------------------------------------------ data
  function recommendations(address) {
    var entry = cache.get(address);
    if (entry && (entry.loading || Date.now() - entry.at < KEEP_MS)) return entry.data;
    entry = { at: Date.now(), data: entry ? entry.data : null, loading: true };
    cache.set(address, entry);
    fetch(address, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (response) { return response.ok ? response.json() : null; })
      .then(function (body) {
        entry.data = body && body.success === true && Array.isArray(body.products) ? body : null;
        var amount = entry.data && entry.data.delivery && Number(entry.data.delivery.freeFrom);
        if (amount > 0) freeFrom = amount;
      })
      .catch(function () { entry.data = null; })
      .then(function () { entry.loading = false; entry.at = Date.now(); schedule(); });
    if (cache.size > 40) cache.delete(cache.keys().next().value);
    return entry.data;
  }

  function usable(item) {
    return item && typeof item.id === "string" && typeof item.slug === "string" && /^[A-Za-z0-9_-]{1,200}$/.test(item.slug)
      && typeof item.name === "string" && typeof item.price === "number" && item.price > 0
      && typeof item.originalPrice === "number" && item.originalPrice > item.price && item.savingPercent > 0;
  }

  // --------------------------------------------------------------------------------------------------- drawing
  function node(tag, className, text) {
    var element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  }

  function rupees(value) { return "₹" + Number(value).toLocaleString("en-IN", { maximumFractionDigits: 2 }); }

  function styles() {
    if (document.getElementById("v4y-deals-style")) return;
    var style = node("style");
    style.id = "v4y-deals-style";
    style.textContent = [
      ".v4y-deals{margin:0;text-align:left}",
      ".v4y-deals h3{margin:0 0 10px;font-size:1.05rem;font-weight:900}",
      ".v4y-deals ul{list-style:none;margin:0;padding:0;display:grid;gap:10px}",
      ".v4y-deals-product ul{grid-template-columns:repeat(auto-fill,minmax(130px,1fr))}",
      ".v4y-deals li{border:1px solid #e5e5e5;border-radius:14px;padding:10px;background:#fff;color:#171717;display:flex;gap:10px;min-width:0}",
      ".v4y-deals-product li{flex-direction:column}",
      ".v4y-deals a{color:inherit;text-decoration:none}",
      ".v4y-deals img{width:64px;height:64px;object-fit:cover;border-radius:10px;background:#f5f5f5;flex:none}",
      ".v4y-deals-product img{width:100%;height:auto;aspect-ratio:1/1}",
      ".v4y-deals .v4y-info{min-width:0;flex:1;display:flex;flex-direction:column;gap:3px}",
      ".v4y-deals .v4y-name{font-size:.8rem;font-weight:700;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow-wrap:anywhere}",
      ".v4y-deals .v4y-store{font-size:.7rem;color:#737373;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
      ".v4y-deals .v4y-price{font-size:.9rem;font-weight:900}",
      ".v4y-deals s{font-weight:500;color:#737373;margin-left:6px;font-size:.75rem}",
      ".v4y-deals .v4y-save{font-size:.7rem;font-weight:900;color:#3f6212}",
      ".v4y-deals .v4y-act{min-height:44px;border:0;border-radius:10px;padding:0 14px;font-size:.78rem;font-weight:900;cursor:pointer;background:#a3e635;color:#0a0a0a;display:inline-flex;align-items:center;justify-content:center;align-self:flex-start;margin-top:auto}",
      ".v4y-deals-product .v4y-act{align-self:stretch}",
      ".v4y-deals .v4y-act[disabled]{opacity:.65;cursor:default}",
      ".v4y-deals .v4y-note{font-size:.72rem;color:#b91c1c;margin:0}",
      ".v4y-nudge,.v4y-wait{margin:0;padding:9px 14px;font-size:.78rem;font-weight:800;text-align:center;background:#ecfccb;color:#365314}",
      ".v4y-wait{background:#fef9c3;color:#713f12}",
      ".v4y-wait .v4y-reload{border:0;background:none;padding:0;color:inherit;font:inherit;text-decoration:underline;cursor:pointer;min-height:28px}",
      "section.v4y-deals-product{padding:32px 0 0;border-top:1px solid #e5e5e5}",
      "section.v4y-deals-checkout{max-width:42rem;margin:28px auto;padding:0 16px}",
      "section.v4y-deals-cart{padding-top:14px;margin-top:14px;border-top:1px solid #e5e5e5}",
      ".dark .v4y-deals li{background:#262626;border-color:#404040;color:#fafafa}",
      ".dark .v4y-deals h3{color:#fafafa}.dark .v4y-deals .v4y-save{color:#bef264}",
      ".dark section.v4y-deals-product,.dark section.v4y-deals-cart{border-color:#262626}",
      ".dark .v4y-nudge{background:#1a2e05;color:#d9f99d}.dark .v4y-wait{background:#422006;color:#fef08a}"
    ].join("");
    document.head.appendChild(style);
  }

  function open(slug, place) {
    var address = "/product/" + encodeURIComponent(slug);
    // In the cart drawer, replace the drawer's temporary history entry so Back returns to the page, not to an old cart.
    if (place === "cart") window.location.replace(address); else window.location.assign(address);
  }

  function onCheckout() { return /^\/checkout\/?$/.test(window.location.pathname); }

  function checkoutReady() {
    var button = document.querySelector('main form button[type="submit"].w-full');  // the shop's "place order" button
    return Boolean(button && !button.disabled && Date.now() >= holdUntil);
  }

  function drawerList() {
    var title = document.getElementById("cart-drawer-title");
    var drawer = title && title.closest('[role="dialog"]');
    return drawer ? drawer.querySelector(':scope > [class*="overflow-y-auto"]') : null;
  }

  // The shop's own footer below the cart list: the lines these boxes put above it are skipped.
  function drawerFooter(scroller) {
    var element = scroller.nextElementSibling;
    while (element && /(^|\s)v4y-/.test(element.className)) element = element.nextElementSibling;
    return element;
  }

  function add(item, place, button, note) {
    if (button.disabled || pending.has(item.id)) return;
    var before = cart();
    if (before && before.cartLoading) { note.textContent = "Your cart is still loading. Please try again in a moment."; return; }
    // while an order is being placed nothing may enter the cart, from any of these boxes
    if (onCheckout() && !checkoutReady()) { note.textContent = "Please wait until your order step has finished."; return; }
    pending.add(item.id);
    button.disabled = true;
    button.textContent = "Adding…";
    note.textContent = "";
    adding++;
    var holding = true;
    function stopHolding() { if (holding) { holding = false; adding--; schedule(); } }
    var holdTimer = window.setTimeout(stopHolding, HOLD_MS);
    var saveStarted = false;
    var controller = typeof AbortController === "function" ? new AbortController() : null;
    var lookupTimer = window.setTimeout(function () { if (controller) controller.abort(); }, LOOKUP_MS);

    function done(label, retry, message) {
      window.clearTimeout(lookupTimer);
      window.clearTimeout(holdTimer);
      if (saveStarted) { saveStarted = false; saving--; }
      pending.delete(item.id);
      stopHolding();
      button.textContent = label;
      button.disabled = !retry;
      note.textContent = message || "";
      schedule();
    }

    // The customer must choose, or the offer is out of date: show the product, except on the checkout page, which is
    // never left (a typed address would be lost).
    function cannot(message) {
      cache.clear();
      if (onCheckout()) { done("Add", true, message); return; }
      done("Opening…", false, message);
      open(item.slug, place);
    }

    fetch("/api/shop-products/published?slug=" + encodeURIComponent(item.slug), {
      credentials: "same-origin", headers: { Accept: "application/json" }, signal: controller ? controller.signal : undefined
    })
      .then(function (response) { return response.ok ? response.json() : null; })
      .then(function (body) {
        window.clearTimeout(lookupTimer);
        var product = body && body.success === true && body.product;
        var live = cart();
        if (!product) { done("Add", true, "Could not add it. Please try again."); return null; }
        if (!live || !Array.isArray(product.variants) || product.variants.length !== 1 || product.variants[0].id !== item.variantId) {
          cannot("Please choose it on the product page.");
          return null;
        }
        var price = Number(product.variants[0].price || product.price);
        if (price !== item.price) { cannot("The price of this item has changed."); return null; }
        if (live.cartLoading) { done("Add", true, "Your cart is still loading. Please try again in a moment."); return null; }
        if (onCheckout() && !checkoutReady()) { done("Add", true); return null; }
        saveStarted = true;
        saving++;
        return live.addItem(product, item.variantId, 1).then(function (ok) {
          if (ok) { added.add(item.id); done("Added ✓", false); }
          else done("Add", true, "Could not add it. It may have just sold out.");
        });
      })
      .catch(function () { done("Add", true, "Could not add it. Please check your connection and try again."); });
  }

  function card(item, place) {
    var row = node("li");
    row.dataset.productId = item.id;
    var href = "/product/" + encodeURIComponent(item.slug);
    // the checkout page is never left from these boxes: no links there
    function link(child, label) {
      if (place === "checkout") return child;
      var anchor = node("a");
      anchor.href = href;
      if (label) anchor.setAttribute("aria-label", label);
      anchor.addEventListener("click", function (event) {
        if (event.button || event.ctrlKey || event.metaKey || event.shiftKey) return;
        event.preventDefault();
        open(item.slug, place);
      });
      anchor.appendChild(child);
      return anchor;
    }
    if (typeof item.image === "string" && /^(https:\/\/|\/media\/)/.test(item.image)) {
      var image = node("img");
      image.src = item.image;
      image.alt = "";
      image.loading = "lazy";
      image.addEventListener("error", function () { image.style.visibility = "hidden"; });
      row.appendChild(link(image, "Open " + item.name));
    }
    var info = node("div", "v4y-info");
    info.appendChild(link(node("span", "v4y-name", item.name)));
    if (item.storeName) info.appendChild(node("span", "v4y-store", String(item.storeName)));
    var price = node("span", "v4y-price", rupees(item.price));
    price.appendChild(node("s", "", rupees(item.originalPrice)));
    info.appendChild(price);
    info.appendChild(node("span", "v4y-save", "Save " + Math.floor(item.savingPercent) + "%"));
    var note = node("p", "v4y-note");
    note.setAttribute("role", "status");
    var direct = !item.needsChoice && typeof item.variantId === "string";
    var label = !direct ? "Choose size" : pending.has(item.id) ? "Adding…" : added.has(item.id) ? "Added ✓" : "Add";
    var action = node("button", "v4y-act", label);
    action.type = "button";
    action.disabled = direct && label !== "Add";
    action.setAttribute("aria-label", (direct ? "Add " : "Choose options for ") + item.name);
    action.addEventListener("click", function () {
      if (direct) add(item, place, action, note); else open(item.slug, place);
    });
    info.appendChild(action);
    info.appendChild(note);
    row.appendChild(info);
    return row;
  }

  function remove(id) {
    var old = document.getElementById(id);
    if (old) old.remove();
  }

  // Draws (or leaves alone) one box. `where` returns [parent, nodeToInsertBefore] or null.
  function box(id, signature, where, build) {
    var spot = where();
    var existing = document.getElementById(id);
    if (!spot) { if (existing) existing.remove(); return; }
    if (existing && existing.dataset.signature === signature && existing.parentNode === spot[0]) return;
    // never replace a list while one of its adds is still running (its button and messages must stay)
    if (existing && pending.size && existing.tagName === "SECTION" && existing.parentNode === spot[0]) return;
    var fresh = build();
    fresh.id = id;
    fresh.dataset.signature = signature;
    if (existing) existing.remove();
    spot[0].insertBefore(fresh, spot[1]);
  }

  function list(id, place, title, items, where) {
    if (!items.length) { remove(id); return; }
    var signature = title + "|" + items.map(function (item) {
      return [item.id, item.price, item.originalPrice, item.variantId, added.has(item.id), pending.has(item.id)].join(":");
    }).join("|");
    box(id, signature, where, function () {
      var section = node("section", "v4y-deals v4y-deals-" + place);
      section.setAttribute("aria-label", title);
      section.appendChild(node("h3", "", title));
      var rows = node("ul");
      items.forEach(function (item) { rows.appendChild(card(item, place)); });
      section.appendChild(rows);
      return section;
    });
  }

  function offers(data, inCart, place) {
    if (!data) return [];
    return data.products.filter(function (item) {
      if (!usable(item) || (inCart.indexOf(item.id) >= 0 && !added.has(item.id) && !pending.has(item.id))) return false;
      return place !== "checkout" || (!item.needsChoice && typeof item.variantId === "string");
    }).slice(0, LIMITS[place]);
  }

  // ------------------------------------------------------------------------------------------------ the places
  function productPage(ids) {
    var match = /^\/product\/([A-Za-z0-9_-]{1,200})\/?$/.exec(window.location.pathname);
    if (!match) { remove("v4y-deals-product"); return; }
    var heading = Array.prototype.filter.call(document.querySelectorAll("main h3"), function (element) {
      return element.textContent.trim() === "You May Also Like";
    })[0];
    var similar = heading && heading.closest("section");
    if (!similar) { remove("v4y-deals-product"); return; }  // the product is still loading, or was not found
    var data = recommendations(API + "?for=" + match[1] + "&limit=10");
    var items = offers(data, ids.filter(function (id) { return !added.has(id); }).concat([match[1]]), "product")
      .filter(function (item) { return item.slug !== match[1]; });
    list("v4y-deals-product", "product", "Deals you may like", items, function () { return [similar.parentNode, similar]; });
  }

  function buyingPlace(live, ids, place) {
    var listId = "v4y-deals-" + place;
    var nudgeId = "v4y-nudge-" + place;
    var spot = null;
    var footer = null;
    if (live && !live.cartLoading && ids.length && (!onCheckout() || checkoutReady())) {
      if (place === "cart") {
        var scroller = drawerList();
        if (scroller) {
          spot = [scroller, null];
          footer = drawerFooter(scroller);
        }
      } else if (onCheckout()) {
        var main = document.querySelector("main");
        if (main) spot = [main, null];
      }
    }
    if (!spot) { remove(listId); remove(nudgeId); return; }
    var subtotal = Math.max(0, Math.floor(Number(live.subtotal) || 0));
    var data = recommendations(API + "?for=" + ids.join(",") + "&subtotal=" + subtotal + "&limit=10");
    // always worked out from the cart as it is NOW, so it can never show an amount from an older cart
    var exact = Number(live.subtotal) || 0;
    var express = live.deliveryMethod === "express";
    var message = freeFrom > 0 && exact > 0 && exact < freeFrom && !express
      ? "Add " + rupees(Math.ceil(freeFrom - exact)) + " more for free standard delivery in Neemuch" : "";
    if (message) {
      box(nudgeId, message, function () {
        if (place === "cart") return footer ? [footer.parentNode, footer] : null;
        var section = document.getElementById(listId);
        return section ? [section.parentNode, section] : [spot[0], null];
      }, function () {
        var line = node("p", "v4y-nudge", message);
        line.setAttribute("role", "status");
        return line;
      });
    } else remove(nudgeId);
    var title = message ? "Add one of these deals" : "Deals to go with your order";
    if (!data) {  // keep the list that is shown until the new answer arrives, with a heading that is still true
      var shown = document.querySelector("#" + listId + " h3");
      if (shown && shown.textContent !== title) {
        shown.textContent = title;
        shown.parentNode.setAttribute("aria-label", title);
      }
      return;
    }
    list(listId, place, title, offers(data, ids, place), function () { return spot; });
  }

  function waitingLine() {
    var scroller = drawerList();
    var footer = scroller && drawerFooter(scroller);
    if (!saving || !footer) { remove("v4y-wait"); return; }
    if (document.getElementById("v4y-wait")) return;
    var line = node("p", "v4y-wait", "Saving your cart… remove and quantity buttons work again in a moment. If this stays, ");
    line.id = "v4y-wait";
    line.setAttribute("role", "status");
    var reload = node("button", "v4y-reload", "reload the page");
    reload.type = "button";
    reload.addEventListener("click", function () { window.location.reload(); });
    line.appendChild(reload);
    footer.parentNode.insertBefore(line, footer);
  }

  function draw() {
    timer = 0;
    try {
      if (window.location.pathname !== path) {
        path = window.location.pathname;
        holdUntil = 0;
      }
      styles();
      var live = cart();
      var ids = cartIds(live);
      // an item the customer has since removed can be offered with "Add" again
      if (live && !live.cartLoading) added.forEach(function (id) { if (ids.indexOf(id) < 0 && !pending.has(id)) added.delete(id); });
      productPage(ids);
      buyingPlace(live, ids, "cart");
      buyingPlace(live, ids, "checkout");
      waitingLine();
    } catch (error) { /* offers are optional: the shop must never be affected */ }
  }

  function schedule() {
    if (!timer) timer = window.setTimeout(draw, 150);
  }

  function start() {
    // While the shop is still saving an added item, a remove or quantity change in the cart would be overwritten when
    // the save finishes. Those buttons wait until it has finished.
    window.addEventListener("click", function (event) {
      if (!saving) return;
      var scroller = drawerList();
      var button = event.target && event.target.closest ? event.target.closest("button") : null;
      if (!scroller || !button || !scroller.contains(button) || button.closest(".v4y-deals")) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      waitingLine();
    }, true);
    // pressing "place order" removes the checkout boxes. While an item is still being added the order waits: if it went
    // through before the cart had saved, the ordered items would come back into the cart.
    window.addEventListener("submit", function (event) {
      if (!onCheckout()) return;
      if (adding || saving) {
        event.preventDefault();
        event.stopImmediatePropagation();
        window.alert("One moment: your item is still being added. Please press the button again shortly. If this continues, reload the page.");
        return;
      }
      holdUntil = Date.now() + 1500;
      remove("v4y-deals-checkout");
      remove("v4y-nudge-checkout");
      remove("v4y-deals-cart");
      window.setTimeout(schedule, 1600);
    }, true);
    // characterData: a quantity change only rewrites numbers on the page
    new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["disabled"] });
    window.addEventListener("popstate", schedule);
    window.setInterval(schedule, 2000);  // cart changes that redraw nothing visible
    schedule();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
