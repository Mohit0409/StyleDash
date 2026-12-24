// storefront:react
import { r as React } from "./index-MMTPd8z_-v4y-outpol-r1.js";
var react_default = React;
var { useState, useEffect, useMemo, forwardRef, createElement } = React;

// storefront:react-router-dom
import { L } from "./index-MMTPd8z_-v4y-outpol-r1.js";

// ../../node_modules/lucide-react/dist/esm/shared/src/utils.js
var toKebabCase = (string) => string.replace(/([a-z0-9])([A-Z])/g, "$1-$2").toLowerCase();
var mergeClasses = (...classes) => classes.filter((className, index, array) => {
  return Boolean(className) && array.indexOf(className) === index;
}).join(" ");

// ../../node_modules/lucide-react/dist/esm/defaultAttributes.js
var defaultAttributes = {
  xmlns: "http://www.w3.org/2000/svg",
  width: 24,
  height: 24,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 2,
  strokeLinecap: "round",
  strokeLinejoin: "round"
};

// ../../node_modules/lucide-react/dist/esm/Icon.js
var Icon = forwardRef(
  ({
    color = "currentColor",
    size = 24,
    strokeWidth = 2,
    absoluteStrokeWidth,
    className = "",
    children,
    iconNode,
    ...rest
  }, ref) => {
    return createElement(
      "svg",
      {
        ref,
        ...defaultAttributes,
        width: size,
        height: size,
        stroke: color,
        strokeWidth: absoluteStrokeWidth ? Number(strokeWidth) * 24 / Number(size) : strokeWidth,
        className: mergeClasses("lucide", className),
        ...rest
      },
      [
        ...iconNode.map(([tag, attrs]) => createElement(tag, attrs)),
        ...Array.isArray(children) ? children : [children]
      ]
    );
  }
);

// ../../node_modules/lucide-react/dist/esm/createLucideIcon.js
var createLucideIcon = (iconName, iconNode) => {
  const Component = forwardRef(
    ({ className, ...props }, ref) => createElement(Icon, {
      ref,
      iconNode,
      className: mergeClasses(`lucide-${toKebabCase(iconName)}`, className),
      ...props
    })
  );
  Component.displayName = `${iconName}`;
  return Component;
};

// ../../node_modules/lucide-react/dist/esm/icons/banknote.js
var Banknote = createLucideIcon("Banknote", [
  ["rect", { width: "20", height: "12", x: "2", y: "6", rx: "2", key: "9lu3g6" }],
  ["circle", { cx: "12", cy: "12", r: "2", key: "1c9p78" }],
  ["path", { d: "M6 12h.01M18 12h.01", key: "113zkx" }]
]);

// ../../node_modules/lucide-react/dist/esm/icons/check.js
var Check = createLucideIcon("Check", [["path", { d: "M20 6 9 17l-5-5", key: "1gmf2c" }]]);

// ../../node_modules/lucide-react/dist/esm/icons/credit-card.js
var CreditCard = createLucideIcon("CreditCard", [
  ["rect", { width: "20", height: "14", x: "2", y: "5", rx: "2", key: "ynyp8z" }],
  ["line", { x1: "2", x2: "22", y1: "10", y2: "10", key: "1b3vmo" }]
]);

// ../../node_modules/lucide-react/dist/esm/icons/landmark.js
var Landmark = createLucideIcon("Landmark", [
  ["line", { x1: "3", x2: "21", y1: "22", y2: "22", key: "j8o0r" }],
  ["line", { x1: "6", x2: "6", y1: "18", y2: "11", key: "10tf0k" }],
  ["line", { x1: "10", x2: "10", y1: "18", y2: "11", key: "54lgf6" }],
  ["line", { x1: "14", x2: "14", y1: "18", y2: "11", key: "380y" }],
  ["line", { x1: "18", x2: "18", y1: "18", y2: "11", key: "1kevvc" }],
  ["polygon", { points: "12 2 20 7 4 7", key: "jkujk7" }]
]);

// ../../node_modules/lucide-react/dist/esm/icons/lock-keyhole.js
var LockKeyhole = createLucideIcon("LockKeyhole", [
  ["circle", { cx: "12", cy: "16", r: "1", key: "1au0dj" }],
  ["rect", { x: "3", y: "10", width: "18", height: "12", rx: "2", key: "6s8ecr" }],
  ["path", { d: "M7 10V7a5 5 0 0 1 10 0v3", key: "1pqi11" }]
]);

// ../../node_modules/lucide-react/dist/esm/icons/message-circle.js
var MessageCircle = createLucideIcon("MessageCircle", [
  ["path", { d: "M7.9 20A9 9 0 1 0 4 16.1L2 22Z", key: "vv11sd" }]
]);

// ../../node_modules/lucide-react/dist/esm/icons/refresh-cw.js
var RefreshCw = createLucideIcon("RefreshCw", [
  ["path", { d: "M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8", key: "v9h5vc" }],
  ["path", { d: "M21 3v5h-5", key: "1q7to0" }],
  ["path", { d: "M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16", key: "3uifl3" }],
  ["path", { d: "M8 16H3v5", key: "1cv678" }]
]);

// ../../node_modules/lucide-react/dist/esm/icons/shield-check.js
var ShieldCheck = createLucideIcon("ShieldCheck", [
  [
    "path",
    {
      d: "M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z",
      key: "oel41y"
    }
  ],
  ["path", { d: "m9 12 2 2 4-4", key: "dzmm74" }]
]);

// ../../node_modules/lucide-react/dist/esm/icons/smartphone.js
var Smartphone = createLucideIcon("Smartphone", [
  ["rect", { width: "14", height: "20", x: "5", y: "2", rx: "2", ry: "2", key: "1yt0o3" }],
  ["path", { d: "M12 18h.01", key: "mhygvu" }]
]);

// ../../node_modules/lucide-react/dist/esm/icons/truck.js
var Truck = createLucideIcon("Truck", [
  ["path", { d: "M14 18V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v11a1 1 0 0 0 1 1h2", key: "wrbu53" }],
  ["path", { d: "M15 18H9", key: "1lyqi6" }],
  [
    "path",
    {
      d: "M19 18h2a1 1 0 0 0 1-1v-3.65a1 1 0 0 0-.22-.624l-3.48-4.35A1 1 0 0 0 17.52 8H14",
      key: "lysw3i"
    }
  ],
  ["circle", { cx: "17", cy: "18", r: "2", key: "332jqn" }],
  ["circle", { cx: "7", cy: "18", r: "2", key: "19iecd" }]
]);

// src/services/apiClient.ts
var csrfToken = "";
var ApiError = class extends Error {
  constructor(message, code = "request_failed", status = 0) {
    super(message);
    this.code = code;
    this.status = status;
    this.name = "ApiError";
  }
};
async function apiFetch(endpoint, init = {}, fetcher = fetch) {
  const headers = new Headers(init.headers);
  const method = (init.method || "GET").toUpperCase();
  if (!["GET", "HEAD", "OPTIONS"].includes(method) && csrfToken) headers.set("X-CSRF-Token", csrfToken);
  let response;
  try {
    response = await fetcher(endpoint, { ...init, headers, credentials: "include" });
  } catch {
    throw new ApiError("The Vibe4You server is unavailable.", "server_unavailable");
  }
  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new ApiError("The server returned an invalid response.", "invalid_response", response.status);
  }
  if (!response.ok) throw new ApiError(payload.error || "Request failed.", payload.code, response.status);
  return payload;
}
function apiJson(endpoint, method, body) {
  return apiFetch(endpoint, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body)
  });
}

// src/services/businessApi.ts
var orderApi = {
  async mine() {
    return (await apiFetch("/api/orders")).orders;
  },
  async one(id) {
    return (await apiFetch(`/api/orders/${encodeURIComponent(id)}`)).order;
  },
  async finalizeTryAtHome(id, itemIndex, keptVariantId) {
    return (await apiJson(
      `/api/orders/${encodeURIComponent(id)}/try-at-home`,
      "POST",
      { itemIndex, keptVariantId }
    )).order;
  },
  async requestCancellation(id) {
    return (await apiJson(
      `/api/orders/${encodeURIComponent(id)}/cancel-request`,
      "POST",
      {}
    )).order;
  },
  async requestExchange(id, itemIndex, targetVariantId) {
    return (await apiJson(
      `/api/orders/${encodeURIComponent(id)}/exchange-requests`,
      "POST",
      { itemIndex, targetVariantId }
    )).order;
  },
  async receipt(id) {
    const response = await fetch(`/api/orders/${encodeURIComponent(id)}/receipt`, { credentials: "include" });
    if (!response.ok) {
      const payload = await response.json().catch(() => ({ error: "Receipt download failed.", code: "receipt_failed" }));
      throw new ApiError(payload.error || "Receipt download failed.", payload.code || "receipt_failed", response.status);
    }
    const disposition = response.headers.get("Content-Disposition") || "";
    const match = /filename="?([^";]+)"?/i.exec(disposition);
    return { blob: await response.blob(), filename: match?.[1] || `vibe4you-receipt-${id}.pdf` };
  }
};
var publicStoreApi = {
  async active() {
    return (await apiFetch("/api/stores/active")).stores;
  }
};

// storefront:../config
import { C } from "./index-MMTPd8z_-v4y-outpol-r1.js";

// src/services/courierTracking.ts
var TRACKING_ID = /^[A-Za-z0-9][A-Za-z0-9._/-]{3,79}$/;
var NOTE_PREFIX = "Courier tracking ID:";
function latestCourierTrackingId(history) {
  for (let index = (history?.length ?? 0) - 1; index >= 0; index -= 1) {
    const entry = history[index];
    if (entry?.status !== "courier_tracking" || typeof entry.note !== "string") continue;
    const note = entry.note.trim();
    if (!note.startsWith(NOTE_PREFIX)) continue;
    const id = note.slice(NOTE_PREFIX.length).trim();
    if (TRACKING_ID.test(id)) return id;
  }
  return null;
}
function dtdcTrackingUrl(trackingId) {
  return `https://www.dtdc.com/track-your-shipment/?awb=${encodeURIComponent(trackingId)}`;
}

// src/pages/deliveryRequestDisplay.ts
var QUOTE_TIME = "We usually confirm within a few hours (10 AM\u20138 PM IST).";
var STEPS = ["Requested", "Price confirmed", "Paid", "Shipped", "Delivered"];
var confirming = "Price being confirmed\u2026";
var date = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" });
var time = new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", hour12: true, timeZone: "Asia/Kolkata" });
var currency = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 0, maximumFractionDigits: 2 });
var hasAmount = (value) => typeof value === "number" && Number.isFinite(value) && value >= 0;
var price = (value) => hasAmount(value) ? currency.format(value) : confirming;
function createdDate(value) {
  const timestamp = Date.parse(value);
  return Number.isFinite(timestamp) ? `${date.format(timestamp)}, ${time.format(timestamp)} IST` : "Request date unavailable";
}
function requestStatus(request, order) {
  const status = request.status;
  if (["cancelled", "delivered", "completed"].includes(status)) return status;
  if (order?.status === "out_for_delivery" || order?.status === "shipped") return "shipped";
  if (order && ["cancelled", "delivered", "completed"].includes(order.status) && !(order.status === "cancelled" && ["quoted", "payment_pending"].includes(status))) return order.status;
  return status || "unknown";
}
function timelineStep(status, paid) {
  switch (status) {
    case "completed":
    case "delivered":
      return 4;
    case "shipped":
    case "out_for_delivery":
      return 3;
    case "paid":
      return 2;
    case "ordered":
      return paid ? 2 : 1;
    case "payment_pending":
    case "quoted":
      return 1;
    case "requested":
      return 0;
    default:
      return -1;
  }
}
var labels = {
  requested: "Checking availability",
  quoted: "Price confirmed",
  payment_pending: "Payment pending",
  paid: "Paid",
  ordered: "COD order placed",
  shipped: "Shipped",
  out_for_delivery: "Out for delivery",
  delivered: "Delivered",
  completed: "Completed",
  cancelled: "Cancelled",
  rejected: "Delivery unavailable"
};
var statusLabel = (status) => labels[status] || "Status being confirmed";
function groupRequests(requests, orders) {
  const active = [];
  const past = [];
  const newest = (item) => {
    const value = Date.parse(item.createdAt);
    return Number.isFinite(value) ? value : -Infinity;
  };
  for (const request of requests) {
    const status = requestStatus(request, orders.get(request.orderId || ""));
    (["cancelled", "delivered", "completed"].includes(status) ? past : active).push(request);
  }
  const byDate = (a, b) => newest(b) - newest(a);
  return { active: active.sort(byDate), past: past.sort(byDate) };
}
var productTitle = (name) => name?.trim().replace(/\bcasio\b/gi, "Casio") || "Requested product";
var reference = (id) => id ? "#" + id.slice(-6).toUpperCase() : "Reference unavailable";
function supportUrl(id, name) {
  const message = `Hi Vibe4You, could you help me with ${name}? Request ${reference(id)} (full ID: ${id || "unavailable"}).`;
  return "https://wa.me/918085810758?" + new URLSearchParams({ text: message });
}
function shipment(order) {
  const id = latestCourierTrackingId(order?.statusHistory);
  if (!id || !order) return null;
  const carrier = order.courierName?.trim();
  const link = carrier?.toLowerCase() === "dtdc" ? dtdcTrackingUrl(id) : carrier?.toLowerCase() === "india post" ? "https://www.indiapost.gov.in/" : `/orders/${encodeURIComponent(order.id)}/track`;
  return { id, carrier: carrier || "Courier tracking", link };
}

// src/pages/DeliveryRequestList.tsx
function Timeline({ step, unpaidCod }) {
  return /* @__PURE__ */ react_default.createElement("ol", { className: "dr-steps", "aria-label": "Delivery progress" }, STEPS.map((label, index) => {
    const skipped = index === 2 && unpaidCod;
    const current = index === step && !skipped;
    const done = index < step && !skipped;
    return /* @__PURE__ */ react_default.createElement("li", { key: label, "aria-current": current ? "step" : void 0, "data-state": current ? "current" : done ? "done" : "pending" }, /* @__PURE__ */ react_default.createElement("span", { className: "dr-marker", "aria-hidden": "true" }, done ? /* @__PURE__ */ react_default.createElement(Check, { size: 12 }) : index + 1), /* @__PURE__ */ react_default.createElement("span", null, label, index === 0 && step === 0 && /* @__PURE__ */ react_default.createElement("small", null, QUOTE_TIME), skipped && /* @__PURE__ */ react_default.createElement("small", null, "Due on delivery")));
  }));
}
function PaymentChoices({ request, gateway, busyId, onPay, onCod }) {
  const quote = request.quote;
  const cod = request.status === "quoted" && Number.isInteger(quote.codDeliveryFee) && hasAmount(quote.codGrandTotal);
  const busy = busyId !== "";
  return /* @__PURE__ */ react_default.createElement("div", { className: "dr-payment" }, /* @__PURE__ */ react_default.createElement("p", { className: "dr-trust" }, /* @__PURE__ */ react_default.createElement(LockKeyhole, { size: 16 }), gateway === "cashfree" ? "Secure payment via Cashfree" : "Secure online payment"), gateway === "cashfree" && /* @__PURE__ */ react_default.createElement("div", { className: "dr-methods" }, /* @__PURE__ */ react_default.createElement("span", null, /* @__PURE__ */ react_default.createElement(Smartphone, null), " UPI"), /* @__PURE__ */ react_default.createElement("span", null, /* @__PURE__ */ react_default.createElement(CreditCard, null), " Card"), /* @__PURE__ */ react_default.createElement("span", null, /* @__PURE__ */ react_default.createElement(Landmark, null), " Netbanking")), /* @__PURE__ */ react_default.createElement("div", { className: "dr-actions" }, gateway === "loading" ? /* @__PURE__ */ react_default.createElement("button", { disabled: true }, "Loading payment options\u2026") : /* @__PURE__ */ react_default.createElement("button", { className: "dr-primary", disabled: busy, onClick: () => onPay(request, gateway === "cashfree" ? "cashfree" : "upi") }, "Pay ", price(quote.grandTotal), " ", gateway === "cashfree" ? "online" : "with UPI"), gateway === "razorpay" && /* @__PURE__ */ react_default.createElement("button", { disabled: busy, onClick: () => onPay(request, "card") }, "Pay by card")), /* @__PURE__ */ react_default.createElement("p", null, "If money is deducted but the order doesn't confirm, contact us and we'll check it and refund you."), /* @__PURE__ */ react_default.createElement("p", null, "Outside Neemuch: returns only if the item is damaged, fake or wrong, with an unboxing video, sent to us within 2 days of delivery."), /* @__PURE__ */ react_default.createElement("p", null, "For approved returns and cancellations, we start refunds within ", C.LEGAL.REFUND_TIMELINE_DAYS, " calendar days. Your bank may take longer. ", /* @__PURE__ */ react_default.createElement(L, { to: "/returns" }, "Returns and cancellation policy")), /* @__PURE__ */ react_default.createElement("p", null, "Closed checkout before paying? You can tap Pay again. If money was deducted, check your order before retrying."), cod && /* @__PURE__ */ react_default.createElement("div", { className: "dr-cod" }, /* @__PURE__ */ react_default.createElement("p", { className: "dr-trust" }, /* @__PURE__ */ react_default.createElement(Banknote, { size: 16 }), " Cash on Delivery available"), /* @__PURE__ */ react_default.createElement("p", null, "No advance, ", quote.codEstimatedDelivery || quote.estimatedDelivery || "7\u20138 business days", ". Delivery charge ", price(quote.codDeliveryFee), "."), /* @__PURE__ */ react_default.createElement("button", { disabled: busy, onClick: () => onCod(request) }, "Pay ", price(quote.codGrandTotal), " at delivery")));
}
function RequestCard({ request, order, storeName, past, ...actions }) {
  const { Photo, onCancel, busyId } = actions;
  const status = requestStatus(request, order);
  const name = productTitle(request.productName);
  const quote = request.quote;
  const isCod = order?.paymentMethod === "cod" || request.status === "ordered";
  const paid = order?.paymentStatus === "paid" || request.status === "paid";
  const step = timelineStep(status, paid);
  const tracking = shipment(order);
  const address = request.address;
  const destination = [address?.street, address?.city, address?.state, address?.pincode].filter(Boolean).join(", ");
  const store = storeName || request.storeName?.trim() || request.storeSlug?.trim();
  const variants = [request.size, request.colourName, request.quantity && `Qty ${request.quantity}`].filter(Boolean).join(" \xB7 ");
  const payable = ["quoted", "payment_pending"].includes(status) && quote && hasAmount(quote.grandTotal) && hasAmount(quote.deliveryFee);
  const placedOrder = ["quoted", "payment_pending", "requested"].includes(status) ? void 0 : order;
  const canCancel = status === "requested" || status === "quoted";
  const eta = placedOrder?.estimatedDelivery || isCod && quote?.codEstimatedDelivery || quote?.estimatedDelivery;
  const pendingEstimate = past || status === "rejected" ? "No estimate recorded" : status === "requested" ? "We\u2019ll confirm the timing with your quote." : "Delivery timing is being confirmed.";
  return /* @__PURE__ */ react_default.createElement("article", { className: "dr-card" }, /* @__PURE__ */ react_default.createElement("header", { className: "dr-card-header" }, /* @__PURE__ */ react_default.createElement(Photo, { slug: request.productSlug, name }), /* @__PURE__ */ react_default.createElement("div", { className: "dr-product" }, /* @__PURE__ */ react_default.createElement("p", { className: "dr-meta" }, reference(request.id), " \xB7 ", /* @__PURE__ */ react_default.createElement("time", { dateTime: request.createdAt }, createdDate(request.createdAt))), /* @__PURE__ */ react_default.createElement("h3", null, name), /* @__PURE__ */ react_default.createElement("p", null, store ? `Sold by ${store} \xB7 Verified local store` : "Local store details unavailable"), variants && /* @__PURE__ */ react_default.createElement("p", null, variants)), /* @__PURE__ */ react_default.createElement("span", { className: "dr-badge", "data-neutral": past || status === "rejected" }, statusLabel(status))), !past && /* @__PURE__ */ react_default.createElement(Timeline, { step, unpaidCod: isCod && !paid }), request.rejectionReason && /* @__PURE__ */ react_default.createElement("p", null, request.rejectionReason), /* @__PURE__ */ react_default.createElement("div", { className: "dr-summary" }, /* @__PURE__ */ react_default.createElement("div", null, /* @__PURE__ */ react_default.createElement("h4", null, "Delivery details"), destination && /* @__PURE__ */ react_default.createElement("p", null, destination), /* @__PURE__ */ react_default.createElement("p", null, /* @__PURE__ */ react_default.createElement("strong", null, "Estimated delivery"), /* @__PURE__ */ react_default.createElement("br", null), eta || pendingEstimate), tracking && /* @__PURE__ */ react_default.createElement("p", null, tracking.carrier, " \xB7 ", /* @__PURE__ */ react_default.createElement("a", { href: tracking.link }, tracking.id)), request.orderId && (placedOrder || ["paid", "ordered", "shipped", "delivered", "completed"].includes(status)) && /* @__PURE__ */ react_default.createElement(L, { to: `/orders/${encodeURIComponent(request.orderId)}/track` }, "Track order")), /* @__PURE__ */ react_default.createElement("dl", { "aria-label": "Price breakdown" }, /* @__PURE__ */ react_default.createElement("div", null, /* @__PURE__ */ react_default.createElement("dt", null, "Product subtotal"), /* @__PURE__ */ react_default.createElement("dd", null, price(placedOrder?.subtotal ?? quote?.productSubtotal ?? request.productSubtotal))), /* @__PURE__ */ react_default.createElement("div", null, /* @__PURE__ */ react_default.createElement("dt", null, "Delivery charge"), /* @__PURE__ */ react_default.createElement("dd", null, price(placedOrder?.deliveryFee ?? (isCod ? quote?.codDeliveryFee : quote?.deliveryFee)))), /* @__PURE__ */ react_default.createElement("div", null, /* @__PURE__ */ react_default.createElement("dt", null, "Total"), /* @__PURE__ */ react_default.createElement("dd", null, price(placedOrder?.grandTotal ?? (isCod ? quote?.codGrandTotal : quote?.grandTotal)))))), quote?.note && /* @__PURE__ */ react_default.createElement("p", null, /* @__PURE__ */ react_default.createElement("strong", null, "Shop update"), " \xB7 ", quote.note), payable && /* @__PURE__ */ react_default.createElement(PaymentChoices, { request, ...actions }), /* @__PURE__ */ react_default.createElement("div", { className: "dr-actions dr-foot" }, /* @__PURE__ */ react_default.createElement("a", { className: "dr-button", href: supportUrl(request.id, name), target: "_blank", rel: "noopener noreferrer" }, /* @__PURE__ */ react_default.createElement(MessageCircle, { size: 16 }), " Ask about this order"), canCancel && /* @__PURE__ */ react_default.createElement("button", { className: "dr-quiet", disabled: !!busyId, onClick: () => onCancel(request) }, "Cancel request")));
}
function DeliveryRequestList({ requests, loading, error, refresh, ...actions }) {
  const [orders, setOrders] = useState(() => /* @__PURE__ */ new Map());
  const [storeNames, setStoreNames] = useState(() => /* @__PURE__ */ new Map());
  useEffect(() => {
    let current = true;
    if (requests.some((request) => request.storeId || request.storeSlug)) {
      publicStoreApi.active().then((stores) => {
        const names = /* @__PURE__ */ new Map();
        for (const store of stores) {
          if (store.id) names.set(store.id, store.storeName);
          if (store.slug) names.set(store.slug, store.storeName);
        }
        if (current) setStoreNames(names);
      }).catch(() => {
      });
    }
    if (requests.some((request) => request.orderId)) {
      orderApi.mine().then((items) => {
        if (current) setOrders(new Map(items.map((order) => [order.id, order])));
      }).catch(() => {
      });
    }
    return () => {
      current = false;
    };
  }, [requests]);
  const { active, past } = useMemo(() => groupRequests(requests, orders), [requests, orders]);
  const card = (item, archived) => /* @__PURE__ */ react_default.createElement(
    RequestCard,
    {
      key: item.id,
      request: item,
      order: orders.get(item.orderId || ""),
      storeName: storeNames.get(item.storeId || "") || storeNames.get(item.storeSlug || ""),
      past: archived,
      ...actions
    }
  );
  return /* @__PURE__ */ react_default.createElement("div", { className: "dr-page" }, /* @__PURE__ */ react_default.createElement("header", { className: "dr-heading" }, /* @__PURE__ */ react_default.createElement("div", null, /* @__PURE__ */ react_default.createElement("h1", null, "Delivery Requests"), /* @__PURE__ */ react_default.createElement("p", null, "Delivery outside 458441")), /* @__PURE__ */ react_default.createElement("button", { type: "button", disabled: loading, onClick: refresh }, /* @__PURE__ */ react_default.createElement(RefreshCw, { size: 15 }), " Refresh")), /* @__PURE__ */ react_default.createElement("aside", { className: "dr-banner" }, /* @__PURE__ */ react_default.createElement(ShieldCheck, { size: 23 }), /* @__PURE__ */ react_default.createElement("div", null, /* @__PURE__ */ react_default.createElement("h2", null, "You pay nothing until we confirm your final price"), /* @__PURE__ */ react_default.createElement("p", null, "We check stock with the shop and book the courier first, then send you one clear total. No hidden charges."))), error && /* @__PURE__ */ react_default.createElement("p", { role: "alert" }, error), loading ? /* @__PURE__ */ react_default.createElement("p", { role: "status" }, "Loading delivery requests\u2026") : (!error || requests.length > 0) && /* @__PURE__ */ react_default.createElement(react_default.Fragment, null, /* @__PURE__ */ react_default.createElement("section", { className: "dr-section", "aria-label": "Active requests" }, /* @__PURE__ */ react_default.createElement("h2", null, active.length, " active request", active.length === 1 ? "" : "s"), active.length ? active.map((item) => card(item, false)) : /* @__PURE__ */ react_default.createElement("div", { className: "dr-empty" }, /* @__PURE__ */ react_default.createElement(Truck, { size: 26 }), /* @__PURE__ */ react_default.createElement("h3", null, past.length ? "You\u2019re all caught up" : "Your delivery requests will appear here"), /* @__PURE__ */ react_default.createElement("p", null, "Choose an eligible product and ask the shop about delivery to your address."), /* @__PURE__ */ react_default.createElement(L, { className: "dr-button", to: "/products" }, "Browse products"))), past.length > 0 && /* @__PURE__ */ react_default.createElement("details", { className: "dr-past" }, /* @__PURE__ */ react_default.createElement("summary", null, "Past requests (", past.length, ")"), past.map((item) => card(item, true)))));
}
export {
  DeliveryRequestList
};
/*! Bundled license information:

lucide-react/dist/esm/shared/src/utils.js:
  (**
   * @license lucide-react v0.428.0 - ISC
   *
   * This source code is licensed under the ISC license.
   * See the LICENSE file in the root directory of this source tree.
   *)

lucide-react/dist/esm/defaultAttributes.js:
  (**
   * @license lucide-react v0.428.0 - ISC
   *
   * This source code is licensed under the ISC license.
   * See the LICENSE file in the root directory of this source tree.
   *)

lucide-react/dist/esm/Icon.js:
  (**
   * @license lucide-react v0.428.0 - ISC
   *
   * This source code is licensed under the ISC license.
   * See the LICENSE file in the root directory of this source tree.
   *)

lucide-react/dist/esm/createLucideIcon.js:
  (**
   * @license lucide-react v0.428.0 - ISC
   *
   * This source code is licensed under the ISC license.
   * See the LICENSE file in the root directory of this source tree.
   *)

lucide-react/dist/esm/icons/banknote.js:
  (**
   * @license lucide-react v0.428.0 - ISC
   *
   * This source code is licensed under the ISC license.
   * See the LICENSE file in the root directory of this source tree.
   *)

lucide-react/dist/esm/icons/check.js:
  (**
   * @license lucide-react v0.428.0 - ISC
   *
   * This source code is licensed under the ISC license.
   * See the LICENSE file in the root directory of this source tree.
   *)

lucide-react/dist/esm/icons/credit-card.js:
  (**
   * @license lucide-react v0.428.0 - ISC
   *
   * This source code is licensed under the ISC license.
   * See the LICENSE file in the root directory of this source tree.
   *)

lucide-react/dist/esm/icons/landmark.js:
  (**
   * @license lucide-react v0.428.0 - ISC
   *
   * This source code is licensed under the ISC license.
   * See the LICENSE file in the root directory of this source tree.
   *)

lucide-react/dist/esm/icons/lock-keyhole.js:
  (**
   * @license lucide-react v0.428.0 - ISC
   *
   * This source code is licensed under the ISC license.
   * See the LICENSE file in the root directory of this source tree.
   *)

lucide-react/dist/esm/icons/message-circle.js:
  (**
   * @license lucide-react v0.428.0 - ISC
   *
   * This source code is licensed under the ISC license.
   * See the LICENSE file in the root directory of this source tree.
   *)

lucide-react/dist/esm/icons/refresh-cw.js:
  (**
   * @license lucide-react v0.428.0 - ISC
   *
   * This source code is licensed under the ISC license.
   * See the LICENSE file in the root directory of this source tree.
   *)

lucide-react/dist/esm/icons/shield-check.js:
  (**
   * @license lucide-react v0.428.0 - ISC
   *
   * This source code is licensed under the ISC license.
   * See the LICENSE file in the root directory of this source tree.
   *)

lucide-react/dist/esm/icons/smartphone.js:
  (**
   * @license lucide-react v0.428.0 - ISC
   *
   * This source code is licensed under the ISC license.
   * See the LICENSE file in the root directory of this source tree.
   *)

lucide-react/dist/esm/icons/truck.js:
  (**
   * @license lucide-react v0.428.0 - ISC
   *
   * This source code is licensed under the ISC license.
   * See the LICENSE file in the root directory of this source tree.
   *)

lucide-react/dist/esm/lucide-react.js:
  (**
   * @license lucide-react v0.428.0 - ISC
   *
   * This source code is licensed under the ISC license.
   * See the LICENSE file in the root directory of this source tree.
   *)
*/
