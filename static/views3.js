/* KronSynq – kalkyler, import/export och inställningar. */
"use strict";

/* ---------- kalkyler ---------- */
const CALC_TYPES = { underhall: "Underhåll per person", boende: "Boende", parkering: "Parkering", fordon: "Fordon", fri: "Egen kalkyl" };
const CALC_TEMPLATES = {
  underhall: () => ({ persons: [{ name: "Person 1", monthly: "", days: "", deduction_per_day: "", other_deduction: "" }], floor_zero: true }),
  boende: () => ({ rows: [{ label: "Hyra / avgift", amount: "", qty: 1, per_months: 1, share_pct: 100 }, { label: "El", amount: "", qty: 1, per_months: 1, share_pct: 100 }, { label: "Hemförsäkring (år)", amount: "", qty: 1, per_months: 12, share_pct: 100 }] }),
  parkering: () => ({ rows: [{ label: "Parkeringsplats", amount: "", qty: 1, per_months: 1, share_pct: 100 }, { label: "Boendeparkering (år)", amount: "", qty: 1, per_months: 12, share_pct: 100 }] }),
  fordon: () => ({ rows: [{ label: "Fordonsskatt (år)", amount: "", qty: 1, per_months: 12, share_pct: 100 }, { label: "Försäkring", amount: "", qty: 1, per_months: 1, share_pct: 100 }, { label: "Drivmedel (pris per liter × liter)", amount: "", qty: 0, per_months: 1, share_pct: 100 }, { label: "Service (år)", amount: "", qty: 1, per_months: 12, share_pct: 100 }] }),
  fri: () => ({ rows: [{ label: "Rad 1", amount: "", qty: 1, per_months: 1, share_pct: 100 }] }),
};

VIEWS.kalkyler = async (args, tok) => {
  const d = await api("GET", "/api/calcs");
  if (stale(tok)) return;
  const addSel = select(Object.entries(CALC_TYPES), "underhall", { "aria-label": "Kalkyltyp" });
  $("#main").replaceChildren(
    h("div", { class: "toolbar" }, h("h1", null, "Kalkyler"), h("div", { class: "spacer" }), addSel,
      h("button", { class: "btn primary", onclick: () => calcEditor({ type: addSel.value, name: CALC_TYPES[addSel.value], params: CALC_TEMPLATES[addSel.value]() }) }, "+ Ny kalkyl")),
    h("div", { class: "info" }, "Separata, redigerbara kalkyler med dina egna parametrar. Inga myndighetsregler är förinställda. Förhandsgranska och bokför sedan resultatet som en post i valfri månad."),
    d.calcs.length ? h("div", { class: "cards2" }, d.calcs.map((c) => h("section", { class: "card" },
      h("div", { class: "card-head" }, h("div", null, h("h2", null, c.name), h("div", { class: "muted small" }, CALC_TYPES[c.type])), h("strong", null, c.preview.error ? "fel" : amtSpan(c.preview.total))),
      c.preview.lines ? h("ul", { class: "small muted" }, c.preview.lines.map((l) => h("li", null, l.text))) : h("p", { class: "neg" }, c.preview.error),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: () => calcEditor(c) }, "Öppna"), h("button", { class: "btn", onclick: () => bookCalc(c) }, "Bokför…")))))
      : h("p", { class: "muted" }, "Inga kalkyler ännu."));
};

function calcEditor(c) {
  const params = JSON.parse(JSON.stringify(c.params));
  const name = h("input", { value: c.name });
  const out = h("div", { class: "card", "aria-live": "polite" });
  const rowsBox = h("div");
  let timer;
  const preview = () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      try {
        const r = await api("POST", "/api/calcs/preview", { type: c.type, name: name.value, params }, { quiet: true });
        out.replaceChildren(h("h3", null, "Förhandsgranskning"), h("ul", { class: "small" }, r.lines.map((l) => h("li", null, l.text))), h("strong", null, r.text));
      } catch (e) { out.replaceChildren(h("p", { class: "neg" }, e.message)); }
    }, 250);
  };
  const inp = (obj, key, attrs = {}) => {
    const el = h("input", { value: obj[key] ?? "", ...attrs });
    el.addEventListener("input", () => { obj[key] = el.value; preview(); });
    return el;
  };
  const draw = () => {
    if (c.type === "underhall") {
      const fz = h("input", { type: "checkbox", checked: params.floor_zero !== false });
      fz.addEventListener("change", () => { params.floor_zero = fz.checked; preview(); });
      rowsBox.replaceChildren(
        ...params.persons.map((p, i) => h("div", { class: "card" }, h("div", { class: "grid2" },
          field("Namn", inp(p, "name")), field("Belopp per månad", inp(p, "monthly", { inputmode: "decimal" })), field("Dagar", inp(p, "days", { inputmode: "decimal" })),
          field("Avdrag per dag", inp(p, "deduction_per_day", { inputmode: "decimal" })), field("Övrigt avdrag", inp(p, "other_deduction", { inputmode: "decimal" }))),
          h("button", { class: "btn ghost danger", onclick: () => { params.persons.splice(i, 1); draw(); preview(); } }, "Ta bort person"))),
        h("div", { class: "row" }, h("button", { class: "btn", onclick: () => { params.persons.push({ name: `Person ${params.persons.length + 1}`, monthly: "", days: "", deduction_per_day: "" }); draw(); } }, "+ Person"),
          h("label", { class: "check" }, fz, "Aldrig under 0 kr")));
    } else {
      rowsBox.replaceChildren(h("div", { class: "tablewrap" }, h("table", null,
        h("thead", null, h("tr", null, h("th", null, "Rad"), h("th", null, "Belopp"), h("th", null, "Antal"), h("th", null, "Per antal månader"), h("th", null, "Andel %"), h("th"))),
        h("tbody", null, params.rows.map((r, i) => h("tr", null, h("td", null, inp(r, "label")), h("td", null, inp(r, "amount", { inputmode: "decimal", class: "amt" })),
          h("td", null, inp(r, "qty", { inputmode: "decimal" })), h("td", null, inp(r, "per_months", { inputmode: "decimal" })), h("td", null, inp(r, "share_pct", { inputmode: "decimal" })),
          h("td", null, h("button", { class: "btn ghost danger", "aria-label": "Ta bort rad", onclick: () => { params.rows.splice(i, 1); draw(); preview(); } }, "✕"))))))),
        h("button", { class: "btn", onclick: () => { params.rows.push({ label: "Ny rad", amount: "", qty: 1, per_months: 1, share_pct: 100 }); draw(); } }, "+ Rad"),
        h("p", { class: "muted small" }, "Per månad = belopp × antal ÷ månader × andel."));
    }
  };
  draw(); preview();
  const btns = [];
  if (c.id) btns.push({ label: "Ta bort", cls: "danger", onClick: async () => { await api("DELETE", `/api/calcs/${c.id}`); route(); } });
  btns.push({ label: "Avbryt" }, { label: "Spara", cls: "primary", onClick: async () => {
    await api(c.id ? "PATCH" : "POST", c.id ? `/api/calcs/${c.id}` : "/api/calcs", { type: c.type, name: name.value, params }); toast("Kalkyl sparad"); route();
  } });
  dialog(c.id ? c.name : "Ny kalkyl – " + CALC_TYPES[c.type], h("div", null, field("Namn", name), rowsBox, out), btns);
}

function bookCalc(c) {
  if (c.preview.error) { toast(c.preview.error, true); return; }
  const y = h("input", { type: "number", value: ST.year }), m = select(MONTHS.map((n, i) => [i + 1, cap(n)]), ST.month);
  const kind = select([["bill", "Fast räkning"], ["benefit", "Bidrag (inkomst)"], ["other_income", "Övrig inkomst"], ["autogiro", "Autogiro"]], c.type === "underhall" ? "bill" : "bill");
  const label = h("input", { value: c.name });
  dialog("Bokför kalkyl", h("div", null, h("p", null, "Förhandsgranskning: ", h("strong", null, fmt(c.preview.total)), " per månad."),
    h("ul", { class: "small muted" }, c.preview.lines.map((l) => h("li", null, l.text))),
    h("div", { class: "grid2" }, field("År", y), field("Månad", m), field("Bokför som", kind), field("Benämning", label))), [
    { label: "Avbryt" },
    { label: "Bokför", cls: "primary", onClick: async () => {
      const path = `/api/calcs/${c.id}/book`;
      const data = {year:Number(y.value), month:Number(m.value), kind:kind.value,
        label:label.value, expected_total:c.preview.total};
      const month = await api("GET",`/api/month/${data.year}/${data.month}`);
      const rows = month.items.filter(i=>i.series_key==="calc-"+c.id)
        .map(({id,label,budget,actual,paid})=>({id,label,budget,actual,paid})).sort((a,b)=>a.id-b.id);
      if(rows.length) {
        const existing=rows.map(r=>r.label+" ("+fmt(r.actual??r.budget)+")").join(", ");
        const confirmed=await confirmDialog("Kalkylen finns redan",
          period([data.year,data.month])+" innehåller redan "+existing+
          ". Vill du lägga till ytterligare "+fmt(data.expected_total)+"?", "Lägg till en gång till");
        if(!confirmed) return false;
        data.confirmed_rows=rows;
      }
      await api("POST",path,data);
      toast("Bokförd"); gotoMonth(data.year, data.month);
    } }]);
}

/* ---------- import / export ---------- */
const FLAG_TITLE = {
  loan_link: "Välj lån för skuldraderna", account_link: "Välj konto", replace_links: "Kopplingar och datum som kan försvinna vid Ersätt",
  pay_day: "Kontrollera utbetalningsdag", reserve_sum: "Kontrollera reservbelopp", loan_split:"Lånebetalningens fördelning",
  review: "Granska H14:H15 (skatt/reserv)", outside_sum: "Belopp utanför summor", year_single_month: "Årsformler som bara refererar en månad",
  formula_no_cache: "Formler utan sparat resultat", empty_value: "Tomma värden", autogiro_savings: "Sparande i autogiro", moved_row: "Flyttade rader",
  layout: "Osäker radplacering – måste väljas", extra_row: "Belopp utan säker summa – måste väljas", merge_conflict: "Sammanfoga: osäkra poster – måste väljas",
  empty_month: "Tomma månadsblad", label_check: "Oväntad etikett", method_check: "Betalsätt att kontrollera",
  text_amount: "Text i beloppsceller", no_label: "Belopp utan etikett", debt_incomplete: "Ofullständiga skuldrader",
};
function fileField(label, input) {
  const name = h("span",{class:"file-name", "aria-live":"polite"}, "Ingen fil vald");
  input.addEventListener("change", () => { name.textContent = input.files[0]?.name || "Ingen fil vald"; });
  if (!input.hasAttribute("aria-label")) input.setAttribute("aria-label",label);
  return field(label,h("span",{class:"file-picker"},
    h("span",{class:"btn","aria-hidden":"true"},"Välj fil"), name, input),{cls:"file-field"});
}

const IMP = { preview: null, decisions: {}, strategies: {} };

function mappingEditor(defaults, invalidate) {
  const names={gross:"Bruttolön",income:"Inkomster",fixed:"Fasta räkningar",review:"Skatt och linser",
    subs:"Abonnemang",debts:"Skuldsaldon",autogiro:"Autogiro",living:"Levnadsbudget",transport:"Transport",tax:"Skattereserv"};
  const labels={label:"Namn",value:"Belopp",marker:"Symbol",info:"Betalningsinfo"};
  const letters=Array.from("ABCDEFGHIJKLMNOPQRSTUVWXYZ");
  const columns=letters.concat(letters.flatMap(a=>letters.map(b=>a+b)));
  const edits={}, selector=select(Object.entries(names),"gross"), editor=h("div",{class:"mapping-fields"});
  const status=h("p",{class:"small muted",role:"status"});
  function update() {
    const changed=Object.keys(edits).map(k=>names[k]);
    status.textContent=changed.length ? "Egen placering för "+changed.join(", ") : "Standardplacering används.";
    invalidate();
  }
  function draw() {
    const key=selector.value, base=defaults[key];
    const set=(fieldName,value)=>{
      const current=edits[key] ||= {};
      if(value==null || (fieldName!=="row" && value===base[fieldName])) delete current[fieldName];
      else current[fieldName]=value;
      if(!Object.keys(current).length) delete edits[key];
      update();
    };
    const fields=Object.keys(base).filter(k=>labels[k]).map(k=>{
      const el=select(columns.map(v=>[v,v]),edits[key]?.[k]||base[k]);
      el.onchange=()=>set(k,el.value);
      return field(labels[k]+" · kolumn",el);
    });
    const multiple=!!base.rows;
    const ranges=value=>value.map(([a,b])=>a===b ? a : a+"–"+b).join(", ");
    const hint=multiple ? ranges(base.rows) : base.row;
    const rows=h("input",{type:"text",placeholder:"Automatiskt ("+hint+")",
      value:edits[key]?.invalid ?? (multiple ? ranges(edits[key]?.rows||[]) : edits[key]?.row||"")});
    rows.oninput=()=>{
      const text=rows.value.trim(), pairs=text.split(",").map(r=>r.trim().split(/\s*[-–:]\s*/).map(Number));
      const valid=pairs.every(pair=>pair.length<=(multiple?2:1) && pair.every(n=>Number.isInteger(n)&&n>=1&&n<=500)
        && pair[0]<=(pair[1]??pair[0])) && (multiple || pairs.length===1);
      const intervals=pairs.map(([a,b])=>[a,b??a]);
      const error=text && (!valid || intervals.some(([a],i)=>i && a<=intervals[i-1][1]));
      if(error) {
        edits[key] ||= {};
        edits[key].invalid=rows.value;
        edits[key].error=multiple ? "Ange rader i stigande ordning, exempelvis 2–13, 16–32." : "Ange en rad mellan 1 och 500.";
        rows.setCustomValidity(edits[key].error); update(); return;
      }
      rows.setCustomValidity("");
      if(edits[key]) {delete edits[key].error;delete edits[key].invalid;}
      set(multiple?"rows":"row",text ? (multiple?intervals:pairs[0][0]) : null);
    };
    editor.replaceChildren(...fields,field(multiple?"Rader":"Rad",rows),
      h("button",{class:"btn",onclick:()=>{delete edits[key];draw();update();}},"Återställ grupp"));
  }
  selector.onchange=draw;
  const panel=h("details",null,h("summary",null,"Kolumnmappning (valfritt)"),
    h("p",{class:"small muted"},"Välj grupp och kolumner. Lämna radfältet tomt för automatisk sökning. Ange flera intervall med kommatecken, exempelvis 2–13, 16–32."),
    field("Grupp i Excel",selector),editor,status);
  panel.ontoggle=()=>{if(panel.open && !editor.childElementCount) draw();};
  return {panel, read:()=>{
    const bad=Object.keys(edits).find(k=>edits[k].error);
    if(bad){panel.open=true;selector.value=bad;draw();toast(names[bad]+". "+edits[bad].error,true);return null;}
    return JSON.stringify(edits);
  }};
}

VIEWS.import = async (args, tok) => {
  const [hist, ys] = await Promise.all([api("GET", "/api/imports"), api("GET", "/api/years")]);
  if (stale(tok)) return;
  const file = h("input", { type: "file", accept: ".xlsx", "aria-label": "Välj Excel-fil" });
  const year = h("input", { type: "number", min: 1900, max: 2200, value: ST.year || new Date().getFullYear() });
  let serial=0;
  const invalidate=()=>{serial++;IMP.preview=null;result.replaceChildren();};
  const mapping=mappingEditor(hist.mapping,invalidate);
  file.addEventListener("change",invalidate);
  year.addEventListener("input",invalidate);
  const exYear = select(Array.from(new Set([...ys.years, ST.year])).sort().map((x) => [x, x]), ST.year);
  const result = h("div", { id: "imp-result" });
  const doPreview = async () => {
    if (!file.files[0]) { toast("Välj en fil först", true); return; }
    invalidate();
    const settings=mapping.read();
    if(!settings) return;
    const current=serial;
    const q = new URLSearchParams({ year: year.value, filename: file.files[0].name });
    if (settings!=="{}") q.set("mapping", settings);
    const buf = await readFile(file.files[0]);
    if (current!==serial || stale(tok)) return;
    const p = await api("POST", "/api/import/preview?"+q, undefined, { raw: buf });
    if (current!==serial || stale(tok)) return;
    IMP.preview = p; IMP.decisions = {}; IMP.strategies = {};
    for (const f of p.flags) if (f.options.length) IMP.decisions[f.id] = f.default;
    for (const em of p.existing_months) IMP.strategies[em.month] = "skip";
    renderImportPreview(result);
  };
  $("#main").replaceChildren(
    h("h1", null, "Import och export"),
    h("section", { id: "imp-form", class: "card" }, h("h2", null, "Importera Excel (lokalt)"),
      h("p", { class: "muted small" }, "Filen läses bara i minnet och ändras aldrig. Makron körs inte och externa länkar följs inte. Du ser allt innan något sparas; importen sker i en transaktion och kan ångras."),
      h("div", { class: "row" }, fileField("Välj Excel-fil (.xlsx)", file), field("År för månadsbladen 1–12", year), h("button", { class: "btn primary", onclick: doPreview }, "Förhandsgranska")),
      mapping.panel),
    result,
    h("section", { class: "card" }, h("h2", null, "Exportera"),
      h("p", { class: "muted small" }, "Riktig XLSX i samma struktur (19 blad, månader 1–12) med formler och sparade resultat. Filen visar beloppen. Överskjutande poster slås ihop. Använd SQLite-kopian för full återställning."),
      h("div", { class: "row" }, field("År", exYear), h("button", { class: "btn", onclick: async () => { const b = await api("GET", `/api/export/${exYear.value}.xlsx`); download(b, `kronsynq-${exYear.value}.xlsx`); } }, "Ladda ned XLSX"))),
    h("section", { class: "card" }, h("h2", null, "Importhistorik"),
      hist.imports.length ? h("div", { class: "tablewrap" }, h("table", null,
        h("thead", null, h("tr", null, h("th", null, "#"), h("th", null, "Fil"), h("th", null, "År"), h("th", null, "Tid"), h("th", null, "Resultat"), h("th", null, "Underlag"), h("th"))),
        h("tbody", null, hist.imports.map((b) => h("tr", { class: b.undone ? "paid" : null },
          h("td", null, b.id), h("td", null, b.filename, h("div", { class: "muted small" }, b.file_sha256.slice(0, 12) + "…")), h("td", null, b.year), h("td", null, b.created),
          h("td", { class: "small" }, b.undone ? "ångrad" : `${b.summary.items || 0} poster, ${b.summary.months_created || 0} nya månader${(b.summary.months_skipped || []).length ? `, ${b.summary.months_skipped.length} överhoppade` : ""}${(b.summary.months_empty || []).length ? `, ${b.summary.months_empty.length} tomma blad` : ""}`,
            (b.summary.skipped_items || []).length ? h("button", { class: "btn ghost small", onclick: () => skippedDialog(b.summary) }, `${b.summary.skipped_items.length} rader lades inte till`) : null),
          h("td", null, b.sheets.map((sn) => h("button", { class: "btn ghost small", onclick: () => sheetDialog(b.id, sn, b.year) }, sn))),
          h("td", { class: "r" }, b.undone ? null : h("button", { class: "btn", onclick: async () => {
            if (!(await confirmDialog("Ångra import", "Oförändrade importerade poster tas bort. Senare ändrade poster behålls. Vid konflikt avbryts ångringen.", "Ångra import", true))) return;
            await api("POST", `/api/imports/${b.id}/undo`, {}); toast("Importen ångrades"); route();
          } }, "Ångra"))))))) : h("p", { class: "muted" }, "Inga importer ännu.")));
};

function renderImportPreview(box) {
  const p = IMP.preview;
  const groups = {};
  const merging = (month) => IMP.strategies[month] === "merge";
  for (const f of p.flags) {
    if (f.type === "merge_conflict" && !merging(f.data.month)) continue;
    if (f.type === "replace_links" && IMP.strategies[f.data.month] !== "replace") continue;
    (groups[f.type] ||= []).push(f);
  }
  const mergePlans = (p.merge_plan || []).filter((x) => merging(x.month));
  const flagCards = Object.entries(groups).map(([type, fl]) => {
    const opts = fl[0].options;
    const single = ["loan_link","account_link","replace_links","pay_day","reserve_sum"].includes(type);
    const bulk = opts.length && !single ? select([["", "Sätt alla till…"], ...opts.map((o) => [o.value, o.label])], "", { "aria-label": "Sätt alla" }) : null;
    if (bulk) bulk.addEventListener("change", () => { if (!bulk.value) return; for (const f of fl) if (f.options.some((o) => o.value === bulk.value)) IMP.decisions[f.id] = bulk.value; renderImportPreview(box); });
    return h("details", { class: "card", open: single || ["review", "outside_sum", "year_single_month", "moved_row", "layout", "extra_row", "merge_conflict", "label_check", "method_check"].includes(type) || null },
      h("summary", null, h("strong", null, `${FLAG_TITLE[type] || type} (${fl.length})`)),
      bulk ? h("div", { class: "row" }, bulk) : null,
      h("table", { class: "flagtable" }, h("tbody", null, fl.map((f) => h("tr", null, h("td", { class: "small" }, f.text),
        h("td", null, f.options.length ? (() => { const sel = select(f.options.map((o) => [o.value, o.label]), IMP.decisions[f.id], {"aria-label":f.text}); sel.addEventListener("change", () => { IMP.decisions[f.id] = sel.value; refreshCompare(); }); return sel; })() : h("span", { class: "badge" }, "info")))))));
  });
  const compareBox = h("div", { id: "imp-compare" });
  box.replaceChildren(
    h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", null, `Förhandsgranskning: ${p.filename}`), h("span", { class: "muted small" }, `SHA-256 ${p.sha256.slice(0, 16)}…`)),
      p.duplicate_file ? h("div", { class: "warn" }, h("strong", null, "Dubblett: "), `Samma fil importerades redan (#${p.duplicate_of.id}, ${p.duplicate_of.created}). Ångra den tidigare importen eller bekräfta nedan.`) : null,
      p.warnings.map((w) => h("div", { class: "warn" }, w)),
      h("div", { class: "sumgrid" },
        ...[["Månader", p.counts.months], ["Poster", p.counts.items], ["Flaggor", p.counts.flags], ["Omappade celler", p.counts.unmapped], ["Kompletterande blad", p.counts.supplementary]]
          .map(([k, v]) => h("div", null, h("div", { class: "k" }, k), h("div", { class: "v" }, v)))),
      p.existing_months.length ? h("div", null, h("h3", null, `Månader som redan finns för ${p.year}`),
        h("p", { class: "muted small" }, "Hoppa över bevarar historiken. Sammanfoga lägger bara till poster som saknas och frågar vid osäkerhet. Ersätt tar bort månadens poster (återställs vid ångra)."),
        h("div", { class: "grid2" }, p.existing_months.map((em) => { const sel = select([["skip", "Hoppa över"], ["merge", "Sammanfoga"], ["replace", "Ersätt"]], IMP.strategies[em.month]); sel.addEventListener("change", () => { IMP.strategies[em.month] = sel.value; renderImportPreview(box); }); return field(`${cap(monthName(em.month))} (${em.items} poster)`, sel); })),
        mergePlans.map((x) => { const n = (st) => x.rows.filter((r) => r.status === st).length;
          return h("details", null, h("summary", null, `Sammanfoga ${monthName(x.month)}: ${n("new")} nya, ${n("same")} finns redan, ${n("conflict")} att välja`),
            h("table", { class: "small" }, h("tbody", null, x.rows.map((r) => h("tr", null, h("td", { class: "muted" }, r.ref), h("td", null, r.label), h("td", { class: "r" }, amtSpan(r.amount)),
              h("td", null, r.status === "new" ? "läggs till" : r.reason)))))); })) : null),
    h("h2", null, "Flaggor – välj hantering"), ...flagCards,
    h("section", { class: "card" }, h("h2", null, "Äldre kalkyl och förslag sida vid sida"), compareBox),
    h("section", { class: "card" }, h("h2", null, "Poster per månad"), p.months.map((m) => m.empty ? h("p", { class: "muted small" }, `Blad ${m.sheet}: inga angivna belopp.`) : h("details", null,
      h("summary", null, `Blad ${m.sheet}: ${m.items.length} poster, brutto ${fmt(m.fields.gross)}, levnad ${fmt(m.fields.living)}, transport ${fmt(m.fields.transport)}, skattereserv ${fmt(m.fields.tax)}`),
      h("table", { class: "small" }, h("tbody", null, m.items.map((i) => h("tr", null, h("td", { class: "muted" }, i.ref), h("td", null, i.label), h("td", null, KINDS[i.kind] || i.kind), h("td", null, i.marker), h("td", { class: "r" }, amtSpan(i.amount)))),
        m.debts.map((x) => h("tr", null, h("td", { class: "muted" }, x.ref), h("td", null, x.label), h("td", null, "Skuldsaldo"), h("td"), h("td", { class: "r" }, amtSpan(x.balance))))))))),
    h("section", { class: "card" }, h("h2", null, `Omappade celler (${p.unmapped.length})`),
      excelUnmapped(p.unmapped),
      h("p", { class: "muted small" }, `Kompletterande blad som sparas som underlag (importeras aldrig som transaktioner): ${p.supplementary.map((x) => x.name).join(", ") || "inga"}.`)),
    h("div", { class: "toolbar" },
      h("button", { class: "btn", onclick: () => { IMP.preview = null; box.replaceChildren(); } }, "Avbryt"),
      h("button", { class: "btn primary", onclick: commitImport }, p.duplicate_file ? "Importera ändå (dubblett)" : "Importera")));
  refreshCompare();
}

async function refreshCompare() {
  const p = IMP.preview, box = $("#imp-compare");
  if (!p || !box) return;
  const r = await api("POST", "/api/import/compare", { token: p.token, decisions: IMP.decisions });
  const empty = new Set(p.months.filter((m) => m.empty).map((m) => m.month));
  box.replaceChildren(h("div", { class: "tablewrap" }, h("table", { class: "side-by-side small" },
    h("thead", null, h("tr", null, h("th", null, "Blad"), h("th", null, "Cell"), h("th", null, "Kontrollvärde"), h("th", { class: "r" }, "Äldre kalkyl"), h("th", { class: "r" }, "Förslag"), h("th", { class: "r" }, "Skillnad"), h("th", null, "Kommentar"))),
    h("tbody", null, r.months.filter((m) => !empty.has(m.month)).flatMap((m) => m.comparison.filter((c) => c.diff || c.metric === "disposable" || c.error).map((c) => h("tr", null,
      h("td", null, m.month), h("td", null, c.ref, c.computed ? h("span", { class: "badge", title: "Formel utan sparat resultat – säkert beräknad" }, "beräknad") : null), h("td", null, c.label),
      h("td", { class: "r" }, c.legacy === null ? "—" : amtSpan(c.legacy)), h("td", { class: "r" }, c.proposal === null ? "—" : amtSpan(c.proposal)),
      h("td", { class: "r diff" }, c.diff ? amtSpan(c.diff, { plus: true }) : "0"), h("td", { class: "small muted" }, c.error || c.note))))))),
  h("p", { class: "muted small" }, "Visar disponibelt för varje månad samt alla avvikelser. C26 och C27 är delsummor och läses aldrig som utgifter."));
}

async function commitImport(event) {
  const p = IMP.preview, box = $("#imp-result");
  if (!p || !box || box.inert) return;
  const form = $("#imp-form");
  const button = event.currentTarget, label = button.textContent;
  button.textContent = "Importerar…";
  form.inert = box.inert = true;
  try {
    const r = await api("POST", "/api/import/commit", { token: p.token, decisions: IMP.decisions, strategies: IMP.strategies, allow_duplicate: p.duplicate_file }, { quiet: true });
    if (!box.isConnected) return;
    IMP.preview = null;
    ST.year = p.year;
    await route();
    toast(`Import klar med ${r.summary.items} poster`);
    if ((r.summary.skipped_items || []).length) skippedDialog(r.summary);
  } catch (e) { toast(e.message, true); }
  finally {
    button.textContent = label;
    form.inert = box.inert = false;
  }
}

function skippedDialog(summary) {
  dialog("Rader som inte lades till", h("div", null, h("p", { class: "muted small" }, "Appens version behölls för dessa rader."),
    h("div", { class: "tablewrap" }, h("table", { class: "small" }, h("tbody", null, summary.skipped_items.map((x) => h("tr", null,
      h("td", null, cap(monthName(x.month))), h("td", { class: "muted" }, x.ref), h("td", null, x.label), h("td", { class: "r" }, amtSpan(x.amount)), h("td", null, x.reason))))))),
  [{ label: "Stäng", cls: "primary" }], { noFocus: true });
}

async function sheetDialog(batch, name, year) {
  const d = await api("GET", `/api/imports/${batch}/sheets/${encodeURIComponent(name)}`);
  excelSheet(d, name, year);
}

function manualMap(cell, sheet, year) {
  const y = h("input", { type: "number", value: year || ST.year }), m = select(MONTHS.map((n, i) => [i + 1, cap(n)]), ST.month);
  const kinds = KINDS;
  const kind = select(Object.entries(kinds), "bill"), label = h("input", { value: `${sheet}!${cell.ref}` }), amt = amountInput(Math.round(cell.v * 100));
  dialog("Mappa cell manuellt", h("div", { class: "grid2" }, field("År", y), field("Månad", m), field("Typ", kind), field("Benämning", label), field("Belopp", amt)), [
    { label: "Avbryt" },
    { label: "Skapa post", cls: "primary", onClick: async () => {
      await api("POST", "/api/items", { year: Number(y.value), month: Number(m.value), kind: kind.value, label: label.value, budget: readAmount(amt, { allowEmpty: false }), recurring: false, note: `Manuellt mappad från ${sheet}!${cell.ref}` });
      toast("Post skapad");
    } }]);
}

/* ---------- inställningar ---------- */
function deleteBackupDialog(copy,count) {
  const pw=h("input",{type:"password",autocomplete:"current-password",required:true});
  dialog("Ta bort säkerhetskopia?",h("div",null,
    h("strong",{class:"backup-name"},copy.name),
    h("p",null,"Kopian tas bort permanent från servern. Dina aktuella uppgifter finns kvar."),
    count===1 ? h("p",{class:"warn"},"Det här är den sista kopian på servern. Ladda gärna ned den först.") : null,
    field("Bekräfta med lösenord",pw)),[
    {label:"Avbryt"},
    {label:"Ta bort permanent",cls:"danger",onClick:async()=>{
      if(!pw.value){pw.reportValidity();return false;}
      await api("DELETE","/api/backups/"+copy.name,{password:pw.value,revision:copy.revision},{quiet:true});
      toast("Säkerhetskopian togs bort.");
      if(location.hash.startsWith("#/installningar")) route();
    }}]);
}

VIEWS.installningar = async (args, tok) => {
  const [st, bk, np] = await Promise.all([api("GET", "/api/settings"), api("GET", "/api/backups"), api("GET", "/api/notify/preview")]);
  if (stale(tok)) return;
  const s0 = st.settings;
  const theme = select([["system", "Följ systemet"], ["light", "Ljust"], ["dark", "Mörkt"]], currentTheme());
  theme.addEventListener("change", () => { writePreference("kronsynq-theme", theme.value); applyTheme(theme.value); });
  const layout = select([["compact","Kompakt"],["detail","Detaljerad"]],compactMode()?"compact":"detail");
  layout.addEventListener("change",()=>chooseLayout(layout.value==="compact"));
  const weeks = h("input", { type: "number", min: 1, max: 6, value: s0.weeks_per_month });
  const cur = h("input", { type: "password", autocomplete: "current-password" }), nw = h("input", { type: "password", autocomplete: "new-password" });
  const restoreFile = h("input", { type: "file", accept: ".sqlite,.db" });
  const chk = (k) => h("input", { type: "checkbox", checked: s0[k] === "1" });
  const n = { ha_en: chk("notify_ha_enabled"), ha_url: h("input", { value: s0.notify_ha_url, placeholder: "https://automation.example" }), ha_ent: h("input", { value: s0.notify_ha_entity }),
    tg_en: chk("notify_tg_enabled"), tg_chat: h("input", { value: s0.notify_tg_chat, placeholder: "chat-id" }), days: h("input", { type: "number", min: 0, max: 60, value: s0.notify_days_before }),
    fx_input:chk("fx_input_enabled"),fx_en: chk("fx_auto_enabled"), fx_url: h("input", { value: s0.fx_auto_url, placeholder: "https://…" }) };
  const askPw = (title) => new Promise((resolve) => {
    const pw = h("input", { type: "password", autocomplete: "current-password" });
    let done = false;
    const dd = dialog(title, h("div", null, h("p", null, "Nuvarande data ersätts. En automatisk säkerhetskopia tas först. Alla behöver logga in igen."), field("Bekräfta med lösenord", pw)), [
      { label: "Avbryt", onClick: () => { done = true; resolve(null); } }, { label: "Återställ", cls: "primary danger", onClick: () => { done = true; resolve(pw.value); } }]);
    dd.el.addEventListener("close", () => { if (!done) resolve(null); });
  });
  const afterRestore = (r) => { toast(`Återställd. Kopia före återställning: ${r.pre_restore_backup}`); S.csrf = null; setTimeout(() => showAuth(false), 800); };
  $("#main").replaceChildren(h("div",{class:"toolbar"},h("h1", null, "Inställningar"),
    h("span",{class:"version-label"},"KronSynq · Version "+$("#version").textContent)),
    h("div", { class: "cards2" },
      h("section", { class: "card" }, h("h2", null, "Utseende och beräkning"),
        h("div", { class: "grid2" }, field("Tema", theme), field("Månadsvy", layout), field("Veckor per månad (fyraveckorsbelopp)", weeks)),
        h("button", { class: "btn", onclick: async () => { await api("PATCH", "/api/settings", { weeks_per_month: Number(weeks.value) }); toast("Sparat"); } }, "Spara")),
      h("section", { class: "card" }, h("h2", null, "Konto"), h("p", { class: "muted small" }, `Inloggad som ${S.user}. Lösenord lagras som scrypt-hash.`),
        h("div", { class: "grid2" }, field("Nuvarande lösenord", cur), field("Nytt lösenord (minst 10 tecken)", nw)),
        h("button", { class: "btn", onclick: async () => { await api("POST", "/api/password", { current: cur.value, new: nw.value }); cur.value = nw.value = ""; toast("Lösenordet är bytt. Andra sessioner loggades ut."); } }, "Byt lösenord"))),
    h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", null, "Säkerhetskopior"),
      h("button", { class: "btn primary", onclick: async () => { await api("POST", "/api/backups", {}); await route();
        const list=$(".backup-list");
        if(list) list.prepend(h("p",{class:"pos small",role:"status"},"Säkerhetskopian sparades.")); } }, "Skapa säkerhetskopia nu")),
      h("p", { class: "muted small" }, "Kopiorna sparas som separata SQLite-filer i datakatalogen (backups/). Ladda ned och förvara även utanför servern."),
      h("div",{class:"backup-list"},bk.backups.length ? bk.backups.map((b) =>
        h("div",{class:"backup-item"},
          h("div",null,h("strong",null,b.created.replace("T"," · ")," · ",Math.round(b.size/1024)," kB"),
            h("div",{class:"muted small"},b.name)),
          h("div",{class:"row"},
            h("button",{class:"btn",onclick:async()=>download(await api("GET","/api/backups/"+b.name),b.name)},"Ladda ned"),
            h("button",{class:"btn ghost",onclick:async()=>{
              const pw=await askPw("Återställ "+b.name);
              if(pw!==null) afterRestore(await api("POST","/api/backups/"+b.name+"/restore",{password:pw}));
            }},"Återställ"),
            h("button",{class:"btn ghost danger",onclick:()=>deleteBackupDialog(b,bk.backups.length)},"Ta bort"))))
        : h("p", { class: "muted" }, "Inga säkerhetskopior ännu.")),
      h("div", { class: "row" }, fileField("Välj SQLite-säkerhetskopia", restoreFile), h("button", { class: "btn", onclick: async () => {
        if (!restoreFile.files[0]) { toast("Välj en fil", true); return; }
        const pw = await askPw("Återställ från fil"); if (pw === null) return;
        afterRestore(await api("POST", "/api/restore-upload", undefined, { raw: await readFile(restoreFile.files[0]), headers: { "X-Confirm-Password": pw } }));
      } }, "Återställ från fil"))),
    h("section", { class: "card" }, h("h2", null, "Aviseringar (förberett – inga utskick)"),
      h("p", { class: "muted small" }, "Konfigurera Home Assistant och Telegram. Appen visar endast en lokal förhandsvisning av vad som skulle skickas; inga meddelanden skickas och inga hemligheter lagras här."),
      h("div", { class: "grid2" }, h("label", { class: "check" }, n.ha_en, "Home Assistant"), field("Adress", n.ha_url), field("Notify-tjänst", n.ha_ent),
        h("label", { class: "check" }, n.tg_en, "Telegram"), field("Chat-id", n.tg_chat), field("Dagar före förfallodag", n.days)),
      h("button", { class: "btn", onclick: async () => { await api("PATCH", "/api/settings", { notify_ha_enabled: n.ha_en.checked, notify_ha_url: n.ha_url.value, notify_ha_entity: n.ha_ent.value, notify_tg_enabled: n.tg_en.checked, notify_tg_chat: n.tg_chat.value, notify_days_before: Number(n.days.value) }); toast("Sparat"); route(); } }, "Spara"),
      h("h3", { style: null }, "Förhandsvisning"),
      np.messages.length ? h("ul", null, np.messages.map((m) => h("li", null, m.text))) : h("p", { class: "muted" }, "Inga förfallodagar inom perioden."),
      h("details", null, h("summary", null, "Nyttolast Home Assistant"), h("pre", { class: "code" }, JSON.stringify(np.home_assistant, null, 2))),
      h("details", null, h("summary", null, "Nyttolast Telegram"), h("pre", { class: "code" }, JSON.stringify(np.telegram, null, 2)))),
    h("section", { class: "card" }, h("h2", null, "Automatisk valutauppdatering"),
      h("label",{class:"check"},n.fx_input,"Hämta kurs när jag skriver exempelvis 15 EUR"),
      h("p",{class:"muted small"},"Senaste publicerade kurs från Frankfurter för EUR, USD och GBP. Belopp och postnamn stannar här. Avmarkera för att enbart använda lokala kurser."),
      h("div", { class: "grid2" }, h("label", { class: "check" }, n.fx_en, "Använd egen kurstjänst och aktivera hämtning under Abonnemang"), field("Egen adress (https)", n.fx_url)),
      h("button", { class: "btn", onclick: async () => { await api("PATCH", "/api/settings", { fx_input_enabled:n.fx_input.checked, fx_auto_enabled: n.fx_en.checked, fx_auto_url: n.fx_url.value }); toast("Sparat"); } }, "Spara")));
};
