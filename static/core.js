/* KronSynq – grundfunktioner: DOM, API, belopp, dialoger. Ingen innerHTML med data (XSS-säkert). */
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  setAttrs(el, attrs);
  appendKids(el, kids);
  return el;
}
const SVGNS = "http://www.w3.org/2000/svg";
function s(tag, attrs, ...kids) {
  const el = document.createElementNS(SVGNS, tag);
  setAttrs(el, attrs);
  appendKids(el, kids);
  return el;
}
function setAttrs(el, attrs) {
  if (!attrs) return;
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.setAttribute("class", v);
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "value" && "value" in el && el.namespaceURI !== SVGNS) el.value = v;
    else if (k === "checked") el.checked = !!v;
    else if (k === "dataset") Object.assign(el.dataset, v);
    else if (v === true) el.setAttribute(k, "");
    else el.setAttribute(k, String(v));
  }
}
function appendKids(el, kids) {
  for (const k of kids.flat(Infinity)) {
    if (k === null || k === undefined || k === false) continue;
    el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  }
}

/* ---------- belopp ---------- */
const MINUS = "−", NBSP = " ";
function fmt(ore, opts = {}) {
  if (ore === null || ore === undefined) return "okänt";
  const neg = ore < 0;
  const o = Math.abs(Math.round(ore));
  const kr = Math.floor(o / 100), rest = o % 100;
  let t = String(kr).replace(/\B(?=(\d{3})+(?!\d))/g, NBSP);
  if (!(opts.whole && rest === 0)) t += "," + String(rest).padStart(2, "0");
  if (opts.plus && !neg && ore !== 0) t = "+" + t;
  return (neg ? MINUS : "") + t + (opts.unit === false ? "" : NBSP + "kr");
}
function fmtIn(ore) { // för inmatningsfält
  if (ore === null || ore === undefined) return "";
  return fmt(ore, { unit: false });
}
/* Tolka svensk eller engelsk beloppstext till heltal ören. Returnerar null för tomt. Kastar Error vid fel.
   Tusental ska stå i grupper om tre siffror och talet får ha ett decimaltecken. Samma regler som i app/money.py. */
function parseKr(str) {
  if (str === null || str === undefined) return null;
  let t = String(str).trim();
  if (!t) return null;
  t = t.replace(/[−–]/g, "-").replace(/(kr|sek|:-)$/i, "").trim();
  let neg = t.startsWith("(") && t.endsWith(")");
  if (neg) t = t.slice(1, -1).trim();
  else if (/^[-+]/.test(t)) { neg = t[0] === "-"; t = t.slice(1).trim(); }
  const m = /^([1-9]\d{0,2}(?:\.\d{3})+)(?:,(\d*))?$/.exec(t)  // 1.234 och 1.234,56
    || /^([1-9]\d{0,2}(?:,\d{3})+)\.(\d*)$/.exec(t)  // 1,234.56
    || /^([1-9]\d{0,2}(?:,\d{3}){2,})$/.exec(t)  // 1,234,567. En ensam grupp, 1,234, är ett svenskt decimaltal.
    || /^([1-9]\d{0,2}(?:\s+\d{3})+|[1-9]\d{0,2}(?:['’]\d{3})+|\d*)(?:[.,](\d*))?$/.exec(t);  // 1 234,56 och 1234.56
  const whole = m ? m[1].replace(/\D/g, "") : "";
  let dec = (m && m[2]) || "";
  if (!whole && !dec) throw new Error("Ogiltigt belopp – skriv t.ex. 1 234,50");
  let extra = 0;
  if (dec.length > 2) { extra = Number(dec[2]) >= 5 ? 1 : 0; dec = dec.slice(0, 2); }
  const v = Number(whole || "0") * 100 + Number(dec.padEnd(2, "0")) + extra;
  if (!Number.isSafeInteger(v) || v > 1e15) throw new Error("Beloppet är för stort");
  return neg && v ? -v : v;
}
const MONTHS = ["januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti", "september", "oktober", "november", "december"];
const MONTHS_SHORT = ["jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec"];
const monthName = (m) => MONTHS[m - 1];
const cap = (t) => t.charAt(0).toUpperCase() + t.slice(1);
const todayISO = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
function fmtDate(iso) { return iso ? iso.slice(0, 10) : ""; }
function amtSpan(ore, opts) { return h("span", { class: "amt" + (ore < 0 ? " neg" : "") }, fmt(ore, opts)); }

/* ---------- API ---------- */
const S = { csrf: null, user: null };
function matchRecord(row) {
  return {headers: {"If-Match": '"' + row.revision + '"'}, quiet: true};
}

async function saveSettings(current, changes) {
  const keys = Object.keys(changes);
  const _before = Object.fromEntries(keys.map(k => [k, current[k] ?? null]));
  const result = await api("PATCH", "/api/settings", {...changes, _before}, {quiet:true});
  // Bara de sparade fälten har uppdaterats i formuläret.
  for (const k of keys) current[k] = result.settings[k];
  return true;
}

async function api(method, path, body, opts = {}) {
  const headers = {};
  let payload;
  if (opts.raw) { payload = opts.raw; headers["Content-Type"] = "application/octet-stream"; }
  else if (body !== undefined) { payload = JSON.stringify(body); headers["Content-Type"] = "application/json"; }
  if (method !== "GET" && S.csrf) headers["X-CSRF-Token"] = S.csrf;
  Object.assign(headers, opts.headers || {});
  let res;
  try {
    res = await fetch(path, { method, headers, body: payload, credentials: "same-origin" });
  } catch (e) {
    toast("Ingen kontakt med servern.", true);
    throw e;
  }
  if (res.headers.get("X-KronSynq-Export-Warning") === "1")
    toast("Excel-filen saknar några osynliga tecken. Se bladet ÄNDRA!! för berörda celler.", true);
  if (res.headers.get("X-KronSynq-Export-Notes"))
    toast("Vissa uppgifter visas på annat sätt eller saknas i Excel. Läs bladet ÄNDRA!! i den nedladdade filen.", true);
  const ct = res.headers.get("Content-Type") || "";
  const data = ct.includes("json") ? await res.json() : await res.blob();
  if (!res.ok) {
    const err = new Error((data && data.error) || `Fel ${res.status}`);
    err.status = res.status; err.data = data;
    if (res.status === 401 && !opts.noAuthRedirect) { S.csrf = null; showAuth(); }
    if (!opts.quiet) toast(err.message, true);
    throw err;
  }
  return data;
}

/* ---------- UI-hjälp ---------- */
function toast(msg, err = false) {
  const t = h("div", { class: "toast" + (err ? " err" : ""), role: err ? "alert" : "status" }, msg);
  $("#toasts").append(t);
  setTimeout(() => t.remove(), err ? 6000 : 2600);
}
function dialog(title, body, buttons = [], opts = {}) {
  const d = h("dialog", { "aria-label": title, class: opts.wide ? "wide" : null });
  const close = () => { d.close(); d.remove(); };
  const foot = h("div", { class: "d-foot" });
  let dirty = false;
  if (buttons.some(b => /^(Spara|Lägg till|Skapa|Uppdatera)/.test(b.label))) {
    for (const event of ["input","change"]) d.addEventListener(event, () => { dirty = true; });
  }
  async function dismiss() {
    if (foot.querySelector("[aria-busy=true]")) return;
    if (!dirty || await confirmDialog("Osparade ändringar", "Om du stänger nu försvinner dina ändringar.", "Stäng utan att spara", true)) close();
  }
  for (const b of buttons) {
    foot.append(h("button", {
      class: "btn " + (b.cls || ""), type: b.submit ? "submit" : "button",
      onclick: async (e) => {
        e.preventDefault();
        const button=e.currentTarget;
        $(".dialog-error",d)?.remove();
        button.disabled=true; button.setAttribute("aria-busy","true");
        try {
          const r = b.onClick ? await b.onClick(close) : undefined;
          if (r !== false && !b.keepOpen) close();
        } catch (err) {
          let alert=$(".dialog-error",d);
          if(!alert){alert=h("p",{class:"dialog-error neg",role:"alert"});foot.prepend(alert);}
          alert.textContent=err.message;
        } finally {button.disabled=false; button.removeAttribute("aria-busy");}
      },
    }, b.label));
  }
  d.append(h("div", { class: "d-head" }, h("h2", null, title), h("button", { class: "btn ghost icon", "aria-label": "Stäng", onclick: dismiss }, "✕")),
    h("div", { class: "d-body" }, body));
  if (buttons.length) d.append(foot);
  d.addEventListener("cancel", (e) => { e.preventDefault(); dismiss(); });
  d.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target.tagName === "INPUT" && e.target.type !== "checkbox") {
      const prim = $(".d-foot .primary", d); if (prim) { e.preventDefault(); prim.click(); }
    }
  });
  document.body.append(d);
  d.showModal();
  const first = $("input:not([type=checkbox]):not([readonly]), select, textarea", d);
  if (first && !opts.noFocus) first.focus();
  return { el: d, close };
}
function confirmDialog(title, text, okLabel = "OK", danger = false, cancelLabel = "Avbryt") {
  return new Promise((resolve) => {
    const finish=value=>close=>{close();resolve(value);return false;};
    const dd = dialog(title, h("p", null, text), [
      { label: cancelLabel, onClick: finish(false) },
      { label: okLabel, cls: danger ? "primary danger" : "primary", onClick: finish(true) },
    ], { noFocus: true });
    dd.el.addEventListener("close", () => resolve(false));
  });
}
function field(label, input, opts = {}) {
  return h("label", { class: "field" + (opts.cls ? " " + opts.cls : "") }, label, input);
}
function amountInput(ore, attrs = {}) {
  return h("input", { type: "text", inputmode: "decimal", autocomplete: "off", class: "amt", value: fmtIn(ore), ...attrs });
}
function readAmount(input, { allowEmpty = true } = {}) {
  const v = parseKr(input.value);
  if (v === null && !allowEmpty) throw new Error("Ange ett belopp");
  return v;
}
function select(options, value, attrs = {}) {
  const el = h("select", attrs, options.map(([v, l]) => h("option", { value: v }, l)));
  el.value = value ?? "";
  return el;
}
function showFormula(f) {
  if (!f) return;
  const rows = (f.terms || []).map((t) => h("tr", null, h("td", null, t.sign === "-" ? MINUS : "+"), h("td", null, t.label), h("td", { class: "r" }, amtSpan(t.amount))));
  dialog(f.name, h("div", { class: "formula" }, h("div", { class: "ftext" }, f.text),
    rows.length ? h("table", null, h("tbody", null, rows), h("tfoot", null, h("tr", null, h("td"), h("td", null, "="), h("td", { class: "r" }, amtSpan(f.result))))) : null),
  [{ label: "Stäng", cls: "primary" }], { noFocus: true });
}
function fxBtn(f, label = "formel") {
  return h("button", { class: "fxbtn", type: "button", title: f ? f.text : "", "aria-label": "Visa formel: " + (f ? f.name : ""), onclick: (e) => { e.stopPropagation(); showFormula(f); } }, label);
}
function download(blob, name) {
  const a = h("a", { href: URL.createObjectURL(blob), download: name });
  document.body.append(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
}
function readFile(file) {
  return new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(r.result); r.onerror = rej; r.readAsArrayBuffer(file); });
}

// Endast visningsval. Vid nekad lagring gäller valet tills fliken laddas om.
const temporaryPreferences = new Map();
function readPreference(key) {
  if (temporaryPreferences.has(key)) return temporaryPreferences.get(key);
  try { return localStorage.getItem(key); } catch { return null; }
}
function writePreference(key, value) {
  try {
    localStorage.setItem(key, value);
    temporaryPreferences.delete(key);
    return true;
  } catch {
    temporaryPreferences.set(key, value);
    return false;
  }
}

/* ---------- tema ---------- */
const THEMES = {
  system: { label: "Följ systemet", group: "Standard" },
  light: { label: "Ljust", group: "Standard" },
  dark: { label: "Mörkt", group: "Standard" },
  y2k: { label: "Y2K Cyber", group: "Med ⚡ Effekter som tillval", effects: true },
  synth: { label: "Synthwave", group: "Med ⚡ Effekter som tillval", effects: true },
  aurora: { label: "Aurora", group: "Med ⚡ Effekter som tillval", effects: true },
  midnatt: { label: "Midnatt (mörkt)", group: "Färgteman" },
  skog: { label: "Skog (mörkt)", group: "Färgteman" },
  nordic: { label: "Nordic (ljust)", group: "Färgteman" },
  papper: { label: "Papper (ljust)", group: "Färgteman" },
};
const knownTheme = (t) => Object.keys(THEMES).includes(t) ? t : "system";
const effectsWanted = () => readPreference("kronsynq-effects") === "on";
function applyTheme(t) {
  const root = document.documentElement, theme = knownTheme(t);
  if (theme === "system") delete root.dataset.theme;
  else root.dataset.theme = theme;
  root.toggleAttribute("data-effects", !!THEMES[theme].effects && effectsWanted());
}
function currentTheme() { return knownTheme(readPreference("kronsynq-theme")); }
function chooseTheme(t) {
  // Ett valt färgtema stannar i knappens ordning tills ett annat färgtema väljs.
  if (THEMES[t].group !== "Standard") writePreference("kronsynq-own-theme", t);
  const kept = writePreference("kronsynq-theme", t);
  applyTheme(t);
  window.dispatchEvent(new Event("themechange"));
  return kept;
}
function chooseEffects(on) {
  const kept = writePreference("kronsynq-effects", on ? "on" : "off");
  applyTheme(currentTheme());
  return kept;
}
function nextTheme() {
  const own = knownTheme(readPreference("kronsynq-own-theme"));
  const order = [...new Set(["system", "light", "dark", own])];
  return order[(order.indexOf(currentTheme()) + 1) % order.length];
}
applyTheme(currentTheme());
