/* KronSynq – årsvy, skulder & sparande, abonnemang & valuta. */
"use strict";

/* ---------- år ---------- */
const YEAR_ROWS = [
  ["income_total", "Nettoinkomster", true], ["gross","Bruttolön (separat)",true], ["fixed_only", "Fasta räkningar", true], ["loans", "Lån", true],
  ["subs", "Abonnemang", true],
  ["autogiro_only", "Autogiro", true], ["savings_part", "Sparande i räkningar", true], ["bills_total", "Summa räkningar", true],
  ["left", "Kvar efter räkningar", true], ["allocs_total", "Transport och reserver", true], ["disposable", "Disponibelt", true],
  ["living_budget", "Levnadsbudget", true], ["extra", "Möjligt extra sparande", true],
  ["savings_budget", "Planerat sparande", true], ["savings_actual", "Bokfört sparande", true],
  ["reserve_payments", "Uttag ur reserv · plan med utfall", true], ["card_invoices", "Kortfakturor · plan med utfall", true],
];
const val = (m, k) => !m.exists ? null : (["fixed", "subs", "autogiro"].includes(k) ? m.bills[k] : m[k]);

function yearAmount(year, key, label, amount) {
  return h("button",{class:"amount-link", "aria-label":"Visa poster för " + label + " " + year + ", " + fmt(amount),
    onclick:()=>drillDialog(year,key,null,label)},amtSpan(amount));
}

function balanceTable(d) {
  const rows = [...d.balances.debts, ...d.balances.accounts];
  return h("section",{class:"card"},h("h2",null,"Senaste saldon"),
    h("p",{class:"muted small"},"Bokfört bygger på avläsningar, autogiro, avbockningar och utfall. ISK visar senast registrerade marknadsvärde. Planen tar även med obetalda poster till årets slut."),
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
  const cmp = args[1] ? Number(args[1]) : null;
  const ys = await api("GET", "/api/years");
  const d = await api("GET", `/api/year/${y}${cmp ? `?compare=${cmp}` : ""}`);
  if (stale(tok)) return;
  selectPeriod([y,ST.month]);
  const years = Array.from(new Set([...ys.years, y, new Date().getFullYear()])).sort();
  const ysel = select(years.map((x) => [x, x]), y, { "aria-label": "År" });
  const csel = select([["", "Jämför med…"], ...years.filter((x) => x !== y).map((x) => [x, x])], cmp ?? "", { "aria-label": "Jämför med år" });
  ysel.addEventListener("change", () => { location.hash = `#/ar/${ysel.value}${csel.value ? "/" + csel.value : ""}`; });
  csel.addEventListener("change", () => { location.hash = `#/ar/${ysel.value}${csel.value ? "/" + csel.value : ""}`; });
  const t = d.totals;
  const tiles = h("div", { class: "hero" },
    tile("Nettoinkomster " + y, t.income_total, `Brutto ${fmt(t.gross)} (separat)`, null),
    tile("Disponibelt " + y, t.disposable, `Räkningar ${fmt(t.bills_total)} · avsättningar ${fmt(t.allocs_total)}`, null),
    tile("Möjligt extra sparande", t.extra, `Bokfört sparande ${fmt(t.savings_actual)}`, null));
  const main = $("#main");
  main.replaceChildren(
    h("div", { class: "toolbar" }, h("h1", null, "Årsöversikt"), h("div", { class: "spacer" }), ysel, csel,
      h("a", { class: "btn", href: `/api/export/${y}.xlsx`, download: `kronsynq-${y}.xlsx` }, "Exportera XLSX")),
    tiles,
    h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", null, "Månad för månad"), h("span", { class: "muted small" }, "Klicka på en månad för att öppna den")),
      yearChart(d, d.compare)),
    h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", null, "Alla tolv månader"), h("span", { class: "muted small" }, "Klicka på en summa för att se posterna bakom")),
      h("div", { class: "tablewrap" }, yearTable(d))),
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
      const rows = m.exists ? [["Nettoinkomster", m.income_total], ["Räkningar + avsättningar", outs[i]], ["Disponibelt", m.disposable]] : [];
      if (c && c.months[i].exists) rows.push([`Disponibelt ${c.year}`, c.months[i].disposable]);
      tip.replaceChildren(h("strong", null, `${cap(MONTHS[i])} ${d.year}`), ...(rows.length ? rows.map(([k, v]) => h("div", { class: "tr" }, h("span", null, k), amtSpan(v))) : [h("div", { class: "muted" }, "Ingen budget")]));
      tip.classList.remove("hidden");
      const r = (ev.target.getBoundingClientRect ? ev.target.getBoundingClientRect() : { right: ev.clientX, top: ev.clientY });
      let left = (ev.clientX || r.right) + 14; if (left + 220 > window.innerWidth) left = (ev.clientX || r.left) - 230;
      tip.style.left = Math.max(4, left) + "px"; tip.style.top = Math.max(4, (ev.clientY || r.top) - 20) + "px";
    };
    hit.addEventListener("mousemove", show); hit.addEventListener("focus", show);
    hit.addEventListener("mouseleave", () => tip.classList.add("hidden")); hit.addEventListener("blur", () => tip.classList.add("hidden"));
    hit.addEventListener("click", () => { tip.remove(); gotoMonth(d.year, i + 1); });
    hit.addEventListener("keydown", (e) => { if (e.key === "Enter") { tip.remove(); gotoMonth(d.year, i + 1); } });
    g.append(hit);
  });
  window.addEventListener("hashchange", () => tip.remove(), { once: true });
  const legend = h("div", { class: "legend" }, h("span", null, h("i", { class: "l1" }), "Nettoinkomster"), h("span", null, h("i", { class: "l2" }), "Räkningar + avsättningar"),
    h("span", null, h("i", { class: "l3" }), `Disponibelt ${d.year}`), c ? h("span", null, h("i", { class: "l3c" }), `Disponibelt ${c.year}`) : null);
  return h("div", null, legend, g);
}
function niceStep(raw) {
  const p = Math.pow(10, Math.floor(Math.log10(Math.max(raw, 1))));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= raw) return m * p;
  return 10 * p;
}

function yearTable(d) {
  const thead = h("thead", null, h("tr", null, h("th", null, "Post"), d.months.map((m) => h("th", { class: "r" },
    h("a", { href: `#/manad/${d.year}/${m.month}` }, cap(MONTHS_SHORT[m.month - 1])))), h("th", { class: "r" }, "Året")));
  const rows = YEAR_ROWS.map(([k, label, drill]) => {
    const total = d.months.reduce((a, m) => a + (val(m, k) || 0), 0);
    return h("tr", null, h("td", null, label), d.months.map((m) => {
      const v = val(m, k);
      if (v === null) return h("td", { class: "r muted" }, "–");
      return h("td", { class: "cell", tabindex: 0, title: drill ? "Visa poster" : "Öppna månaden",
        onclick: () => drill ? drillDialog(d.year, k, m.month, label) : gotoMonth(d.year, m.month),
        onkeydown: (e) => { if (e.key === "Enter") e.target.click(); } }, amtSpan(v));
    }), h("td", { class: "cell", tabindex:0, onkeydown:e=>{if(e.key==="Enter")e.target.click()}, onclick: () => drill && drillDialog(d.year, k, null, label) }, h("strong", null, amtSpan(total))));
  });
  return h("table", { class: "year-table" }, thead, h("tbody", null, rows));
}

async function drillDialog(year, metric, month, label) {
  const r = await api("GET", `/api/year/${year}/drill?metric=${metric}${month ? `&month=${month}` : ""}`);
  const kinds = KINDS;
  dialog(`${label} – ${month ? cap(monthName(month)) + " " : ""}${year}`, h("div", null,
    r.items.length ? h("table", null,
      h("thead", null, h("tr", null, h("th", null, "Mån"), h("th", null, "Post"), h("th", null, "Typ"), h("th", { class: "r" }, "Belopp"))),
      h("tbody", null, r.items.map((i) => h("tr", { class: "clickable", onclick: () => { $$("dialog").forEach((x) => x.remove()); if (i.kind === "gross" || INCOME_KINDS.includes(i.kind)) location.hash = `#/inkomster/${i.year}/${i.month}`; else gotoMonth(i.year, i.month); } },
        h("td", null, MONTHS_SHORT[i.month - 1]), h("td", null, i.label, i.source_ref ? h("div", { class: "src muted small" }, i.source_ref) : null),
        h("td", { class: "small muted" }, i.kind === "gross" ? "Lön före skatt" : kinds[i.kind] || i.kind), h("td", { class: "r" }, amtSpan(i.eff))))),
      h("tfoot", null, h("tr", null, h("td", { colspan: 3 }, "Summa"), h("td", { class: "r" }, amtSpan(r.total)))))
      : h("p", { class: "muted" }, "Inga poster.")), [{ label: "Stäng", cls: "primary" }], { noFocus: true });
}

function compareCard(a, b) {
  return h("section", { class: "card" }, h("h2", null, `Jämförelse ${a.year} mot ${b.year}`),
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

function savingsOverview(d) {
  const panel=h("section",{class:"card savings-overview","aria-label":"Sparande per månad"});
  const month=select(MONTHS.map((n,i)=>[i+1,cap(n)]),ST.month,{"aria-label":"Månad för sparande"});
  const sum=(rows,key)=>rows.reduce((total,row)=>total+(row[key]??0),0);
  const edit=async row=>{
    const data=await api("GET","/api/month/"+d.year+"/"+row.month);
    if(!panel.isConnected || +month.value!==row.month) return;
    const item=data.items.find(i=>i.id===row.id && i.kind==="savings_transfer");
    if(!item) {toast("Sparraden har ändrats. Laddar om.");return route();}
    itemDialog(data,item);
  };
  const display=()=>{
    const rows=d.savings.filter(r=>r.month===+month.value);
    const list=rows.map(row=>{
      const account=d.accounts.find(a=>a.id===row.account_id);
      const target=account?accountName(account,d.accounts):row.investment?"Koppla ISK":"Välj sparkonto";
      const dated=row.investment && account?.ledger.find(r=>r.month===row.month);
      const status=debitLabel(row) || (row.booked==null?"Planerat":row.actual!=null?"Utfall":"Betalt");
      return h("div",{class:"saving-row"},
        h("div",null,h("strong",null,row.label),h("small",{class:"muted"},status),h("small",null,target),
          row.investment?h("small", {class:"fund-value"},"ISK / fonder · Marknadsvärde ",
            dated?.value_date?fmt(dated.actual_closing)+" ("+dated.value_date+")":"okänt"):null,
          row.investment && account && !account.archived && d.year<=Number(todayISO().slice(0,4))
            ?h("button",{class:"amount-link small",onclick:()=>valuationDialog(account)},"Ange marknadsvärde"):null),
        h("div",null,h("small",{class:"muted"},"Planerat"),amtSpan(row.budget)),
        h("div",null,h("small",{class:"muted"},"Medräknat"),row.booked==null?"—":amtSpan(row.booked)),
        h("button",{type:"button",class:"btn",onclick:()=>edit(row),
          "aria-label":"Ändra sparande för "+row.label},"Ändra"));
    });
    panel.replaceChildren(
      h("div",{class:"card-head"},h("h2",null,"Sparande · "+d.year),month),
      h("p",null,"Medräknat i "+monthName(+month.value)+" ",h("strong",null,fmt(sum(rows,"booked"))),
        " · Medräknat under året ",h("strong",null,fmt(sum(d.savings,"booked")))),
      ...(rows.some(r=>r.investment)?[h("p",{class:"muted small"},"Insättningar och fondvärde kan skilja sig åt.")]:[]),
      ...(rows.length?list:[h("p",{class:"muted"},"Inga sparöverföringar i "+monthName(+month.value)+".")]),
      h("p",{class:"small muted"},"Här visas även sparande utan valt konto. Endast kopplade rader påverkar kontosaldon. Autogiro räknas från förfallodagen eller månadens början om datum saknas. Ingen bankkontroll görs."),
      h("a",{href:"#/manad/"+d.year+"/"+month.value},"Öppna "+monthName(+month.value)+" i Månad"));
  };
  month.onchange=()=>{selectPeriod([d.year,+month.value]);history.replaceState(null,"","#/konton/"+d.year+"/"+month.value);display();};
  display();
  return panel;
}

VIEWS.konton = async (args, tok) => {
  const y=Number(args[0]) || ST.year;
  const [d,ys]=await Promise.all([api("GET","/api/accounts?year="+y),api("GET","/api/years")]);
  if (stale(tok)) return;
  const selected=Number(args[1]);
  selectPeriod([y,Number.isInteger(selected) && selected>=1 && selected<=12 ? selected : ST.month]);
  const years=[...new Set([...ys.years,y,y-1,y+1])].filter(v=>v>=1900 && v<=2200).sort();
  const yearSelect=select(years.map(v=>[v,v]),y,{"aria-label":"År för skulder och sparande"});
  yearSelect.onchange=()=>{location.hash="#/konton/"+yearSelect.value;};
  const main = $("#main");
  const accRows = d.accounts;
  const debts = d.debts;
  const unknown = debts.filter(x => x.actual_balance == null).length;
  const totalDebt = debts.reduce((s2, x) => s2 + (x.actual_balance || 0), 0);
  const savings=accRows.filter(a=>a.kind!=="bank" && !a.simple_transport);
  const known=savings.filter(a=>a.actual_balance!=null);
  const totalSave=savings.length && !known.length ? null : known.reduce((sum,a)=>sum+a.actual_balance,0);
  main.replaceChildren(
    h("div", { class: "toolbar" }, h("h1", null, "Skulder och sparande"), yearSelect, h("div", { class: "spacer" }),
      h("button", { class: "btn", onclick: () => accountDialog(null) }, "+ Konto / reserv / sparmål"),
      h("button", { class: "btn", onclick: () => debtDialog(null) }, "+ Lån / kredit")),
    h("div", { class: "info" }, "Bokfört följer avläsningar, utfall, autogiro och avbockade poster. Planen tar med registrerade poster till och med december "+y+". Okända saldon ingår inte i summorna."),
    h("div", { class: "hero" },
      tile(unknown ? "Kända skulder" : "Total skuld "+y, unknown && unknown === debts.length ? null : -totalDebt,
        unknown ? `${unknown} saknar saldo · se Historik` : `${debts.length} skulder`, null),
      tile("Saldo på sparkonton och reserver", totalSave, "Senaste kända värden till och med december "+y+". Insättningar visas nedan.", null),
      tile("Nettoförmögenhet (känd)", unknown || totalSave==null ? null : totalSave - totalDebt, unknown ? "Skuldsaldo saknas" : "Känt sparande minus skulder", null)),
    savingsOverview(d),
    h("section", { class: "card" }, h("h2", null, "Konton, reserver och sparmål"),
      h("div", { class: "tablewrap" }, h("table", null,
        h("thead", null, h("tr", null, h("th", null, "Namn"), h("th", null, "Typ"), h("th", { class: "r" }, "Ingående i januari"), h("th", { class: "r" }, "Enligt plan i december"), h("th", { class: "r" }, "Bokfört"), h("th", null, "Sparmål"), h("th"))),
        h("tbody", null, accRows.map((a) => a.simple_transport ?
          h("tr", null, h("td",null,a.name==="Transportreserv"?"Transport":a.name),
            h("td",{colspan:5,class:"muted"},"Månadsbudget · redigeras under Månad"),
            h("td",{class:"r"},h("button",{class:"btn ghost",onclick:()=>accountDialog(a)},"Ändra"))) :
          h("tr", null,
          h("td", null, a.name, a.archived?h("span",{class:"badge"},"Arkiverat"):null, a.owner ? h("div", { class: "muted small" }, a.owner) : null),
          h("td", null, ACC_KIND[a.purpose==="isk"?"isk":a.kind], a.purpose && a.purpose!=="isk" ? h("div", { class: "muted small" }, a.purpose.startsWith("other:") ? a.purpose.slice(6) : PURPOSE[a.purpose]) : null),
          h("td", { class: "r" }, amtSpan(a.year_opening)),
          h("td", { class: "r" }, a.purpose==="isk"?"—":amtSpan(a.balance)),
          h("td", { class: "r" }, bookedAmount(a)),
          h("td", null, a.goal ? goalBar(a) : h("span", { class: "muted" }, "—")),
          h("td", { class: "r" }, a.purpose==="isk" && !a.archived && y<=Number(todayISO().slice(0,4)) ?
            h("button",{class:"btn",onclick:()=>valuationDialog(a)},"Marknadsvärde"):null,
            h("button", { class: "btn ghost", onclick: () => ledgerDialog(a) }, "Månad för månad"), h("button", { class: "btn ghost", onclick: () => accountDialog(a) }, "Ändra")))))))),
    h("section", { class: "card" }, h("h2", null, "Lån, krediter och interna lån"),
      debts.length ? h("div", { class: "tablewrap" }, h("table", null,
        h("thead", null, h("tr", null, h("th", null, "Namn"), h("th", null, "Typ"), h("th", { class: "r" }, "Ränta"), h("th", { class: "r" }, "Ingående i januari"), h("th", { class: "r" }, "Bokfört"), h("th", { class: "r" }, "Enligt plan"), h("th"))),
        h("tbody", null, debts.map((x) => h("tr", null,
          h("td", null, x.name, x.archived?h("span",{class:"badge"},"Arkiverad"):null, x.lender ? h("div", { class: "muted small" }, x.lender) : null), h("td", null, DEBT_KIND[x.kind]),
          h("td", { class: "r" }, x.rate_bp ? (x.rate_bp / 100).toLocaleString("sv-SE") + " %" : "—"),
          h("td", { class: "r" }, amtSpan(x.year_opening)),
          h("td", { class: "r" }, bookedAmount(x)), h("td", {class:"r"}, amtSpan(x.balance)),
          h("td", { class: "r" }, h("button", { class: "btn ghost", onclick: () => debtLedgerDialog(x) }, "Historik"), h("button", { class: "btn ghost", onclick: () => debtDialog(x) }, "Ändra"))))))) : h("p", { class: "muted" }, "Inga skulder registrerade.")));
};

function goalBar(a) {
  const pct = a.actual_balance === null ? 0 : Math.max(0, Math.min(100, Math.round((a.actual_balance / a.goal) * 100)));
  return h("div", { title: `${pct} %` }, h("div", { class: "small" }, `${fmt(a.goal)}${a.goal_date ? " till " + a.goal_date : ""}`), h("div", { class: "progress" }, Object.assign(h("div"), { style: `width:${pct}%` })));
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
  [{ label: "Stäng" }, { label: "Spara saldo", cls: "primary", onClick: async () => { await api("POST", `/api/debts/${x.id}/balances`, { year: Number(y.value), month: Number(m.value), balance: readAmount(bal, { allowEmpty: false }) }); toast("Saldo sparat"); route(); } }]);
}

function accountDialog(a) {
  const isNew = !a;
  a = a || { name: "", kind: "savings", purpose: "", owner: "", opening: null, opening_year: null, opening_month: null, goal: null, goal_date: null, note: "" };
  const own=a.purpose?.startsWith("other:");
  const purposeText=h("input",{value:own?a.purpose.slice(6):"",maxlength:60});
  const ownField=field("Beskriv syftet",purposeText);
  const savingsInfo=h("p",{class:"muted small"},"Varje sparkonto har eget saldo. Välj kontot på sparraden i Månad → Sparande. För autogiro väljer du när beloppet ska räknas med. Vid manuell överföring markerar du Betald eller fyller i Utfall.");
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
  const budgetOnly=h("input",{type:"checkbox",checked:!!a.budget_only});
  const annual=amountInput(a.annual_cost);
  const options=h("div",{class:"reserve-settings"},
    field("Syfte",f.purpose),ownField,
    h("label",{class:"check"},separate,"Separat sparkonto · betalningar dras direkt härifrån"),
    h("label",{class:"check"},budgetOnly,"Följ endast budgeten utan saldopåminnelser"),
    field("Beräknad årskostnad (valfri)",annual),
    h("p",{class:"small muted"},"Kontotyp och separat sparkonto gäller alla månader. För att stämma av en enskild månad använder du Stäm av saldo i månadsvyn."));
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
  if (!isNew) btns.push({ label: "Ta bort", cls: "danger", onClick: async () => { if (!(await confirmDialog("Ta bort konto", "Konton med poster arkiveras i stället för att raderas.", "Ta bort", true))) return false; await api("DELETE", `/api/accounts/${a.id}?year=${ST.year}`); route(); } });
  btns.push({ label: "Avbryt" }, { label: "Spara", cls: "primary", onClick: async () => {
    const p = { name: f.name.value, kind: f.kind.value, purpose: f.kind.value!=="reserve"?"":f.purpose.value==="custom"?"other:"+purposeText.value.trim():f.purpose.value, owner: f.owner.value, opening: readAmount(f.opening),
      opening_year: f.opening_year.value ? Number(f.opening_year.value) : null, opening_month: f.opening_month.value ? Number(f.opening_month.value) : null,
      goal: readAmount(f.goal), goal_date: f.goal_date.value || null, note: f.note.value };
    if(f.kind.value==="isk") Object.assign(p,{kind:"savings",purpose:"isk",opening:null,
      opening_year:a.opening_year??null,opening_month:a.opening_month??null});
    if(f.kind.value==="reserve") Object.assign(p,{separate:separate.checked,budget_only:budgetOnly.checked,annual_cost:readAmount(annual)});
    await api(isNew ? "POST" : "PATCH", isNew ? "/api/accounts" : `/api/accounts/${a.id}`, p); toast("Sparat"); route();
  } });
  dialog(isNew ? "Nytt konto" : a.name, h("div", null, h("div", { class: "grid2" }, field("Namn", f.name), field("Typ", f.kind), field("Ägare", f.owner),
    openingFields, field("Sparmål", f.goal), field("Måldatum", f.goal_date)),investmentInfo,savingsInfo,options,field("Anteckning", f.note)), btns);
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
  if (!isNew) btns.push({ label: "Arkivera", cls: "danger", onClick: async () => { await api("DELETE", `/api/debts/${x.id}?year=${ST.year}`); route(); } });
  btns.push({ label: "Avbryt" }, { label: "Spara", cls: "primary", onClick: async () => {
    const rate = f.rate.value.trim() ? Math.round(Number(f.rate.value.replace(",", ".")) * 100) : 0;
    if (!Number.isFinite(rate)) throw new Error("Ogiltig ränta");
    const p = { name: f.name.value, kind: f.kind.value, lender: f.lender.value, rate_bp: rate, opening: readAmount(f.opening),
      opening_year: f.opening_year.value ? Number(f.opening_year.value) : null, opening_month: f.opening_month.value ? Number(f.opening_month.value) : null, note: f.note.value };
    await api(isNew ? "POST" : "PATCH", isNew ? "/api/debts" : `/api/debts/${x.id}`, p); toast("Sparat"); route();
  } });
  dialog(isNew ? "Ny skuld" : x.name, h("div", null, h("div", { class: "grid2" }, field("Namn", f.name), field("Typ", f.kind), field("Långivare", f.lender), field("Ränta % (info)", f.rate),
    field("Ingående skuld (kräver år och månad)", f.opening), field("Från år", f.opening_year), field("Månad", f.opening_month)), field("Anteckning", f.note),
    h("p", { class: "muted small" }, "Betala skulden genom en post av typen Lånebetalning i månaden (amortering + ränta). Saldot minskar med amorteringen.")), btns);
}

/* ---------- abonnemang & valuta ---------- */
const CYCLE = { month: "Månad", quarter: "Kvartal", year: "År", once: "Engång", lifetime: "Livstid" };
const CUR = ["SEK", "EUR", "USD", "GBP"];
const fmtCur = (minor, cur) => cur === "SEK" ? fmt(minor) : `${fmt(minor, { unit: false })} ${cur}`;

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

function monthlySubscriptions(month, hasContracts, restart) {
  const earlier=restart.filter(e=>e.item_id==null);
  const available=new Map(restart.map(e=>[e.item_id,e]));
  const title = period([month.year, month.month]);
  const rows = month.items.filter(i => i.kind === "card_sub");
  const other = month.items.filter(i => i.kind !== "card_sub" && i.subscription_id);
  const zero=rows.filter(i=>i.eff===0).length;
  const heading = h("div", {class:"card-head"},
    h("h2", null, title),
    month.exists ? h("strong", null, amtSpan(month.summary.bills.subs)) : null);
  const entry = i => {
    const source = i.subscription_id ? "Schemalagt" : i.source_ref ? "Excel" : "Månadspost";
    const group = i.kind === "card_sub" ? "" : " · " + month.kinds[i.kind];
    return h("li", null, h("button", {type:"button", onclick:()=>itemDialog(month, i),
      "aria-label":"Ändra månadspost " + i.label},
      h("span", null, h("strong", null, i.label), h("small", {class:"muted"}, source + group +
        (i.idle_subscription ? " · Ingen kostnad" : i.debit_status ? " · "+debitLabel(i) : i.credit_purchase ? " · Kreditköp" : i.paid ? " · Betald" : " · Obetald"))),
      amtSpan(i.eff), h("span", {"aria-hidden":"true"}, "›")),
      available.has(i.id)?restartButton(month,available.get(i.id)):null);
  };
  return h("section", {class:"card month-subs", "aria-label":"Månadens abonnemang"}, heading,
    month.exists ? [
      rows.length?h("p",{class:"sub-count"},rows.length+" abonnemang · "+(rows.length-zero)+" med belopp · "+zero+" med 0 kr"):null,
      h("p", {class:"muted"}, "Samma poster som under Abonnemang i Månad. Ändringar gäller bara " + monthName(month.month) + "."),
      rows.length ? h("ul", null, rows.map(entry)) : h("p", null, "Inga poster i gruppen Abonnemang ännu."),
      earlier.length?h("details",null,h("summary",null,"Tidigare abonnemang som saknas denna månad ("+earlier.length+")"),
        earlier.map(e=>h("div",{class:"row earlier-sub"},h("strong",null,e.label),restartButton(month,e)))):null,
      other.length ? [h("h3",null,"Abonnemang som ingår i andra grupper"),
        h("p",{class:"muted small"},"Dessa ingår redan i sina grupper och räknas inte i summan ovan."),
        h("ul",null,other.map(entry))] : null,
      h("div", {class:"row"},
        h("button", {class:"btn", onclick:()=>itemDialog(month, null, "card_sub")}, "+ Ny månadspost"),
        hasContracts ? h("button", {class:"btn", onclick:()=>syncSubscriptions(month)}, "Synka abonnemang") : null)
    ] : h("a", {href:`#/manad/${month.year}/${month.month}`}, "Skapa budget för " + title.toLowerCase()));
}

function subscriptionHistory(year, rows) {
  if(!rows.length) return null;
  const price = (cell,month) => {
    if(!cell) return h("td",{class:"r muted"},"—");
    return h("td",{class:"r"},
      h("a",{href:"#/manad/"+year+"/"+month},
        cell.has_booked?amtSpan(cell.booked):null,
        cell.pending?h("div",{class:"small muted"},"Plan ",amtSpan(cell.plan)):null));
  };
  return h("section",{class:"card sub-history"},
    h("h2",null,"Abonnemang månad för månad · "+year),
    h("p",{class:"muted small"},"Varje månad visar bokförda belopp och eventuell plan. Streck betyder att månaden saknar belopp eller har en tom nollrad. Poster med samma namn summeras. Välj ett belopp för att öppna månaden."),
    h("div",{class:"tablewrap"},h("table",{class:"year-table"},
      h("thead",null,h("tr",null,h("th",null,"Namn"),MONTHS_SHORT.map(m=>h("th",{class:"r"},cap(m))))),
      h("tbody",null,rows.map(row=>h("tr",null,h("td",null,row.name),
        row.months.map((cell,i)=>price(cell,i+1))))))));
}

VIEWS.abonnemang = async (args, tok) => {
  selectPeriod(args);
  const [month, d, cal, fx] = await Promise.all([api("GET", `/api/month/${ST.year}/${ST.month}`),
    api("GET", "/api/subscriptions?year="+ST.year+"&month="+ST.month), api("GET", "/api/subscriptions/calendar?months=12&from="+ST.year+"-01-01"), api("GET", "/api/fx")]);
  if (stale(tok)) return;
  ST.data = month;
  const active = d.subscriptions.filter((x) => x.active);
  const byMonth = {};
  for (const e of cal.events) (byMonth[e.date.slice(0, 7)] ||= []).push(e);
  const yearCharges = cal.events.filter((e) => e.type === "charge").reduce((a, e) => a + (e.sek || 0), 0);
  $("#main").replaceChildren(
    calendarBar(month),
    h("h1", null, "Abonnemang och prenumerationer"),
    monthlySubscriptions(month, d.subscriptions.length, month.restart),
    subscriptionHistory(month.year,d.history),
    h("div", {class:"toolbar"}, h("h2", null, "Betalningsschema · "+period([month.year,month.month])), h("div", {class:"spacer"}),
      h("button", {class:"btn primary", onclick:()=>subDialog(null)}, "+ Nytt betalningsschema")),
    h("p", {class:"muted"}, "Valfritt för abonnemang med fasta datum. Här kan du planera prisändringar, uppsägning och betalningar per månad, kvartal eller år."),
    ...(d.subscriptions.length ? [
    h("p", {class:"muted small"}, "Pris och jämförelse gäller vald månad. Nästa debitering räknas från månadens början. Efter ett uppehåll väljer du Starta igen för en ny period. Synka abonnemang hämtar saknade debiteringar till vald månad."),
    h("div", { class: "hero" },
      tile("Schemalagt per månad", d.monthly_comparable_total, `${active.length} aktiva scheman`, null),
      tile("Schemalagda betalningar "+month.year, yearCharges, `${cal.from} – ${cal.to}`, null),
      tile("Nästa debitering", 0, "", null)),
    h("section", { class: "card" }, h("div", { class: "tablewrap" }, h("table", null,
      h("thead", null, h("tr", null, h("th", null, "Namn"), h("th", null, "Period"), h("th", { class: "r" }, "Debitering"), h("th", { class: "r" }, "I SEK"), h("th", { class: "r" }, "Jämförbar/mån"), h("th", null, "Nästa"), h("th", null, "Nästa uppsägningsfrist"), h("th", null, "Status"), h("th"))),
      h("tbody", null, d.subscriptions.map((x) => h("tr", { class: x.active ? null : "paid" },
        h("td", null, x.name,h("div",{class:"muted small"},x.start_date+" – "+(x.end_date||"tills vidare")), x.category ? h("div", { class: "muted small" }, x.category) : null), h("td", null, CYCLE[x.cycle]),
        h("td", { class: "r" }, x.active && x.current ? fmtCur(x.current.amount, x.current.currency) : "—"),
        h("td", { class: "r" }, !x.active || x.current_sek === null || x.current_sek === undefined ? "—" : amtSpan(x.current_sek), x.active && x.rate_source && x.current && x.current.currency !== "SEK" ? h("div", { class: "muted small" }, x.rate_source === "reserv" ? "reservkurs" : "kurs " + x.rate_source) : null),
        h("td", { class: "r" }, !x.active ? "—" : ["once", "lifetime"].includes(x.cycle) ? h("span", { class: "muted" }, "ingen löpande") : amtSpan(x.monthly_comparable)),
        h("td", null, x.next_charge || h("span", { class: "muted" }, x.cycle === "lifetime" ? "förnyas aldrig" : "—")),
        h("td", null, x.cancel_deadline || "—", x.missed_deadline ?
          h("div", {class:"muted small"}, "Fristen för nästa debitering gick ut " + x.missed_deadline) : null),
        h("td", null, x.future ? h("span",{class:"badge"},"kommande") : !x.active ? h("span", { class: "badge" }, "avslutad") : x.cancelled_on ? h("span", { class: "badge warn" }, `uppsagd, gäller t.o.m. ${x.end_date || "?"}`) : h("span", { class: "badge good" }, "aktiv")),
        h("td", { class: "r" }, h("button", { class: "btn ghost", onclick: () => subDialog(x) }, "Ändra"),
          x.end_date && x.cycle!=="once" && x.cycle!=="lifetime" && !d.subscriptions.some(a=>a.name===x.name && a.start_date>x.end_date) ?
            h("button",{class:"btn",onclick:()=>subDialog(null,x)},"Starta igen"):null))))))),
    h("section", { class: "card" }, h("h2", null, "Betalningskalender "+month.year),
      h("p", { class: "muted small" }, "Planerade debiteringar enligt betalningsschemat. Kalendern visar även uppsägningsfrister."),
      Object.keys(byMonth).length ? Object.entries(byMonth).map(([ym, evs]) => h("div", { class: "cal-month" },
        h("h3", null, `${monthName(Number(ym.slice(5)))} ${ym.slice(0, 4)}`),
        h("table", null, h("tbody", null, evs.map((e) => h("tr", null, h("td", { style: null }, e.date), h("td", null, e.name),
          h("td", null, e.type === "charge" ? CYCLE[e.cycle] : e.type === "cancel_deadline" ? h("span", { class: "badge warn" }, "sista uppsägningsdag") : h("span", { class: "badge" }, "upphör")),
          h("td", { class: "r" }, e.type === "charge" ? [e.currency !== "SEK" ? h("span", { class: "muted small" }, fmtCur(e.amount, e.currency) + " · ") : null, e.sek === null ? "kurs saknas" : amtSpan(e.sek)] : "")))))))
        : h("p", { class: "muted" }, "Inga händelser."))] : []),
    fxCard(fx));
  paintCalendar(month);
  const nxt = d.subscriptions.filter((x) => x.next_charge && x.next_charge<=cal.to).sort((a, b) => a.next_charge.localeCompare(b.next_charge))[0];
  const t3 = $$(".hero .tile")[2];
  if (t3) t3.replaceChildren(h("div", { class: "t-label" }, "Nästa debitering"), h("div", { class: "t-value" }, nxt ? nxt.next_charge : "—"), h("div", { class: "t-sub" }, nxt ? `${nxt.name} · ${nxt.next_sek !== null ? fmt(nxt.next_sek) : "kurs saknas"}` : "Inga kommande"));
};

function subDialog(x, previous=null) {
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
    method: select(Object.entries(METHOD_LABEL), x.method || ""), kind: select([["card_sub", "Abonnemang"], ["bill", "Fast räkning"], ["autogiro", "Autogiro"]], x.kind || "card_sub"),
    note: h("textarea", null, x.note || ""), amount: amountInput(cur.amount), currency: select(CUR.map((c) => [c, c]), cur.currency),
  };
  const pAmount = amountInput(null), pCur = select(CUR.map((c) => [c, c]), cur.currency), pDate = h("input", { type: "date", value: todayISO() });
  const priceInfo=currencyInput(f.amount), newPriceInfo=currencyInput(pAmount);
  const priceHist = !isNew ? h("div", null, h("h3", null, "Prishistorik"),
    h("p", { class: "muted small" }, "En prisändring gäller från datumet. Redan bokförda månader behåller sitt belopp."),
    h("table", null, h("tbody", null, x.prices.map((p) => h("tr", null, h("td", null, `från ${p.valid_from}`), h("td", { class: "r" }, fmtCur(p.amount, p.currency)),
      h("td", { class: "r" }, x.prices.length > 1 ? h("button", { class: "btn ghost danger", onclick: async () => { await api("DELETE", `/api/sub-prices/${p.id}`); $$("dialog").forEach((z) => z.remove()); route(); } }, "✕") : null))))),
    h("div", { class: "grid2" }, field("Nytt pris", pAmount), field("Valuta", pCur), field("Gäller från", pDate)),newPriceInfo,
    h("button", { class: "btn", type: "button", onclick: async () => { const price=await convertedPrice(pAmount,pCur); if(!price)return; await api("POST", `/api/subscriptions/${x.id}/prices`, { valid_from: pDate.value, ...price }); toast("Prisändring sparad"); $$("dialog").forEach((z) => z.remove()); route(); } }, "Lägg till prisändring")) : null;
  const btns = [];
  if (!isNew) btns.push({ label: "Ta bort", cls: "danger", onClick: async () => { if (!(await confirmDialog("Ta bort abonnemang", "Bokförda månadsposter ligger kvar.", "Ta bort", true))) return false; await api("DELETE", `/api/subscriptions/${x.id}`); route(); } });
  btns.push({ label: "Avbryt" }, { label: "Spara", cls: "primary", onClick: async () => {
    const p = { name: f.name.value, category: f.category.value, cycle: f.cycle.value, start_date: f.start_date.value, end_date: f.end_date.value || null,
      cancelled_on: f.cancelled_on.value || null, notice_days: Number(f.notice_days.value || 0), method: f.method.value, note: f.note.value, kind: f.kind.value };
    if(previous) p.restart_of=previous.id;
    if (isNew) { const price=await convertedPrice(f.amount,f.currency); if(!price)return false; Object.assign(p,price); }
    await api(isNew ? "POST" : "PATCH", isNew ? "/api/subscriptions" : `/api/subscriptions/${x.id}`, p); toast("Sparat"); route();
  } });
  dialog(previous?"Starta igen":isNew ? "Nytt betalningsschema" : x.name, h("div", null,
    previous?h("p",{class:"info"},"Förra perioden slutade "+previous.end_date+". Kontrollera första debitering och pris. Tidigare månader behåller sina belopp."):null,
    h("p",{class:"small muted"},"Skriv 15 EUR för att spara ett fast pris i kronor. För ett pris i euro skriver du 15 och väljer EUR i valutalistan."),
    h("div", { class: "grid2" }, field("Namn", f.name), field("Kategori", f.category), field("Period", f.cycle), field("Start / första debitering", f.start_date),
      isNew ? h("div",null,field("Pris", f.amount),priceInfo) : null, isNew ? field("Valuta", f.currency) : null,
      field("Uppsagd datum", f.cancelled_on), field("Sista giltighetsdag", f.end_date), field("Uppsägningstid (dagar)", f.notice_days), field("Betalningssätt", f.method), field("Bokförs som", f.kind)),
    h("p", { class: "muted small" }, "Vid uppsägning anger du sista giltighetsdag. Befintliga månadsposter ligger kvar. Engång och livstid debiteras en gång och förnyas aldrig. Månadsdebiteringar på den 29–31:a flyttas till månadens sista dag i kortare månader."),
    field("Anteckning", f.note), priceHist), btns);
}

function fxCard(fx) {
  const cur = select(["EUR", "USD", "GBP"].map((c) => [c, c]), "EUR"), date = h("input", { type: "date", value: todayISO() });
  const rate = h("input", { inputmode: "decimal", placeholder: "SEK per enhet, t.ex. 11,4523" });
  const parseRate = (t) => { const v = Number(String(t).replace(/\s/g, "").replace(",", ".")); if (!(v > 0)) throw new Error("Ogiltig kurs"); return Math.round(v * 1e6); };
  const fbInputs = ["EUR", "USD", "GBP"].map((c) => [c, h("input", { inputmode: "decimal", value: String(fx.fallback[c] / 1e6).replace(".", ",") })]);
  return h("section", { class: "card" }, h("h2", null, "Valutakurser"),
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
      h("button", { class: "btn", onclick: async () => { const p = {}; for (const [c, i] of fbInputs) p[`fx_fallback_${c}`] = parseRate(i.value); await api("PATCH", "/api/settings", p); toast("Reservkurser sparade"); } }, "Spara reservkurser")));
}
