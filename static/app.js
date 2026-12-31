/* KronSynq – inloggning, router och månadsvy. */
"use strict";

const INCOME_KINDS = ["net_salary", "other_income", "benefit"];
const SECTIONS = [
  { key: "fixed", title: "Fasta räkningar", kinds: ["bill"], add: "bill" },
  { key: "loans", title: "Lån", kinds: ["debt_payment"], add: "debt_payment" },
  { key: "subs", title: "Abonnemang", kinds: ["card_sub"], add: "card_sub" },
  { key: "autogiro", title: "Autogiro", kinds: ["autogiro"], add: "autogiro" },
  { key: "savings", title: "Sparande", kinds: ["savings_transfer"], add: "savings_transfer" },
  { key: "allocs", title: "Avsättningar till reserver", kinds: ["reserve_alloc"], add: "reserve_alloc" },
  { key: "cash", title: "Betalningar ur reserv och kortfakturor", kinds: ["reserve_payment", "card_invoice"], add: "reserve_payment",
    note: "Räknas i kassaflödet men belastar inte disponibelt (kostnaden är redan budgeterad)." },
];
const BILL_KINDS = SECTIONS.filter(s => !["allocs", "cash"].includes(s.key)).flatMap(s => s.kinds);
const KINDS = {
  net_salary: "Utbetald lön", other_income: "Övrig nettoinkomst", benefit: "Bidrag", bill: "Fast räkning", debt_payment: "Lånebetalning",
  card_sub: "Abonnemang", autogiro: "Autogiro", savings_transfer: "Sparöverföring", reserve_alloc: "Avsättning till reserv",
  reserve_payment: "Betalning ur reserv", card_invoice: "Kreditkortsfaktura",
};
const METHOD_LABEL = { "": "—", autogiro: "Autogiro", "e-faktura": "E-faktura", kort: "Kort", kreditkort: "Kreditkort", swish: "Swish", manuell: "Manuell", "övrigt": "Övrigt" };
const ACC_KIND = { isk:"ISK / fonder", bank: "Bankkonto", savings: "Sparkonto", child_savings: "Barnsparande", reserve: "Reserv" };
const ST = { year: null, month: null, mode: "budget", data: null };

/* ---------- inloggning ---------- */
async function boot() {
  $("#theme-btn").addEventListener("click", () => {
    const next = nextTheme();
    chooseTheme(next);
    toast({ system: "Tema: följer systemet", light: "Tema: ljust", dark: "Tema: mörkt" }[next] || `Tema: ${THEMES[next].label}`);
  });
  $("#logout-btn").addEventListener("click", async () => { await api("POST", "/api/logout", {}).catch(() => {}); S.csrf = null; showAuth(); });
  window.addEventListener("hashchange", route);
  window.addEventListener("focus", refreshPaymentDay);
  document.addEventListener("visibilitychange", refreshPaymentDay);
  const st = await api("GET", "/api/state");
  $("#version").textContent = st.version;
  if (st.logged_in) { S.csrf = st.csrf; S.user = st.username; startApp(); }
  else showAuth(st.needs_setup);
}

async function showAuth(needsSetup) {
  if (needsSetup === undefined) {
    try { needsSetup = (await api("GET", "/api/state", undefined, { quiet: true })).needs_setup; } catch { needsSetup = false; }
  }
  $("#top").classList.add("hidden");
  const main = $("#main");
  const user = h("input", { name: "username", autocomplete: "username", required: true, minlength: 3, maxlength: 60 });
  const pw = h("input", { name: "password", type: "password", autocomplete: needsSetup ? "new-password" : "current-password", required: true });
  const pw2 = needsSetup ? h("input", { type: "password", autocomplete: "new-password", required: true }) : null;
  const err = h("p", { class: "neg", role: "alert" });
  const form = h("form", {
    onsubmit: async (e) => {
      e.preventDefault(); err.textContent = "";
      if (needsSetup && pw.value !== pw2.value) { err.textContent = "Lösenorden matchar inte."; return; }
      try {
        const r = await api("POST", needsSetup ? "/api/setup" : "/api/login", { username: user.value.trim(), password: pw.value }, { quiet: true, noAuthRedirect: true });
        S.csrf = r.csrf; S.user = r.username; startApp();
      } catch (ex) { err.textContent = ex.message; }
    },
  },
  field("Användarnamn", user), field("Lösenord" + (needsSetup ? " (minst 10 tecken)" : ""), pw),
  needsSetup ? field("Upprepa lösenord", pw2) : null, err,
  h("button", { class: "btn primary", type: "submit" }, needsSetup ? "Skapa konto och logga in" : "Logga in"));
  main.replaceChildren(h("div", { class: "auth" }, h("div", { class: "card" },
    h("img", {class:"auth-mark", alt:"", width:56, height:56, src:"/icon.svg"}),
    h("h1", null, needsSetup ? "Välkommen till KronSynq" : "Logga in"),
    needsSetup ? h("p", { class: "muted" }, "Första start: skapa ditt lokala konto. Det finns inget standardlösenord.") : null,
    form, h("p", {class:"version-label"}, "KronSynq · Version " + $("#version").textContent))));
  user.focus();
}

function startApp() {
  $("#top").classList.remove("hidden");
  const now = new Date();
  ST.year = ST.year || now.getFullYear();
  ST.month = ST.month || now.getMonth() + 1;
  if (!location.hash || location.hash === "#/") location.hash = `#/manad/${ST.year}/${ST.month}`;
  else route();
}

const VIEWS = {};
let ROUTE_TOK = 0;
const stale = (tok) => tok !== ROUTE_TOK;
async function route() {
  if (!S.csrf) return;
  $("#main").classList.remove("compact");
  const parts = location.hash.replace(/^#\/?/, "").split("/");
  const v = parts[0] || "manad";
  $$("#tabs a").forEach((a) => { if (a.dataset.v === v) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
  if (v !== ST.view || (parts[1] && (+parts[1] !== ST.year || +parts[2] !== ST.month))) ST.filter = 0;
  if (v !== ST.view) ST.mode = "budget";
  ST.view = v;
  const fn = VIEWS[v] || VIEWS.manad;
  const tok = ++ROUTE_TOK;
  try { await fn(parts.slice(1), tok); } catch (e) { if (e.status !== 401) { console.error(e); $("#main").replaceChildren(h("div", { class: "warn" }, "Kunde inte visa sidan: " + e.message)); } }
}

/* ---------- månadsvy ---------- */
function incomeView() { return location.hash.split("/")[1] === "inkomster"; }
function subscriptionsView() { return location.hash.split("/")[1] === "abonnemang"; }
function gotoPeriod(y, m) {
  const view = subscriptionsView() ? "abonnemang" : incomeView() ? "inkomster" : "manad";
  location.hash = `#/${view}/${y}/${m}`;
}

function selectPeriod(args) {
  if (args[0] && args[1]) { ST.year = Number(args[0]); ST.month = Number(args[1]); }
  for (const v of ["ar","konton"]) {
    const link=$("#tabs a[data-v="+v+"]");
    if(link) link.href="#/"+v+"/"+ST.year;
  }
  for (const v of ["manad", "inkomster", "abonnemang"]) $(`#tabs a[data-v=${v}]`).href = `#/${v}/${ST.year}/${ST.month}`;
}

VIEWS.inkomster = VIEWS.manad = async (args, tok) => {
  selectPeriod(args);
  const d = await api("GET", `/api/month/${ST.year}/${ST.month}`);
  if (stale(tok)) return;
  renderMonth(d);
};

function gotoMonth(y,m) { openBudgetRow(y,m); }

let rowTarget;
function openBudgetRow(year,month,target={}) {
  const view = target.kind==="gross" || INCOME_KINDS.includes(target.kind) ? "inkomster" : "manad";
  ST.filter=0;
  ST.mode="budget";
  const hash="#/"+view+"/"+year+"/"+month;
  rowTarget={...target,hash};
  if (location.hash===hash) route();
  else location.hash=hash;
}

function revealTarget(d) {
  const target=rowTarget;
  rowTarget=null;
  if (!target || target.hash!==location.hash) return;
  const normalize=name=>name?.trim().toLocaleLowerCase("sv").replace(/\s+/g," ");
  const row=d.items.find(i=>i.id===target.id) ||
    (target.section==="subs" && d.items.find(i=>(i.kind==="card_sub" || i.subscription_id) &&
      normalize(i.label)===normalize(target.label) && (i.paid || i.actual!=null || i.budget || i.subscription_id))) ||
    d.items.find(i=>i.label===target.label && (!target.kind || i.kind===target.kind));
  const shortcut=target.kind==="gross" ? "gross" : target.label==="Levnadsbudget" ? "living_budget" :
    row?.kind==="reserve_alloc" && d.accounts.some(a=>a.id===row.account_id && a.simple_transport) ? "transport" : null;
  const nodes=shortcut ? $$('[data-fk="'+shortcut+'"]') : row ? $$('#m-body [data-id="'+row.id+'"]') :
    target.section ? $$('#m-body details[data-section="'+CSS.escape(target.section)+'"] summary') : [];
  for (const node of nodes) {
    for (let parent=node.closest("details");parent;parent=parent.parentElement?.closest("details")) parent.open=true;
  }
  const visible=nodes.find(el=>el.getClientRects().length);
  if (!visible) return;
  syncGroupButton();
  visible.classList.add("found-row");
  const focus=target.column ? $('[data-col="'+CSS.escape(target.column)+'"]',visible) || $(".open",visible) : null;
  if (!visible.matches("input,summary")) visible.tabIndex=-1;
  (focus || visible).focus({preventScroll:true});
  visible.scrollIntoView({block:"center"});
  setTimeout(()=>visible.classList.remove("found-row"),4000);
}

function monthOptions(d) {
  const actions=h("div",{class:"month-options"});
  const menu=dialog("Månadsval · "+periodName([d.year,d.month]), actions);
  function add(label,action) {
    actions.append(h("button",{class:"btn",onclick:()=>{menu.close(); action();}},label));
  }
  if (matchMedia("(max-width: 600px)").matches) {
    add("Idag",()=>$(".period-tools .today").click());
    if (!incomeView() && d.has_schedules) add("Synka abonnemang",()=>syncSubscriptions(ST.data));
  }
  if (d.available.length>1) add("Komplettera",()=>createMonth(d.year,d.month,d.prev));
  add("Ändra belopp framåt",()=>forwardMonth(ST.data));
  add("Rensa månad",()=>clearMonth(d));
  actions.append(h("details",null,h("summary",null,"Vad kan jag ångra?"),
    h("p",null,"Ångra senaste sparar upp till tio steg per startmånad för rader, belopp, status och rensning. Ändringar framåt ångras tillsammans där du började. Nyare ändringar kan stoppa ångringen."),
    h("p",null,"Kopiering och Excel-import har egna knappar för att ångra."),
    h("p",null,"Kontoändringar och byten av betalningsperiod ligger utanför månadshistoriken. För att få tillbaka hela det tidigare läget krävs en säkerhetskopia. Återställning ersätter hela databasen.")));
}

function currentPeriod(d) {
  return ["inkomster", "manad"].includes(location.hash.split("/")[1]) && d.year === ST.year && d.month === ST.month;
}

// En flik kan stå kvar över midnatt. Byt inte ut en pågående inmatning.
let paymentTimer, checkingDay=false;
function watchPaymentDay() {
  clearTimeout(paymentTimer);
  // Använd serverns dygnsgräns även om telefonen är i en annan tidszon.
  const delay=ST.data?.next_day*1000-Date.now()+2000;
  paymentTimer=setTimeout(refreshPaymentDay, delay>0 ? Math.min(delay, 26*3600000) : 60000);
}
async function refreshPaymentDay() {
  const d=ST.data, token=ROUTE_TOK;
  if (checkingDay || !S.csrf || !d?.exists || !currentPeriod(d) || document.hidden) return;
  const editing=()=>!!$("dialog[open]") || document.activeElement?.matches("input,textarea,select,[contenteditable]");
  clearTimeout(paymentTimer);
  if (editing()) {
    paymentTimer=setTimeout(refreshPaymentDay,30000);
    return;
  }
  checkingDay=true;
  try {
    const next=await api("GET","/api/month/"+d.year+"/"+d.month,undefined,{quiet:true});
    if (stale(token) || d!==ST.data) return;
    if (editing()) {
      paymentTimer=setTimeout(refreshPaymentDay,30000);
      return;
    }
    if (d.today!==next.today) renderMonth(next);
    else watchPaymentDay();
  } catch {
    if (S.csrf && d===ST.data) paymentTimer=setTimeout(refreshPaymentDay,60000);
  } finally { checkingDay=false; }
}

async function syncSubscriptions(d) {
  const r = await api("POST", `/api/month/${d.year}/${d.month}/sync-subs`, {});
  const n = r.result.added;
  if (r.result.warnings?.length) {
    dialog("Kontrollera betalningsscheman",h("div",null,h("p",null,"Tillagda debiteringar – "+n),
      r.result.warnings.map(text=>h("p",null,text))),[{label:"Stäng"}]);
  } else toast(n ? `${n} ${n === 1 ? "debitering tillagd" : "debiteringar tillagda"}` : "Inga nya debiteringar att lägga till.");
  renderMonth(r);
}

function renderMonth(d) {
  if(location.hash.startsWith("#/konton") && d.year===ST.year) return route();
  if (subscriptionsView() && d.year === ST.year && d.month === ST.month) return route();
  if (!currentPeriod(d)) return;
  const incomes = incomeView();
  $("#main").classList.remove("compact");
  const expandedAccounts=ST.data?.year===d.year && ST.data.month===d.month ?
    $$(".reserve-card[open]").map(el=>el.dataset.account) : [];
  ST.data = d;
  watchPaymentDay();
  const focusKey = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.fk : null;
  const main = $("#main");
  const title = `${cap(monthName(d.month))} ${d.year}`;
  const tb = h("div", { class: "toolbar period-tools" },
    h("div", { class: "monthpick" },
      h("button", { class: "btn icon", "aria-label": "Föregående månad", disabled: d.prev.year < 1900, onclick: () => gotoPeriod(d.prev.year, d.prev.month) }, "◀"),
      h("h1", { class: "label", style: null }, title),
      h("button", { class: "btn icon", "aria-label": "Nästa månad", disabled: d.next.year > 2200, onclick: () => gotoPeriod(d.next.year, d.next.month) }, "▶")),
    d.exists ? h("button",{class:"btn month-options-button","aria-label":"Månadsval",onclick:()=>monthOptions(ST.data)},"Månadsval") : null,
    h("button", { class: "btn today"+(d.exists?" in-menu":""), onclick: () => { const n = new Date(); gotoPeriod(n.getFullYear(), n.getMonth() + 1); } }, "Idag"),
    h("div", { class: "spacer" }),
    d.exists && !incomes ? h("div", { class: "seg", role: "group", "aria-label": "Visa" },
      h("button", { "aria-pressed": String(ST.mode === "budget"), onclick: () => { ST.mode = "budget"; renderMonth(ST.data); } }, "Budget"),
      h("button", { "aria-pressed": String(ST.mode === "cash"), onclick: () => { ST.mode = "cash"; renderMonth(ST.data); } }, "Kassaflöde")) : null,
    h("button",{id:"undo-change",class:"btn",hidden:true}),
    d.can_undo ? h("button",{class:"btn",onclick:()=>undoCopy(ST.data).catch(()=>{})},"Ångra kopiering") : null,
    d.exists && d.next.year <= 2200 ? h("button", { class: "btn copy-next",
      "aria-label":"Kopiera "+(incomes?"hela månaden ":"")+"till "+monthName(d.next.month)+(d.year<2200?" eller hela "+(d.year+1):""),
      onclick: () => createMonth(d.next.year, d.next.month, { year: d.year, month: d.month }) },
      incomes?"Kopiera hela månaden":"Kopiera",
      h("span",{class:incomes?"copy-from":null}," till "+monthName(d.next.month)),
      h("span",{class:"copy-from"},d.year<2200?" eller hela "+(d.year+1):""),h("span",{class:"copy-arrow"}," →")) : null,
    !incomes && d.exists && d.has_schedules ? h("button", { class: "btn sync-subs in-menu", "aria-label":"Synka abonnemang", title: "Lägg in månadens abonnemangsdebiteringar", onclick: () => syncSubscriptions(ST.data) }, "Synka", h("span",null,"abonnemang"), h("span",{class:"short"},"schema")) : null);
  if (!d.exists) {
    const src = d.prev.exists ? d.prev : d.copy_source || (d.available.length ? d.prev : null);
    main.replaceChildren(calendarBar(d),tb, h("div", { class: "card" },
      h("h2", null, `Ingen budget för ${monthName(d.month)} ${d.year} ännu`),
      h("p", { class: "muted" }, "Kopiera återkommande poster från en tidigare månad. Betaldstatus och utfall kopieras aldrig och befintlig historik skrivs inte över."),
      h("div", { class: "row" },
        src ? h("button", { class: "btn primary", onclick: () => createMonth(d.year, d.month, src) }, `Kopiera budget…`) : null,
        h("button", { class: "btn" + (src ? "" : " primary"), onclick: () => createMonth(d.year, d.month, null) }, "Skapa tom månad"),
        h("a", { class: "btn", href: "#/import" }, "Importera Excel"))));
    paintCalendar(d);
    return;
  }
  const parts = [calendarBar(d),tb, h("div", { id: "m-sum" }), h("div", { id: "m-body" })];
  main.replaceChildren(...parts);
  renderSummary(d);
  for (const card of $$(".reserve-card")) if (expandedAccounts.includes(card.dataset.account)) card.open=true;
  const body = $("#m-body");
  if (incomes) body.replaceChildren(...incomeSections(d));
  else if (ST.mode === "cash") body.replaceChildren(renderCashflow(d));
  else {
    const groups=SECTIONS.map(sec=>renderSection(d,sec)).filter(Boolean);
    if (!groups.length && ST.filter) groups.push(h("p",{class:"info",role:"status"},
      ["","Inga obetalda poster.","Inga betalda poster.","Inga kommande autogiron.","Inga automatiskt medräknade autogiron."][ST.filter]," ",
      h("button",{class:"btn",onclick:()=>{ST.filter=0;renderMonth(ST.data);}},"Visa alla poster")));
    body.replaceChildren(...groups,renderMonthNote(d));
  }
  revealTarget(d);
  syncGroupButton();
  if (focusKey) { const el = $(`[data-fk="${CSS.escape(focusKey)}"]`); if (el) el.focus(); }
}

function renderSummary(d) {
  paintCalendar(d);
  const active = document.activeElement;
  const key = $("#m-sum").contains(active) && active.dataset.fk;
  const text = key && active.value;
  const position = key && active.selectionStart;
  updateSummary(d);
  // Ett svar på föregående inmatning kan komma efter att man börjat i nästa fält.
  if (key) {
    const next = $("#m-sum [data-fk='" + CSS.escape(key) + "']");
    if (next && !active.readOnly) {
      next.value = text;
      next.focus({preventScroll:true});
      if (position != null) next.setSelectionRange(position, active.selectionEnd);
    }
  }
}

function updateSummary(d) {
  const sm = d.summary, f = sm.formulas;
  if (incomeView()) {
    $("#m-sum").replaceChildren(incomeSummary(d));
    return;
  }
  if (ST.mode==="cash") {
    $("#m-sum").replaceChildren(...sm.warnings.filter(w=>!w.acked && w.type!=="reserve_unknown").map(w=>renderWarning(d,w)));
    return;
  }
  const hero = h("div", { class: "hero" },
    tile("Kvar att betala själv", sm.remaining,
      sm.auto_pending ? "Dras automatiskt senare · "+fmt(sm.auto_pending) :
        sm.unpaid_count ? sm.unpaid_count+(sm.unpaid_count===1?" obetald post":" obetalda poster") : "Inget kvar att bocka av",
      f.remaining),
    tile(sm.disposable<0?"Kvar att leva för · Underskott":"Kvar att leva för", sm.disposable, `Disponibelt efter reserver · ${fmt(sm.disposable_per_week)}/vecka (${sm.weeks} v)`, f.disposable),
    tile("Kan sparas extra", sm.extra, `Efter levnadsbudget ${fmt(sm.living_budget)} (${fmt(sm.per_week)}/vecka)`, f.extra));
  if (sm.disposable>=0) hero.children[1].classList.add("surplus");
  if (sm.unpaid_count) {
    $(".t-value",hero).replaceWith(h("button",{class:"t-value amount-link",type:"button",
      "aria-label":"Visa kvar att betala själv, "+fmt(sm.remaining), onclick:()=>{
        ST.filter=1;
        renderMonth(ST.data);
        const first=$(".payment-tools [aria-pressed=true]");
        first?.focus({preventScroll:true});
        first?.scrollIntoView({block:"center"});
      }},fmt(sm.remaining),h("span",{class:"show-unpaid"},"Visa obetalda")));
  }
  if (sm.auto_pending) hero.classList.add("has-upcoming");
  const warns = sm.warnings.filter(w=>!w.acked && (w.type!=="reserve_unknown" || !d.accounts.some(a=>a.id===w.account_id && a.overview))).map((w) => renderWarning(d, w));
  const cell = (k, v, fx, extra) => h("div", null, h("div", { class: "k" }, k, fx ? fxBtn(fx, "ƒ") : null), extra || h("div", { class: "v" }, amtSpan(v)));
  const mobile=monthMobile.matches;
  const compact = mobile || compactMode();
  const grid = h("div", { class: "sumgrid", "aria-label": "Månadens summor" },
    cell(h("a",{href:"#/inkomster/"+d.year+"/"+d.month},"Nettoinkomster"), sm.income_total, f.income),
    cell("Räkningar", sm.bills_total, f.bills),
    cell("Transport", sm.allocs.transport, f.transport, allocationControl(d,"transport","Transport")),
    cell("Skattereserv · linser", sm.allocs.tax, f.tax, allocationControl(d,"tax","Skattereserv")),
    cell("Levnadsbudget", 0, mobile ? null : f.per_week, monthInput(d, "living_budget", "Levnadsbudget")));
  if (mobile || !compact) grid.append(
    cell("Varav lån", sm.loans, f.loans),
    cell("Kvar efter räkningar", sm.left, f.left),
    cell("Utfall räkningar", sm.actual_bills, f.actual_bills, h("div", { class: "v" }, sm.actual_count ? amtSpan(sm.actual_bills) : h("span", { class: "muted" }, "ej angivet"))));
  if ((mobile || !compact) && sm.auto_total) grid.append(cell("Medräknade autogiron",sm.auto_total,f.auto_total));
  if ((mobile || !compact) && sm.auto_pending) grid.append(cell("Kommande autogiro",sm.auto_pending,f.auto_pending));
  if (mobile) grid.append(
    cell("Kvar att leva för per vecka", sm.disposable_per_week, f.disposable_per_week),
    cell("Levnadsbudget per vecka", sm.per_week, f.per_week));
  const expanded=$("#m-sum .overview-grid")?.open ?? false;
  const opened=$$("#m-sum .reserve-card").map(el=>el.open);
  $("#main").classList.toggle("compact",compact);
  $("#m-sum").replaceChildren(hero, ...warns,
    mobile ? h("details", {class:"overview-grid",open:expanded},
      h("summary",null,"Månadens belopp"),grid):grid,reservePanel(d), ST.mode==="budget"?payments(d):"");
  syncGroupButton();
  $$("#m-sum .reserve-card").forEach((el,i)=>{el.open=!!opened[i];});
}

function tile(label, ore, sub, f) {
  return h("div", { class: "tile" }, h("div", { class: "t-label" }, label), h("div", { class: "t-value" + (ore < 0 ? " neg" : "") }, fmt(ore)),
    h("div", { class: "t-sub" }, sub), f ? h("div", { class: "fx" }, fxBtn(f)) : null);
}

function renderWarning(d, w) {
  if (w.type==="same_account") {
    const item=d.items.find(i=>i.id===w.item_id);
    return h("div",{class:"warn",role:"alert"},w.text," ",
      h("button",{class:"btn",onclick:()=>itemDialog(d,item)},"Kontrollera sparrad"));
  }
  const acc = d.accounts.find((a) => a.id === w.account_id);
  if (w.type==="reserve_booked_shortage") {
    const pending=d.items.filter(i=>w.pending_ids.includes(i.id));
    return h("div",{class:"warn",role:"alert"},
      h("strong",null,w.account+" har negativt bokfört saldo "+fmt(w.balance)+". "),
      pending.length
        ? (pending.length===1?"En avsättning":"Avsättningar")+" på "+fmt(w.pending)+" väntar på bekräftelse. Markera bara överföringar som är gjorda."
        : "Kontrollera tidigare överföringar och saldot på kontot.",
      h("div",{class:"row"},pending.map(i=>h("button",{class:"btn",onclick:()=>itemDialog(d,i)},
        pending.length===1?"Kontrollera avsättning":i.label+" · "+fmt(i.eff))),
        !pending.length && acc?.overview ? h("button",{class:"btn",onclick:()=>reconcile(d,acc)},"Stäm av saldo"):null));
  }
  const payItems = d.items.filter((i) => i.kind === "reserve_payment" && i.account_id === w.account_id);
  const checked = acc?.overview?.current?.check != null;
  const btns = [
    checked ? h("button",{class:"btn",onclick:()=>reconcile(d,acc)},"Kontrollera avstämning") :
      acc?.opening != null ? h("button",{class:"btn",onclick:()=>reconcile(d,acc)},"Stäm av saldo") :
      h("button", { class: "btn", onclick: () => openingDialog(acc, d) }, "Ange ingångssaldo"),
    !acc?.archived && !checked && w.type === "reserve_shortage" && payItems[0] ? h("button", { class: "btn", onclick: async e => {
      const button = e.currentTarget;
      button.disabled = true;
      try {
        const r = await itemRequest(payItems[0], "POST", {shortage:w.shortage}, "/cover-shortage");
        renderMonth(r);
        toast("Underskottet täcks från disponibelt");
      } catch { button.disabled = false; }
    } }, "Täck från disponibelt") : null,
    w.type==="reserve_unknown" ? h("button",{class:"btn ghost",onclick:async()=>{
      await api("PATCH","/api/accounts/"+acc.id,{budget_only:true}, {...matchRecord(acc),quiet:false});
      renderMonth(await api("GET","/api/month/"+d.year+"/"+d.month));
    }},"Följ endast budgeten") :
    h("button", { class: "btn ghost", onclick: async () => { let r; for (const i of payItems) r = await itemRequest(i, "PATCH", {ack:true}); if (r) renderMonth(r); } }, w.type === "reserve_shortage" ? "Behåll negativt" : "Fråga inte igen"),
  ];
  return h("div", { class: "warn", role: "alert" }, h("strong", null, w.type === "reserve_shortage" ? "Underskott i reserv: " : "Valfri saldouppföljning · "), checked ? w.account + " har ett negativt avstämt slutsaldo. Kontrollera avstämningen innan du gör fler avsättningar." : w.text, h("div", { class: "row", style: null }, btns));
}

function openingDialog(acc, d) {
  if (!acc) return;
  const amt = amountInput(acc.opening);
  const y = h("input", { type: "number", min: 1900, max: 2200, value: acc.opening_year || d.year });
  const m = select(MONTHS.map((n, i) => [i + 1, cap(n)]), acc.opening_month || d.month);
  dialog(`Ingångssaldo – ${acc.name}`, h("div", null,
    h("p", { class: "muted" }, "Saldot gäller vid början av vald månad. Lämna tomt för okänt."),
    h("div", { class: "grid2" }, field("Saldo", amt), field("År", y), field("Månad", m))), [
    { label: "Avbryt" },
    { label: "Spara", cls: "primary", onClick: async () => {
      await api("PATCH", `/api/accounts/${acc.id}`, { opening: readAmount(amt), budget_only:false, opening_year: Number(y.value), opening_month: Number(m.value) }, matchRecord(acc));
      if (location.hash.startsWith("#/manad")) renderMonth(await api("GET", `/api/month/${ST.year}/${ST.month}`)); else route();
    } }]);
}

// Betalsättet är samma fält i månaden och i abonnemangets schema.
function methodsFor(kind,current) {
  return Object.entries(METHOD_LABEL).filter(([method])=>!INCOME_KINDS.includes(kind) ||
    ["","manuell","swish","övrigt",current].includes(method));
}
function paymentGroupField(input, month, scheduled=false, linked=false) {
  const names = new Set([...(month?.payment_groups || []), ...(month?.items || []).map(i=>i.payment_group),
    ...(month?.accounts || []).filter(a=>!a.archived && a.kind==="bank").map(a=>a.name)]);
  const id = "payment-names-"+(scheduled ? "schedule" : "item");
  input.setAttribute("list", id);
  const title = "Flik för konto eller kort";
  return h("div", null, field(title,input),
    h("datalist",{id},[...names].filter(Boolean).map(value=>h("option",{value}))),
    h("small",{class:"muted"},"Ange ett smeknamn, aldrig kortnummer. Fliken påverkar bara sorteringen."+
      (scheduled ? " Gäller nya debiteringar." : linked ? " Gäller denna månad. Ändra även schemat för nya debiteringar." : "")));
}
function paymentGroupInput(value) {
  return h("input",{value:value || "",maxlength:40,autocomplete:"off",placeholder:"T.ex. Konto 3 eller Kort 1"});
}

function paymentField(f) {
  const fieldNode=field("Betalningssätt",f.method);
  const draw=()=>{
    const method=f.method.value;
    const sub=f.kind.value==="card_sub";
    fieldNode.firstChild.textContent=sub?"Hur betalas abonnemanget?":"Betalningssätt";
    const option=([value,text])=>h("option",{value},text);
    if (sub) {
      f.method.replaceChildren(
        option(["manuell","Jag betalar själv"]),
        option(["autogiro","Dras automatiskt"]),
        option(["kreditkort","På kortfaktura"]),
        h("optgroup",{label:"Övriga val med avbockning"},
          ["kort","e-faktura","swish","övrigt"].map(value=>option([value,METHOD_LABEL[value]])),
          option(["","Ej valt · manuellt"])));
    } else {
      f.method.replaceChildren(...methodsFor(f.kind.value,method).map(option));
    }
    f.method.value=method;
  };
  f.kind.addEventListener("change",draw);
  draw();
  return fieldNode;
}

function subscriptionStatus(i) {
  if (!i.eff) return "Ingen kostnad";
  if (i.credit_purchase) return "På kortfaktura";
  if (i.payment_state==="pending") return i.due_date?"Dras "+(i.debit_on||i.due_date):"Dras vid månadens början";
  if (i.debit_status) return debitLabel(i);
  if (i.paid) return "Betald";
  return i.method?"Kvar att betala själv":"Betalning ej vald · räknas manuellt";
}

function countedPayment(i) {
  return i.debit_status ? i.debit_status==="recorded" : !!i.paid;
}

function debitLabel(i) {
  return {automatic:"Autogiro · medräknat",pending:"Autogiro · kommande",
    empty:"Autogiro · inget belopp",recorded:i.actual===null?"Autogiro · betalt":"Autogiro · utfall"}[i.debit_status];
}

function paymentBadge(i) {
  if (i.credit_purchase)
    return h("span",{class:"auto-debit",title:"Betalas via separat kortfaktura"},"Faktura");
  if (!i.debit_status) return null;
  return h("span",{class:"auto-debit",title:debitLabel(i),"aria-label":debitLabel(i)},
    {pending:"Senare",empty:"—",automatic:"Medräknat",recorded:i.actual===null?"Betald":"Utfall"}[i.debit_status]);
}

function paymentNote(it) {
  if (it.overdue) return h("span",{class:"neg small"},"Förfallen "+it.due_date);
  if (it.credit_purchase && it.eff) return "Kreditköp · betalas på kortfakturan";
  if (it.kind==="reserve_alloc") return it.paid || it.actual!==null?"Intern avsättning · överförd":"Intern avsättning";
  if (it.payment_state==="pending") return it.due_date?"Autogiro "+it.debit_on:"Autogiro vid månadens början";
  return null;
}

function sectionItems(d, sec) {
  return d.items.filter(i => {
    if (!sec.kinds.includes(i.display_kind)) return false;
    if (ST.filter===4) return i.payment_state==="paid" && i.debit_status==="automatic";
    if (ST.filter===2 && i.debit_status==="automatic") return false;
    if (ST.filter) return i.payment_state===[null,"unpaid","paid","pending"][ST.filter];
    // En enkel transportbudget redigeras redan i beloppsöversikten.
    return !(sec.key === "allocs" && d.accounts.some(a => a.id === i.account_id && a.simple_transport));
  });
}
function sectionTotal(d, sec) {
  return sectionItems(d, sec).reduce((a, i) => a + i.eff, 0);
}
function updateSectionTotals(d) {
  for (const sec of SECTIONS) { const el = $(`#tot-${sec.key}`); if (el) el.replaceChildren(amtSpan(sectionTotal(d, sec))); }
}

const monthMobile=matchMedia("(max-width: 1000px)");
monthMobile.addEventListener("change",()=>{
  if ($("#m-sum") && ST.data && currentPeriod(ST.data) && !incomeView() && ST.mode==="budget")
    renderSummary(ST.data);
});

function compactMode() {
  return readPreference("kronsynq-compact")!=="no";
}

function chooseLayout(compact) {
  const saved = writePreference("kronsynq-compact", compact ? "yes" : "no");
  if (!saved) toast("Webbläsaren kan bara behålla vyn tills sidan laddas om.");
}

function groupKey(section) {
  return (compactMode() ? "kronsynq-group-" : "kronsynq-detail-group-") + section;
}

function restoreGroup(group) {
  const saved = readPreference(groupKey(group.dataset.section));
  group.open = saved ? saved==="open" : !!$("tbody tr",group);
}

function showLayout(compact) {
  const changed=compactMode()!==compact;
  chooseLayout(compact);
  // Behåll befintliga fält och eventuella pågående sparningar.
  for (const group of $$(".bill-group details")) {
    if ((!compact || ST.filter) && $("tbody tr",group)) setGroup(group,true);
    else if (changed) restoreGroup(group);
  }
  updateSummary(ST.data);
  $('.layout-choice [aria-pressed="true"]').focus({preventScroll:true});
}

function syncGroupButton() {
  const button=$("#toggle-groups"), groups=$$(".bill-group details");
  if(!button) return;
  button.disabled=!groups.length;
  button.textContent=groups.some(g=>g.open) ? "Fäll ihop alla" : "Visa alla grupper";
}

function setGroup(group,open) {
  group.open=open;
  if (!ST.filter) writePreference(groupKey(group.dataset.section), open ? "open" : "closed");
}

function toggleGroups() {
  const groups=$$(".bill-group details");
  const open=!groups.some(g=>g.open);
  groups.forEach(g=>setGroup(g,open));
  syncGroupButton();
}

function renderSection(d, sec) {
  const items = sectionItems(d, sec);
  if (ST.filter && !items.length) return null;
  const group = h("details", { "data-section":sec.key },
    h("summary", { class: "section-title" }, h("h2", null, sec.title),
      h("span", { class: "muted small" }, `${items.length} st`),
      h("span", { class: "tot", id: `tot-${sec.key}` }, amtSpan(sectionTotal(d, sec)))),
    sec.note ? h("p", { class: "muted small" }, sec.note) : null,
    sec.key === "subs" ? h("p",{class:"muted small"},"Varje kostnad behöver bara läggas in en gång. ",
      h("a",{href:`#/abonnemang/${d.year}/${d.month}`},"Visa alla abonnemang")) : null,
    itemList(d, sec, items));
  if (ST.filter) group.open=true;
  else restoreGroup(group);
  // Spara direkt, även om användaren byter månad innan toggle-händelsen utlöses.
  $("summary", group).addEventListener("click", event => {
    event.preventDefault();
    setGroup(group,!group.open);
    syncGroupButton();
  });
  const add = h("button", {class:"btn group-add", "aria-label":"Lägg till i " + sec.title,
    onclick: () => itemDialog(ST.data, null, sec.add)}, "+", h("span", null, " Lägg till"));
  return h("section", { class: "card bill-group", "aria-label": sec.title }, group, add);
}

function itemList(d, sec, items) {
  if (!items.length) return h("p", {class:"muted"}, "Inga poster.");
  const table = h("table", { class: "items" },
    h("thead", null, h("tr", null,
      h("th", { class: "c-paid" }, h("span", { class: "sr-only" }, sec.key === "income" ? "Mottagen" : "Betald"), "✓"), h("th", null, "Benämning"),
      h("th", { class: "r" }, "Budget"), h("th", { class: "r" }, "Utfall"), h("th", null, sec.key === "income" ? "Utbetalning" : "Förfaller"),
      h("th", null, "Betalningssätt"), h("th", null, "Anteckning"), h("th", { class: "r" }, h("span", { class: "sr-only" }, "Åtgärder")))),
    h("tbody", null, items.map((it) => itemRow(d, it, sec))));
  const mlist = h("ul", { class: "mlist" }, items.map((it) => itemCard(d, it, sec)));
  return [table, mlist];
}

const COLS = ["label", "budget", "actual", "due", "method", "note"];
function rowExceptions(d,it) {
  const badges=[];
  if (it.kind==="debt_payment" && !it.debt_id)
    badges.push(h("span",{class:"badge"},"Utan skuldkoppling"));
  if (it.subscription_id || it.period?.scheduled)
    badges.push(h("a",{class:"badge",href:"#/abonnemang/"+d.year+"/"+d.month,
      onclick:event=>event.stopPropagation()},"Styrs av schema"));
  else if (!it.recurring)
    badges.push(h("span",{class:"badge",title:"Kopieras inte till nästa månad"},"Engång"));
  return badges;
}

function itemRow(d, it, sec) {
  const tr = h("tr", { class: countedPayment(it) ? "paid" : null, "data-kind": it.kind, "data-id": it.id });
  const fk = (c) => `${it.id}:${c}`;
  const paid = paymentBadge(it) || h("input", { type: "checkbox", checked: !!it.paid, "aria-label": `${sec.key === "income" ? "Mottagen" : "Betald"}: ${it.label}`, "data-fk": fk("paid"),
    onchange: () => changePaid(it, paid) });
  const label = h("input", { value: it.label, "aria-label": "Benämning", "data-col": "label", "data-fk": fk("label") });
  const derived = it.kind === "debt_payment" && (it.amort !== null || it.interest !== null);
  const budget = amountInput(it.budget, { "aria-label": `Budget ${it.label}`, "data-col": "budget", "data-fk": fk("budget"), readonly: derived || null,
    title: derived ? "Amortering + ränta. Välj Ändra för att justera lånet." : null });
  const actual = amountInput(it.actual, { "aria-label": `Utfall ${it.label}`, placeholder: "—", "data-col": "actual", "data-fk": fk("actual") });
  const budgetInfo=derived?null:currencyInput(budget,it.budget_fx);
  const actualInfo=currencyInput(actual,it.actual_fx);
  const isIncome = sec.key === "income";
  const due = isIncome ? h("input", { type: "number", min: 1, max: 31, value: it.pay_day ?? "", "aria-label": "Utbetalningsdag", "data-col": "due", "data-fk": fk("due"), placeholder: "dag" })
    : h("input", { type: "date", value: it.due_date || "", "aria-label": "Förfallodatum", "data-col": "due", "data-fk": fk("due") });
  if (!isIncome) due.classList.toggle("dated",!!it.due_date);
  const method = select(methodsFor(it.kind,it.method), it.method || "", { "aria-label": "Betalningssätt", "data-col": "method", "data-fk": fk("method") });
  const note = h("input", { value: it.note || "", "aria-label": "Anteckning", "data-col": "note", "data-fk": fk("note") });
  const bind = (el, getPatch) => {
    el.addEventListener("change", async () => {
      if(el.quote && /(?:eur|usd|gbp)\s*$/i.test(el.value)) return saveConverted(el,it,el.dataset.col);
      let patch;
      try { patch = getPatch(); } catch (e) {
        el.value = el.dataset.orig ?? "";
        const info = el === budget ? budgetInfo : el === actual ? actualInfo : null;
        if (info) {
          info.textContent = e.message + ". Tidigare belopp behålls.";
          info.classList.add("neg");
        } else toast(e.message, true);
        return;
      }
      if (!patch) return;
      const submitted = el.value;
      if (it.debit_status && patch.due_date && !await confirmDebitDate(d,patch.due_date)) {
        el.value=el.dataset.orig;
        return;
      }
      const ok = await saveItem(it, patch);
      if (!ok) {
        if (el.value === submitted) {
          el.value = el.dataset.orig;
          if (el.quote) el.showQuote(it[el.dataset.col + "_fx"]);
        }
        return;
      }
      el.dataset.orig = submitted;
      if (el.value === submitted) { if(el.quote)el.showQuote(it[el.dataset.col + "_fx"]); el.classList.remove("saved"); void el.offsetWidth; el.classList.add("saved"); }
    });
    el.dataset.orig = el.value;
    el.addEventListener("keydown", (e) => rowKeys(e, el));
  };
  bind(label, () => ({ label: label.value }));
  if (!derived) bind(budget, () => { const v = readAmount(budget) ?? 0; budget.value = fmtIn(v); return v === it.budget ? null : { budget: v }; });
  else budget.addEventListener("keydown", (e) => rowKeys(e, budget));
  bind(actual, () => { const v = readAmount(actual); actual.value = fmtIn(v); return v === it.actual ? null : { actual: v }; });
  bind(due, () => isIncome ? { pay_day: due.value ? Number(due.value) : null } : { due_date: due.value || null });
  bind(method, () => ({ method: method.value }));
  bind(note, () => ({ note: note.value }));
  const badges = [];
  if (it.overdue || it.kind==="reserve_alloc") badges.push(paymentNote(it));
  if (it.kind==="card_sub") badges.push(monthlyRestart(d,it));
  if (it.kind==="savings_transfer") badges.push(savingsTarget(d,it));
  if (it.kind !== it.display_kind || (it.kind !== sec.add && sec.kinds.length > 1)) badges.push(h("span", { class: "badge" }, d.kinds[it.kind]));
  if (it.orig_currency && it.orig_currency !== "SEK") badges.push(h("span", { class: "badge", title: it.note }, it.orig_currency));
  badges.push(...rowExceptions(d,it));
  tr.append(
    h("td", { class: "c-paid" }, paid),
    h("td", { class: "lbl" }, h("div", { class: "row", style: null }, label), badges.length ? h("div", { class: "row" }, badges) : null),
    h("td", { class: "c-amt" }, budget,budgetInfo), h("td", { class: "c-amt" }, actual,actualInfo), h("td", { class: "c-date" }, due),
    h("td", { class: "c-meth" }, method), h("td", null, note),
    h("td", { class: "c-act" },
      h("button", { class: "btn ghost icon edit-row", "aria-label": `Ändra ${it.label}`, onclick: () => itemDialog(d, it) }, "Ändra"),
      h("button", { class: "btn ghost icon danger", "aria-label": `Ta bort ${it.label}`, title: "Ta bort", onclick: () => deleteItem(it) }, "✕")));
  return tr;
}

function rowKeys(e, el) {
  const col = el.dataset.col;
  const move = (dir) => {
    const inputs = $$(`table.items [data-col="${col}"]`).filter(input => !input.closest("details:not([open])") && input.getClientRects().length);
    const i = inputs.indexOf(el);
    const next = inputs[i + dir];
    if (next) { next.focus(); if (next.select) next.select(); }
  };
  if (e.key === "Enter") { e.preventDefault(); el.blur(); el.focus(); move(e.shiftKey ? -1 : 1); }
  else if (e.key === "Escape") { el.value = el.dataset.orig ?? el.value; el.blur(); }
  else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && el.type !== "number" && el.type !== "date" && el.tagName !== "SELECT") {
    e.preventDefault(); el.blur(); move(e.key === "ArrowDown" ? 1 : -1);
  }
}

function monthlyRestart(d,it) {
  const entry=d.restart.find(e=>e.item_id===it.id);
  return h("span",{"data-restart":it.id,hidden:!entry},entry?restartButton(d,entry):null);
}

function savingsTarget(d,it) {
  const account=d.accounts.find(a=>a.id===it.account_id);
  const title=account?accountName(account,d.accounts):it.investment?"ISK / fonder":"Välj sparkonto";
  return h("button",{class:"amount-link small savings-target",type:"button",
    "aria-label":"Välj sparkonto för "+it.label,
    onclick:ev=>{ev.stopPropagation();editSavings(d,it);}},title);
}

function accountName(account,accounts) {
  const owner=account.owner?" · "+account.owner:"";
  const duplicate=accounts.some(a=>a.id!==account.id && a.name===account.name && a.owner===account.owner);
  return account.name+owner+(duplicate?" · nr "+account.id:"");
}

function itemCard(d, it, sec) {
  const li = h("li", { "data-id":it.id, class: countedPayment(it) ? "paid" : null });
  const outflow = sec.key !== "income" && sec.key !== "allocs";
  const chk = paymentBadge(it) || h("input", { type: "checkbox", checked: !!it.paid, "aria-label": `${sec.key === "income" ? "Mottagen" : "Betald"}: ${it.label}`,
    onchange: () => changePaid(it, chk) });
  const note=paymentNote(it);
  const method=it.debit_status?"Autogiro":METHOD_LABEL[it.method || ""];
  const details=[
    !note && it.kind==="card_sub" ? subscriptionStatus(it) : null,
    it.due_date && !it.overdue && it.payment_state!=="pending" ? "förfaller "+it.due_date : null,
    it.pay_day ? "den "+it.pay_day+":e" : null,
    !it.credit_purchase && it.payment_state!=="pending" && method!=="—" ? method : null,
    it.actual!==null ? "utfall "+fmt(it.actual) : null
  ].filter(Boolean).join(" · ");
  li.append(
    h("label", { class: "chk" }, chk),
    h("div", { class: "body clickable", onclick: () => itemDialog(d, it) }, h("div", { class: "name" }, it.label), h("div", { class: "meta" }, note,note && details?" · ":null,details || (note || outflow ? "" : d.kinds[it.kind])),rowExceptions(d,it),it.kind==="savings_transfer"?savingsTarget(d,it):it.kind==="card_sub"?monthlyRestart(d,it):null),
    h("div", { class: "amtcol clickable", onclick: () => itemDialog(d, it) }, amtSpan(it.eff)),
    h("button", { class: "btn ghost open", "aria-label": `Ändra ${it.label}`, onclick: () => itemDialog(d, it) }, "Ändra"));
  return li;
}

function itemRequest(it, method, data, suffix="") {
  return api(method, "/api/items/" + it.id + suffix, data, {headers:{"If-Match": '"' + it.revision + '"'}});
}

function focusPayment(el) {
  if (!el) return;
  el.focus({preventScroll:true});
  const rect=el.getBoundingClientRect();
  const header=$("header.top");
  const top=header && getComputedStyle(header).position==="sticky" ? header.getBoundingClientRect().bottom : 0;
  if (rect.top<top+6 || rect.bottom>innerHeight-6) el.scrollIntoView({block:"center"});
}

function visibleChecks() {
  return $$('#m-body input[type="checkbox"]').filter(el=>el.getClientRects().length);
}

async function changePaid(it, box) {
  const focused=document.activeElement===box;
  const filter=ST.filter, page=location.hash;
  const index=focused && filter ? visibleChecks().indexOf(box) : -1;
  box.disabled = true;
  try {
    if (!await saveItem(it, {paid:box.checked})) box.checked = !!it.paid;
  } finally {
    box.disabled=false;
    if (focused && document.activeElement===document.body && page===location.hash && filter===ST.filter) {
      if (box.isConnected) box.focus({preventScroll:true});
      else if (index!==-1) {
        const checks=visibleChecks();
        focusPayment(checks[Math.min(index,checks.length-1)] || $("#m-body .info button") ||
          $("#m-body .bill-group summary") || $(".payment-tools [aria-pressed=true]"));
      }
    }
  }
}

// Varje svar innehåller hela månaden. Spara i ordning så äldre svar inte ersätter nya summor.
let pendingEdits = Promise.resolve();
let clearSaveStatus;
function queueEdit(save) {
  const task=pendingEdits.then(async()=>{
    const status=$("#save-status");
    clearTimeout(clearSaveStatus);
    status.classList.remove("neg");
    status.textContent="Sparar…";
    let ok=false;
    try {
      const result=await save();
      ok=result!==false;
      return result;
    } finally {
      status.textContent=ok?"Sparat":"Kunde inte spara";
      status.classList.toggle("neg",!ok);
      clearSaveStatus=setTimeout(()=>{status.textContent="";},ok?3200:6500);
    }
  });
  pendingEdits=task.catch(()=>{});
  return task;
}
const itemSaves = new WeakMap();
function saveItem(it, patch) {
  const task = queueEdit(() => saveRow(it, patch));
  itemSaves.set(it, task);
  return task;
}

async function reviewForward(d,it,patch) {
  const plan=await itemRequest(it,"POST",patch,"/forward-preview");
  const inline="previous_budget" in patch;
  const before=patch.previous_budget??it.budget;
  const changed=plan.months.filter(m=>!m.reason);
  const skipped=plan.months.filter(m=>m.reason);
  const month=periodName([d.year,d.month]);
  const body=h("div",{class:"forward-preview"},
    h("h3",null,it.label),
    h("p",{class:"info"},fmt(before)+" → "+fmt(patch.budget)),
    h("p",null,inline?"Redan sparat i "+month+".":"Ändringen börjar i "+month+". Bara budgetbeloppet förs vidare."),
    !inline && (it.paid || it.actual!==null || it.debit_status==="automatic")?h("p",null,"Den valda raden har redan en betalning eller ett utfall. Du ändrar ändå dess budgetbelopp."):null,
    plan.price_from?h("p",null,"Nytt pris i betalningsschemat från "+plan.price_from+
      (plan.price_until?". Nästa prisändring gäller från "+plan.price_until+".":".")):null,
    changed.length?h("p",null,h("strong",null,"Ändras också"),h("br"),changed.map(m=>period(m.period)).join(", ")):
      h("p",null,"Inga senare månadsrader kan ändras."),
    skipped.length?h("details",{open:true},
      h("summary",null,"Behålls ("+skipped.length+")"),
      skipped.map(m=>h("div",{class:"planline"},period(m.period),h("span",{class:"muted"},m.reason)))):null,
    h("p",{class:"small muted"},"Inga nya månadsrader skapas."));
  return new Promise(resolve=>{
    const buttons=[{label:"Avbryt"}];
    if (!inline || changed.length || plan.price_from)
      buttons.push({label:!changed.length && !plan.price_from?"Spara bara i "+month:"Spara framåt",
        cls:"primary",onClick:()=>resolve(plan.revision)});
    const {el}=dialog("Granska ändringen",body,buttons);
    el.addEventListener("close",()=>resolve(null),{once:true});
  });
}

// Direktinmatning behåller sitt vanliga tangentbordsflöde. Erbjud fortsättning efter sparning.
function offerForward(row,d,item,previous) {
  const cell=$('[data-col="budget"]',row)?.parentElement;
  if (!cell) return;
  $(".forward-link",cell)?.remove();
  if (!item.forward || previous===item.budget) return;
  const it={...item};
  const link=h("button",{type:"button",class:"amount-link small forward-link",onclick:async()=>{
    link.disabled=true;
    try {
      const patch={budget:it.budget,previous_budget:previous};
      const revision=await reviewForward(d,it,patch);
      if (!revision) return;
      const result=await itemRequest(it,"PATCH",{...patch,forward_revision:revision});
      renderMonth(result);
      toast("Ändringen har sparats.");
    } catch { /* API-anropet visar felmeddelandet. */ }
    finally {link.disabled=false;}
  }},"Ändra framåt…");
  cell.append(link);
}

async function saveRow(it, patch) {
  const previous=it.budget;
  try {
    const r = await itemRequest(it, "PATCH", patch);
    if (!currentPeriod(r)) return true;
    const wasInactive = inactiveIncome(it), group = it.display_kind, oldPayment=it.payment_state, oldDebit=it.debit_status;
    Object.assign(it, r.items.find((x) => x.id === it.id) || {});
    const dayChanged=ST.data?.today!==r.today;
    ST.data = r;
    if (dayChanged || group !== it.display_kind || (ST.filter && (oldPayment!==it.payment_state || oldDebit!==it.debit_status)) || (incomeView() && wasInactive !== inactiveIncome(it))) {
      renderMonth(r);
    } else {
      const row = $(`table.items tr[data-id="${it.id}"]`);
      const card = $(`.mlist li[data-id="${it.id}"]`);
      if (row && card) {
        if ("budget" in patch) offerForward(row,r,it,previous);
        else $(".forward-link",row)?.remove();
        const sec = incomeView() ? {key:"income"} : SECTIONS.find(sec => sec.kinds.includes(it.display_kind));
        const checkbox = $('input[type="checkbox"]',row);
        if ("due_date" in patch) $(".c-date input",row).classList.toggle("dated",!!it.due_date);
        if (oldDebit!==it.debit_status || (it.debit_status && "actual" in patch) || "method" in patch ||
            "due_date" in patch || oldPayment!==it.payment_state || (it.kind==="reserve_alloc" && ("paid" in patch || "actual" in patch))) {
          const fresh=itemRow(r,it,sec);
          if (!checkbox || !$("input[type=checkbox]",fresh)) $(".c-paid",row).replaceWith($(".c-paid",fresh));
          const badges=$(".lbl > .row:nth-child(2)",row);
          const updated=$(".lbl > .row:nth-child(2)",fresh);
          if(badges) badges.remove();
          if(updated) $(".lbl > .row",row).after(updated);
        }
        if ("paid" in patch && checkbox) checkbox.checked = !!it.paid;
        row.classList.toggle("paid", countedPayment(it));
        if ("label" in patch) {
          checkbox?.setAttribute("aria-label", (incomeView() ? "Mottagen: " : "Betald: ") + it.label);
          for (const [col, title] of [["budget","Budget"],["actual","Utfall"]])
            $(`[data-col="${col}"]`,row).setAttribute("aria-label", title + " " + it.label);
          const buttons = $$(".c-act button",row);
          const target=$(".savings-target",row);
          if(target) target.replaceWith(savingsTarget(r,it));
          buttons[0].setAttribute("aria-label","Ändra " + it.label);
          buttons[1].setAttribute("aria-label","Ta bort " + it.label);
        }
        if ("paid" in patch && !it.debit_status && !it.credit_purchase) {
          $('input[type="checkbox"]',card).checked = !!it.paid;
          $(".meta",card).replaceWith($(".meta",itemCard(r,it,sec)));
          card.classList.toggle("paid", !!it.paid);
        } else card.replaceWith(itemCard(r,it,sec));
      }
      if (["card_sub","bill","autogiro"].includes(it.kind)) {
        const byId=new Map(r.items.map(item=>[item.id,item]));
        for (const slot of $$("[data-restart]")) {
          const item=byId.get(+slot.dataset.restart);
          if(item) slot.replaceWith(monthlyRestart(r,item));
        }
      }
      renderSummary(r);
      updateSectionTotals(r);
      if ("budget" in patch && it.actual!==null && it.actual!==it.budget)
        toast("Budgeten är sparad. Utfallet styr summan.");
    }
    return true;
  } catch { return false; }
}
async function deleteItem(it) {
  if (!(await confirmDialog("Ta bort post", `Ta bort "${it.label}" från ${monthName(ST.month)}? Andra månader påverkas inte.`, "Ta bort", true))) return;
  const r = await itemRequest(it,"DELETE");
  renderMonth(r); toast("Posten togs bort");
}

function confirmDebitDate(d, date) {
  if (date.startsWith(d.year+"-"+String(d.month).padStart(2,"0")+"-")) return true;
  return confirmDialog("Datum utanför månaden","Datumet ligger utanför "+monthName(d.month)+" "+d.year+
    ". Autogiro räknas tidigast från månadens början.","Använd datumet");
}

const ITEM_CYCLES = {month:"Varje månad",quarter:"Var tredje månad",halfyear:"Varje halvår",
  year:"En gång per år",once:"Engångsbetalning",lifetime:"Livstid"};

function editSavings(d,it) {
  return itemDialog(d,it,null,null,"",!it.account_id);
}

async function itemDialog(d, it, kind, presetAccount=null, presetLabel="", chooseAccount=false) {
  if (it && itemSaves.has(it)) {
    const hash=location.hash;
    await itemSaves.get(it);
    if (location.hash!==hash) return;
  }
  const isNew = !it;
  it = it ? {...it} : { kind, label: presetLabel, category: "", budget: 0, actual: null, paid: 0, due_date: null, pay_day: null, method: "", note: "", recurring: kind === "reserve_payment" || kind === "card_invoice" ? 0 : 1, marker: "", account_id: presetAccount, debt_id: null, amort: null, interest: null };
  const f = {
    label: h("input", { value: it.label, maxlength: 120 }),
    kind: select(Object.entries(d.kinds).filter(([k]) => !incomeView() || INCOME_KINDS.includes(k)), it.kind),
    category: h("input", { value: it.category || "", maxlength: 60 }),
    budget: amountInput(it.budget),
    actual: amountInput(it.actual, { placeholder: "inte angivet" }),
    paid: h("input", { type: "checkbox", checked: !!it.paid }),
    due_date: h("input", { type: "date", value: it.due_date || "" }),
    pay_day: h("input", { type: "number", min: 1, max: 31, value: it.pay_day ?? "" }),
    method: select(Object.entries(METHOD_LABEL), it.method || ""),
    payment_group: paymentGroupInput(it.payment_group || (isNew && subscriptionsView() ? d.selectedGroup : "")),
    note: h("textarea", { maxlength: 1000 }, it.note || ""),
    recurring: h("input", { type: "checkbox", checked: !!it.recurring }),
    marker: h("input", { value: it.marker || "", maxlength: 10 }),
    account_id: select([["", "—"], ...d.accounts.map(a => [a.id, a.simple_transport ? "Transport (månadsbudget)" : `${accountName(a,d.accounts)} (${ACC_KIND[a.purpose==="isk"?"isk":a.kind]})`])], it.account_id ?? ""),
    debt_id: select([["", "—"], ...d.debts.filter(x=>!x.archived || x.id===it.debt_id).map(x=>[x.id,x.name+(x.archived?' (arkiverat)':'')])], it.debt_id ?? ""),
    amort: amountInput(it.amort),
    interest: amountInput(it.interest),
  };
  if (isNew && subscriptionsView()) f.kind.disabled = true;
  const budgetInfo=currencyInput(f.budget,it.budget_fx), actualInfo=currencyInput(f.actual,it.actual_fx);
  const forwardChoice=h("input",{type:"checkbox"});
  const forwardBox=h("label",{class:"check",hidden:true},forwardChoice,"Ändra även kommande månader");
  const showForward=()=>{
    forwardBox.hidden=!it.forward || f.budget.value===fmtIn(it.budget) || f.kind.value!==it.kind ||
      cycle.value!==originalCycle || !f.recurring.checked && !it.subscription_id;
    if (forwardBox.hidden) forwardChoice.checked=false;
    const save=$(".d-foot .primary",body.closest("dialog"));
    if(save) save.textContent=forwardChoice.checked?"Granska framåt":isNew?"Lägg till":"Spara";
  };
  const groupField = paymentGroupField(f.payment_group,d,false,!!it.subscription_id);
  const wrapAcc = field("Konto / reserv", f.account_id);
  const noTarget = h("p",{class:"small muted"},"Utan kontokoppling visas raden under Skulder & sparande. Inget kontosaldo ändras.");
  const paidField=h("label",{class:"check"},f.paid,incomeView()?"Mottagen":"Betald");
  const timing=select([["start","Från månadens början"],["date","På valt datum"]],it.due_date?"date":"start");
  const timingField=field("Räkna autogiro",timing);
  const autoNote=h("p",{class:"small muted"});
  const newName=h("input",{maxlength:80});
  const owner=h("input",{maxlength:60});
  const newKind=select([["savings","Sparkonto"],["child_savings","Barnsparande"],["isk","ISK / fonder"]],it.investment?"isk":"savings");
  if(it.investment) newName.value=it.label.slice(0,80);
  const opening=amountInput(null,{placeholder:"Okänt"});
  let creating=false;
  const toggleCreation=kind=>{
    if (chooseAccount && !creating) newKind.value=kind;
    creating=!creating;
    sync();
    if(creating) newName.focus();
    else f.account_id.focus();
  };
  const create=h("button",{type:"button",class:"btn",onclick:()=>toggleCreation("savings")},"+ Nytt sparkonto");
  const createFund=h("button",{type:"button",class:"btn",onclick:()=>toggleCreation("isk")},"+ Nytt ISK");
  const openingField=field("Saldo före överföringar i "+period([d.year,d.month])+" (valfritt)",opening);
  const fundHint=h("p",{class:"muted small"},"På ISK är överföringen en insättning. Registrera marknadsvärdet separat under Skulder & sparande.");
  const newFields=h("div",{class:"grid2 new-savings"},
    field("Namn på nytt sparkonto",newName),field("Kontotyp",newKind),field("Ägare (valfritt)",owner),
    openingField,fundHint,
    h("p",{class:"small muted"},"Kontot skapas när du sparar raden. Kopplingen gäller den här månaden och följer med vid kopiering."));
  const classification=select([["tax","Fordonsskatt"],["lenses","Linser"]],it.payment_class||"tax");
  const wrapClass=field("Betalningen gäller",classification);
  const loanWarning="Ingen skuld vald. Betalningen räknas i månaden men minskar inget skuldsaldo.";
  const noDebt=h("p",{class:"warn",role:"status"},loanWarning);
  const wrapDebt = h("div", { class: "grid2" }, field("Skuld", f.debt_id), field("Amortering", f.amort), field("Ränta", f.interest));
  const wrapPayDay = field("Utbetalningsdag", f.pay_day);
  const wrapDue = field("Förfallodatum", f.due_date);
  const originalCycle=it.period?.cycle || (it.recurring?"month":"once");
  const options=Object.entries(ITEM_CYCLES).filter(([id])=>id!=="lifetime" || originalCycle==="lifetime");
  const cycle=select(options,originalCycle);
  const cycleField=field("Hur ofta betalar du?",cycle);
  const recurringField=h("label",{class:"check"},f.recurring,"Återkommande (kopieras till nästa månad)");
  const periodHint=h("p",{class:"small muted"});
  const price=it.period?.price;
  const priceChoices=(it.period?.changes||[]).map(change=>({
    change,box:h("input",{type:"checkbox"})
  }));
  const keepPrices=h("div",null,
    h("p",{class:"small"},"Markera bara de prisändringar som även ska gälla den nya perioden. Övriga följer inte med."),
    priceChoices.map(({change,box})=>h("label",{class:"check"},box,
      change.valid_from+" · "+fmtCur(change.amount,change.currency))));
  const currencyHint=h("p",{class:"small muted"});
  const cycleGroup=h("div",null,cycleField,periodHint,keepPrices,currencyHint);
  const periodText=()=>{
    if (cycleGroup.hidden) return;
    const changed=cycle.value!==originalCycle;
    keepPrices.hidden=!changed || !priceChoices.length || ["once","lifetime"].includes(cycle.value);
    currencyHint.hidden=!changed || !price || price.currency==="SEK";
    if (!currencyHint.hidden) currencyHint.textContent="Nuvarande pris är "+fmtCur(price.amount,price.currency)+
      ". Behåll beloppet eller skriv den nya avgiften med valuta, till exempel 15 "+price.currency+".";
    if (cycle.value===originalCycle && it.period?.scheduled) {
      periodHint.textContent="Belopp och betalsätt gäller den här månaden. Byter du period gäller den från den här månaden.";
      return;
    }
    const step={quarter:3,halfyear:6,year:12,month:1}[cycle.value];
    if (!step) {
      periodHint.textContent="Betalas bara den här gången.";
      return;
    }
    if (step===1 && !it.period?.scheduled) {
      periodHint.textContent="Följer med när du kopierar månaden.";
      return;
    }
    if (it.period?.end_date) {
      periodHint.textContent="Den nya perioden gäller från vald månad. Slutdatum "+it.period.end_date+" ligger kvar.";
      return;
    }
    const next=d.month-1+step;
    periodHint.textContent="Ange hela avgiften i Budget. Nästa betalningsmånad blir "+
      monthName(next%12+1)+" "+(d.year+Math.floor(next/12))+". Befintliga månadsrader behålls.";
  };
  cycle.addEventListener("change",periodText);
  const hint = h("p", { class: "muted small" });
  const sync = () => {
    const k = f.kind.value;
    cycleGroup.hidden=k!=="card_sub" && !it.subscription_id;
    groupField.hidden=cycleGroup.hidden;
    recurringField.hidden=!cycleGroup.hidden;
    periodText();
    const saving=k==="savings_transfer";
    const auto=!INCOME_KINDS.includes(k) && k!=="reserve_alloc" &&
      (f.method.value==="autogiro" || (k==="autogiro" && !f.method.value));
    timingField.hidden=!auto;
    wrapDue.hidden=auto && timing.value==="start";
    wrapDue.firstChild.textContent=auto?"Dragningsdatum":"Förfallodatum";
    autoNote.textContent=f.paid.checked || f.actual.value.trim()
      ? "Utfall eller betalmarkering har företräde framför datumet."
      : "Ingen avbockning behövs. KronSynq har ingen kontakt med banken.";
    const invoice=k==="card_sub" && f.method.value==="kreditkort";
    paidField.hidden=(auto || invoice) && !it.paid && !f.paid.checked;
    timingField.firstChild.textContent=k==="card_sub"?"När räknas dragningen?":"Räkna autogiro";
    autoNote.hidden=!auto;
    create.hidden=!saving;
    createFund.hidden=!saving || creating || !chooseAccount;
    create.textContent=creating?"Välj befintligt konto":"+ Nytt sparkonto";
    newFields.hidden=!saving || !creating;
    openingField.hidden=newKind.value==="isk";
    fundHint.hidden=!openingField.hidden;
    wrapAcc.classList.toggle("hidden", (saving && creating) || !["reserve_alloc","reserve_payment","savings_transfer"].includes(k));
    const isReserve=["reserve_payment","reserve_alloc"].includes(k);
    wrapAcc.firstChild.textContent=k==="savings_transfer"?(it.investment?"Till ISK":"Till sparkonto"):"Konto / reserv";
    f.account_id.options[0].textContent=k==="savings_transfer"?"Inget konto valt":"Välj reserv…";
    if(k==="savings_transfer" && d.accounts.some(a=>a.id===+f.account_id.value && a.kind==="reserve"))
      f.account_id.value="";
    for(const opt of f.account_id.options) {
      const a=d.accounts.find(a=>a.id===Number(opt.value));
      const keep=!isNew && a && a.id===it.account_id && k===it.kind;
      opt.hidden=!!a && !keep && (a.archived || (saving && !["savings","child_savings"].includes(a.kind)));
      opt.disabled=opt.hidden || !!a && ((isReserve?a.kind!=="reserve":a.kind==="reserve") ||
        (a.simple_transport && it.account_id !== a.id));
    }
    if (isReserve && (!f.account_id.value || f.account_id.selectedOptions[0]?.disabled)) {
      // En äldre okopplad reserv ska inte byta till skattereserven av sig själv.
      const existing = !isNew && ["reserve_payment","reserve_alloc"].includes(it.kind);
      const choices=Array.from(f.account_id.options).filter(opt=>opt.value && !opt.disabled);
      f.account_id.value = !existing && choices.length===1 ? choices[0].value : "";
    }
    noTarget.hidden=!saving || creating || !!f.account_id.value;
    wrapClass.hidden=k!=="reserve_payment" || !d.accounts.some(a=>a.id===+f.account_id.value && a.purpose==="tax");
    noDebt.hidden=k!=="debt_payment" || !!f.debt_id.value;
    wrapDebt.classList.toggle("hidden", k !== "debt_payment");
    f.recurring.disabled = k === "reserve_payment";
    if (f.recurring.disabled) f.recurring.checked = false;
    wrapPayDay.classList.toggle("hidden", !["net_salary", "other_income", "benefit"].includes(k));
    f.budget.readOnly = k === "debt_payment" && (f.amort.value || f.interest.value);
    hint.textContent = {
      card_sub: invoice ? "Köpet ingår i budgeten. Lägg in kortfakturan separat om den saknas." :
        auto ? "Dragningen ingår i budgeten och visas separat tills den räknas med." :
        "Beloppet står kvar under Kvar att betala själv tills du markerar Betald. Rader på 0 kr räknas bort.",
      reserve_alloc: "Avsättning minskar disponibelt och ökar reserven (intern överföring).",
      reserve_payment: "Betalningen dras från vald reserv och påverkar inte disponibelt igen.",
      card_invoice: "Kreditkortsfaktura: köpen är redan bokförda, fakturan syns bara i kassaflödet.",
      savings_transfer: auto?"Ange månadens sparande i Budget. Utfall ersätter budgeten, även vid 0 kr.":"Markera Betald när du har fört över pengarna. Utfall ändrar beloppet.",
      debt_payment: "Betalning = amortering + ränta. Vid ändrat utfall behöver du kontrollera fördelningen för att se rätt skuldsaldo.",
    }[k] || "";
    if (!auto && !invoice && !INCOME_KINDS.includes(k) && !["card_sub","reserve_alloc","savings_transfer"].includes(k))
      hint.textContent+=(hint.textContent?" ":"")+"Utfall ändrar beloppet. Markera Betald när du har betalat.";
    if (k==="reserve_alloc" && d.accounts.some(a=>a.id===+f.account_id.value && a.simple_transport))
      hint.textContent="Transport dras en gång från det du har kvar att leva för. Ange 0 om kostnaden redan ingår i en räkning.";
    if (k === "debt_payment" && (f.amort.value || f.interest.value)) {
      try { f.budget.value = fmtIn((parseKr(f.amort.value) || 0) + (parseKr(f.interest.value) || 0)); } catch { /* visas vid spara */ }
    }
  };
  f.debt_id.addEventListener("change",sync);
  f.account_id.addEventListener("change",sync);
  timing.addEventListener("change",sync);
  f.due_date.addEventListener("change",()=>{
    if (timingField.hidden) timing.value=f.due_date.value?"date":"start";
  });
  f.actual.addEventListener("input",sync);
  f.paid.addEventListener("change",sync);
  f.method.addEventListener("change",sync);
  newKind.addEventListener("change",sync);
  f.kind.addEventListener("change", ()=>{f.recurring.checked=!(["reserve_payment","card_invoice"].includes(f.kind.value));sync();}); f.amort.addEventListener("input", sync); f.interest.addEventListener("input", sync);
  sync();
  const body = h("div", null,
    h("div", { class: "grid2" }, field("Benämning", f.label), field("Typ", f.kind), h("div",null,field("Budget", f.budget),budgetInfo), h("div",null,field("Utfall", f.actual),actualInfo),
      wrapAcc,wrapClass,cycleGroup, paymentField(f), groupField, timingField, wrapDue, wrapPayDay, field("Kategori", f.category)),
    forwardBox,create,newFields,hint,autoNote,noTarget,wrapDebt,noDebt,
    h("div", { class: "row" }, paidField, recurringField),
    h("p",{class:"small muted"},"Skriv exempelvis 15 EUR i Budget eller Utfall för att räkna om till kronor. Endast kurser hämtas externt."),
    field("Anteckning", f.note), field("Symbol (från Excel, tolkas inte)", f.marker),
    it.source_ref ? h("p", { class: "muted small" }, `Importerad från ${it.source_ref}`) : null);
  const collect = (bq,aq) => {
    const k = f.kind.value;
    const p = {
      label: f.label.value.trim(), kind: k, category: f.category.value, actual: aq?.sek??readAmount(f.actual), actual_fx:aq, budget_fx:bq, payment_class:wrapClass.hidden?null:classification.value, paid: f.paid.checked,
      method: f.method.value, note: f.note.value, recurring: f.recurring.checked, marker: f.marker.value,
      due_date: wrapDue.hidden ? null : f.due_date.value || null, pay_day: f.pay_day.value ? Number(f.pay_day.value) : null,
      account_id: !wrapAcc.classList.contains("hidden") && f.account_id.value ? Number(f.account_id.value) : null,
    };
    if (!cycleGroup.hidden) {
      p.payment_group=f.payment_group.value.trim() || null;
      delete p.recurring;
      if (isNew || cycle.value!==originalCycle || (!it.period && k!==it.kind)) {
        p.cycle=cycle.value;
        if (it.period) {
          p.period_revision=it.period.revision;
          p.keep_prices=keepPrices.hidden ? [] : priceChoices.filter(x=>x.box.checked).map(x=>x.change.id);
        }
      }
    }
    if (k==="savings_transfer" && creating) {
      if(!newName.value.trim()) throw new Error("Ange ett namn på sparkontot.");
      p.new_savings={name:newName.value.trim(),owner:owner.value.trim(),kind:newKind.value,opening:newKind.value==="isk"?null:readAmount(opening)};
    }
    if (k === "debt_payment") {
      p.debt_id = f.debt_id.value ? Number(f.debt_id.value) : null;
      p.amort = readAmount(f.amort); p.interest = readAmount(f.interest);
    }
    if (!(k === "debt_payment" && (p.amort !== null || p.interest !== null))) p.budget = bq?.sek??readAmount(f.budget)??0;
    if (cycleGroup.hidden && it.payment_group) p.payment_group=null;
    return p;
  };
  const before = isNew ? null : collect(null, null);
  const chooseSavings=()=>{
    // Använd samma kontofält som i hela formuläret. Skicka bara ändringar i kontovalet.
    const extra=h("div",{class:"row"},create,createFund);
    const quick=h("div",null,h("p",null,it.label+" · "+periodName([d.year,d.month])+" · "+fmt(it.eff)),
      wrapAcc,extra,newFields,paidField,
      h("p",{class:"small muted"},"Kopplingen gäller den här månaden och följer med vid kopiering."));
    dialog("Välj sparkonto",quick,[{label:"Ändra hela raden",onClick:close=>{
      close();
      chooseAccount=false;
      cycleGroup.before(wrapAcc);
      forwardBox.after(create,newFields);
      recurringField.before(paidField);
      const full=dialog(it.label,body,buttons);
      if (creating || f.account_id.value || f.paid.checked!==!!it.paid)
        full.el.dispatchEvent(new Event("input"));
      return false;
    }},{label:"Avbryt"},{label:"Spara",cls:"primary",onClick:async()=>{
      if (!creating && !f.account_id.value) {
        f.account_id.focus();
        throw new Error("Välj ett konto eller skapa ett nytt.");
      }
      const fields=collect(null,null);
      const patch=creating?{new_savings:fields.new_savings}:{account_id:fields.account_id};
      if (fields.paid!==!!it.paid) patch.paid=fields.paid;
      const result=await itemRequest(it,"PATCH",patch);
      renderMonth(result);
      toast("Kontot är kopplat till "+periodName([d.year,d.month])+".");
    }}]);
  };
  f.budget.addEventListener("input",showForward);
  for(const ctl of [forwardChoice,cycle,f.kind,f.recurring]) ctl.addEventListener("change",showForward);
  const buttons = [];
  if (!isNew && canDeactivateIncome(it)) {
    buttons.push({label:"Inaktivera", onClick: async (close) => {
      close();
      await deactivateIncome(it);
      return false;
    }});
  }
  if (!isNew) buttons.push({ label: "Ta bort", cls: "danger", onClick: async (close) => { close(); await deleteItem(it); return false; } });
  buttons.push({ label: "Avbryt" }, {
    label: isNew ? "Lägg till" : "Spara", cls: "primary", onClick: async () => {
      if (!timingField.hidden && timing.value==="date" && !f.due_date.value) {
        f.due_date.focus();
        throw new Error("Välj ett dragningsdatum.");
      }
      const rawBudget=f.budget.value;
      const bq=await f.budget.quote();
      if(bq===false) return false;
      const aq=await f.actual.quote();
      if(aq===false || !body.isConnected || rawBudget!==f.budget.value) return false;
      const p = collect(bq,aq);
      if (p.kind==="debt_payment" && !p.debt_id &&
          !await confirmDialog("Lånebetalning utan skuld",loanWarning,"Spara utan koppling",false,"Välj skuld")) {
        f.debt_id.focus();
        return false;
      }
      if (!isNew && p.cycle && !it.subscription_id && it.period?.scheduled &&
          !await confirmDialog("Samma namn i betalningsschemat",
            "Vill du ändra perioden för "+it.label+" från "+monthName(d.month)+" "+d.year+"? Befintliga månadsrader behålls.",
            "Ändra perioden")) return false;
      if (!timingField.hidden && p.due_date && p.due_date!==it.due_date &&
          !await confirmDebitDate(d,p.due_date)) return false;
      if (["reserve_payment","reserve_alloc"].includes(p.kind) && !p.account_id) {
        f.account_id.focus();
        throw new Error("Välj en reserv under Konto / reserv.");
      }
      if (isNew && ["card_sub","bill","autogiro"].includes(p.kind)) {
        const name = label => label.trim().toLocaleLowerCase("sv").replace(/\s+/g," ");
        const twin = d.items.find(i => ["card_sub","bill","autogiro"].includes(i.kind) &&
          (p.kind === "card_sub" || i.kind === "card_sub" || i.subscription_id) && name(i.label) === name(p.label));
        if (twin && !await confirmDialog("Samma namn finns redan",
          `${twin.label} finns i ${monthName(d.month)} med ${fmt(twin.eff)}. Lägg bara till en rad om det är en separat betalning.`,
          "Lägg till ändå")) return false;
      }
      if (!isNew) {
        for (const key of Object.keys(p)) {
          if (p[key] === before[key] && !(key === "budget" && bq) && !(key === "actual" && aq))
            delete p[key];
        }
        if (p.cycle && price && price.currency!=="SEK" && ("budget" in p || it.period.confirm_sek) && !bq) {
          if (!await confirmDialog("Byta till fast pris i kronor?",
            "Priset är "+fmtCur(price.amount,price.currency)+". Med "+fmt(p.budget??it.budget)+
            " följer kommande betalningar inte längre valutakursen. Avbryt för att ange belopp med valuta.",
            "Byt till kronor")) return false;
          p.confirm_sek=true;
        }
        if (!Object.keys(p).length) return;
        if (forwardChoice.checked && "budget" in p && p.budget!==it.budget) {
          const revision=await reviewForward(d,it,p);
          if (!revision) return false;
          p.forward_revision=revision;
        }
      }
      const r = isNew ? await api("POST", "/api/items", { year: d.year, month: d.month, ...p }) : await itemRequest(it, "PATCH", p);
      renderMonth(r); toast(isNew ? "Posten lades till" : "Sparat");
    },
  });
  if (chooseAccount) chooseSavings();
  else dialog(isNew ? "Ny post" : it.label, body, buttons);
}

async function undoChange(d) {
  const change=d.last_change;
  await pendingEdits;
  if (!change || !currentPeriod(d)) return;
  if (change.token!==ST.data.last_change?.token) {
    toast("En ny ändring sparades. Kontrollera vad du vill ångra.", true);
    return;
  }
  const month=periodName([d.year,d.month]);
  const password=h("input",{type:"password",autocomplete:"current-password"});
  const messages={
    schedule:"Månadsraderna återställs för "+change.periods.map(p=>periodName(p)).join(", ")+". Betalningsschemat ligger kvar.",
    reset:"Betalmarkeringar, utfall och status återställs för "+month+".",
    remove:"Hela budgeten för "+month+" återställs, inklusive inkomster, anteckning, status och eventuella kontoavstämningar och interna överföringar.",
    forward:change.periods.length?"Budgetbeloppet återställs i "+change.periods.map(p=>periodName(p)).join(", ")+".":"Månadsraderna behålls.",
    add:"Den nya posten tas bort från "+month+".",
    delete:"Posten läggs tillbaka i "+month+".",
    edit:"Posten återställs i "+month+".",
    status:"Föregående månadsstatus återställs för "+month+".",
    month:"Uppgiften återställs för "+change.periods.map(periodName).join(", ")+"."
  };
  const body=h("div",{class:"forward-preview"},
    h("h3",null,change.title),
    change.label?h("p",null,h("strong",null,change.label)):null,
    change.budget?h("p",{class:"info"},fmt(change.budget[0])+" → "+fmt(change.budget[1])):null,
    h("p",null,messages[change.action]),
    change.price?h("p",null,"Det tidigare priset i betalningsschemat återställs."):null,
    change.passed.length?h("p",{class:"info"},"Autogiro har räknats med sedan ändringen. Kontrollera dragningarna innan du ångrar. Berörda datum är "+change.passed.join(", ")+"."):null,
    change.password?h("p",null,"Andra månaders poster lämnas kvar. Saldon som förs vidare kan ändras."):null,
    change.password?field("Bekräfta med lösenord",password):null);
  const {el}=dialog("Ångra i "+month,body,[{label:"Avbryt"},
    {label:change.password?"Återställ månaden":"Ångra ändring",cls:"primary",onClick:async()=>{
      const data={token:change.token};
      if(change.password) data.password=password.value;
      const result=await api("POST","/api/month/"+d.year+"/"+d.month+"/undo-change",data);
      if (currentPeriod(result)) {
        ST.filter=0;
        renderMonth(result);
      }
      toast(change.password?"Månaden har återställts.":"Ändringen har ångrats.");
    }}]);
  if(change.password) {
    const submit=$(".d-foot .primary",el);
    submit.disabled=true;
    password.oninput=()=>{submit.disabled=!password.value;};
  }
}

function paintUndo(d) {
  const button=$("#undo-change");
  if (!button || !currentPeriod(d)) return;
  button.hidden=!d.last_change;
  if (!d.last_change) return;
  const c=d.last_change;
  button.textContent=c.password?"Ångra rensning":(c.action==="forward" || (c.action==="month" && c.periods.length>1))?"Ångra ändring framåt":"Ångra senaste";
  button.title=c.title+(c.label?" · "+c.label:"");
  button.onclick=()=>undoChange(d);
}

async function clearMonth(d) {
  await pendingEdits;
  if (!currentPeriod(d)) return;
  const month=ST.data;
  if (!month.exists) return;
  const title=periodName([month.year,month.month]);
  const choice=select([["","Välj vad du vill rensa"],["reset","Behåll budgetraderna"],
    ["delete","Ta bort hela månadsbudgeten"]],"");
  const password=h("input",{type:"password",autocomplete:"current-password"});
  const explanation=h("div",{class:"info"});
  const payments=month.items.filter(i=>i.paid).length;
  const actuals=month.items.filter(i=>i.actual!==null).length;
  const warning=h("div",{hidden:true},explanation,
    h("p",null,"Konton, lånesaldon, fondvärden och betalningsscheman ligger kvar. Saldon som förs vidare kan ändras."),
    h("p",null,"Du kan normalt ångra rensningen här i månaden. Senare ändringar kan hindra det."),
    h("p",{class:"small muted"},"En säkerhetskopia skapas först. Återställning av kopian ersätter hela databasen."),
    field("Bekräfta med lösenord",password));
  const {el}=dialog("Rensa "+title,h("div",null,field("Vad vill du göra?",choice),warning),
    [{label:"Avbryt"},{label:"Rensa",cls:"danger",onClick:async()=>{
      if (!choice.value || !password.value) throw new Error("Välj åtgärd och ange lösenordet.");
      const remove=choice.value==="delete";
      await api(remove?"DELETE":"POST","/api/month/"+month.year+"/"+month.month+(remove?"":"/reset"),
        {password:password.value,revision:month.clear.revision});
      ST.filter=0;
      await route();
      toast((remove?"Tog bort budgeten för ":"Nollställde betalningar i ")+title+". "+
        ($("#undo-change:not([hidden])") && currentPeriod(month) && ST.data?.last_change?.password
          ? "Välj Ångra rensning vid månadens namn." : "Säkerhetskopian finns under Inställningar."));
    }}]);
  const submit=$(".d-foot .danger",el);
  submit.disabled=true;
  choice.onchange=()=>{
    password.value="";
    submit.disabled=true;
    warning.hidden=!choice.value;
    const remove=choice.value==="delete";
    submit.textContent=remove?"Ta bort månadsbudgeten":"Nollställ betalningar";
    explanation.replaceChildren(h("strong",null,cap(title)),h("p",null,
      remove ? "Alla poster ("+month.items.length+"), inklusive inkomster, samt månadens inställningar, anteckning och eventuella kontoavstämningar och interna överföringar tas bort." :
      payments+(payments===1?" betalmarkering":" betalmarkeringar")+" och "+actuals+" utfall tas bort. Budgetbelopp, datum, anteckningar, avstämningar och interna överföringar finns kvar. Autogiro räknas fortfarande enligt dina inställningar."),
      h("span",{class:"small"},"Månadsstatus och möjligheten att ångra kopieringen för denna månad försvinner."));
  };
  password.oninput=()=>{submit.disabled=!choice.value || !password.value;};
}

function renderMonthNote(d) {
  const ta = h("textarea", { "aria-label": "Anteckning för månaden", maxlength: 2000 }, d.data.note || "");
  let original = ta.value;
  ta.addEventListener("change", async () => {
    ta.readOnly = true;
    try {
      const r = await queueEdit(()=>api("PATCH", `/api/month/${d.year}/${d.month}`, {note:ta.value, before:{note:original}}));
      original = ta.value = r.data.note;
      if (currentPeriod(r)) { ST.data = r; paintCalendar(r); }

    } catch { ta.value = original; }
    finally { ta.readOnly = false; }
  });
  return h("section", { class: "card" }, h("h2", null, "Anteckning"), h("p", { class: "muted small" }, "Fri text för månaden."), ta);
}

function renderCashflow(d) {
  const cf = d.summary.cashflow, f = d.summary.formulas;
  const line = (label, v, sign, note) => h("tr", null, h("td", null, label, note ? h("div", { class: "muted small" }, note) : null), h("td", { class: "r" }, sign), h("td", { class: "r" }, amtSpan(v)));
  const pays = d.items.filter((i) => i.kind === "reserve_payment" || i.kind === "card_invoice");
  const credit = d.items.filter(i => i.credit_purchase);
  const stages=["Hittills","Återstår","Hela månaden"];
  const flow=(label,key,formula)=>h("tr",null,
    h("th",{scope:"row"},label,formula?fxBtn(formula,"ƒ"):null),
    [d.summary.real,d.summary.cashflow_remaining,cf].map((data,index)=>
      h("td",{class:"r"},h("span",{class:"stage"},stages[index]),amtSpan(data[key]))));
  return h("div", null,
    h("section",{class:"card"},h("h2",null,"Kassaflöde"),
      h("table",{class:"flow"},h("thead",null,h("tr",null,h("th",null,"Samlat"),
        stages.map(label=>h("th",{class:"r",scope:"col"},label)))),
        h("tbody",null,flow("Inbetalningar","in"),flow("Utbetalningar","out"),
          flow("Netto","net",f.real),flow("Till separata reserver","transfers"),
          flow("Betalt ur separata reserver","direct"),
          cf.internal_net?flow("Interna flyttar till eller från lönekontot","internal_net"):null,
          flow("Kassaflöde lönekonto","payroll_net"))),
      h("p",null,"Utfall ändrar beloppet. Markera manuella utgifter som betalda när pengarna har dragits. Autogiro räknas vid valt datum eller direkt vid registrerat utfall."),
      h("p",{class:"muted small"},"Levnadsbudgeten ingår i Återstår. Överföringar till separata reserver minskar bara lönekontot. Betalningar därifrån ingår bara i det samlade kassaflödet."),
      d.summary.income_total && !d.summary.real.in ? h("p",{class:"warn"},"Inga inkomster är markerade som mottagna. Nettot här kan därför vara lägre än i budgeten."):null),
    h("details", { class: "card flow-detail" }, h("summary",null,"Så räknas hela månaden"),
      fxBtn(f.cashflow),
      h("table", null, h("tbody", null,
        line("Inbetalningar (netto)", cf.in, "+"),
        line("Räkningar som dras från kontot", cf.bills_from_bank, MINUS),
        line("Betalningar ur reserv", cf.reserve_payments, MINUS, "Dras från vald reserv"),
        line("Kreditkortsfakturor", cf.card_invoices, MINUS, "Köpen är redan bokförda"),
        line("Levnadskostnader (budget)", cf.living, MINUS)),
      h("tfoot", null, h("tr", null, h("td", null, "Netto kassaflöde"), h("td"), h("td", { class: "r" }, amtSpan(cf.net)))))),
    h("section", { class: "card" }, h("h2", null, "Överföringar och kreditköp"),
      h("table", null, h("tbody", null,
        line("Transport och reserver", cf.allocations_internal, ""),
        line("Bokfört på kreditkort (betalas via faktura)", cf.on_credit_card, "")))),
    pays.length ? h("section", { class: "card" }, h("h2", null, "Betalningar ur reserv och kortfakturor"),
      h("table", null, h("tbody", null, pays.map((i) => h("tr", null, h("td", null, i.label), h("td", null, d.kinds[i.kind]),
        h("td", null, (d.accounts.find((a) => a.id === i.account_id) || {}).name || ""), h("td", { class: "r" }, amtSpan(i.eff))))))) : null,
    credit.length ? h("section", { class: "card" }, h("h2", null, "Bokfört på kreditkort"),
      h("table", null, h("tbody", null, credit.map((i) => h("tr", null, h("td", null, i.label), h("td", { class: "r" }, amtSpan(i.eff))))))) : null);
}

document.addEventListener("DOMContentLoaded", boot);
