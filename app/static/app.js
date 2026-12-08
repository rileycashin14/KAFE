// KAFE customer site: weekly menu, cart, checkout and order lookup.
// No framework. Every value from the API is escaped before it goes into HTML.
"use strict";

const view = document.getElementById("view");
const cartEl = document.getElementById("cart");
const cartBody = document.getElementById("cartBody");
const scrim = document.getElementById("scrim");
const cartToggle = document.getElementById("cartToggle");

const CART_KEY = "kafe.cart";
const ORDERS_KEY = "kafe.orders";
const WIDE = window.matchMedia("(min-width: 1100px)");

const state = {
  weeks: [],
  weekId: null,
  menu: [],
  filters: { q: "", restaurant: "", tags: new Set() },
  cart: load(CART_KEY, { weekId: null, items: {} }),
};

// ---------- helpers ----------
function load(key, fallback) {
  try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
}
function save(key, value) { localStorage.setItem(key, JSON.stringify(value)); }
function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
const money = cents => (cents / 100).toLocaleString("en-US", { style: "currency", currency: "USD" });
const dayFmt = iso => new Date(iso + "T12:00:00").toLocaleDateString("en-US", { weekday: "long", month: "short", day: "numeric" });
const dateTimeFmt = iso => new Date(iso).toLocaleString("en-US", { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error || `Request failed (${res.status})`);
  return body;
}

function timeLeft(iso) {
  const ms = new Date(iso) - Date.now();
  if (ms <= 0) return "Ordering closed";
  const h = Math.floor(ms / 36e5), d = Math.floor(h / 24);
  if (d >= 2) return `${d} days left to order`;
  if (h >= 1) return `${h} hour${h === 1 ? "" : "s"} left to order`;
  return `${Math.max(1, Math.floor(ms / 6e4))} minutes left to order`;
}

function setView(html) {
  view.innerHTML = html;
  view.focus({ preventScroll: true });
}

// ---------- cart ----------
function cartLines() {
  return Object.entries(state.cart.items)
    .map(([id, qty]) => ({ item: state.menu.find(m => m.offering_id === Number(id)), qty }))
    .filter(l => l.item && l.qty > 0);
}

function setQty(offeringId, qty) {
  const item = state.menu.find(m => m.offering_id === offeringId);
  if (!item) return;
  const max = item.units_remaining ?? Infinity;
  qty = Math.max(0, Math.min(qty, max));
  if (state.cart.weekId !== state.weekId) state.cart = { weekId: state.weekId, items: {} };
  if (qty === 0) delete state.cart.items[offeringId];
  else state.cart.items[offeringId] = qty;
  save(CART_KEY, state.cart);
  renderCart();
  // refresh steppers on the menu without a full re-render
  document.querySelectorAll(`[data-qty-for="${offeringId}"]`).forEach(o => { o.textContent = qty; });
  document.querySelectorAll(`[data-dec="${offeringId}"]`).forEach(b => { b.disabled = qty === 0; });
  document.querySelectorAll(`[data-inc="${offeringId}"]`).forEach(b => { b.disabled = qty >= max; });
}

function stepper(item, qty) {
  const max = item.units_remaining ?? Infinity;
  return `<span class="stepper" role="group" aria-label="Quantity of ${esc(item.name)}">
    <button type="button" data-dec="${item.offering_id}" aria-label="Remove one" ${qty === 0 ? "disabled" : ""}>−</button>
    <output data-qty-for="${item.offering_id}" aria-live="polite">${qty}</output>
    <button type="button" data-inc="${item.offering_id}" aria-label="Add one" ${qty >= max ? "disabled" : ""}>+</button>
  </span>`;
}

function renderCart() {
  const lines = cartLines();
  const units = lines.reduce((s, l) => s + l.qty, 0);
  document.getElementById("cartCount").textContent = units;
  if (!lines.length) {
    cartBody.innerHTML = `<p class="empty">Your cart is empty.<br>Add trays from this week's menu.</p>`;
    if (document.getElementById("placeBtn") && location.hash.startsWith("#/checkout")) route();
    return;
  }
  const total = lines.reduce((s, l) => s + l.qty * l.item.price_cents, 0);
  const servings = lines.reduce((s, l) => s + l.qty * l.item.serves, 0);
  const onCheckout = location.hash.startsWith("#/checkout");
  cartBody.innerHTML = `
    ${lines.map(({ item, qty }) => `
      <div class="line">
        <strong>${esc(item.name)}</strong>
        <span class="amt">${money(qty * item.price_cents)}</span>
        <span class="sub">${esc(item.restaurant)} · ${esc(dayFmt(item.fulfillment_day))}</span>
        <span class="sub">${qty} × ${money(item.price_cents)} · serves ${qty * item.serves}</span>
        ${stepper(item, qty)}
      </div>`).join("")}
    <div class="totals">
      <div><span>Servings</span><span>${servings}</span></div>
      <div class="grand"><span>Total</span><span>${money(total)}</span></div>
    </div>
    <p class="hint">An item that doesn't reach its kitchen minimum by the cutoff is cancelled and removed from your total.</p>
    ${onCheckout ? "" : `<a class="btn block" href="#/checkout">Checkout</a>`}`;
  syncCheckout(total);
}

// keep the checkout page's summary and button in step with the cart
function syncCheckout(total) {
  const summary = document.getElementById("summary");
  if (summary) summary.innerHTML = cartBody.innerHTML;
  const btn = document.getElementById("placeBtn");
  if (btn) btn.textContent = `Place order · ${money(total)}`;
}

function openCart(open) {
  cartEl.classList.toggle("open", open);
  cartToggle.setAttribute("aria-expanded", String(open));
  const docked = open && WIDE.matches;
  document.body.classList.toggle("cart-open-desktop", docked);
  scrim.hidden = !open || docked;
}
cartToggle.addEventListener("click", () => openCart(!cartEl.classList.contains("open")));
document.getElementById("cartClose").addEventListener("click", () => openCart(false));
scrim.addEventListener("click", () => openCart(false));
document.addEventListener("keydown", e => { if (e.key === "Escape") openCart(false); });

document.addEventListener("click", e => {
  const inc = e.target.closest("[data-inc]"), dec = e.target.closest("[data-dec]");
  if (inc) { const id = Number(inc.dataset.inc); setQty(id, (state.cart.items[id] || 0) + 1); }
  if (dec) { const id = Number(dec.dataset.dec); setQty(id, (state.cart.items[id] || 0) - 1); }
});

// ---------- menu ----------
async function loadWeek(weekId) {
  state.weekId = weekId;
  state.menu = weekId ? await api(`/api/weeks/${weekId}/menu`) : [];
  if (state.cart.weekId !== weekId) state.cart = { weekId, items: {} };
  // drop cart lines for items that are gone or now over capacity
  for (const [id, qty] of Object.entries(state.cart.items)) {
    const item = state.menu.find(m => m.offering_id === Number(id));
    if (!item) delete state.cart.items[id];
    else if (item.units_remaining != null && qty > item.units_remaining) state.cart.items[id] = item.units_remaining;
  }
  save(CART_KEY, state.cart);
  renderCart();
}

function filtered() {
  const { q, restaurant, tags } = state.filters;
  const needle = q.trim().toLowerCase();
  return state.menu.filter(m =>
    (!restaurant || m.restaurant === restaurant) &&
    [...tags].every(t => m.dietary.includes(t)) &&
    (!needle || `${m.name} ${m.description} ${m.restaurant}`.toLowerCase().includes(needle)));
}

function card(item) {
  const qty = state.cart.items[item.offering_id] || 0;
  const pct = Math.min(100, Math.round(100 * item.units_ordered / item.min_units));
  const met = item.units_ordered >= item.min_units;
  const need = item.min_units - item.units_ordered;
  const soldOut = item.units_remaining === 0;
  return `<article class="card">
    <h3>${esc(item.name)}</h3>
    ${item.description ? `<p class="desc">${esc(item.description)}</p>` : ""}
    <div class="price">${money(item.price_cents)}<small>${money(Math.round(item.price_cents / item.serves))} / serving</small></div>
    <div class="meta">
      <span>Serves <strong>${item.serves}</strong></span>
      <span>Ready <strong>${esc(dayFmt(item.fulfillment_day))}</strong></span>
      ${item.units_remaining != null ? `<span><strong>${item.units_remaining}</strong> left</span>` : ""}
    </div>
    ${item.dietary.length ? `<div class="tags">${item.dietary.map(t => `<span class="tag">${esc(t)}</span>`).join("")}</div>` : ""}
    <div class="progress ${met ? "met" : ""}">
      <div class="bar" role="progressbar" aria-valuemin="0" aria-valuemax="${item.min_units}" aria-valuenow="${Math.min(item.units_ordered, item.min_units)}" aria-label="Orders toward kitchen minimum"><span style="width:${pct}%"></span></div>
      <span class="note">${met ? "✓ Minimum reached, this will be made"
        : `${need} more ${need === 1 ? "unit" : "units"} needed by the cutoff to cook this batch`}</span>
    </div>
    <div class="add">${soldOut && !qty ? `<span class="soldout">Sold out for this week</span>` : stepper(item, qty)}</div>
  </article>`;
}

function renderMenuList() {
  const list = document.getElementById("menuList");
  if (!list) return;
  const items = filtered();
  if (!state.menu.length) { list.innerHTML = `<p class="empty">No restaurants have posted this week's menu yet. Check back soon.</p>`; return; }
  if (!items.length) { list.innerHTML = `<p class="empty">Nothing matches those filters.</p>`; return; }
  const byRestaurant = new Map();
  for (const m of items) (byRestaurant.get(m.restaurant) ?? byRestaurant.set(m.restaurant, []).get(m.restaurant)).push(m);
  list.innerHTML = [...byRestaurant].map(([name, rows]) => `
    <section class="restaurant">
      <h2>${esc(name)} <small>${rows.length} item${rows.length === 1 ? "" : "s"}</small></h2>
      <div class="grid">${rows.map(card).join("")}</div>
    </section>`).join("");
}

async function showMenu() {
  state.weeks = await api("/api/weeks?open_only=true");
  if (!state.weeks.length) {
    await loadWeek(null);
    setView(`<div class="hero"><div><h1>This week's menu</h1>
      <p>There's no open order week right now. New weeks open every week, so check back soon.</p></div></div>`);
    return;
  }
  const wanted = Number(new URLSearchParams(location.hash.split("?")[1]).get("week"));
  const week = state.weeks.find(w => w.order_week_id === wanted) ?? state.weeks.find(w => w.order_week_id === state.cart.weekId) ?? state.weeks[0];
  await loadWeek(week.order_week_id);

  const restaurants = [...new Set(state.menu.map(m => m.restaurant))].sort();
  const tags = [...new Set(state.menu.flatMap(m => m.dietary))].sort();
  setView(`
    <div class="hero">
      <div>
        <h1>Meals for the week of ${esc(dayFmt(week.week_of))}</h1>
        <p>Order trays and family meals from Madison's locally owned kitchens. Pooling orders lets each restaurant cook in confirmed batches.</p>
        <span class="cutoff">Order by ${esc(dateTimeFmt(week.order_cutoff))} · ${esc(timeLeft(week.order_cutoff))}</span>
      </div>
      ${state.weeks.length > 1 ? `<label class="week-pick">Order week
        <select id="weekSel">${state.weeks.map(w => `<option value="${w.order_week_id}" ${w.order_week_id === week.order_week_id ? "selected" : ""}>Week of ${esc(dayFmt(w.week_of))}</option>`).join("")}</select>
      </label>` : ""}
    </div>
    <div class="filters" role="search">
      <input type="search" id="q" placeholder="Search dishes or restaurants" aria-label="Search" value="${esc(state.filters.q)}">
      ${restaurants.length > 1 ? `<select id="rest" aria-label="Restaurant"><option value="">All restaurants</option>
        ${restaurants.map(r => `<option ${r === state.filters.restaurant ? "selected" : ""}>${esc(r)}</option>`).join("")}</select>` : ""}
      ${tags.map(t => `<button type="button" class="chip" data-tag="${esc(t)}" aria-pressed="${state.filters.tags.has(t)}">${esc(t)}</button>`).join("")}
    </div>
    <div id="menuList"></div>`);
  renderMenuList();

  document.getElementById("weekSel")?.addEventListener("change", e => { location.hash = `#/?week=${e.target.value}`; });
  document.getElementById("q").addEventListener("input", e => { state.filters.q = e.target.value; renderMenuList(); });
  document.getElementById("rest")?.addEventListener("change", e => { state.filters.restaurant = e.target.value; renderMenuList(); });
  view.querySelectorAll("[data-tag]").forEach(b => b.addEventListener("click", () => {
    const t = b.dataset.tag;
    state.filters.tags.has(t) ? state.filters.tags.delete(t) : state.filters.tags.add(t);
    b.setAttribute("aria-pressed", String(state.filters.tags.has(t)));
    renderMenuList();
  }));
}

// ---------- checkout ----------
async function showCheckout() {
  if (!state.weeks.length) state.weeks = await api("/api/weeks?open_only=true");
  if (!state.menu.length && state.cart.weekId) {
    try { await loadWeek(state.cart.weekId); } catch { /* week gone */ }
  }
  const lines = cartLines();
  if (!lines.length) {
    setView(`<h1>Checkout</h1><p class="empty">Your cart is empty. <a href="#/">Browse this week's menu</a>.</p>`);
    return;
  }
  const week = state.weeks.find(w => w.order_week_id === state.cart.weekId);
  const saved = load("kafe.customer", {});
  setView(`
    <h1>Checkout</h1>
    ${week ? `<p class="cutoff">Order by ${esc(dateTimeFmt(week.order_cutoff))}</p>` : ""}
    <div class="two-col" style="margin-top:1rem">
      <form class="checkout panel" id="checkoutForm" novalidate>
        <div id="formMsg" role="alert"></div>
        <label class="field">Name <input name="customer_name" autocomplete="name" required value="${esc(saved.customer_name)}"></label>
        <label class="field">Email <input name="customer_email" type="email" autocomplete="email" required value="${esc(saved.customer_email)}"></label>
        <label class="field">Organization <span class="opt">(optional: company, team or group)</span>
          <input name="organization" autocomplete="organization" value="${esc(saved.organization)}"></label>
        <label class="field">Delivery address <span class="opt">(optional: leave blank for pickup)</span>
          <textarea name="delivery_address" rows="2" autocomplete="street-address">${esc(saved.delivery_address)}</textarea></label>
        <button class="btn block" type="submit" id="placeBtn">Place order · ${money(lines.reduce((s, l) => s + l.qty * l.item.price_cents, 0))}</button>
        <p class="hint">You won't be charged online yet. Payment is arranged when the order is confirmed after the cutoff.</p>
      </form>
      <div class="panel"><h2>Order summary</h2><div id="summary"></div></div>
    </div>`);
  renderCart();

  document.getElementById("checkoutForm").addEventListener("submit", async e => {
    e.preventDefault();
    const form = e.target, msg = document.getElementById("formMsg"), btn = document.getElementById("placeBtn");
    const data = Object.fromEntries(new FormData(form));
    for (const k of Object.keys(data)) data[k] = data[k].trim() || null;
    if (!data.customer_name || !data.customer_email || !form.customer_email.checkValidity()) {
      msg.innerHTML = `<p class="alert error">Please enter your name and a valid email address.</p>`;
      return;
    }
    btn.disabled = true;
    try {
      const res = await api(`/api/weeks/${state.cart.weekId}/orders`, {
        method: "POST",
        body: JSON.stringify({ ...data, lines: cartLines().map(l => ({ offering_id: l.item.offering_id, quantity: l.qty })) }),
      });
      save("kafe.customer", data);
      const orders = load(ORDERS_KEY, []);
      orders.unshift({ id: res.order_id, token: res.token, week_id: state.cart.weekId, placed: new Date().toISOString() });
      save(ORDERS_KEY, orders.slice(0, 20));
      location.hash = `#/order/${res.order_id}/${res.token}?new=1`; // change route before emptying the cart
      state.cart = { weekId: state.cart.weekId, items: {} };
      save(CART_KEY, state.cart);
      renderCart();
      openCart(false);
    } catch (err) {
      msg.innerHTML = `<p class="alert error">${esc(err.message)}</p>`;
      btn.disabled = false;
      loadWeek(state.cart.weekId).catch(() => {}); // refresh capacity in case it changed
    }
  });
}

// ---------- order detail ----------
async function showOrder(id, token, isNew) {
  let o;
  try { o = await api(`/api/orders/${id}?token=${encodeURIComponent(token)}`); }
  catch { setView(`<h1>Order not found</h1><p>Check that you used the full link from your confirmation. <a href="#/lookup">Find my order</a></p>`); return; }
  const link = `${location.origin}/#/order/${o.order_id}/${token}`;
  const anyListed = o.lines.some(l => l.offering_status === "listed");
  setView(`
    ${isNew ? `<p class="alert ok">Order placed. Save the link below: it's how you view or cancel this order.</p>` : ""}
    <div class="hero"><div>
      <h1>Order #${o.order_id} <span class="status ${esc(o.status)}">${o.status === "placed" ? "Placed" : "Cancelled"}</span></h1>
      <p>For the week of ${esc(dayFmt(o.week_of))} · ${esc(o.customer_name)}${o.organization ? ` · ${esc(o.organization)}` : ""}</p>
    </div></div>
    <div class="two-col">
      <div class="panel">
        <h2>Items</h2>
        ${o.lines.map(l => `<div class="line">
          <strong>${esc(l.name)}</strong><span class="amt">${money(l.quantity * l.unit_price_cents)}</span>
          <span class="sub">${esc(l.restaurant)} · ${esc(dayFmt(l.fulfillment_day))} · ${l.quantity} × serves ${l.serves}</span>
          <span class="sub"><span class="status ${esc(l.offering_status)}">${{ listed: "Waiting for cutoff", confirmed: "Confirmed", cancelled: "Cancelled: not enough orders" }[l.offering_status] ?? esc(l.offering_status)}</span></span>
        </div>`).join("")}
        <div class="totals"><div class="grand"><span>Total</span><span>${money(o.status === "cancelled" ? 0 : o.total_cents)}</span></div></div>
        ${anyListed && o.status === "placed" ? `<p class="hint">Items are confirmed after the cutoff (${esc(dateTimeFmt(o.order_cutoff))}) if they reach their kitchen minimum.</p>` : ""}
      </div>
      <div class="panel">
        <h2>Your order link</h2>
        <p class="hint">Anyone with this link can view or cancel the order, so keep it private.</p>
        <div class="copy"><input readonly value="${esc(link)}" aria-label="Order link" id="orderLink"><button class="btn ghost" id="copyBtn" type="button">Copy</button></div>
        ${o.delivery_address ? `<h3 style="margin-top:1.25rem">Delivery</h3><p>${esc(o.delivery_address)}</p>` : `<h3 style="margin-top:1.25rem">Pickup</h3><p>Pick up from each restaurant on the day shown.</p>`}
        ${o.can_cancel ? `<button class="btn danger" id="cancelBtn" type="button" style="margin-top:1rem">Cancel order</button>` : ""}
        <div id="cancelMsg" role="alert"></div>
      </div>
    </div>`);
  document.getElementById("copyBtn").addEventListener("click", async e => {
    try { await navigator.clipboard.writeText(link); e.target.textContent = "Copied"; }
    catch { document.getElementById("orderLink").select(); }
  });
  document.getElementById("cancelBtn")?.addEventListener("click", async e => {
    if (!confirm(`Cancel order #${o.order_id}? This can't be undone.`)) return;
    e.target.disabled = true;
    try { await api(`/api/orders/${o.order_id}/cancel?token=${encodeURIComponent(token)}`, { method: "POST" }); showOrder(id, token, false); }
    catch (err) { document.getElementById("cancelMsg").innerHTML = `<p class="alert error">${esc(err.message)}</p>`; e.target.disabled = false; }
  });
}

// ---------- lookup ----------
function showLookup() {
  const recent = load(ORDERS_KEY, []);
  setView(`
    <h1>Find my order</h1>
    <div class="two-col">
      <form class="checkout panel" id="lookupForm">
        <label class="field">Order link <input name="link" placeholder="Paste the link from your confirmation" required></label>
        <div id="lookupMsg" role="alert"></div>
        <button class="btn" type="submit">Open order</button>
      </form>
      <div class="panel"><h2>Orders on this device</h2>
        ${recent.length ? recent.map(r => `<div class="line"><a href="#/order/${Number(r.id)}/${encodeURIComponent(r.token)}">Order #${Number(r.id)}</a>
          <span class="sub">Placed ${esc(dateTimeFmt(r.placed))}</span></div>`).join("") : `<p class="hint">No orders placed from this browser yet.</p>`}
      </div>
    </div>`);
  document.getElementById("lookupForm").addEventListener("submit", e => {
    e.preventDefault();
    const m = e.target.link.value.match(/#\/order\/(\d+)\/([\w-]+)/);
    if (!m) { document.getElementById("lookupMsg").innerHTML = `<p class="alert error">That doesn't look like a KAFE order link.</p>`; return; }
    location.hash = `#/order/${m[1]}/${m[2]}`;
  });
}

// ---------- router ----------
async function route() {
  const [path, query] = location.hash.replace(/^#/, "").split("?");
  const parts = (path || "/").split("/").filter(Boolean);
  if (WIDE.matches === false) openCart(false);
  try {
    if (parts[0] === "checkout") await showCheckout();
    else if (parts[0] === "order" && parts[1] && parts[2]) await showOrder(Number(parts[1]), parts[2], new URLSearchParams(query).has("new"));
    else if (parts[0] === "lookup") showLookup();
    else await showMenu();
  } catch (err) {
    setView(`<p class="alert error">Something went wrong: ${esc(err.message)}</p>`);
  }
  renderCart();
}
// ---------- Updates from the web (server: app/update.py), the same as PartyTrail's ----------
// On this Mac and Tailscale devices the top bar has Check for updates. It turns into "Update available" when GitHub has
// something newer: checked when the page opens and again every 30 minutes while it stays open (the server asks GitHub at most
// every 10 minutes). Update now pulls the new code, backs up the database and restarts KAFE; the page waits for the new server
// (its boot id changes) and reloads. Every page, customers' too, also notices when KAFE was updated while it was open and
// offers a reload, so nobody orders from old code.
const updBtn = document.getElementById("updbtn");
const updDialog = document.getElementById("upd");
const updBody = document.getElementById("updBody");
const updNow = document.getElementById("updNow");
const RECHECK_MS = 30 * 60 * 1000, VERSION_POLL_MS = 2 * 60 * 1000;

function updateButton(info) {
  const on = !!(info && info.available);
  updBtn.classList.toggle("on", on);
  updBtn.textContent = on ? "Update available" : "Check for updates";
}

async function quietUpdateCheck() {
  try { updateButton(await api("/api/update/check")); } catch { /* quiet: the button still opens the full check */ }
}

async function checkUpdates() {
  updBody.innerHTML = `<p class="hint">Asking GitHub...</p>`;
  updNow.hidden = true; updNow.disabled = false; updNow.textContent = "Update now";
  updDialog.showModal();
  let info;
  try { info = await api("/api/update/check?force=1"); }
  catch (e) { updBody.innerHTML = `<p class="alert error">${esc(e.message)}</p>`; return; }
  updateButton(info);
  if (!info.supported) { updBody.innerHTML = `<p>${esc(info.reason)}</p>`; return; }
  if (info.error) {
    updBody.innerHTML = `<p class="alert error">${esc(info.error)}</p><p class="hint">Check the Mac's internet connection and GitHub sign-in, then try again.</p>`;
    return;
  }
  if (!info.available) { updBody.innerHTML = `<p>KAFE ${esc(info.current)} is the newest version.</p>`; return; }
  updBody.innerHTML = `
    <p>You have ${esc(info.current)}. ${info.behind ? `GitHub has ${esc(info.latest)}.` : "Newer code is already in the KAFE folder."}</p>
    ${info.new.map(v => `<h3>What's new in ${esc(v.version)}</h3><ul class="whatsnew">${v.notes.map(n => `<li>${esc(n)}</li>`).join("")}</ul>`).join("")}
    <p class="hint">The database is backed up first. KAFE restarts, which takes a few seconds. Orders and carts are kept.</p>`;
  updNow.hidden = false;
}

async function runUpdate() {
  updNow.disabled = true; updNow.textContent = "Updating...";
  let r;
  try { r = await api("/api/update", { method: "POST", body: "{}" }); }
  catch (e) { updNow.disabled = false; updNow.textContent = "Update now"; updBody.insertAdjacentHTML("beforeend", `<p class="alert error">${esc(e.message)}</p>`); return; }
  updNow.textContent = "Restarting...";
  updBody.innerHTML = `<p>Downloaded. KAFE is restarting...</p>`;
  for (let i = 0; i < 60; i++) {
    await new Promise(res => setTimeout(res, 1000));
    try { const m = await api("/api/meta"); if (m.boot !== r.boot) { location.reload(); return; } } catch { /* still restarting */ }
  }
  updBody.innerHTML = `<p class="alert error">KAFE has not come back after a minute.</p>
    <p>On the Mac, run KAFE.command (or <code>python3 ~/KAFE/kafe_service.py status</code>) to see why.</p>`;
  updNow.disabled = false; updNow.textContent = "Reload"; updNow.onclick = () => location.reload();
}

// Every page: was KAFE updated while this page was open?
async function watchVersion() {
  try {
    const m = await api("/api/meta");
    if (state.meta && m.version !== state.meta.version) document.getElementById("newver").hidden = false;
  } catch { /* the server is restarting or the network dropped: try again next time */ }
}

async function startUpdates() {
  try { state.meta = await api("/api/meta"); } catch { return; }
  document.getElementById("ver").textContent = `KAFE ${state.meta.version}`;
  setInterval(watchVersion, VERSION_POLL_MS);
  if (!state.meta.can_update) return;
  updBtn.hidden = false;
  updBtn.addEventListener("click", checkUpdates);
  updNow.addEventListener("click", runUpdate);
  document.getElementById("updClose").addEventListener("click", () => updDialog.close());
  quietUpdateCheck();
  setInterval(quietUpdateCheck, RECHECK_MS);
}

document.getElementById("reloadBtn").addEventListener("click", () => location.reload());
window.addEventListener("hashchange", route);
route().then(startUpdates);
