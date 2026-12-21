/* HighGround web UI. Talks only to the nginx gateway (/api/...), which forwards
 * each request to the right microservice. */
"use strict";

const CONFIG = window.HIGHGROUND || { version: "dev", features: {} };

// Same suburb list as services/common/suburbs.py (approximate centre points).
const SUBURBS = {
  "Albion": [-27.4319, 153.0420], "Auchenflower": [-27.4747, 152.9958], "Brisbane City": [-27.4698, 153.0251],
  "Bulimba": [-27.4527, 153.0577], "Chelmer": [-27.5150, 152.9741], "Fairfield": [-27.5076, 153.0233],
  "Fig Tree Pocket": [-27.5276, 152.9625], "Goodna": [-27.6106, 152.8996], "Graceville": [-27.5225, 152.9814],
  "Hamilton": [-27.4385, 153.0640], "Indooroopilly": [-27.5000, 152.9750], "Jindalee": [-27.5340, 152.9390],
  "Kedron": [-27.4038, 153.0294], "Milton": [-27.4706, 153.0028], "Moorooka": [-27.5341, 153.0249],
  "New Farm": [-27.4673, 153.0498], "Newstead": [-27.4472, 153.0457], "Oxley": [-27.5528, 152.9757],
  "Rocklea": [-27.5450, 153.0010], "Sherwood": [-27.5326, 152.9783], "St Lucia": [-27.4975, 153.0137],
  "Toowong": [-27.4848, 152.9925], "West End": [-27.4820, 153.0090], "Windsor": [-27.4342, 153.0285],
  "Yeronga": [-27.5172, 153.0175],
};
const SEVERITY_COLOURS = { 1: "#d9a400", 2: "#e8590c", 3: "#c1121f" };
const SEVERITY_NAMES = { 1: "Low", 2: "Medium", 3: "High" };

const $ = (id) => document.getElementById(id);
const state = { token: null, user: null, pin: null, markers: null, map: null };

/* ---------- small helpers ---------- */

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function timeAgo(iso) {
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  return hours < 24 ? `${hours} h ago` : `${Math.round(hours / 24)} d ago`;
}

let toastTimer;
function toast(message, bad = false) {
  const t = $("toast");
  t.textContent = message;
  t.className = bad ? "toast bad" : "toast";
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, 3500);
}

function logServedBy(res) {
  const backend = res.headers.get("X-Served-By");
  const frontend = res.headers.get("X-Frontend-Pod");
  if (!backend && !frontend) return;
  const label = [frontend && `frontend/${frontend}`, backend].filter(Boolean).join(" → ");
  const log = $("served-log");
  log.prepend(el("li", {}, label));
  while (log.children.length > 4) log.lastChild.remove();
}

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json" };
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  let res;
  try {
    res = await fetch(path, { ...options, headers });
  } catch (err) {
    throw new Error("Can't reach HighGround right now. Check your connection and try again.");
  }
  logServedBy(res);
  let data = {};
  try { data = await res.json(); } catch (err) { /* empty body */ }
  if (res.status === 401 && state.token && path !== "/api/auth/login") {
    setSession(null, null);
  }
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status}).`);
  return data;
}

function requireLogin() {
  if (state.user) return true;
  toast("Log in first. Use the demo account if you just want to try it.");
  openAuth("login");
  return false;
}

/* ---------- session ---------- */

function setSession(token, user) {
  state.token = token;
  state.user = user;
  try {
    if (token) localStorage.setItem("hg-session", JSON.stringify({ token, user }));
    else localStorage.removeItem("hg-session");
  } catch (err) { /* storage unavailable */ }
  renderAccount();
  loadMyCheckin();
  if (user && SUBURBS[user.suburb]) {
    for (const id of ["hz-suburb", "hp-suburb"]) $(id).value = user.suburb;
  }
}

function restoreSession() {
  try {
    const saved = JSON.parse(localStorage.getItem("hg-session") || "null");
    if (saved && saved.token) { state.token = saved.token; state.user = saved.user; }
  } catch (err) { /* ignore */ }
  renderAccount();
}

function renderAccount() {
  const box = $("account");
  box.replaceChildren();
  if (state.user) {
    box.append(
      el("span", { class: "who" }, `${state.user.name} · ${state.user.suburb}`),
      el("button", { class: "btn btn-small", type: "button", onclick: () => { setSession(null, null); toast("Logged out."); } }, "Log out"),
    );
  } else {
    box.append(el("button", { id: "open-login", class: "btn btn-solid", type: "button", onclick: () => openAuth("login") }, "Log in"));
  }
}

let authMode = "login";
function openAuth(mode) {
  setAuthMode(mode);
  $("auth-error").hidden = true;
  $("auth-dialog").showModal();
}
function setAuthMode(mode) {
  authMode = mode;
  document.querySelectorAll(".auth-tab").forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
  document.querySelectorAll(".reg-only").forEach((n) => { n.hidden = mode !== "register"; });
  $("auth-submit").textContent = mode === "login" ? "Log in" : "Create account";
  $("au-password").autocomplete = mode === "login" ? "current-password" : "new-password";
}

async function submitAuth(event) {
  event.preventDefault();
  const payload = { email: $("au-email").value, password: $("au-password").value };
  if (authMode === "register") {
    payload.name = $("au-name").value;
    payload.suburb = $("au-suburb").value;
  }
  try {
    const data = await api(`/api/auth/${authMode === "login" ? "login" : "register"}`, {
      method: "POST", body: JSON.stringify(payload),
    });
    setSession(data.token, data.user);
    $("auth-dialog").close();
    $("au-password").value = "";
    toast(authMode === "login" ? `Welcome back, ${data.user.name}.` : `Account created. Welcome, ${data.user.name}.`);
  } catch (err) {
    $("auth-error").textContent = err.message;
    $("auth-error").hidden = false;
  }
}

/* ---------- gauges ---------- */

async function loadGauges() {
  const [hz, ck, hp] = await Promise.allSettled([
    api("/api/hazards/stats"), api("/api/checkins/summary"), api("/api/help/summary"),
  ]);
  $("g-hazards").textContent = hz.status === "fulfilled" ? hz.value.active_total : "–";
  $("g-needhelp").textContent = ck.status === "fulfilled" ? ck.value.counts.need_help : "–";
  $("g-safe").textContent = ck.status === "fulfilled" ? ck.value.counts.safe : "–";
  $("g-open").textContent = hp.status === "fulfilled" ? hp.value.counts.open : "–";
}

/* ---------- 1. hazards ---------- */

function initMap() {
  if (!window.L) {
    $("map").textContent = "The map couldn't load. The hazard list still works.";
    return;
  }
  state.map = L.map("map").setView([-27.495, 152.99], 12);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 18, attribution: "&copy; OpenStreetMap contributors",
  }).addTo(state.map);
  state.markers = L.layerGroup().addTo(state.map);
  state.map.on("click", (e) => {
    state.pin = e.latlng;
    if (state.pinMarker) state.pinMarker.remove();
    state.pinMarker = L.marker(e.latlng).addTo(state.map);
    $("pin-hint").textContent = `Pinned at ${e.latlng.lat.toFixed(4)}, ${e.latlng.lng.toFixed(4)}. Now fill in the form.`;
  });
}

async function loadHazards() {
  const params = new URLSearchParams();
  if ($("f-suburb").value) params.set("suburb", $("f-suburb").value);
  if ($("f-type").value) params.set("type", $("f-type").value);
  if ($("f-cleared").checked) params.set("status", "all");
  const list = $("hazard-list");
  try {
    const data = await api(`/api/hazards?${params}`);
    fillTypeSelects(data.types);
    list.replaceChildren();
    if (state.markers) state.markers.clearLayers();
    if (!data.hazards.length) list.append(el("li", { class: "empty" }, "No hazards reported here. Stay alert and report anything you see."));
    for (const h of data.hazards) {
      list.append(hazardItem(h));
      if (state.markers) {
        L.circleMarker([h.lat, h.lng], {
          radius: 7 + h.severity * 3, color: "#fff", weight: 2,
          fillColor: h.status === "cleared" ? "#8a9599" : SEVERITY_COLOURS[h.severity], fillOpacity: 0.9,
        }).bindPopup(`<b>${escapeHtml(h.type_label)}</b> · ${escapeHtml(h.suburb)}<br>${escapeHtml(h.description)}`)
          .addTo(state.markers);
      }
    }
  } catch (err) {
    list.replaceChildren(el("li", { class: "empty" }, err.message));
  }
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text;
  return div.innerHTML;
}

function hazardItem(h) {
  const mine = state.user && h.reporter_id === state.user.id;
  const actions = el("div", { class: "item-actions" });
  if (h.status === "active") {
    if (!mine) actions.append(el("button", { class: "btn btn-small", type: "button", onclick: () => hazardAction(h.id, "confirm") }, "I can see this too"));
    actions.append(el("button", { class: "btn btn-small", type: "button", onclick: () => hazardAction(h.id, "clear") }, "Mark cleared"));
  }
  if (mine) actions.append(el("button", { class: "btn btn-small", type: "button", onclick: () => deleteHazard(h.id) }, "Delete"));
  return el("li", { class: `item sev-${h.severity}${h.status === "cleared" ? " cleared" : ""}` },
    el("div", { class: "item-top" },
      el("span", { class: "item-title" }, `${h.type_label} · ${h.suburb}`),
      el("span", { class: "pill" }, h.status === "cleared" ? "Cleared" : `${SEVERITY_NAMES[h.severity]} severity`)),
    el("span", {}, h.description),
    el("span", { class: "item-meta" },
      `${h.reporter_name} · ${timeAgo(h.created_at)} · confirmed by ${h.confirm_count}`,
      h.example ? " " : "", h.example ? el("span", { class: "pill example" }, "example") : null),
    actions);
}

async function hazardAction(id, action) {
  if (!requireLogin()) return;
  try {
    await api(`/api/hazards/${encodeURIComponent(id)}/${action}`, { method: "POST" });
    toast(action === "confirm" ? "Thanks, your confirmation was added." : "Marked as cleared.");
    refreshHazards();
  } catch (err) { toast(err.message, true); }
}

async function deleteHazard(id) {
  try {
    await api(`/api/hazards/${encodeURIComponent(id)}`, { method: "DELETE" });
    toast("Report deleted.");
    refreshHazards();
  } catch (err) { toast(err.message, true); }
}

async function submitHazard(event) {
  event.preventDefault();
  if (!requireLogin()) return;
  const payload = {
    type: $("hz-type").value, suburb: $("hz-suburb").value,
    severity: Number($("hz-severity").value), description: $("hz-desc").value,
  };
  if (state.pin) { payload.lat = state.pin.lat; payload.lng = state.pin.lng; }
  try {
    await api("/api/hazards", { method: "POST", body: JSON.stringify(payload) });
    $("hz-desc").value = "";
    state.pin = null;
    if (state.pinMarker) { state.pinMarker.remove(); state.pinMarker = null; }
    $("pin-hint").textContent = "Reported. Thank you. Click the map to pin another spot.";
    toast("Hazard reported. Neighbours can now see it on the map.");
    refreshHazards();
  } catch (err) { toast(err.message, true); }
}

let typesFilled = false;
function fillTypeSelects(types) {
  if (typesFilled || !types) return;
  for (const [value, label] of Object.entries(types)) {
    $("hz-type").append(el("option", { value }, label));
    $("f-type").append(el("option", { value }, label));
  }
  typesFilled = true;
}

function refreshHazards() { loadHazards(); loadGauges(); }

/* ---------- 2. safety check-ins ---------- */

const STATUS_LABELS = { safe: "I'm safe", need_help: "Needs help", evacuated: "Evacuated" };

async function loadCheckins() {
  const params = new URLSearchParams();
  if ($("ck-search").value.trim()) params.set("q", $("ck-search").value.trim());
  if ($("ck-filter").value) params.set("status", $("ck-filter").value);
  const list = $("checkin-list");
  try {
    const data = await api(`/api/checkins?${params}`);
    list.replaceChildren();
    if (!data.checkins.length) list.append(el("li", { class: "empty" }, "Nobody matches that search yet."));
    for (const c of data.checkins) {
      list.append(el("li", { class: `item st-${c.status}` },
        el("div", { class: "item-top" },
          el("span", { class: "item-title" }, `${c.name} · ${c.suburb}`),
          el("span", { class: "pill" }, STATUS_LABELS[c.status] || c.status)),
        c.note ? el("span", {}, c.note) : null,
        el("span", { class: "item-meta" }, `Updated ${timeAgo(c.updated_at)}`,
          c.example ? " " : "", c.example ? el("span", { class: "pill example" }, "example") : null)));
    }
  } catch (err) {
    list.replaceChildren(el("li", { class: "empty" }, err.message));
  }
}

async function loadMyCheckin() {
  const box = $("my-checkin");
  if (!state.user) { box.textContent = ""; return; }
  try {
    const data = await api("/api/checkins/me");
    box.textContent = data.checkin
      ? `Your current status: ${STATUS_LABELS[data.checkin.status]} (${timeAgo(data.checkin.updated_at)}).`
      : "You haven't checked in yet.";
  } catch (err) { box.textContent = ""; }
}

async function submitCheckin(event) {
  event.preventDefault();
  if (!requireLogin()) return;
  const status = document.querySelector('input[name="status"]:checked').value;
  try {
    await api("/api/checkins", { method: "POST", body: JSON.stringify({ status, note: $("ck-note").value }) });
    $("ck-note").value = "";
    toast("Checked in. People searching for you will see your status.");
    loadCheckins(); loadMyCheckin(); loadGauges();
  } catch (err) { toast(err.message, true); }
}

/* ---------- 3. help board ---------- */

let kindsFilled = false;
async function loadHelp() {
  const params = new URLSearchParams();
  if ($("hp-filter").value) params.set("status", $("hp-filter").value);
  const list = $("help-list");
  try {
    const data = await api(`/api/help?${params}`);
    if (!kindsFilled && data.kinds) {
      for (const [value, label] of Object.entries(data.kinds)) $("hp-kind").append(el("option", { value }, label));
      kindsFilled = true;
    }
    list.replaceChildren();
    if (!data.requests.length) list.append(el("li", { class: "empty" }, "No requests here right now."));
    for (const r of data.requests) list.append(helpItem(r));
  } catch (err) {
    list.replaceChildren(el("li", { class: "empty" }, err.message));
  }
}

function helpItem(r) {
  const me = state.user && state.user.id;
  const actions = el("div", { class: "item-actions" });
  if (r.status === "open" && r.requester_id !== me) {
    actions.append(el("button", { class: "btn btn-small btn-solid", type: "button", onclick: () => helpAction(r.id, "claim") }, "I'll help"));
  }
  if (r.status === "claimed" && me && (r.requester_id === me || r.volunteer_id === me)) {
    actions.append(el("button", { class: "btn btn-small", type: "button", onclick: () => helpAction(r.id, "complete") }, "Mark done"));
  }
  const statusText = r.status === "open" ? "Open" : r.status === "claimed" ? `Claimed by ${r.volunteer_name}` : "Done";
  return el("li", { class: `item${r.status === "done" ? " done" : ""}` },
    el("div", { class: "item-top" },
      el("span", { class: "item-title" }, `${r.kind_label} · ${r.suburb}`),
      el("span", { class: "pill" }, statusText)),
    el("span", {}, r.details),
    el("span", { class: "item-meta" }, `${r.requester_name} · ${r.people} ${r.people === 1 ? "person" : "people"} · ${timeAgo(r.created_at)}`,
      r.example ? " " : "", r.example ? el("span", { class: "pill example" }, "example") : null),
    actions);
}

async function helpAction(id, action) {
  if (!requireLogin()) return;
  try {
    await api(`/api/help/${encodeURIComponent(id)}/${action}`, { method: "POST" });
    toast(action === "claim" ? "Thank you. You're now the volunteer for this request." : "Marked as done.");
    loadHelp(); loadGauges();
  } catch (err) { toast(err.message, true); }
}

async function submitHelp(event) {
  event.preventDefault();
  if (!requireLogin()) return;
  const payload = {
    kind: $("hp-kind").value, suburb: $("hp-suburb").value,
    people: Number($("hp-people").value), details: $("hp-details").value,
  };
  try {
    await api("/api/help", { method: "POST", body: JSON.stringify(payload) });
    $("hp-details").value = "";
    toast("Request posted. Volunteers can now claim it.");
    loadHelp(); loadGauges();
  } catch (err) { toast(err.message, true); }
}

/* ---------- tabs and start-up ---------- */

function showTab(name) {
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
  for (const id of ["hazards", "safety", "help"]) $(`tab-${id}`).hidden = id !== name;
  if (name === "hazards" && state.map) setTimeout(() => state.map.invalidateSize(), 0);
  if (name === "safety") { loadCheckins(); loadMyCheckin(); }
  if (name === "help") loadHelp();
}

function fillSuburbs() {
  for (const select of document.querySelectorAll(".suburb-select")) {
    for (const name of Object.keys(SUBURBS)) select.append(el("option", { value: name }, name));
  }
  if (state.user && SUBURBS[state.user.suburb]) {
    for (const id of ["hz-suburb", "hp-suburb"]) $(id).value = state.user.suburb;
  }
}

function start() {
  $("version").textContent = `HighGround ${CONFIG.version}`;
  $("contacts").hidden = !(CONFIG.features && CONFIG.features.emergencyContacts);
  restoreSession();
  fillSuburbs();
  initMap();

  document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => showTab(t.dataset.tab)));
  document.querySelectorAll(".auth-tab").forEach((t) => t.addEventListener("click", () => setAuthMode(t.dataset.mode)));
  $("auth-form").addEventListener("submit", submitAuth);
  $("auth-cancel").addEventListener("click", () => $("auth-dialog").close());
  $("hazard-form").addEventListener("submit", submitHazard);
  $("checkin-form").addEventListener("submit", submitCheckin);
  $("help-form").addEventListener("submit", submitHelp);
  ["f-suburb", "f-type", "f-cleared"].forEach((id) => $(id).addEventListener("change", loadHazards));
  $("ck-filter").addEventListener("change", loadCheckins);
  let searchTimer;
  $("ck-search").addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = setTimeout(loadCheckins, 300); });
  $("hp-filter").addEventListener("change", loadHelp);

  loadGauges();
  loadHazards();
  loadMyCheckin();
  // Keep the situation fresh during an emergency: counters, plus the map and
  // lists on the open tab, every 20 seconds.
  setInterval(() => {
    loadGauges();
    if (!$("tab-hazards").hidden) loadHazards();
    if (!$("tab-safety").hidden) loadCheckins();
    if (!$("tab-help").hidden) loadHelp();
  }, 20000);
}

start();
