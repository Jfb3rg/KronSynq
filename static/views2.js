/* KronSynq – årsvy, skulder & sparande, abonnemang & valuta. */
"use strict";

/* ---------- år ---------- */
const YEAR_ROWS = [
  ["income_total", "Nettoinkomster", true], ["gross","Bruttolön (separat)",true], ["fixed_only", "Fasta räkningar", true], ["loans", "Lån", true],
  ["subs", "Abonnemang", true],
  ["autogiro_only", "Autogiro", true], ["savings_part", "Sparande i räkningar", true], ["bills_total", "Summa räkningar", true],
  ["left", "Kvar efter räkningar", true], ["allocs_total", "Transport och reserver", true], ["disposable", "Kvar att leva för", true],
  ["living_budget", "Levnadsbudget", true], ["extra", "Kan sparas extra", true],
  ["savings_budget", "Planerat sparande", true], ["savings_actual", "Bokfört sparande", true],
  ["reserve_payments", "Uttag ur reserv · plan med utfall", true], ["card_invoices", "Kortfakturor · plan med utfall", true],
];
const YEAR_SUMS = ["income_total", "bills_total", "left", "disposable", "extra"];
const val = (m, k) => !m.exists ? null : (["fixed", "subs", "autogiro"].includes(k) ? m.bills[k] : m[k]);

// Länkar från översikterna visar alltid hela budgeten, även efter ett filter eller Kassaflöde.
function openFullMonth(year, month) {
  ST.mode = "budget"; ST.filter = 0;
  gotoMonth(year, month);
}
const onActivate = (action) => (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); action(); } };

function yearAmount(year, key, label, amount) {
  return h("button",{class:"amount-link", "aria-label":"Visa poster för " + label + " " + year + ", " + fmt(amount),
    onclick:()=>drillDialog(year,key,null,label)},amtSpan(amount));
}

function balanceTable(d) {
  const rows = [...d.balances.debts, ...d.balances.accounts];
  return h("section",{class:"card"},h("h2",null,"Senaste saldon"),
    h("p",{class:"muted small"},"Bokfört bygger på avläsningar, autogiro och bekräftade betalningar. ISK visar senast registrerade marknadsvärde. Planen tar även med obetalda poster till årets slut."),
    h("div",{class:"tablewrap"},h("table",null,
      h("thead",null,h("tr",null,h("th",null,"Konto eller skuld"),h("th",{class:"r"},"Bokfört"),h("th",{class:"r"},"Enligt plan"))),
      h("tbody",null,rows.map(x=>{
        const sign = DEBT_KIND[x.kind] ? -1 : 1;
        return h("tr",null,h("td",null,h("a",{href:"#/konton/"+d.year},x.name),
          h("div",{class:"muted small"}, DEBT_KIND[x.kind] || ACC_KIND[x.purpose==="isk"?"isk":x.kind])),
          h("td",{class:"r"}, x.actual_balance == null ? "okänt" : amtSpan(sign*x.actual_balance),
            x.actual_as_of ? h("div",{class:"muted small"},x.actual_as_of) : null),
          h("td",{class:"r"},x.balance == null ? "okänt" : amtSpan(sign*x.balance)));
      })))));
}

VIEWS.ar = async (args, tok) => {
  const y = Number(args[0]) || ST.year || new Date().getFullYear();
  const cmp = args[1] && Number(args[1]) !== y ? Number(args[1]) : null;
  if (args[1] && !cmp) history.replaceState(null, "", `#/ar/${y}`);
  const ys = await api("GET", "/api/years");
  const d = await api("GET", `/api/year/${y}${cmp ? `?compare=${cmp}` : ""}`);
  if (stale(tok)) return;
  selectPeriod([y,ST.month]);
  const years = Array.from(new Set([...ys.years, y, new Date().getFullYear()])).sort();
  const ysel = select(years.map((x) => [x, x]), y, { "aria-label": "År" });
  const csel = select([["", "Jämför med…"], ...years.filter((x) => x !== y).map((x) => [x, x])], cmp ?? "", { "aria-label": "Jämför med år" });
  const show = () => { location.hash = `#/ar/${ysel.value}${csel.value && csel.value !== ysel.value ? "/" + csel.value : ""}`; };
  ysel.addEventListener("change", show);
  csel.addEventListener("change", show);
  const t = d.totals;
  const tiles = h("div", { class: "hero" },
    tile("Nettoinkomster " + y, t.income_total, `Brutto ${fmt(t.gross)} (separat)`, null),
    tile("Kvar att leva för " + y, t.disposable, `Räkningar ${fmt(t.bills_total)} · avsättningar ${fmt(t.allocs_total)}`, null),
    tile("Kan sparas extra", t.extra, `Bokfört sparande ${fmt(t.savings_actual)}`, null));
  const main = $("#main");
  main.replaceChildren(
    h("div", { class: "toolbar" }, h("h1", null, "Årsöversikt"), h("div", { class: "spacer" }), ysel, csel,
      h("button",{class:"btn",onclick:()=>compareMonths(d)},"Jämför månader"),
      h("button", { class: "btn", onclick: async () => download(await api("GET", `/api/export/${y}.xlsx`), `kronsynq-${y}.xlsx`) }, "Exportera XLSX")),
    tiles,
    h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", null, "Månad för månad"), h("span", { class: "muted small" }, "Klicka på en månad för att öppna den")),
      yearChart(d, d.compare)),
    h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", null, "Alla tolv månader"), h("span", { class: "muted small" }, "Belopp i kronor. Välj ett belopp för att se posterna eller en månad för att öppna budgeten.")),
      h("div", { class: "tablewrap year-wrap" }, yearTable(d))),
    h("div", { class: "cards2" },
      h("section", { class: "card" }, h("h2", null, "Skatt och reserver"), h("table", null, h("tbody", null,
        [["tax_actual","Betald fordonsskatt"],["lenses_actual","Betalda linser"],
          ["tax_alloc_actual","Överfört till skatt och linser"],["tax_alloc","Avsättning enligt plan"]].map(([key,label]) =>
          h("tr",null,h("td",null,label),h("td",{class:"r"},yearAmount(y,key,label,d[key])))),
        h("tr",null,h("td",{class:"muted small",colspan:2},"Avsättningen räknas bara en gång i budgeten."))))),
      balanceTable(d)),
    forecastCard(d),
    d.compare ? compareCard(d, d.compare) : "");
};

function yearChart(d, c) {
  const W = Math.round(Math.max(340, Math.min(1100, ($("#main").clientWidth || 900) - 64))), H = W < 600 ? 240 : 300, P = { l: 58, r: 8, t: 12, b: 28 };
  const ms = d.months;
  const outs = ms.map((m) => m.exists ? m.bills_total + m.allocs_total : 0);
  const vals = [...ms.map((m) => m.exists ? m.income_total : 0), ...outs, ...ms.map((m) => m.exists ? m.disposable : 0),
    ...(c ? c.months.map((m) => m.exists ? m.disposable : 0) : [])];
  let max = Math.max(0, ...vals), min = Math.min(0, ...vals);
  if (max === min) max = min + 100000;
  const step = niceStep((max - min) / 4);
  max = Math.ceil(max / step) * step; min = Math.floor(min / step) * step;
  const y = (v) => P.t + (H - P.t - P.b) * (1 - (v - min) / (max - min));
  const bw = (W - P.l - P.r) / 12;
  const g = s("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": `Inkomster, utgifter och disponibelt per månad ${d.year}` });
  const grid = s("g", { class: "grid axis" });
  for (let v = min; v <= max + 1; v += step) {
    grid.append(s("line", { x1: P.l, x2: W - P.r, y1: y(v), y2: y(v), class: v === 0 ? "zero" : null }),
      s("text", { x: P.l - 6, y: y(v) + 4, "text-anchor": "end" }, fmt(v, { unit: false, whole: true }).replace(/,00$/, "")));
  }
  g.append(grid);
  const bars = s("g"), axis = s("g", { class: "axis" });
  const barW = Math.min(22, (bw - 10) / 2);
  const bar = (x, v, cls) => {
    const y0 = y(0), y1 = y(v);
    const top = Math.min(y0, y1), hgt = Math.max(Math.abs(y1 - y0), v ? 1 : 0);
    const r = Math.min(4, hgt / 2, barW / 2);
    // rundat i dataänden, rakt mot baslinjen
    const up = v >= 0;
    const p = up ? `M${x},${top + hgt} V${top + r} Q${x},${top} ${x + r},${top} H${x + barW - r} Q${x + barW},${top} ${x + barW},${top + r} V${top + hgt} Z`
      : `M${x},${top} V${top + hgt - r} Q${x},${top + hgt} ${x + r},${top + hgt} H${x + barW - r} Q${x + barW},${top + hgt} ${x + barW},${top + hgt - r} V${top} Z`;
    return s("path", { d: p, class: cls });
  };
  ms.forEach((m, i) => {
    const cx = P.l + bw * i + bw / 2;
    if (m.exists) {
      bars.append(bar(cx - barW - 1, m.income_total, "s1"), bar(cx + 1, outs[i], "s2"));
    }
    axis.append(s("text", { x: cx, y: H - 8, "text-anchor": "middle" }, MONTHS_SHORT[i]));
  });
  g.append(bars, axis);
  const linePts = (arr) => arr.map((m, i) => m.exists ? [P.l + bw * i + bw / 2, y(m.disposable)] : null);
  const drawLine = (pts, cls) => {
    let dstr = "", pen = false;
    pts.forEach((p) => { if (!p) { pen = false; return; } dstr += (pen ? "L" : "M") + p[0] + "," + p[1]; pen = true; });
    if (dstr) g.append(s("path", { d: dstr, class: cls }));
  };
  if (c) drawLine(linePts(c.months), "s3c");
  const pts = linePts(ms);
  drawLine(pts, "s3");
  pts.forEach((p) => p && g.append(s("circle", { cx: p[0], cy: p[1], r: 4, class: "s3d" })));
  // hover-lager
  const tip = h("div", { class: "tip hidden" });
  document.body.append(tip);
  ms.forEach((m, i) => {
    const hit = s("rect", { x: P.l + bw * i, y: P.t, width: bw, height: H - P.t - P.b, class: "hit", tabindex: 0, role: "button",
      "aria-label": `${cap(MONTHS[i])}: ${m.exists ? `netto ${fmt(m.income_total)}, utgifter ${fmt(outs[i])}, disponibelt ${fmt(m.disposable)}` : "ingen budget"}` });
    const show = (ev) => {
      const rows = m.exists ? [["Nettoinkomster", m.income_total], ["Räkningar + avsättningar", outs[i]], ["Kvar att leva för", m.disposable]] : [];
      if (c && c.months[i].exists) rows.push([`Kvar att leva för ${c.year}`, c.months[i].disposable]);
      tip.replaceChildren(h("strong", null, `${cap(MONTHS[i])} ${d.year}`), ...(rows.length ? rows.map(([k, v]) => h("div", { class: "tr" }, h("span", null, k), amtSpan(v))) : [h("div", { class: "muted" }, "Ingen budget")]));
      tip.classList.remove("hidden");
      const r = (ev.target.getBoundingClientRect ? ev.target.getBoundingClientRect() : { right: ev.clientX, top: ev.clientY });
      let left = (ev.clientX || r.right) + 14; if (left + 220 > window.innerWidth) left = (ev.clientX || r.left) - 230;
      tip.style.left = Math.max(4, left) + "px"; tip.style.top = Math.max(4, (ev.clientY || r.top) - 20) + "px";
    };
    hit.addEventListener("mousemove", show); hit.addEventListener("focus", show);
    hit.addEventListener("mouseleave", () => tip.classList.add("hidden")); hit.addEventListener("blur", () => tip.classList.add("hidden"));
    hit.addEventListener("click", () => { tip.remove(); openFullMonth(d.year, i + 1); });
    hit.addEventListener("keydown", (e) => { if (e.key === "Enter") { tip.remove(); openFullMonth(d.year, i + 1); } });
    g.append(hit);
  });
  window.addEventListener("hashchange", () => tip.remove(), { once: true });
  const legend = h("div", { class: "legend" }, h("span", null, h("i", { class: "l1" }), "Nettoinkomster"), h("span", null, h("i", { class: "l2" }), "Räkningar + avsättningar"),
    h("span", null, h("i", { class: "l3" }), `Kvar att leva för ${d.year}`), c ? h("span", null, h("i", { class: "l3c" }), `Kvar att leva för ${c.year}`) : null);
  return h("div", null, legend, g);
}
function niceStep(raw) {
  const p = Math.pow(10, Math.floor(Math.log10(Math.max(raw, 1))));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= raw) return m * p;
  return 10 * p;
}

function yearTable(d) {
  const thead = h("thead", null, h("tr", null, h("th", { scope: "col" }, "Post"), d.months.map((m) => h("th", { class: "r", scope: "col" },
    h("a", { href: `#/manad/${d.year}/${m.month}`, "aria-label": `Öppna ${monthName(m.month)} ${d.year}`,
      onclick: (e) => { if (e.ctrlKey || e.metaKey || e.shiftKey) return; e.preventDefault(); openFullMonth(d.year, m.month); } }, cap(MONTHS_SHORT[m.month - 1])))),
    h("th", { class: "r year-total", scope: "col" }, "Året")));
  const cell = (key, month, label, amount, cls = "") => {
    const open = () => drillDialog(d.year, key, month, label);
    return h("td", { class: "cell" + cls, tabindex: 0, title: "Visa poster", onclick: open, onkeydown: onActivate(open) }, amount);
  };
  // Visa ören när de finns. Valutaenheten står i tabellens rubrik.
  const amount = value => amtSpan(value, {whole:true, unit:false});
  const rows = YEAR_ROWS.map(([k, label]) => {
    const total = d.months.reduce((a, m) => a + (val(m, k) || 0), 0);
    return h("tr", { class: YEAR_SUMS.includes(k) ? "sum-row" : null }, h("td", null, label), d.months.map((m) => {
      const v = val(m, k);
      return v === null ? h("td", { class: "r muted" }, "–") : cell(k, m.month, label, amount(v));
    }), cell(k, null, label, h("strong", null, amount(total)), " year-total"));
  });
  return h("table", { class: "year-table" }, thead, h("tbody", null, rows));
}

function openYearItem(i, metric) {
  $$("dialog").forEach((x) => { x.close(); x.remove(); });
  const section = metric === "subs" || i.kind === "card_sub" ? "subs" : undefined;
  openBudgetRow(i.year, i.month, { id: i.id, label: i.label, kind: i.kind, section });
}

async function drillDialog(year, metric, month, label) {
  const r = await api("GET", `/api/year/${year}/drill?metric=${metric}${month ? `&month=${month}` : ""}`);
  const kinds = KINDS;
  dialog(`${label} – ${month ? cap(monthName(month)) + " " : ""}${year}`, h("div", null,
    r.items.length ? h("table", null,
      h("thead", null, h("tr", null, h("th", null, "Mån"), h("th", null, "Post"), h("th", null, "Typ"), h("th", { class: "r" }, "Belopp"))),
      h("tbody", null, r.items.map((i) => h("tr", { class: "clickable", onclick: () => openYearItem(i, metric) },
        h("td", null, MONTHS_SHORT[i.month - 1]),
        h("td", null, h("button", { type: "button", class: "amount-link year-item", "aria-label": `Öppna ${i.label} i ${monthName(i.month)} ${i.year}` }, i.label),
          i.source_ref ? h("div", { class: "src muted small" }, i.source_ref) : null),
        h("td", { class: "small muted" }, i.kind === "gross" ? "Lön före skatt" : kinds[i.kind] || i.kind), h("td", { class: "r" }, amtSpan(i.eff))))),
      h("tfoot", null, h("tr", null, h("td", { colspan: 3 }, "Summa"), h("td", { class: "r" }, amtSpan(r.total)))))
      : h("p", { class: "muted" }, "Inga poster.")), [{ label: "Stäng", cls: "primary" }], { noFocus: true });
}

function compareCard(a, b) {
  const count=d=>d.months.filter(m=>m.exists).length;
  const coverage=d=>d.year+" · "+count(d)+" av 12 månader";
  return h("section", { class: "card" }, h("h2", null, `Jämförelse ${a.year} mot ${b.year}`),
    h("p",{class:count(a)===count(b)?"muted":"info"},coverage(a)+" · "+coverage(b)+
      (count(a)===count(b)?"":". Åren har olika många registrerade månader. Summorna gäller bara registrerade månader.")),
    h("div", { class: "tablewrap" }, h("table", null,
      h("thead", null, h("tr", null, h("th", null, "Post"), h("th", { class: "r" }, a.year), h("th", { class: "r" }, b.year), h("th", { class: "r" }, "Skillnad"))),
      h("tbody", null, [...YEAR_ROWS, ["tax_actual","Faktisk skattekostnad"],["lenses_actual","Betalda linser"]].map(([k, label]) => {
        const amount = d => d[k] ?? d.months.reduce((sum, m) => sum + (val(m, k) || 0), 0);
        const va = amount(a), vb = amount(b);
        return h("tr", null, h("td", null, label), h("td", { class: "r" }, yearAmount(a.year,k,label,va)),
          h("td", { class: "r" }, yearAmount(b.year,k,label,vb)), h("td", { class: "r" }, amtSpan(va - vb, { plus: true })));
      })))));
}

/* ---------- skulder & sparande ---------- */
const DEBT_KIND = { loan: "Lån", credit: "Kredit", internal: "Internt lån" };
const PURPOSE = { "": "—", transport: "Transport", tax: "Fordonsskatt & linser", other: "Övrigt", custom: "Eget syfte" };

function transferControls(d,month) {
  const available=d.accounts.filter(a=>!a.archived && a.kind!=="reserve" && a.purpose!=="isk" &&
    a.ledger[month-1].exists && (!a.opening_year || a.opening_year<d.year ||
      (a.opening_year===d.year && a.opening_month<=month)));
  const moves=d.transfers.filter(t=>t.month===month);
  const name=id=>accountName(d.accounts.find(a=>a.id===id),d.accounts);
  const date=period([d.year,month]);
  const undo=async t=>{
    if(!await confirmDialog("Ångra överföring",date+" · "+name(t.source)+" → "+name(t.target)+" · "+fmt(t.amount)+". Båda kontona räknas om.","Ångra överföring",true)) return;
    await api("DELETE","/api/transfers/"+t.id,{revision:t.revision});
    route();
  };
  function add(){
    const choices=[["","Välj konto…"],...available.map(a=>[a.id,accountName(a,d.accounts)])];
    const from=select(choices,""), to=select(choices,""), amount=amountInput(null);
    const preview=h("p",{"aria-live":"polite"});
    const selected=field=>available.find(a=>a.id===Number(field.value));
    const refresh=()=>{
      for(const opt of to.options) opt.disabled=!!opt.value && opt.value===from.value;
      if(from.value===to.value) to.value="";
      preview.replaceChildren();
      let n;
      try { n=readAmount(amount); } catch { return; }
      if(!(n>0) || !selected(from) || !selected(to)) return;
      for(const field of [from,to]){
        const a=selected(field),r=a.ledger[month-1];
        const newBalance=r.actual_closing==null?null:r.actual_closing+(field===from?-n:n);
        preview.append(h("div",null,a.name," · ",fmt(r.actual_closing)," → ",amtSpan(newBalance)));
      }
    };
    from.onchange=to.onchange=amount.oninput=refresh;
    dialog("Överför mellan konton",h("div",null,h("strong",null,date),
      h("p",null,"Registrera en flytt som redan är gjord. Inga pengar skickas till banken. En överföring som redan finns under Månad ska bara registreras där."),
      h("p",{class:"small muted"},"Vanliga radändringar kan fortfarande ångras. En överföring kan däremot spärra ångring av rensning eller kopiering tills du tar bort den."),
      field("Från konto",from),field("Till konto",to),field("Belopp i kronor",amount),preview),
      [{label:"Avbryt"},{label:"Spara överföring",cls:"primary",onClick:async()=>{
        const source=selected(from),target=selected(to),n=readAmount(amount,{allowEmpty:false});
        if(!source || !target || source===target || n<=0) throw new Error("Välj två olika konton och ange ett positivt belopp.");
        if([source,target].some(a=>a.ledger[month-1].check!=null)) throw new Error("Ångra först avstämningen för månaden på de berörda kontona.");
        await api("POST","/api/transfers",{year:d.year,month,amount:n,source:source.id,target:target.id,
          revisions:[source.ledger[month-1].revision,target.ledger[month-1].revision]});
        toast("Överföringen är registrerad");
        route();
      }}]);
  }
  return h("div",null,
    h("button",{class:"btn",onclick:()=>available.length>=2?add():toast("Skapa månaden och välj två aktiva bank- eller sparkonton, inklusive barnsparande.",true)},"Överför mellan konton"),
    moves.length?h("p",{class:"muted small"},"Interna överföringar påverkar bara kontosaldona."):null,
    moves.map(t=>h("div",{class:"row"},name(t.source)+" → "+name(t.target),amtSpan(t.amount),
      h("button",{class:"btn ghost",onclick:()=>undo(t)},"Ångra överföring"))));
}

function savingsOverview(d) {
  const panel=h("section",{class:"card savings-overview","aria-label":"Sparande per månad"});
  const month=select(MONTHS.map((n,i)=>[i+1,cap(n)]),ST.month,{"aria-label":"Månad för sparande"});
  const sum=(rows,key)=>rows.reduce((total,row)=>total+(row[key]??0),0);
  const edit=async row=>{
    const data=await api("GET","/api/month/"+d.year+"/"+row.month);
    if(!panel.isConnected || +month.value!==row.month) return;
    const item=data.items.find(i=>i.id===row.id && i.kind==="savings_transfer");
    if(!item) {toast("Sparraden har ändrats. Laddar om.");return route();}
    editSavings(data,item);
  };
  const display=()=>{
    const rows=d.savings.filter(r=>r.month===+month.value);
    const list=rows.map(row=>{
      const account=d.accounts.find(a=>a.id===row.account_id);
      const choose=row.investment?"Koppla ISK":"Välj sparkonto";
      const ledger=account?.ledger?.find(r=>r.month===row.month);
      const dated=row.investment && ledger;
      const status=debitLabel(row) || (row.booked==null?"Planerat":"Betalt");
      return h("div",{class:"saving-row"},
        h("div",null,h("strong",null,row.label),h("small",{class:"muted"},status),
          account?h("small",null,"Till ",accountName(account,d.accounts)):null,
          account && !row.investment && account.purpose!=="isk"?h("small",{class:"month-balance"},"Kontots saldo efter "+monthName(row.month)+" ",fmt(ledger?.actual_closing)):null,
          row.investment?h("small", {class:"fund-value"},"ISK / fonder · Marknadsvärde ",
            dated?.value_date?fmt(dated.actual_closing)+" ("+dated.value_date+")":"okänt"):null,
          row.investment && account && !account.archived && d.year<=Number(todayISO().slice(0,4))
            ?h("button",{class:"amount-link small",onclick:()=>valuationDialog(account)},"Ange marknadsvärde"):null),
        h("div",null,h("small",{class:"muted"},row.actual==null?"Planerat":"Utfall"),amtSpan(row.actual??row.budget)),
        h("div",null,h("small",{class:"muted"},"Medräknat"),row.booked==null?"—":amtSpan(row.booked)),
        h("button",{type:"button",class:"btn"+(account?"":" choose-account"),onclick:()=>edit(row),
          "aria-label":(account?"":choose+" · ")+"Ändra sparande för "+row.label},account?"Ändra":choose));
    });
    panel.replaceChildren(
      h("div",{class:"card-head"},h("h2",null,"Månadens insättningar · "+d.year),month),
      h("p",{class:"muted small"},"Så mycket förs över under månaden. Hur mycket som finns på kontona ser du under Saldon."),
      h("p",null,"Medräknat i "+monthName(+month.value)+" ",h("strong",null,fmt(sum(rows,"booked")))),
      ...(rows.some(r=>r.investment)?[h("p",{class:"muted small"},"Insättningar och fondvärde kan skilja sig åt.")]:[]),
      ...(rows.length?list:[h("p",{class:"muted"},"Inga sparöverföringar i "+monthName(+month.value)+".")]),
      transferControls(d,+month.value),
      h("h3",null,"Hela året"),
      h("p",null,"Insatt och medräknat under "+d.year+" ",h("strong",null,fmt(sum(d.savings,"booked")))),
      h("p",{class:"small muted"},"Här visas även sparande utan valt konto. Endast kopplade rader påverkar kontosaldon. Autogiro räknas från förfallodagen eller månadens början om datum saknas. Ingen bankkontroll görs."),
      h("a",{href:"#/manad/"+d.year+"/"+month.value},"Öppna "+monthName(+month.value)+" i Månad"));
  };
  month.onchange=()=>{selectPeriod([d.year,+month.value]);history.replaceState(null,"","#/konton/"+d.year+"/"+month.value);display();};
  display();
  return panel;
}

VIEWS.konton = async (args, tok) => {
  const y=Number(args[0]) || ST.year;
  const [d,ys]=await Promise.all([api("GET","/api/accounts?year="+y+"&archive=1"),api("GET","/api/years")]);
  if (stale(tok)) return;
  const selected=Number(args[1]);
  selectPeriod([y,Number.isInteger(selected) && selected>=1 && selected<=12 ? selected : ST.month]);
  const years=[...new Set([...ys.years,y,y-1,y+1])].filter(v=>v>=1900 && v<=2200).sort();
  const yearSelect=select(years.map(v=>[v,v]),y,{"aria-label":"År för skulder och sparande"});
  yearSelect.onchange=()=>{location.hash="#/konton/"+yearSelect.value;};
  const main = $("#main");
  const accRows = d.accounts.filter(a=>!a.archive_only);
  const archive = d.accounts.filter(a=>a.archived);
  d.accounts=accRows;
  const debts = d.debts;
  const unknown = debts.filter(x => x.actual_balance == null).length;
  const totalDebt = debts.reduce((s2, x) => s2 + (x.actual_balance || 0), 0);
  const savings=accRows.filter(a=>a.kind!=="bank" && !a.simple_transport);
  const known=savings.filter(a=>a.actual_balance!=null);
  const missing=savings.length-known.length;
  const totalSave=savings.length && !known.length ? null : known.reduce((sum,a)=>sum+a.actual_balance,0);
  main.replaceChildren(
    h("div", { class: "toolbar" }, h("h1", null, "Skulder och sparande"), yearSelect, h("div", { class: "spacer" }),
      h("button", { class: "btn", onclick: () => accountDialog(null) }, "+ Konto / reserv / sparmål"),
      h("button", { class: "btn", onclick: () => debtDialog(null) }, "+ Lån / kredit")),
    h("div", { class: "info" }, "Bokfört följer avläsningar, autogiro och bekräftade överföringar. Markera manuella betalningar som betalda. Planen tar med registrerade poster till och med december "+y+". På lönekontot ingår även levnadsbudgeten i planen. Okända saldon ingår inte i summorna."),
    h("div", { class: "hero" },
      tile(unknown ? "Kända skulder" : "Total skuld "+y, unknown && unknown === debts.length ? null : -totalDebt,
        unknown ? `${unknown} saknar saldo · se Historik` : `${debts.length} skulder`, null),
      tile("Sparkonton, reserver och ISK", totalSave,
        (missing===1?"1 okänt saldo. ":missing?missing+" okända saldon. ":"")+"Senaste kända värden till och med december "+y+".", null),
      tile("Känt sparande minus skulder", unknown || totalSave==null ? null : totalSave - totalDebt,
        unknown ? "Skuldsaldo saknas" : "Bankkonton ingår inte"+(missing===1?" · 1 okänt saldo":missing?" · "+missing+" okända saldon":""), null)),
    h("details",{class:"card flow-detail"},h("summary",null,"Vilka saldon ingår?"),
      h("p",null,"Senaste bokförda sparande, reserver och fondvärden minus skulder. Arkiverade konton och lån med poster i år ingår. Om en skuld är okänd visas inget netto."),
      h("ul",null,[...accRows,...debts].map(a=>h("li",null,a.name,a.archived?" (arkiverat)":""," · ",
        a.kind==="bank" || a.simple_transport?"ingår inte":a.actual_balance==null?"okänt saldo, ingår inte":
          debts.includes(a)?"skuld, dras av "+fmt(a.actual_balance):fmt(a.actual_balance)))),
      h("p",{class:"muted small"},"Arkiverade konton och lån utan underlag för året ingår inte.")),
    savingsOverview(d),
    h("h2", { class: "group-title" }, "Saldon"),
    h("p", { class: "muted small" }, "Konton, reserver och sparmål visas här. Ta bort tomma konton eller arkivera konton med historik."),
    accountSection("Sparkonton och bankkonton", accRows.filter(a => a.kind !== "reserve" && a.purpose !== "isk"), y),
    accountSection("Reserver", accRows.filter(a => a.kind === "reserve"), y),
    accountSection("ISK och fonder", accRows.filter(a => a.purpose === "isk"), y),
    debtSection(debts, d.archived_debts),
    archive.length?h("details",{class:"card flow-detail"},h("summary",null,"Arkiverade konton och reserver ("+archive.length+")"),
      archive.map(a=>h("div",{class:"row"},accountName(a,archive),
        h("button",{class:"btn","aria-label":"Återaktivera "+a.name,onclick:async()=>{
          if(!await confirmDialog("Återaktivera konto",a.name+" blir valbart igen. Kontrollera saldona för tidigare år.","Återaktivera")) return;
          await api("PATCH","/api/accounts/"+a.id+"?year="+y,{archived:false},{...matchRecord(a),quiet:false});
          toast(a.name+" är aktivt igen");
          route();
        }},"Återaktivera"), a.archive_only ? accountAction(a,y) : null))):"");
};

// En låst kontotyp betyder inte att ett tomt extrakonto måste arkiveras.
function canRemoveAccount(a) {
  return a.archive_reason === "" || (a.archive_reason == null && !a.structure_locked);
}

async function finishAccount(a, year, remove) {
  const action = remove ? "Ta bort" : "Arkivera";
  const text = remove
    ? a.name+" tas bort permanent, inklusive eventuellt sparmål och anteckning. Det går inte att ångra."
    : [a.archive_reason, a.name+" arkiveras från januari "+year+".",
       a.payroll ? "Lön och räkningar kopplas då inte längre till kontot från det året." : "",
       "Saldon och poster sparas. Kontot kan fortfarande synas under år med poster. Du kan återaktivera det i arkivet."].filter(Boolean).join(" ");
  if (!await confirmDialog(action+" konto", text, action, remove)) return false;
  const url = "/api/accounts/"+a.id+"?year="+year;
  await api(remove ? "DELETE" : "PATCH", remove ? url+"&empty_only=1" : url,
    remove ? undefined : {archived:true}, {...matchRecord(a), quiet:false});
  toast(a.name+(remove ? " har tagits bort" : " har arkiverats"));
  await route();
}

function accountAction(a, year) {
  const remove = canRemoveAccount(a);
  const label = remove ? "Ta bort" : "Arkivera";
  if (a.archived && !remove) return null;
  return h("button", {class:"btn ghost", "aria-label":label+" "+a.name,
    onclick:()=>finishAccount(a, year, remove)}, label);
}

function accountSection(title, rows, y) {
  if (!rows.length) return h("section", { class: "card balance-group", "aria-label": title }, h("h3", null, title), h("p", { class: "muted" }, "Inga registrerade."));
  const isk = rows.every(a => a.purpose === "isk");
  const goals = rows.some(a => a.goal);
  const heads = isk ? ["Värde i början av januari", "Senaste marknadsvärde"] : ["Ingående i januari", "Bokfört saldo", "Plan i december"];
  const row = a => {
    if (a.simple_transport) return h("tr", null, h("td", null, a.name === "Transportreserv" ? "Transport" : a.name),
      h("td", { colspan: heads.length + (goals ? 1 : 0), class: "muted" }, "Månadsbudget · redigeras under Månad"),
      h("td", { class: "r" }, h("button", { class: "btn ghost", onclick: () => accountDialog(a) }, "Ändra"), accountAction(a,y)));
    const purpose = a.purpose.startsWith("other:") ? a.purpose.slice(6) : isk ? "" : PURPOSE[a.purpose];
    return h("tr", null,
      h("td", null, a.name, a.archived ? h("span", { class: "badge" }, "Arkiverat") : null,
        a.kind !== "reserve" && !isk && a.name!==(a.payroll?"Lönekonto":ACC_KIND[a.kind]) ? h("div", { class: "muted small" }, a.payroll ? "Lönekonto" : ACC_KIND[a.kind]) : null,
        a.purpose && purpose && purpose!==a.name ? h("div", { class: "muted small" }, purpose) : null,
        a.owner ? h("div", { class: "muted small" }, a.owner) : null),
      h("td", { class:"r","data-title":heads[0] }, amtSpan(a.year_opening)),
      h("td", { class:"r","data-title":heads[1] }, bookedAmount(a)),
      isk ? null : h("td", { class:"r","data-title":heads[2] }, amtSpan(a.balance)),
      goals ? h("td", {"data-title":"Sparmål"}, a.goal ? goalBar(a) : h("span", { class: "muted" }, "—")) : null,
      h("td", { class: "r" }, isk && !a.archived && y <= Number(todayISO().slice(0, 4)) ?
        h("button", { class: "btn", onclick: () => valuationDialog(a) }, "Marknadsvärde") : null,
        a.can_payroll ? h("button", { class: "btn", onclick: async () => {
          if (!await confirmDialog("Välj lönekonto", "Räkna löner och räkningar på "+a.name+" från januari "+y+"? Tidigare år behålls.", "Välj lönekonto")) return;
          await api("POST", "/api/accounts/"+a.id+"/payroll", {year:y, name:a.name});
          route();
        }}, "Använd som lönekonto") : null,
        !isk && (!a.archived || a.ledger.some(r=>r.check!=null))?h("button",{class:"btn",onclick:()=>reconcile({year:y,month:ST.month},a)},a.archived?"Visa avstämning":"Stäm av saldo"):null,
        h("button", { class: "btn ghost", onclick: () => ledgerDialog(a) }, "Månad för månad"),
        h("button", { class: "btn ghost", onclick: () => accountDialog(a) }, "Ändra"), accountAction(a,y)));
  };
  return h("section", { class: "card balance-group", "aria-label": title }, h("h3", null, title),
    isk ? h("p", { class: "muted small" }, "Marknadsvärdet är det du senast läste av. Insättningar visas ovan.") : null,
    h("div", { class: "tablewrap" }, h("table", null,
      h("thead", null, h("tr", null, h("th", null, "Namn"), heads.map(x => h("th", { class: "r" }, x)), goals ? h("th", null, "Sparmål") : null,
        h("th", { "aria-label": "Åtgärder" }))),
      h("tbody", null, rows.map(row)))));
}

function debtSection(debts, archived=[]) {
  return h("section", { class: "card balance-group", "aria-label": "Lån och krediter" }, h("h3", null, "Lån, krediter och interna lån"),
    debts.length ? h("div", { class: "tablewrap" }, h("table", null,
      h("thead", null, h("tr", null, h("th", null, "Namn"), h("th", { class: "r" }, "Ränta"), h("th", { class: "r" }, "Skuld i början av januari"), h("th", { class: "r" }, "Bokförd skuld"), h("th", { class: "r" }, "Plan i december"),
        h("th", { "aria-label": "Åtgärder" }))),
      h("tbody", null, debts.map((x) => h("tr", null,
        h("td", null, x.name, x.archived ? h("span", { class: "badge" }, "Arkiverad") : null,
          h("div", { class: "muted small" }, DEBT_KIND[x.kind] + (x.lender ? " · " + x.lender : ""))),
        h("td", { class:"r","data-title":"Ränta" }, x.rate_bp ? (x.rate_bp / 100).toLocaleString("sv-SE") + " %" : "—"),
        h("td", { class:"r","data-title":"Skuld i början av januari" }, amtSpan(x.year_opening)),
        h("td", { class:"r","data-title":"Bokförd skuld" }, bookedAmount(x)), h("td", { class:"r","data-title":"Plan i december" }, amtSpan(x.balance)),
        h("td", { class: "r" }, x.archived ? h("button", { class: "btn", "aria-label": "Återaktivera " + x.name, onclick: () => reactivateDebt(x) }, "Återaktivera") : null,
          h("button", { class: "btn ghost", onclick: () => debtLedgerDialog(x) }, "Historik"),
          h("button", { class: "btn ghost", onclick: () => debtDialog(x) }, "Ändra"))))))) : h("p", { class: "muted" }, "Inga aktiva skulder."),
    archived.length ? h("details",{class:"flow-detail"},
      h("summary",null,"Arkiverade lån utan poster i år ("+archived.length+")"),
      archived.map(x=>h("button",{class:"btn",onclick:()=>reactivateDebt(x)},"Återaktivera "+x.name))) : null);
}

async function reactivateDebt(x) {
  await api("PATCH", `/api/debts/${x.id}`, { archived: false }, {...matchRecord(x),quiet:false});
  toast(x.name + " är aktivt igen");
  route();
}

async function archiveDebt(x) {
  if (!(await confirmDialog("Arkivera " + x.name + "?", "Från och med " + ST.year + " räknas skulden som arkiverad. Tidigare saldon och betalningar ligger kvar. Du kan återaktivera den senare.", "Arkivera", true))) return false;
  const saved = await api("DELETE", `/api/debts/${x.id}?year=${ST.year}`, undefined, matchRecord(x));
  route();
  const archived = [...saved.debts, ...saved.archived_debts].find(d => d.id === x.id);
  // Utan poster under året lämnar skulden listan. Därför erbjuds återställning direkt.
  dialog("Skulden är arkiverad", h("p", null, x.name + " är arkiverad från och med " + ST.year + "."),
    [...(archived ? [{ label: "Återaktivera", onClick: () => reactivateDebt(archived) }] : []),
      { label: "Klar", cls: "primary" }], { noFocus: true });
}

function goalBar(a) {
  const pct = a.actual_balance === null ? 0 : Math.max(0, Math.min(100, Math.round((a.actual_balance / a.goal) * 100)));
  const g=a.goal_progress;
  return h("div",null,h("div",{class:"small"},fmt(a.goal)+(a.goal_date?" till "+a.goal_date:"")),
    g.remaining==null?h("small",null,"Okänt saldo"):h("div",null,
      h("div",{class:"progress"},Object.assign(h("div"),{style:"width:"+pct+"%"})),
      h("small",null,g.remaining===0?"Målet är nått":fmt(g.remaining)+" kvar"),
      g.months?h("div",{class:"small muted"},g.months+(g.months===1?" månad":" månader")+" vid "+fmt(g.monthly)+"/månad som i "+monthName(g.month)):
        g.remaining?h("div",{class:"small muted"},"Ingen månadsinsättning att räkna på"):null));
}

function bookedAmount(row) {
  return [h("strong",null,fmt(row.actual_balance)),
    row.actual_as_of ? h("div",{class:"small muted"},row.actual_as_of) : null];
}

function valuationDialog(a) {
  const today=todayISO();
  const end=ST.year+"-12-31";
  const date=h("input",{type:"date",min:ST.year+"-01-01",max:today<end?today:end,
    value:today<end?today:end});
  const price=amountInput(null);
  const update=()=>{price.value=fmtIn(a.valuations[date.value]??null);};
  date.onchange=update;
  update();
  dialog("Marknadsvärde · "+a.name,h("div",null,
    h("p",null,"Ange hela kontots värde på det datum du läste av det. Insättningar läggs aldrig ovanpå värdet."),
    field("Värdedatum",date),field("Marknadsvärde i kronor",price),
    Object.entries(a.valuations).reverse().map(([day,amount])=>h("button",{class:"btn ghost",onclick:()=>{date.value=day;update();}},day+" · "+fmt(amount)))),
    [{label:"Ta bort värde",cls:"danger",onClick:async()=>{
      const before=a.valuations[date.value];
      if(before==null) throw new Error("Välj ett datum med registrerat värde.");
      if(!await confirmDialog("Ta bort marknadsvärde",date.value+" · "+fmt(before),"Ta bort",true)) return false;
      await api("POST","/api/accounts/"+a.id+"/valuation",{date:date.value,remove:true,before});
      route();
    }},{label:"Avbryt"},{label:"Spara värde",cls:"primary",onClick:async()=>{
      if(!date.value || !date.checkValidity()) throw new Error("Välj ett passerat datum eller dagens datum inom valt år.");
      await api("POST","/api/accounts/"+a.id+"/valuation",{date:date.value,amount:readAmount(price,{allowEmpty:false}),
        before:a.valuations[date.value]??null});
      route();
    }}]);
}

function ledgerDialog(a) {
  if(a.purpose==="isk") {
    dialog(a.name+" – månad för månad",h("div",null,
      h("p",null,"Senast avläst marknadsvärde visas med datum. Insättningar påverkar bara månadsbudgeten."),
      a.ledger.map(r=>h("p",null,h("strong",null,cap(monthName(r.month)))," · Insatt ",amtSpan(r.actual_in),
        h("br"),"Marknadsvärde ",r.value_date?fmt(r.actual_closing)+" ("+r.value_date+")":"okänt"))),
      [{label:"Stäng"}]);
    return;
  }
  dialog(a.name+" – månad för månad",calendarLedger(a.ledger,ST.month),
    [{label:"Stäng",cls:"primary"}],{noFocus:true});
}

function debtLedgerDialog(x) {
  const y = h("input", { type: "number", value: ST.year, min: 1900, max: 2200 });
  const m = select(MONTHS.map((n, i) => [i + 1, cap(n)]), ST.month);
  const bal = amountInput(null, { placeholder: "saldo efter månadens betalning" });
  dialog(`${x.name} – historik`, h("div", null,
    h("p",{class:"muted small"},"Ingående skuld, amortering och ränta följer planen med eventuella utfall. Avläst saldo gäller alltid."),
    x.ledger.length ? h("div", { class: "tablewrap" }, h("table", null,
      h("thead", null, h("tr", null, h("th", null, "Månad"), h("th", { class: "r" }, "In"), h("th", { class: "r" }, "Amortering"), h("th", { class: "r" }, "Ränta"), h("th", { class: "r" }, "Betalt"), h("th", { class: "r" }, "Planerat saldo"), h("th",{class:"r"},"Bokfört saldo"), h("th", null, "Källa"))),
      h("tbody", null, x.ledger.map((r) => h("tr", null, h("td", null, `${r.year}-${String(r.month).padStart(2, "0")}`),
        h("td", { class: "r" }, r.opening === null ? "okänt" : amtSpan(r.opening)), h("td", { class: "r" }, amtSpan(r.amort)), h("td", { class: "r" }, amtSpan(r.interest)),
        h("td", { class: "r" }, amtSpan(r.actual_paid)), h("td", { class: "r" }, r.closing === null ? "okänt" : h("strong", null, fmt(r.closing))), h("td",{class:"r"},fmt(r.actual_closing)), h("td", { class: "small muted" }, r.source, r.split_mismatch ? h("div",{class:"warn"},"Kontrollera amortering och ränta mot utfallet.") : null)))))) : h("p", { class: "muted" }, "Ingen historik ännu."),
    h("h3", { style: null }, "Registrera avläst saldo"),
    h("div", { class: "grid2" }, field("År", y), field("Månad", m), field("Saldo", bal))),
  [{ label: "Stäng" }, { label: "Spara saldo", cls: "primary", onClick: async () => {
    const year = Number(y.value), month = Number(m.value);
    const previous = x.ledger.find(r => r.year === year && r.month === month && r.source === "avläst");
    await api("POST", `/api/debts/${x.id}/balances`, {year, month,
      before: previous?.closing ?? null, balance: readAmount(bal, {allowEmpty:false})}, matchRecord(x));
    toast("Saldo sparat"); route();
  } }]);
}

function accountDialog(a) {
  const isNew = !a;
  a = a || { name: "", kind: "savings", purpose: "", owner: "", opening: null, opening_year: null, opening_month: null, goal: null, goal_date: null, note: "" };
  const own=a.purpose?.startsWith("other:");
  const purposeText=h("input",{value:own?a.purpose.slice(6):"",maxlength:60});
  const ownField=field("Beskriv syftet",purposeText);
  const savingsInfo=h("p",{class:"muted small"},"Varje sparkonto har eget saldo. Välj kontot på sparraden i Månad → Sparande. För autogiro väljer du när beloppet ska räknas med. Vid manuell överföring markerar du Betald. Utfall ändrar beloppet.");
  const f = {
    name: h("input", { value: a.name }), kind: select(Object.entries(ACC_KIND).filter(([k])=>isNew || k!=="isk" || a.purpose==="isk"), a.purpose==="isk"?"isk":a.kind), purpose: select(Object.entries(PURPOSE), own?"custom":a.purpose || ""),
    owner: h("input", { value: a.owner || "", placeholder: "t.ex. barnets namn" }), opening: amountInput(a.opening, { placeholder: "okänt" }),
    opening_year: h("input", { type: "number", value: a.opening_year ?? "", min: 1900, max: 2200 }),
    opening_month: select([["", "—"], ...MONTHS.map((n, i) => [i + 1, cap(n)])], a.opening_month ?? ""),
    goal: amountInput(a.goal), goal_date: h("input", { type: "date", value: a.goal_date || "" }), note: h("textarea", null, a.note || ""),
  };
  if(a.purpose==="isk") f.kind.disabled=true;
  const openingFields=[field("Ingångssaldo (kräver år och månad)", f.opening),field("Gäller från år", f.opening_year),field("Månad", f.opening_month)];
  const investmentInfo=h("p",{class:"small muted"},"Använd Marknadsvärde efter att du har skapat kontot för att ange hur mycket fonderna är värda.");
  const separate=h("input",{type:"checkbox",checked:!!a.separate});
  if(a.structure_locked) {
    for(const input of [f.kind,f.purpose,purposeText,separate]) input.disabled=true;
  } else if(!isNew) {
    f.kind.querySelector('option[value="bank"]').disabled=true;
  }
  const budgetOnly=h("input",{type:"checkbox",checked:!!a.budget_only});
  const annual=amountInput(a.annual_cost);
  const options=h("div",{class:"reserve-settings"},
    field("Syfte",f.purpose),ownField,
    h("label",{class:"check"},separate,"Separat sparkonto · betalningar dras direkt härifrån"),
    h("label",{class:"check"},budgetOnly,"Följ endast budgeten utan saldopåminnelser"),
    field("Beräknad årskostnad (valfri)",annual),
    h("p",{class:"small muted"},"Stäm av en enskild månad med Stäm av saldo i månadsvyn."));
  const syncOptions=()=>{
    options.hidden=f.kind.value!=="reserve";
    investmentInfo.hidden=f.kind.value!=="isk";
    for(const field of openingFields) field.hidden=!investmentInfo.hidden;
    ownField.hidden=f.purpose.value!=="custom";
    savingsInfo.hidden=!["savings","child_savings"].includes(f.kind.value);
  };
  f.purpose.onchange=syncOptions;
  f.kind.onchange=syncOptions;
  syncOptions();
  if(a.opening!=null && a.opening_year && a.opening_month) {
    f.opening_year.disabled=f.opening_month.disabled=true;
  }
  const btns = [];
  if (!isNew) {
    if (!a.archived) btns.push({label:"Arkivera",onClick:()=>finishAccount(a,ST.year,false)});
    if (canRemoveAccount(a)) btns.push({label:"Ta bort",cls:"danger",onClick:()=>finishAccount(a,ST.year,true)});
  }
  btns.push({ label: "Avbryt" }, { label: "Spara", cls: "primary", onClick: async () => {
    const p = { name: f.name.value, kind: f.kind.value, purpose: f.kind.value!=="reserve"?"":f.purpose.value==="custom"?"other:"+purposeText.value.trim():f.purpose.value, owner: f.owner.value, opening: readAmount(f.opening),
      opening_year: f.opening_year.value ? Number(f.opening_year.value) : null, opening_month: f.opening_month.value ? Number(f.opening_month.value) : null,
      goal: readAmount(f.goal), goal_date: f.goal_date.value || null, note: f.note.value };
    if(f.kind.value==="isk") Object.assign(p,{kind:"savings",purpose:"isk",opening:null,
      opening_year:a.opening_year??null,opening_month:a.opening_month??null});
    if(f.kind.value==="reserve") Object.assign(p,{separate:separate.checked,budget_only:budgetOnly.checked,annual_cost:readAmount(annual)});
    if(a.structure_locked) { delete p.kind; delete p.purpose; delete p.separate; }
    await api(isNew ? "POST" : "PATCH", isNew ? "/api/accounts" : `/api/accounts/${a.id}`, p, isNew ? {} : matchRecord(a)); toast("Sparat"); route();
  } });
  dialog(isNew ? "Nytt konto" : a.name, h("div", null, h("div", { class: "grid2" }, field("Namn", f.name), field("Typ", f.kind), field("Ägare", f.owner),
    openingFields, field("Sparmål", f.goal), field("Måldatum", f.goal_date)),a.structure_locked?h("p",{class:"small muted"},a.kind==="reserve"?
      "Typ, syfte och separat konto är låsta för att bevara tidigare saldon. Skapa en ny reserv för en annan användning.":
      "Kontotypen är låst för att bevara tidigare saldon. Skapa ett nytt konto om du behöver en annan typ."):null,
    investmentInfo,savingsInfo,options,field("Anteckning", f.note)), btns);
}

function debtDialog(x) {
  const isNew = !x;
  x = x || { name: "", kind: "loan", lender: "", rate_bp: 0, opening: null, opening_year: null, opening_month: null, note: "" };
  const f = {
    name: h("input", { value: x.name }), kind: select(Object.entries(DEBT_KIND), x.kind), lender: h("input", { value: x.lender || "" }),
    rate: h("input", { inputmode: "decimal", value: x.rate_bp ? String(x.rate_bp / 100).replace(".", ",") : "" , placeholder: "t.ex. 4,25" }),
    opening: amountInput(x.opening, { placeholder: "okänt" }), opening_year: h("input", { type: "number", value: x.opening_year ?? "" }),
    opening_month: select([["", "—"], ...MONTHS.map((n, i) => [i + 1, cap(n)])], x.opening_month ?? ""), note: h("textarea", null, x.note || ""),
  };
  if(x.opening!=null && x.opening_year && x.opening_month) {
    f.opening_year.disabled=f.opening_month.disabled=true;
  }
  const btns = [];
  if (!isNew) btns.push(x.archived ? { label: "Återaktivera", onClick: () => reactivateDebt(x) }
    : { label: "Arkivera", cls: "danger", onClick: () => archiveDebt(x) });
  btns.push({ label: "Avbryt" }, { label: "Spara", cls: "primary", onClick: async () => {
    const rate = f.rate.value.trim() ? Math.round(Number(f.rate.value.replace(",", ".")) * 100) : 0;
    if (!Number.isFinite(rate)) throw new Error("Ogiltig ränta");
    const p = { name: f.name.value, kind: f.kind.value, lender: f.lender.value, rate_bp: rate, opening: readAmount(f.opening),
      opening_year: f.opening_year.value ? Number(f.opening_year.value) : null, opening_month: f.opening_month.value ? Number(f.opening_month.value) : null, note: f.note.value };
    await api(isNew ? "POST" : "PATCH", isNew ? "/api/debts" : `/api/debts/${x.id}`, p, isNew ? {} : matchRecord(x)); toast("Sparat"); route();
  } });
  dialog(isNew ? "Ny skuld" : x.name, h("div", null, h("div", { class: "grid2" }, field("Namn", f.name), field("Typ", f.kind), field("Långivare", f.lender), field("Ränta % (info)", f.rate),
    field("Ingående skuld (kräver år och månad)", f.opening), field("Från år", f.opening_year), field("Månad", f.opening_month)), field("Anteckning", f.note),
    h("p", { class: "muted small" }, "Betala skulden genom en post av typen Lånebetalning i månaden (amortering + ränta). Saldot minskar med amorteringen.")), btns);
}

/* ---------- abonnemang & valuta ---------- */
const CYCLE = { month: "Månad", quarter: "Kvartal", halfyear: "Halvår", year: "År", once: "Engång", lifetime: "Livstid" };
const CUR = ["SEK", "EUR", "USD", "GBP"];
const fmtCur = (minor, cur) => cur === "SEK" ? fmt(minor) : `${fmt(minor, { unit: false })} ${cur}`;

const singleCharge = x => x.cycle === "once" || x.cycle === "lifetime";

// Kursen bakom ett belopp i utländsk valuta. Utan datum är det den manuella reservkursen.
function rateText(x) {
  if (!x || !x.rate_micro) return null;
  const rate = (x.rate_micro/1e6).toLocaleString("sv-SE", {minimumFractionDigits:4, maximumFractionDigits:6});
  // Hårda mellanslag håller ihop belopp respektive kurs när raden bryts på mobil.
  return [fmtCur(x.amount, x.currency).replace(" ", NBSP)+" · "+(x.rate_source==="reserv" || !x.rate_date ? "reservkurs" : "kurs")+NBSP+rate,
    x.rate_date ? [" ", h("span", {class:"num"}, "("+x.rate_date+")")] : null];
}

// Visas bara när månadens sparade belopp skiljer sig från schemats. Raden ändras aldrig härifrån.
function registeredNote(reg, currency) {
  if (!reg || !reg.differs) return null;
  return h("div", {class:"small registered"},
    h("span", {class:"badge"}, "avviker"), " ", (reg.booked ? "Bokfört " : "I budgeten ")+fmt(reg.sek),
    reg.difference == null ? null : h("div", {class:"muted"}, "Skillnad "+fmt(reg.difference,{plus:true})),
    currency && currency !== "SEK" ? h("div", {class:"muted"}, rateText(reg.fx) || "Eget belopp utan kurs") : null);
}

function restartMonthly(month,entry) {
  const price=amountInput(entry.previous);
  const info=currencyInput(price);
  const copy=h("input",{type:"checkbox",checked:!!entry.recurring});
  dialog("Starta igen – "+entry.label,h("div",null,
    h("p",null,"Priset gäller "+period([month.year,month.month])+". Tidigare och redan skapade månader behåller sina belopp."),
    entry.previous?h("p",{class:"muted small"},"Senaste beloppet är förifyllt. Ändra om priset har ändrats."):null,
    field("Pris",price),info,
    entry.method?h("p",{class:"muted small"},"Betalsätt · "+METHOD_LABEL[entry.method]):null,
    h("label",{class:"check"},copy,"Ta med när jag kopierar månaden"),
    h("p",{class:"muted small"},"Detta ändrar bara din budget. Du behöver själv starta tjänsten hos leverantören.")),
    [{label:"Avbryt"},{label:"Starta igen",cls:"primary",onClick:async()=>{
      const q=await price.quote();
      if(q===false) return false;
      const budget=q?.sek??readAmount(price,{allowEmpty:false});
      if(budget<=0) throw new Error("Ange ett pris över noll.");
      const result=await api("POST","/api/month/"+month.year+"/"+month.month+"/restart-sub",
        {budget,budget_fx:q,recurring:copy.checked,revision:entry.revision});
      renderMonth(result);
      toast("Abonnemanget är med i månadens budget.");
    }}]);
}

function restartButton(month,entry) {
  return h("button",{type:"button",class:"btn restart-sub",title:"Starta igen – "+entry.label,
    onclick:ev=>{ev.stopPropagation();restartMonthly(month,entry);}},"Starta igen");
}

function tabLabel(row) {
  const method = row.payment_tab.slice("method:".length);
  if (!row.payment_group) return METHOD_LABEL[method] && method ? METHOD_LABEL[method] : "Ej valt";
  const name = row.payment_group;
  return ["Alla","Ej valt",...Object.values(METHOD_LABEL)].some(v=>v.toLowerCase()===name.toLowerCase()) ?
    name+" (egen flik)" : name;
}

function subscriptionTabs(month, schedules, content) {
  const entries = month.items.filter(i=>i.kind==="card_sub" || i.subscription_id);
  const tabs = new Map();
  for (const row of [...entries,...schedules,...month.restart]) {
    if (!tabs.has(row.payment_tab)) tabs.set(row.payment_tab,row);
  }
  if (!tabs.size) return null;
  const bar = h("div",{class:"payment-tabs",role:"group","aria-label":"Filtrera efter konto eller kort"});
  const draw = key => {
    month.selectedTab = key;
    month.selectedGroup = tabs.get(key)?.payment_group || "";
    const match = row => !key || row.payment_tab===key;
    for (const b of bar.children) b.setAttribute("aria-pressed",String(b.dataset.key===key));
    const section = $(".month-subs",content);
    section.replaceWith(monthlySubscriptions(month,schedules.length,month.restart.filter(match),key));
    for (const [i,row] of $$(".sub-schedules tbody tr",content).entries()) row.hidden=!match(schedules[i]);
    for (const child of content.children) {
      if (child.classList.contains("month-subs")) continue;
      child.hidden = child.classList.contains("sub-schedules") ? !schedules.some(match) : !!key;
    }
  };
  const button = (key,label) => h("button",{type:"button",class:"btn",dataset:{key},
    "aria-pressed":String(!key),onclick:()=>draw(key)},label);
  bar.append(button("","Alla"));
  for (const [key,row] of [...tabs].sort((a,b)=>tabLabel(a[1]).localeCompare(tabLabel(b[1]),"sv",{numeric:true}))) {
    bar.append(button(key,tabLabel(row)));
  }
  if (tabs.has(month.selectedTab)) draw(month.selectedTab);
  return bar;
}

function monthlySubscriptions(month, hasContracts, restart, key="") {
  const earlier=restart.filter(e=>e.item_id==null);
  const available=new Map(restart.map(e=>[e.item_id,e]));
  const title = period([month.year, month.month]);
  const items = month.items.filter(i=>!key || i.payment_tab===key);
  const rows = items.filter(i => i.kind === "card_sub" || (key && i.subscription_id));
  const other = key ? [] : items.filter(i => i.kind !== "card_sub" && i.subscription_id);
  const zero=rows.filter(i=>i.eff===0).length;
  const heading = h("div", {class:"card-head"},
    h("h2", null, title),
    month.exists ? h("strong", null, key ? "På fliken · " : other.length ? "I gruppen Abonnemang · " : "", amtSpan(key ? month.tab_totals[key] ?? 0 : month.summary.bills.subs)) : null);
  const entry = i => {
    const source = ITEM_CYCLES[i.period.cycle];
    const group = i.kind === "card_sub" ? "" : " · " + month.kinds[i.kind];
    return h("li", null, h("button", {type:"button", onclick:()=>itemDialog(month, i),
      "aria-label":"Ändra månadspost " + i.label},
      h("span", null, h("strong", null, i.label), h("small", {class:"muted"}, source + group + (i.payment_group ? " · "+i.payment_group : "") +
        " · "+subscriptionStatus(i))),
      amtSpan(i.eff), h("span", {"aria-hidden":"true"}, "›")),
      available.has(i.id)?restartButton(month,available.get(i.id)):null);
  };
  return h("section", {class:"card month-subs", "aria-label":"Månadens abonnemang"}, heading,
    month.exists ? [
      rows.length?h("p",{class:"sub-count"},rows.length+" abonnemang · "+(rows.length-zero)+" med belopp · "+zero+" med 0 kr"):null,
      h("p", {class:"muted small"}, key ? "Här visas månadens poster och betalningsscheman för fliken. Välj Alla för att se hela historiken och kalendern." : "Samma poster som i Månad. Välj en post och ange ett namn under Flik för konto eller kort."),
      rows.length ? h("ul", null, rows.map(entry)) : h("p", null, key ? "Inga betalningar på fliken den här månaden." : "Inga poster i gruppen Abonnemang ännu."),
      earlier.length?h("details",null,h("summary",null,"Tidigare abonnemang som saknas denna månad ("+earlier.length+")"),
        earlier.map(e=>h("div",{class:"row earlier-sub"},h("strong",null,e.label),restartButton(month,e)))):null,
      other.length ? [h("h3",null,"Abonnemang som ingår i andra grupper"),
        h("p",{class:"muted small"},"Dessa ingår redan i sina grupper och räknas inte i summan ovan."),
        h("ul",null,other.map(entry))] : null,
      hasContracts && !key ? h("button", {class:"btn", title:"Hämtar alla saknade debiteringar från dina scheman till månaden", onclick:()=>syncSubscriptions(month)}, "Synka abonnemang") : null
    ] : h("a", {href:`#/manad/${month.year}/${month.month}`}, "Skapa budget för " + title.toLowerCase()),
    newSubscription(month));
}

function newSubscription(month) {
  const choice = (text, primary, action, help) => h("div", null,
    h("button", {type:"button", class:"btn" + (primary ? " primary" : ""), onclick:action}, text), h("p", {class:"muted small"}, help));
  return h("div", {class:"new-sub", role:"group", "aria-labelledby":"new-sub-title"},
    h("h3", {id:"new-sub-title"}, "Nytt abonnemang"),
    h("p", {class:"small"}, "Välj ett av sätten. Kostnaden ska bara läggas in en gång."),
    h("div", {class:"new-sub-choices"},
      month.exists ? choice("+ Ny månadspost", true, ()=>itemDialog(month, null, "card_sub"), "Enklast. Läggs in i " + periodName([month.year, month.month]) + " och kan följa med när du kopierar månaden.") : null,
      choice("+ Nytt betalningsschema", !month.exists, ()=>subDialog(null, null, month), "För fast debiteringsdag, utländsk valuta, uppsägning eller planerade prisändringar.")));
}

// Bara månadsvisa abonnemang har uppehåll. Kvartal, halvår och år saknar belopp mellan debiteringarna.
function pauseText(row, schedules) {
  const own = schedules.filter(x => x.name.trim().toLowerCase() === row.name.trim().toLowerCase());
  if (own.some(x => x.cycle !== "month")) return null;
  const used = row.months.flatMap((cell, i) => cell ? [i] : []);
  // Utan schema krävs två månader i rad för att raden ska kunna tolkas som månadsvis.
  if (!own.length && !used.some((m, i) => i && m === used[i - 1] + 1)) return null;
  const gaps = used.slice(1).flatMap((m, i) => {
    const from = used[i] + 1, to = m - 1;
    return from > to ? [] : [from === to ? MONTHS_SHORT[from] : MONTHS_SHORT[from] + "–" + MONTHS_SHORT[to]];
  });
  return gaps.length ? "Uppehåll " + gaps.join(", ") : null;
}

function subscriptionHistory(year, rows, schedules) {
  if(!rows.length) return null;
  const price = (cell,month,name) => {
    if(!cell) return h("td",{class:"r muted"},"—");
    return h("td",{class:"r"},
      h("a",{href:"#/manad/"+year+"/"+month,onclick:e=>{
        if(e.ctrlKey || e.metaKey || e.shiftKey) return;
        e.preventDefault();
        openBudgetRow(year,month,{label:name,kind:"card_sub",section:"subs"});
      }},
        cell.has_booked?amtSpan(cell.booked):null,
        cell.pending?h("div",{class:"small muted"},"Plan ",amtSpan(cell.plan)):null));
  };
  return h("section",{class:"card sub-history"},
    h("h2",null,"Historik · "+year),
    h("p",{class:"muted small"},"Streck betyder att inget belopp finns den månaden. Poster med samma namn summeras. Välj ett belopp för att öppna posten i budgeten."),
    h("div",{class:"tablewrap"},h("table",{class:"year-table"},
      h("thead",null,h("tr",null,h("th",null,"Namn"),MONTHS_SHORT.map(m=>h("th",{class:"r"},cap(m))))),
      h("tbody",null,rows.map(row=>h("tr",null,h("td",null,row.name,
          h("small",{class:"muted pause"},pauseText(row,schedules))),
        row.months.map((cell,i)=>price(cell,i+1,row.name))))))));
}

VIEWS.abonnemang = async (args, tok) => {
  selectPeriod(args);
  const [month, d, cal, fx, reviewControls] = await Promise.all([api("GET", `/api/month/${ST.year}/${ST.month}`),
    api("GET", "/api/subscriptions?year="+ST.year+"&month="+ST.month), api("GET", "/api/subscriptions/calendar?months=12&from="+ST.year+"-01-01"), api("GET", "/api/fx"), scheduleReviewControls(ST)]);
  if (stale(tok)) return;
  if ($(".payment-tabs") && ST.data?.year===month.year && ST.data?.month===month.month)
    month.selectedTab = ST.data.selectedTab;
  ST.data = month;
  month.payment_groups = d.payment_groups;
  const byMonth = {};
  for (const e of cal.events) (byMonth[e.date.slice(0, 7)] ||= []).push(e);
  const charges = cal.events.filter((e) => e.type === "charge");
  const yearCharges = charges.reduce((a, e) => a + (e.sek || 0), 0);
  const unknown = charges.filter((e) => e.sek === null).length;
  const differing = charges.filter((e) => e.registered && e.registered.differs).length;
  const running = d.monthly_comparable_count, missing = d.monthly_comparable_missing;
  const content = h("div", {class:"subscription-content"},
    monthlySubscriptions(month, d.subscriptions.length, month.restart),
    ...reviewControls,
    d.subscriptions.length ? [
    h("div", { class: "hero" },
      tile(missing ? "Schemalagt per månad · Delsumma" : "Schemalagt per månad", missing && missing === running ? null : d.monthly_comparable_total,
        (running === 1 ? "1 aktivt schema" : running + " aktiva scheman") + " · jämförelse" + (missing ? ` · ${missing} utan känt belopp ingår inte` : ""), null),
      tile("Schemalagda betalningar "+month.year, unknown && unknown === charges.length ? null : yearCharges, `${cal.from} – ${cal.to}` + (unknown ? ` · ${unknown} utan känt belopp ingår inte` : "") +
        (differing ? ` · ${differing} avviker från månadens belopp` : ""), null),
      nextTile(d, month.year)),
    h("section", { class: "card sub-schedules" }, h("h2", null, "Betalningsschema · "+period([month.year,month.month])),
      h("p", {class:"muted small"}, "Pris och intervall för vald månad. Nästa betalning räknas från "+d.today+". Betalningen bockas av i Månad."),
      h("div", { class: "tablewrap" }, h("table", null,
      h("thead", null, h("tr", null, h("th", null, "Namn"), h("th", null, "Nästa betalning"), h("th", { class: "r" }, "Pris"), h("th", null, "Intervall"), h("th", { class: "r" }, "Jämförbar/mån"), h("th", null, "Status"),
        h("th", { "aria-label": "Åtgärder" }))),
      h("tbody", null, d.subscriptions.map((x) => scheduleRow(x, d.subscriptions, month))))))] : null,
    subscriptionHistory(month.year,d.history,d.subscriptions),
    d.subscriptions.length ? [
    h("details", { class: "card sub-calendar" }, h("summary", null, h("h2", null, "Betalningskalender "+month.year)),
      h("p", { class: "muted small" }, "Planerade debiteringar enligt schemats pris och kurs. Avviker månadens sparade belopp visas båda. Sparade belopp ändras inte. Kalendern visar även uppsägningsfrister."),
      Object.keys(byMonth).length ? Object.entries(byMonth).map(([ym, evs]) => h("div", { class: "cal-month" },
        h("h3", null, `${monthName(Number(ym.slice(5)))} ${ym.slice(0, 4)}`),
        h("table", null, h("tbody", null, evs.map((e) => h("tr", null, h("td", null, h("span", { class: "num" }, e.date)), h("td", null, e.name),
          h("td", null, e.type === "charge" ? CYCLE[e.cycle] : e.type === "cancel_deadline" ? h("span", { class: "badge warn" }, "sista uppsägningsdag") : h("span", { class: "badge" }, "upphör")),
          h("td", { class: "r" }, e.type === "charge" ? [e.price_missing ? "pris saknas" : e.sek === null ? [h("span", { class: "muted small" }, fmtCur(e.amount, e.currency) + " · "), "kurs saknas"] : amtSpan(e.sek),
            rateText(e) ? h("div", { class: "muted small" }, rateText(e)) : null, registeredNote(e.registered, e.currency)] : "")))))))
        : h("p", { class: "muted" }, "Inga händelser."))] : null,
    fxCard(fx));
  $("#main").replaceChildren(...[calendarBar(month), h("h1", null, "Abonnemang och prenumerationer"),
    subscriptionTabs(month,d.subscriptions,content),content].filter(Boolean));
  paintCalendar(month);
};

const yearLink = year => h("a", {href:"#/abonnemang/"+year+"/1"}, "Visa "+year);

// Räknas från den valda månadens första dag. Belopp från nästa år visas först när det året är valt.
function nextTile(d, year) {
  const next = d.subscriptions.filter(x => x.next_charge).sort((a, b) => a.next_charge.localeCompare(b.next_charge))[0];
  const later = d.subscriptions.map(x => x.next_year).filter(Boolean).sort()[0];
  const reg = next && next.next_registered;
  return h("div", {class:"tile"}, h("div", {class:"t-label"}, "Nästa debitering från "+d.today),
    h("div", {class:"t-value"}, next ? next.next_charge : "—"),
    h("div", {class:"t-sub"}, next ? [next.name+" · "+(next.next_price_missing ? "pris saknas" : next.next_sek === null ? "kurs saknas" : fmt(next.next_sek)),
      reg && reg.differs ? " · "+(reg.booked ? "bokfört " : "i budgeten ")+fmt(reg.sek) : null,
      next.next_charge < todayISO() ? " · datumet har passerat" : null]
      : later ? ["Inga fler "+year+" · ", yearLink(later)] : "Inga kommande"));
}

function scheduleRow(x, all, month) {
  const foreign = x.current && x.current.currency !== "SEK";
  const single = singleCharge(x), priced = !["future","ended"].includes(x.state);
  const restartable = x.end_date && !single && !all.some(a=>a.name===x.name && a.start_date>x.end_date);
  const status = { future:["", "kommande"], ended:["", "avslutad"], active:[" good", "aktiv"], completed:["", "slutförd"],
    cancelled:[" warn", `uppsagd, gäller t.o.m. ${x.end_date || "?"}`], license:[" good", "livstidslicens"],
    unpaid:[" warn", "väntar på betalning"], due:["", "betalas "+x.start_date] }[x.state];
  const span = x.cycle === "once" ? "Engångsbetalning "+x.start_date
    : x.cycle === "lifetime" ? "Livstidslicens från "+x.start_date+(x.end_date?" till "+x.end_date:"") : x.start_date+" – "+(x.end_date||"tills vidare");
  return h("tr", { class: x.active || x.state === "license" ? null : "paid" },
    h("td", null, x.name, h("div",{class:"muted small"},span), x.payment_group ? h("div",{class:"muted small"},x.payment_group) : null, x.category ? h("div", { class: "muted small" }, x.category) : null),
    h("td", null, x.next_charge || (x.next_year ? yearLink(x.next_year) : h("span", { class: "muted" }, single && !x.future ? "förnyas aldrig" : "—")),
      x.next_charge && x.next_charge < todayISO() ? h("div", { class: "muted small" }, "datumet har passerat") : null,
      x.cancel_deadline ? h("div", { class: "muted small" }, "Säg upp senast " + x.cancel_deadline) : null,
      x.missed_deadline ? h("div", {class:"muted small"}, "Fristen för förnyelsen " + x.missed_renewal + " gick ut " + x.missed_deadline) : null),
    h("td", { class: "r" }, !priced ? "—" : !x.current ? "pris saknas" : x.current_sek == null ? "kurs saknas" : amtSpan(x.current_sek),
      priced && foreign ? h("div", { class: "muted small" }, rateText({...x.current, rate_micro:x.rate_micro, rate_date:x.rate_date, rate_source:x.rate_source}) || fmtCur(x.current.amount, x.current.currency)) : null,
      priced ? registeredNote(x.registered, x.current && x.current.currency) : null),
    h("td", null, CYCLE[x.cycle]),
    h("td", { class: "r muted" }, !priced ? "—" : single ? "ingen löpande" : fmt(x.monthly_comparable)),
    h("td", null, h("span", { class: "badge" + status[0] }, status[1])),
    h("td", { class: "r" }, h("button", { class: "btn ghost", onclick: () => subDialog(x) }, "Ändra"),
      restartable ? h("button",{class:"btn",onclick:()=>subDialog(null,x,month)},"Starta igen"):null));
}

// Styr bara om valet visas. Servern avgör vad som faktiskt förfaller.
function dueInMonth(start, end, cycle, year, month) {
  if (!start) return false;
  const [y, m, day] = start.split("-").map(Number);
  const passed = (year - y) * 12 + month - m;
  const step = {month:1, quarter:3, halfyear:6, year:12}[cycle];
  if (passed < 0 || (step ? passed % step : passed)) return false;
  const date = Math.min(day, new Date(Date.UTC(year, month, 0)).getUTCDate());
  return !end || `${year}-${String(month).padStart(2,"0")}-${String(date).padStart(2,"0")}` <= end;
}

function subDialog(x, previous=null, month=null) {
  const isNew = !x;
  const selected=ST.year+"-"+String(ST.month).padStart(2,"0")+"-01";
  if(previous) {
    const next=new Date(previous.end_date+"T00:00:00Z");
    next.setUTCDate(next.getUTCDate()+1);
    const earliest=next.toISOString().slice(0,10);
    x={...previous,id:null,current:null,start_date:selected>earliest?selected:earliest,
       end_date:null,cancelled_on:null};
  }
  x = x || { name: "", category: "", cycle: "month", start_date: todayISO().slice(0,7)===selected.slice(0,7)?todayISO():selected, end_date: null, cancelled_on: null, notice_days: 0, method: "kort", note: "", kind: "card_sub", prices: [] };
  const cur = x.current || (x.prices && x.prices[x.prices.length - 1]) || { amount: 0, currency: "SEK" };
  const f = {
    name: h("input", { value: x.name, disabled: !!previous }), category: h("input", { value: x.category || "" }), cycle: select(Object.entries(CYCLE), x.cycle),
    start_date: h("input", { type: "date", value: x.start_date }), end_date: h("input", { type: "date", value: x.end_date || "" }),
    cancelled_on: h("input", { type: "date", value: x.cancelled_on || "" }), notice_days: h("input", { type: "number", min: 0, max: 400, value: x.notice_days || 0 }),
    payment_group: paymentGroupInput(x.payment_group || (isNew && !previous ? month?.selectedGroup : "")),
    method: select(Object.entries(METHOD_LABEL), x.method || ""), kind: select([["card_sub", "Abonnemang"], ["bill", "Fast räkning"], ["autogiro", "Autogiro"]], x.kind || "card_sub"),
    note: h("textarea", null, x.note || ""), amount: amountInput(cur.amount), currency: select(CUR.map((c) => [c, c]), cur.currency),
  };
  const pAmount = amountInput(null), pCur = select(CUR.map((c) => [c, c]), cur.currency), pDate = h("input", { type: "date", value: todayISO() });
  const priceInfo=currencyInput(f.amount), newPriceInfo=currencyInput(pAmount);
  const priceError = h("p", {role:"alert", class:"neg", hidden:true});
  async function changePrice(method, url, data) {
    try {
      await api(method, url, data, matchRecord(x));
      if (method === "POST") toast("Prisändring sparad");
      priceError.closest("dialog")?.remove();
      route();
    } catch (e) { priceError.hidden = false; priceError.textContent = e.message; }
  }
  const priceHist = !isNew ? h("div", null, h("h3", null, "Prishistorik"),
    h("p", { class: "muted small" }, "En prisändring gäller från datumet. Redan bokförda månader behåller sitt belopp. Spara ett nytt pris med samma datum om startpriset är fel."),
    h("table", null, h("tbody", null, x.prices.map((p, i) => h("tr", null, h("td", null, `från ${p.valid_from}`), h("td", { class: "r" }, fmtCur(p.amount, p.currency)),
      h("td", { class: "r" }, x.prices.length > 1 && !i && x.prices[1].valid_from > x.start_date ? h("span", { class: "muted small" }, "startpris")
        : x.prices.length > 1 ? h("button", { class: "btn ghost danger", "aria-label": `Ta bort priset från ${p.valid_from}`, onclick: async () => { await changePrice("DELETE", `/api/sub-prices/${p.id}`); } }, "✕") : null))))),
    h("div", { class: "grid2" }, field("Nytt pris", pAmount), field("Valuta", pCur), field("Gäller från", pDate)),newPriceInfo,
    h("button", { class: "btn", type: "button", onclick: async () => { const price=await convertedPrice(pAmount,pCur); if(!price)return; await changePrice("POST", `/api/subscriptions/${x.id}/prices`, { valid_from: pDate.value, ...price }); } }, "Lägg till prisändring"), priceError) : null;
  const target = isNew && month?.exists ? periodName([month.year, month.month]) : null;
  const include = h("input", {type:"checkbox", checked:true});
  const includeField = h("label", {class:"check", hidden:true}, include, "Lägg in betalningen i " + target + " direkt");
  const includeInfo = h("p", {class:"small muted", hidden:!target});
  const syncInclude = () => {
    if (!target) return;
    const due = dueInMonth(f.start_date.value, f.end_date.value, f.cycle.value, month.year, month.month);
    includeField.hidden = !due;
    includeInfo.textContent = due ? "Bara det här schemat läggs in. Andra abonnemang ändras inte."
      : "Ingen betalning förfaller i " + target + ". Schemat påverkar inte den månaden.";
  };
  for (const input of [f.start_date, f.end_date, f.cycle]) input.addEventListener("change", syncInclude);
  syncInclude();
  const btns = [];
  if (!isNew) {
    const end=()=>{
      f.end_date.focus({preventScroll:true});
      f.end_date.scrollIntoView({block:"center"});
    };
    btns.push({label:"Avsluta från datum",onClick:()=>{end();return false;}},
      {label:"Ta bort betalningsschema",cls:"danger",onClick:close=>{
        dialog("Ta bort betalningsschema",h("div",null,
          h("p",null,"Betalningsschemat för ",h("strong",null,x.name)," och hela prishistoriken tas bort permanent. Befintliga månadsposter ligger kvar."),
          h("p",null,"För ett uppehåll kan du i stället ange sista giltighetsdag och behålla priserna.")),[
          {label:"Avbryt"},
          {label:"Avsluta från datum",onClick:dismiss=>{dismiss();end();}},
          {label:"Ta bort permanent",cls:"danger",onClick:async()=>{
            await api("DELETE","/api/subscriptions/"+x.id,undefined,matchRecord(x));
            close();
            route();
          }}
        ]);
        return false;
      }});
  }
  btns.push({ label: "Avbryt" }, { label: "Spara", cls: "primary", onClick: async () => {
    const p = { name: f.name.value, category: f.category.value, cycle: f.cycle.value, start_date: f.start_date.value, end_date: f.end_date.value || null,
      cancelled_on: f.cancelled_on.value || null, notice_days: Number(f.notice_days.value || 0), method: f.method.value, payment_group:f.payment_group.value.trim(), note: f.note.value, kind: f.kind.value };
    if (!isNew && p.cycle!==x.cycle && x.prices.length>1) {
      if (!await confirmDialog("Behåll alla priser för den nya perioden?",
        "Här ändrar du hela schemat. Priserna i prishistoriken gäller då per ny period. "+
        "För att välja enskilda prisändringar från en viss månad kan du i stället ändra månadsposten.",
        "Behåll alla priser")) return false;
      p.confirmed_prices=x.prices;
    }
    if(previous) p.restart_of=previous.id;
    if (isNew) { const price=await convertedPrice(f.amount,f.currency); if(!price)return false; Object.assign(p,price); }
    const wanted = target && include.checked && dueInMonth(p.start_date, p.end_date, p.cycle, month.year, month.month);
    if (wanted) p.include_period = {year:month.year, month:month.month};
    const saved = await api(isNew ? "POST" : "PATCH", isNew ? "/api/subscriptions" : `/api/subscriptions/${x.id}`, p, isNew ? {} : matchRecord(x));
    if (saved.warnings?.length) toast(saved.warnings.join(" "),true);
    else toast(!wanted ? "Sparat" : saved.included_count ? "Schemat är sparat och betalningen ligger i " + target + "."
      : "Schemat är sparat. Ingen ny betalning lades in i " + target + ".");
    await route();
  } });
  dialog(previous?"Starta igen":isNew ? "Nytt betalningsschema" : x.name, h("div", null,
    previous?h("p",{class:"info"},"Förra perioden slutade "+previous.end_date+". Kontrollera första debitering och pris. Tidigare månader behåller sina belopp."):null,
    h("p",{class:"small muted"},"Skriv 15 EUR för att spara ett fast pris i kronor. För ett pris i euro skriver du 15 och väljer EUR i valutalistan."),
    h("div", { class: "grid2" }, field("Namn", f.name), field("Kategori", f.category), field("Period", f.cycle), field("Start / första debitering", f.start_date),
      isNew ? h("div",null,field("Pris", f.amount),priceInfo) : null, isNew ? field("Valuta", f.currency) : null,
      field("Uppsagd datum", f.cancelled_on), field("Sista giltighetsdag", f.end_date), field("Uppsägningstid (dagar)", f.notice_days), paymentField(f), paymentGroupField(f.payment_group,month || ST.data,true), field("Bokförs som", f.kind)),
    includeField, includeInfo,
    h("p", { class: "muted small" }, "Ange sista giltighetsdag och välj Spara. Betalningar till och med den dagen ingår. Du behöver själv säga upp tjänsten hos leverantören. Befintliga månadsposter ligger kvar. Engång och livstid debiteras en gång och förnyas aldrig. Månadsdebiteringar på den 29–31:a flyttas till månadens sista dag i kortare månader."),
    field("Anteckning", f.note), priceHist), btns);
}

function fxCard(fx) {
  const cur = select(["EUR", "USD", "GBP"].map((c) => [c, c]), "EUR"), date = h("input", { type: "date", value: todayISO() });
  const rate = h("input", { inputmode: "decimal", placeholder: "SEK per enhet, t.ex. 11,4523" });
  const parseRate = (t) => { const v = Number(String(t).replace(/\s/g, "").replace(",", ".")); if (!(v > 0)) throw new Error("Ogiltig kurs"); return Math.round(v * 1e6); };
  const originalRates = Object.fromEntries(Object.entries(fx.fallback).map(([k,v])=>["fx_fallback_"+k, String(v)]));
  const fbInputs = ["EUR", "USD", "GBP"].map((c) => [c, h("input", { inputmode: "decimal", value: String(fx.fallback[c] / 1e6).replace(".", ",") })]);
  return h("section", { class: "card sub-rates" }, h("h2", null, "Valutakurser"),
    h("p", { class: "muted small" }, "Daterade kurser används för debiteringar från och med datumet. Saknas kurs används reservkursen. Kurser som använts i historiska poster låses och kan inte ändras."),
    h("div", { class: "row" }, field("Valuta", cur), field("Datum", date), field("Kurs", rate),
      h("button", { class: "btn", onclick: async () => { await api("POST", "/api/fx", { currency: cur.value, date: date.value, rate_micro: parseRate(rate.value) }); toast("Kurs sparad"); route(); } }, "Spara kurs"),
      h("button", { class: "btn", title: fx.auto_enabled ? "" : "Aktivera under Inställningar", disabled: !fx.auto_enabled || null, onclick: async () => { const r = await api("POST", "/api/fx/auto", {}); toast(`${r.updated} kurser uppdaterade`); route(); } }, "Hämta automatiskt")),
    fx.rates.length ? h("table", null, h("thead", null, h("tr", null, h("th", null, "Valuta"), h("th", null, "Datum"), h("th", { class: "r" }, "SEK per enhet"), h("th", null, "Källa"), h("th"))),
      h("tbody", null, fx.rates.map((r) => h("tr", null, h("td", null, r.currency), h("td", null, r.date), h("td", { class: "r num" }, (r.rate_micro / 1e6).toLocaleString("sv-SE", { minimumFractionDigits: 4 })),
        h("td", null, r.source, r.locked ? h("span", { class: "badge", title: "Använd i historik" }, " 🔒 låst") : null),
        h("td", { class: "r" }, r.locked ? null : h("button", { class: "btn ghost danger", onclick: async () => { await api("DELETE", `/api/fx/${r.id}`); route(); } }, "✕")))))) : h("p", { class: "muted" }, "Inga daterade kurser ännu."),
    h("h3", { style: null }, "Manuella reservkurser"),
    h("div", { class: "row" }, fbInputs.map(([c, i]) => field(c, i)),
      h("button", { class: "btn", onclick: async () => { const p = {}; for (const [c, i] of fbInputs) p[`fx_fallback_${c}`] = parseRate(i.value); try { await saveSettings(originalRates,p); toast("Reservkurser sparade"); } catch (e) { toast(e.message,true); } } }, "Spara reservkurser")));
}

function compareMonths(d) {
  const last=d.months.filter(m=>m.exists).at(-1)?.month || ST.month || 1;
  const end=d.year===1900 && last===1?2:last;
  const defaults=[[end===1?d.year-1:d.year,end===1?12:end-1],[d.year,end]];
  const pickers=defaults.map(([y,m],i)=>{
    const label=i?"Till":"Från";
    const year=h("input",{type:"number",min:1900,max:2200,value:y,"aria-label":label+" år"});
    const month=select(MONTHS.map((n,j)=>[j+1,cap(n)]),m,{"aria-label":label+" månad"});
    return {box:h("div",{class:"compare-period"},h("strong",null,label),month,year),
      value:()=>[year.valueAsNumber,Number(month.value)]};
  });
  const result=h("div",{"aria-live":"polite",class:"year-detail"});
  let generation=0;
  const controls=h("div",{class:"compare-controls",oninput:()=>{generation++; result.replaceChildren();}},
    pickers.map(p=>p.box));
  dialog("Jämför månader",h("div",null,controls,result),[{label:"Stäng"},
    {label:"Jämför",cls:"primary",keepOpen:true,onClick:async()=>{
      const periods=pickers.map(p=>p.value());
      if(periods.some(([y])=>!Number.isInteger(y)||y<1900||y>2200)) throw new Error("Välj år mellan 1900 och 2200.");
      const version=++generation;
      const comparison=await api("GET","/api/compare/"+periods.flat().join("/"));
      if(version===generation) result.replaceChildren(comparisonTable(periods,comparison));
    }}],{wide:true,noFocus:true});
}

function comparisonTable(periods,{columns,changes}) {
  const missing=columns.includes(null);
  const number=(value,action)=>value==null?"–":h("button",{class:"amount-link",onclick:action},amtSpan(value));
  const heading=()=>h("thead",null,h("tr",null,h("th",null,"Post"),
    periods.map(p=>h("th",{class:"r"},period(p))),h("th",{class:"r"},"Förändring")));
  const table=rows=>detailTable(h("table",null,heading(),h("tbody",null,rows)));
  const diff=v=>h("td",{class:"r"},v==null?"–":amtSpan(v,{plus:true}));
  const lines=YEAR_ROWS.filter(([k])=>YEAR_SUMS.includes(k)||["living_budget","gross","allocs_total"].includes(k));
  return h("div",null,periods.map((p,i)=>columns[i]?null:h("p",{class:"info"},period(p)+" saknar budget. Ingen skillnad beräknas.")),
    h("p",{class:"small muted"},"Välj ett belopp för att öppna underlaget. Förändringen räknas från första till andra månaden."),
    table(lines.map(([k,label])=>h("tr",null,h("td",null,label),periods.map(([y,m],i)=>
      h("td",{class:"r"},number(columns[i]?.[k],()=>drillDialog(y,k,m,label)))),diff(missing?null:columns[1][k]-columns[0][k])))),
    missing?null:h("section",null,h("h3",null,"Ändrade poster"),
      !changes.length?h("p",null,"Inga ändrade radbelopp."):h("div",null,
        h("p",{class:"small muted"},"Utfall går före budget. Samma namn, typ, konto och lån grupperas. Streck betyder att posten saknas."),
        table(changes.map(c=>h("tr",null,
          h("td",null,c.label,h("div",{class:"small muted"},KINDS[c.kind])),
          c.rows.map((rows,i)=>{
            const [year,month]=periods[i];
            const open=row=>openYearItem({...row,year,month});
            return h("td",{class:"r"},number(c.amounts[i],()=>{
              if(rows.length===1) return open(rows[0]);
              dialog(c.label+" · "+periodName(periods[i]),h("div",null,rows.map(row=>
                h("p",null,h("button",{class:"amount-link",onclick:()=>open(row)},row.label+" · "+fmt(row.amount)+" "+(row.source_ref||""))))));
            }));
          }),diff(c.difference)))))));
}
