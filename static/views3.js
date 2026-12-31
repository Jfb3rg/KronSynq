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
    h("p", { class: "muted" }, "Räkna fram ett belopp per månad med dina egna siffror. En kalkyl påverkar inte budgeten förrän du väljer Bokför."),
    d.calcs.length ? h("div", { class: "cards2" }, d.calcs.map((c) => h("section", { class: "card" },
      h("div", { class: "card-head" }, h("div", null, h("h2", null, c.name), h("div", { class: "muted small" }, CALC_TYPES[c.type])), h("strong", null, c.preview.error ? "fel" : amtSpan(c.preview.total))),
      c.preview.lines ? h("ul", { class: "small muted" }, c.preview.lines.map((l) => h("li", null, l.text))) : h("p", { class: "neg" }, c.preview.error),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: () => calcEditor(c) }, "Öppna"), h("button", { class: "btn", onclick: () => bookCalc(c) }, "Bokför…")))))
      : h("p", { class: "muted" }, "Inga kalkyler ännu. Välj en typ och Ny kalkyl."));
};

/* Fält per kalkylrad. check ger ett felmeddelande eller tom text. */
const calcAmount = (v) => { try { parseKr(v); return ""; } catch { return "Skriv ett belopp, till exempel 1 234,50."; } };
const calcNumber = (v) => Number.isFinite(Number(String(v ?? "").replace(/\s/g, "").replace(",", "."))) ? "" : "Skriv ett tal, till exempel 2 eller 0,5.";
const calcValue = (v) => Number(String(v).replace(/\s/g, "").replace(",", "."));
const CALC_ROW_FIELDS = [
  ["amount", "Belopp (kr)", calcAmount],
  ["qty", "Antal", calcNumber],
  ["per_months", "Period (månader)", (v) => calcNumber(v) || (String(v ?? "").trim() && calcValue(v) <= 0 ? "Perioden måste vara längre än 0 månader." : "")],
  ["share_pct", "Andel (%)", calcNumber],
];
const CALC_PERSON_FIELDS = [
  ["monthly", "Belopp per månad (kr)", calcAmount],
  ["days", "Dagar", (v) => calcNumber(v) || (calcValue(v) < 0 ? "Antal dagar kan inte vara negativt." : "")],
  ["deduction_per_day", "Avdrag per dag (kr)", calcAmount],
  ["other_deduction", "Övrigt avdrag (kr)", calcAmount],
];

function calcEditor(c) {
  const params = JSON.parse(JSON.stringify(c.params));
  const people = c.type === "underhall";
  const list = people ? (params.persons ||= []) : (params.rows ||= []);
  const nameKey = people ? "name" : "label", noun = people ? "person" : "rad";
  const name = h("input", { value: c.name, maxlength: 80 });
  const out = h("div", { class: "card calc-result", "aria-live": "polite" });
  const rowsBox = h("div");
  let timer, serial = 0, ids = 0;
  const invalid = () => $$('[aria-invalid="true"]', rowsBox);
  const preview = () => {
    clearTimeout(timer);
    const mine = ++serial;
    timer = setTimeout(async () => {
      const wrong = invalid();
      if (wrong.length) {
        out.replaceChildren(h("p", { class: "neg" }, "Rätta först: " + wrong.map((el) => el.getAttribute("aria-label")).join("; ") + "."));
        return;
      }
      try {
        const r = await api("POST", "/api/calcs/preview", { type: c.type, name: name.value, params }, { quiet: true });
        if (mine !== serial) return;
        out.replaceChildren(h("h3", null, "Förhandsgranskning"), h("ul", { class: "small" }, r.lines.map((l) => h("li", null, l.text))), h("strong", null, r.text));
      } catch (e) { if (mine === serial) out.replaceChildren(h("p", { class: "neg" }, e.message)); }
    }, 250);
  };
  const rowName = (row, i) => String(row[nameKey] || "").trim() || `${cap(noun)} ${i + 1}`;
  const valueField = (row, i, [key, label, check], names) => {
    const error = h("span", { class: "field-error", id: `calc-error-${++ids}`, hidden: true });
    const el = h("input", { value: row[key] ?? "", inputmode: "decimal", autocomplete: "off", "aria-describedby": error.id });
    const mark = () => {
      const text = check(el.value);
      if (text) el.setAttribute("aria-invalid", "true"); else el.removeAttribute("aria-invalid");
      error.textContent = text; error.hidden = !text;
    };
    names.push(() => el.setAttribute("aria-label", `${label}, ${rowName(row, i)}`));
    el.addEventListener("input", () => { row[key] = el.value; mark(); preview(); });
    mark();
    return h("td", null, field(label, el), error);
  };
  // Lägg till och ta bort ändrar innehållet utan att något fält skrivs i. Meddela dialogen.
  const changed = () => { rowsBox.dispatchEvent(new Event("input", { bubbles: true })); preview(); };
  const draw = (focus) => {
    const rows = list.map((row, i) => {
      const names = [];
      const label = h("input", { value: row[nameKey] ?? "", "aria-label": `Benämning, ${noun} ${i + 1}` });
      const remove = h("button", { class: "btn ghost danger", type: "button", onclick: () => {
        list.splice(i, 1); draw(Math.min(i, list.length - 1)); changed();
      } }, "Ta bort");
      const tr = h("tr", { class: "calc-row", role: "group" });
      names.push(() => { tr.setAttribute("aria-label", rowName(row, i)); remove.setAttribute("aria-label", `Ta bort ${rowName(row, i)}`); });
      tr.append(h("td", { class: "calc-name" }, field("Benämning", label)),
        ...(people ? CALC_PERSON_FIELDS : CALC_ROW_FIELDS).map((f) => valueField(row, i, f, names)),
        h("td", { class: "calc-remove" }, remove));
      label.addEventListener("input", () => { row[nameKey] = label.value; names.forEach((fn) => fn()); preview(); });
      names.forEach((fn) => fn());
      return tr;
    });
    const add = h("button", { class: "btn", type: "button", onclick: () => {
      list.push(people ? { name: `Person ${list.length + 1}`, monthly: "", days: "", deduction_per_day: "", other_deduction: "" }
        : { label: "Ny rad", amount: "", qty: 1, per_months: 1, share_pct: 100 });
      draw(list.length - 1); changed();
    } }, people ? "+ Person" : "+ Rad");
    let floor = null;
    if (people) {
      const box = h("input", { type: "checkbox", checked: params.floor_zero !== false });
      box.addEventListener("change", () => { params.floor_zero = box.checked; preview(); });
      floor = h("label", { class: "check" }, box, "Aldrig under 0 kr");
    }
    rowsBox.replaceChildren(
      h("p", { class: "muted small" }, people ? "Per person = belopp − (dagar × avdrag per dag + övrigt avdrag)."
        : "Per månad = belopp × antal ÷ period × andel. Ange 12 månader för en årsavgift och 3 för en kvartalsavgift."),
      h("table", { class: "calc-rows", role: "presentation" }, h("tbody", { role: "presentation" }, rows)),
      h("div", { class: "row" }, add, floor));
    if (focus !== undefined) (rows[focus] ? $("input", rows[focus]) : add).focus();
  };
  draw(); preview();
  const btns = [];
  if (c.id) btns.push({ label: "Ta bort", cls: "danger", onClick: async () => {
    if (!(await confirmDialog("Ta bort kalkylen?", `${c.name} tas bort. Belopp som du redan har bokfört ligger kvar i månaderna.`, "Ta bort kalkylen", true))) return false;
    await api("DELETE", `/api/calcs/${c.id}`, undefined, matchRecord(c));
    toast("Kalkylen togs bort"); route();
  } });
  btns.push({ label: "Avbryt" }, { label: "Spara", cls: "primary", onClick: async () => {
    const wrong = invalid();
    if (wrong.length) { wrong[0].focus(); throw new Error("Rätta de markerade fälten. Kalkylen är inte sparad."); }
    await api(c.id ? "PATCH" : "POST", c.id ? `/api/calcs/${c.id}` : "/api/calcs", { type: c.type, name: name.value, params }, c.id ? matchRecord(c) : {quiet:true});
    toast("Kalkylen är sparad"); route();
  } });
  dialog(c.id ? c.name : "Ny kalkyl – " + CALC_TYPES[c.type], h("div", { class: "calc-editor" }, field("Kalkylens namn", name), rowsBox, out), btns);
}

/* Numret kan ha återanvänts före 1.0.6. Visa radens ursprung när det skiljer sig från kalkylens namn. */
function calcOrigin(rows, name) {
  const names = rows.map((r) => /^Från kalkyl: (.+?)\. (?:Underhåll totalt|Per månad) = /.exec(r.note || "")?.[1])
    .filter((n) => n && n !== name);
  return names.length ? ` Bokfört från ${[...new Set(names)].map((n) => `”${n}”`).join(", ")}, ett tidigare namn eller en borttagen kalkyl.` : "";
}

function bookCalc(c) {
  if (c.preview.error) { toast(c.preview.error, true); return; }
  const y = h("input", { type: "number", value: ST.year }), m = select(MONTHS.map((n, i) => [i + 1, cap(n)]), ST.month);
  const kind = select([["bill", "Fast räkning"], ["benefit", "Bidrag (inkomst)"], ["other_income", "Övrig inkomst"], ["autogiro", "Autogiro"]], "bill");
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
      const booked = month.items.filter(i=>i.series_key==="calc-"+c.id);
      const rows = booked.map(({id,label,budget,actual,paid})=>({id,label,budget,actual,paid})).sort((a,b)=>a.id-b.id);
      if(rows.length) {
        const existing=rows.map(r=>r.label+" ("+fmt(r.actual??r.budget)+")").join(", ");
        const confirmed=await confirmDialog("Kalkylen finns redan",
          period([data.year,data.month])+" innehåller redan "+existing+
          "."+calcOrigin(booked, c.name)+" Vill du lägga till ytterligare "+fmt(data.expected_total)+"?", "Lägg till en gång till");
        if(!confirmed) return false;
        data.confirmed_rows=rows;
      }
      await api("POST",path,data,matchRecord(c));
      toast("Bokförd"); gotoMonth(data.year, data.month);
    } }]);
}

/* ---------- import / export ---------- */
const FLAG_TITLE = {
  income_kind: "Kontrollera inkomsttyp",
  loan_link: "Välj lån för skuldraderna", account_link: "Välj konto", replace_links: "Kopplingar och datum som kan försvinna vid Ersätt",
  pay_day: "Kontrollera utbetalningsdag", reserve_sum: "Kontrollera reservbelopp", loan_split:"Lånebetalningens fördelning",
  review: "Granska H14:H15 (skatt/reserv)", outside_sum: "Belopp utanför summor", year_single_month: "Årsformler som bara refererar en månad",
  formula_no_cache: "Formler utan sparat resultat", empty_value: "Tomma värden", autogiro_savings: "Sparande i autogiro", moved_row: "Flyttade rader",
  layout: "Osäker radplacering – måste väljas", extra_row: "Belopp utan säker summa – måste väljas", merge_conflict: "Sammanfoga: osäkra poster – måste väljas",
  empty_month: "Tomma månadsblad", label_check: "Oväntad etikett", method_check: "Betalsätt att kontrollera",
  debit_date: "Ogiltiga dragningsdatum – måste väljas",
  year_mismatch: "Kontrollera året – måste väljas", unknown_value: "Okända belopp – måste väljas", merge_field: "Bruttolön och levnadsbudget vid Sammanfoga",
  replace_loss: "Uppgifter som ändras eller försvinner vid Ersätt", merged_row: "Samlingsrader som inte stämmer – måste väljas",
  merged_old: "Samlingsrader utan delposter", recurring_mixed: "Återkommande eller engångspost – måste väljas",
  text_amount: "Text i beloppsceller", no_label: "Belopp utan etikett", debt_incomplete: "Ofullständiga skuldrader",
};
function fileField(label, input) {
  const name = h("span",{class:"file-name", "aria-live":"polite"}, "Ingen fil vald");
  input.addEventListener("change", () => { name.textContent = input.files[0]?.name || "Ingen fil vald"; });
  if (!input.hasAttribute("aria-label")) input.setAttribute("aria-label",label);
  return field(label,h("span",{class:"file-picker"},
    h("span",{class:"btn","aria-hidden":"true"},"Välj fil"), name, input),{cls:"file-field"});
}

const IMP = { preview: null, decisions: {}, strategies: {}, planned: {}, serial: 0 };

/* Webbläsaren vägrar läsa en fil som har sparats om eller flyttats efter valet. */
async function readChosenFile(input) {
  try { return await readFile(input.files[0]); }
  catch { toast("Filen kunde inte läsas. Den kan ha ändrats eller flyttats. Välj filen igen.", true); return null; }
}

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
    const buf = await readChosenFile(file);
    if (!buf || current!==serial || stale(tok)) return;
    const p = await api("POST", "/api/import/preview?"+q, undefined, { raw: buf });
    if (current!==serial || stale(tok)) return;
    IMP.preview = p; IMP.decisions = {}; IMP.strategies = {};
    for (const f of p.flags) if (f.options.length) IMP.decisions[f.id] = f.default;
    for (const em of p.existing_months) IMP.strategies[em.month] = "skip";
    IMP.planned = Object.fromEntries(p.months.map((m) => [m.month, m.proposal.planned]));
    renderImportPreview(result);
  };
  $("#main").replaceChildren(
    h("h1", null, "Import och export"),
    h("section", { id: "imp-form", class: "card" }, h("h2", null, "Importera från Excel"),
      h("p", { class: "muted small" }, "Välj fil och år och granska sedan. Inget sparas förrän du väljer Importera, och importen går att ångra. Originalfilen ändras aldrig."),
      h("div", { class: "row" }, fileField("Välj Excel-fil (.xlsx)", file), field("År för månadsbladen 1–12", year), h("button", { class: "btn primary", onclick: doPreview }, "Förhandsgranska")),
      mapping.panel),
    result,
    h("div", { class: "cards2" },
      h("section", { id: "export-card", class: "card" }, h("h2", null, "Exportera till Excel"),
        h("p", { class: "muted small" }, "En arbetsbok med årets belopp och formler, för att läsa eller räkna vidare. Dragningsdatum för autogiro följer med i det nya formatet. Interna överföringar, avstämningar, betalmarkeringar, historik och inställningar följer inte med. Filen kan därför inte återställa KronSynq. Bladet ÄNDRA!! i filen listar blad som saknas, formler som har ersatts med värden och rader som har slagits ihop."),
        h("div", { class: "row" }, field("År", exYear), h("button", { class: "btn", onclick: async () => { const b = await api("GET", `/api/export/${exYear.value}.xlsx`); download(b, `kronsynq-${exYear.value}.xlsx`); } }, "Ladda ned XLSX"))),
      h("section", { id: "backup-card", class: "card" }, h("h2", null, "Säkerhetskopia av allt"),
        h("p", { class: "muted small" }, "Hela databasen med alla år, betalmarkeringar, historik och inställningar. Det är den här kopian som behövs för att återställa KronSynq."),
        h("a", { class: "btn", href: "#/installningar/kopior" }, "Gå till säkerhetskopior"))),
    h("section", { class: "card" }, h("h2", null, "Importhistorik"),
      hist.imports.length ? h("div", { class: "tablewrap" }, h("table", null,
        h("thead", null, h("tr", null, h("th", null, "#"), h("th", null, "Fil"), h("th", null, "År"), h("th", null, "Tid"), h("th", null, "Resultat"), h("th", null, "Sparade blad"), h("th"))),
        h("tbody", null, hist.imports.map((b) => h("tr", { class: b.undone ? "paid" : null },
          h("td", null, b.id), h("td", null, b.filename, h("div", { class: "muted small" }, b.file_sha256.slice(0, 12) + "…")), h("td", null, b.year, b.summary.file_year ? h("div", { class: "muted small" }, `filen gällde ${b.summary.file_year}`) : null), h("td", null, b.created),
          h("td", { class: "small" }, b.undone ? "ångrad" : `${b.summary.items || 0} poster, ${b.summary.months_created || 0} nya månader${(b.summary.months_skipped || []).length ? `, ${b.summary.months_skipped.length} överhoppade` : ""}${(b.summary.months_empty || []).length ? `, ${b.summary.months_empty.length} tomma blad` : ""}`,
            (b.summary.skipped_items || []).length ? h("button", { class: "btn ghost small", onclick: () => skippedDialog(b.summary) }, `${b.summary.skipped_items.length} rader lades inte till`) : null,
            undoReport(b) ? h("button", { class: "btn ghost small", onclick: () => undoDialog(b) }, "Visa vad som behölls") : null),
          h("td", null, b.sheets.map((sn) => h("button", { class: "btn ghost small", onclick: () => sheetDialog(b.id, sn, b.year) }, sn))),
          h("td", { class: "r" }, b.undone ? null : h("button", { class: "btn", onclick: async () => {
            if (!(await confirmDialog("Ångra import", "Importerade poster som du inte har ändrat tas bort. Ändrade lån och egna poster behålls och visas efteråt. Bruttolön och levnadsbudget från filen tas bort. Om något inte går att återställa säkert avbryts ångringen.", "Ångra import", true))) return;
            const after = await api("POST", `/api/imports/${b.id}/undo`, {});
            toast("Importen ångrades"); await route();
            const done = after.imports.find((x) => x.id === b.id);
            if (done && undoReport(done)) undoDialog(done);
          } }, "Ångra"))))))) : h("p", { class: "muted" }, "Inga importer ännu.")));
};

/* Vad som händer med en månad i filen: new, skip, merge eller replace. En tom månad i appen fylls som en ny. */
function importStrategy(month) {
  const existing = IMP.preview.existing_months.find((m) => m.month === month);
  return existing && !existing.blank ? IMP.strategies[month] : "new";
}

/* Summerar serverns räkning per månad. total är exakt det antal poster som importen skriver. */
function importPlan() {
  const out = { rows: 0, removed: 0, allocations: 0, outside: 0, skipped: 0, known: 0, total: 0, open: new Set() };
  for (const m of IMP.preview.months) {
    const n = IMP.planned[m.month], how = importStrategy(m.month);
    for (const key of ["rows", "removed", "allocations", "outside"]) out[key] += n[key];
    if (how === "skip") { out.skipped += n.total; continue; }
    const added = how === "merge" ? n.merge : n.total;
    out.known += n.total - added;
    out.total += added;
    for (const id of how === "merge" ? n.open_merge : n.open) out.open.add(id);
  }
  for (const f of IMP.preview.flags) {
    if (IMP.decisions[f.id] !== "stop") continue;
    if (f.type === "year_mismatch") out.open.add(f.id);
    if (["replace_links", "replace_loss"].includes(f.type) && importStrategy(f.data.month) === "replace" && replaceNeedsAnswer(f)) out.open.add(f.id);
  }
  return out;
}

/* Dina andra val kan ha gjort att inget längre försvinner. */
const replaceNeedsAnswer = (f) => f.type === "replace_links" || !!IMP.planned[f.data.month]?.replace?.losses;

const importPosts = (n) => `${n} ${n === 1 ? "post" : "poster"}`;

/* Frågor som gäller med valda strategier, grupperade per typ. Frågor utan val är upplysningar. */
function importQuestions() {
  const groups = new Map();
  for (const f of IMP.preview.flags) {
    if (!f.options.length) continue;
    if (["merge_conflict", "merge_field"].includes(f.type) && importStrategy(f.data.month) !== "merge") continue;
    if (["replace_links", "replace_loss"].includes(f.type) && (importStrategy(f.data.month) !== "replace" || !replaceNeedsAnswer(f))) continue;
    if (!groups.has(f.type)) groups.set(f.type, []);
    groups.get(f.type).push(f);
  }
  const must = (fl) => fl.some((f) => f.default === "stop");
  return [...groups].sort((a, b) => must(b[1]) - must(a[1]));
}

function showImportGroup(type) {
  const card = $(`#imp-questions [data-type="${type}"]`);
  if (!card) return;
  card.open = true;
  const open = importPlan().open;
  const target = $$("select[data-flag]", card).find((el) => open.has(el.dataset.flag)) || $("select[data-flag]", card);
  card.scrollIntoView({ block: "start" });
  target.focus({ preventScroll: true });
}

function drawImportOverview() {
  const box = $("#imp-overview-body"), p = IMP.preview;
  if (!box || !p) return;
  const plan = importPlan(), left = plan.open.size;
  const groups = importQuestions();
  const line = (label, n, sign = "+") => n ? h("tr", null, h("td", null, label), h("td", { class: "r" }, (sign === "-" ? MINUS : sign) + n)) : null;
  const opened = $(".imp-count", box)?.open;
  box.replaceChildren(
    h("p", { id: "imp-expected", class: "imp-expected" }, h("strong", null, importPosts(plan.total)), " läggs till"),
    h("p", { id: "imp-left", class: left ? "imp-left open" : "imp-left" }, left
      ? `${left} beslut återstår innan importen kan genomföras.` : groups.length ? "Inga beslut återstår. Du kan ändra förvalen innan du importerar."
        : "Inga beslut återstår. Filen gav inga frågor."),
    groups.length ? h("ul", { class: "imp-decisions" }, groups.map(([type, fl]) => {
      const open = fl.filter((f) => plan.open.has(f.id)).length;
      const changed = fl.filter((f) => IMP.decisions[f.id] !== f.default).length;
      return h("li", { dataset: { decision: type } },
        h("button", { class: "amount-link", type: "button", onclick: () => showImportGroup(type) }, `${FLAG_TITLE[type] || type} (${fl.length})`),
        h("span", { class: "badge " + (open ? "bad" : changed ? "good" : "") }, open ? `${open} att välja` : fl.some((f) => f.default === "stop" && IMP.decisions[f.id] === "stop") ? "Behövs inte" : changed ? "Valt" : "Förval"));
    })) : "",  // replaceChildren skriver ut null som text
    h("details", { class: "imp-count", open: opened }, h("summary", null, "Så räknas antalet"),
      h("table", { class: "small" }, h("tbody", null,
        line("Rader på månadsbladen", plan.rows, ""),
        line("Avsättningar till Transport och Fordonsskatt & linser", plan.allocations),
        line("Belopp utanför summorna som du tar med", plan.outside),
        line("Rader som inte ska importeras", plan.removed, "-"),
        line("Poster i månader som hoppas över", plan.skipped, "-"),
        line("Rader som redan finns eller väntar på val vid sammanfogning", plan.known, "-")),
      h("tfoot", null, h("tr", null, h("td", null, "Läggs till"), h("td", { class: "r" }, plan.total)))),
      h("p", { class: "muted small" }, "Transport och skattereserv har egna celler på varje månadsblad och blir två avsättningar per månad. Skuldsaldon sparas på lånen och räknas inte som poster.")));
  const foot = $("#imp-foot");
  if (foot) foot.textContent = importPosts(plan.total) + " läggs till" + (left ? ` · ${left} beslut återstår` : "");
}

function importQuestion(f) {
  const sel = select(f.options.map((o) => [o.value, o.label]), IMP.decisions[f.id], { "aria-label": f.text, dataset: { flag: f.id } });
  sel.addEventListener("change", () => { IMP.decisions[f.id] = sel.value; refreshCompare(); });
  return h("tr", null, h("td", { class: "small" }, f.text), h("td", null, sel));
}

function drawImportQuestions() {
  const box = $("#imp-questions");
  if (!box || !IMP.preview) return;
  const before = new Map($$("details[data-type]", box).map((el) => [el.dataset.type, el.open]));
  const cards = importQuestions().map(([type, fl]) => {
    // Koppling till lån och konton samt frågor med egna belopp väljs rad för rad.
    const single = ["loan_link", "account_link", "replace_links", "replace_loss", "pay_day", "income_kind", "reserve_sum", "year_mismatch", "unknown_value", "merge_field", "merged_row", "recurring_mixed", "debit_date"].includes(type);
    const bulk = !single && fl.length > 1 ? select([["", "Sätt alla till…"], ...fl[0].options.filter((o) => o.value !== "stop").map((o) => [o.value, o.label])], "", { "aria-label": `Sätt alla: ${FLAG_TITLE[type] || type}` }) : null;
    const rows = fl.map(importQuestion);
    if (bulk) bulk.addEventListener("change", () => {
      if (!bulk.value) return;
      fl.forEach((f, i) => {
        if (!f.options.some((o) => o.value === bulk.value)) return;
        IMP.decisions[f.id] = $("select", rows[i]).value = bulk.value;
      });
      bulk.value = "";
      refreshCompare();
    });
    // Frågor som stoppar importen och rader som ändrar vad som räknas visas direkt.
    const open = before.get(type) ?? (fl.some((f) => f.default === "stop") || ["review", "outside_sum"].includes(type));
    return h("details", { class: "card", open, dataset: { type } },
      h("summary", null, h("strong", null, `${FLAG_TITLE[type] || type} (${fl.length})`)),
      bulk ? h("div", { class: "row" }, bulk) : null,
      h("table", { class: "flagtable" }, h("tbody", null, rows)));
  });
  box.replaceChildren(...(cards.length ? [h("h2", null, "Beslut och förval"), ...cards] : []));
}

function importNotes(p) {
  const groups = {};
  for (const f of p.flags) if (!f.options.length) (groups[f.type] ||= []).push(f);
  const types = Object.keys(groups);
  if (!types.length) return null;
  // Rader som inte kunde läsas ska synas utan att användaren letar.
  const lost = types.some((t) => ["text_amount", "method_check", "label_check", "moved_row", "debt_incomplete", "loan_split", "pay_day", "merged_old"].includes(t));
  return h("details", { class: "card", id: "imp-notes", open: lost }, h("summary", null, h("strong", null, `Upplysningar om filen (${types.reduce((n, t) => n + groups[t].length, 0)})`)),
    types.map((t) => h("div", null, h("h3", null, FLAG_TITLE[t] || t), h("ul", { class: "small" }, groups[t].map((f) => h("li", null, f.text))))));
}

/* Exakt vad Ersätt gör med månaden. Serverns jämförelse räknas om efter varje val. */
function replaceDetails(month) {
  const d = IMP.planned[month]?.replace;
  if (!d) return null;
  const rows = (items, what) => items.map((r) => h("tr", null, h("td", null, what), h("td", { class: "file-name" }, h("strong", null, r.label), h("div", { class: "muted small" }, KINDS[r.kind] || r.kind),
    r.details.map((t) => h("div", null, t))), h("td", { class: "r" }, amtSpan(r.amount))));
  return h("details", { open: true, dataset: { replace: month } }, h("summary", null, `Ersätt ${monthName(month)}: ${d.removed.length} försvinner, ${d.changed.length} ändras, ${d.added.length} läggs till`),
    d.month.map((t) => h("p", { class: "small" }, t + ".")),
    d.losses ? null : h("p", { class: "muted small" }, "Inga befintliga uppgifter ändras eller försvinner."),
    h("div", { class: "tablewrap" }, h("table", { class: "small" }, h("tbody", null,
      rows(d.removed, "Försvinner"), rows(d.changed, "Ändras"), rows(d.added, "Läggs till")))));
}

function importExisting(p) {
  const held = p.existing_months.filter((m) => !m.blank), blank = p.existing_months.filter((m) => m.blank);
  if (!p.existing_months.length) return null;
  const plans = h("div");
  const drawPlans = () => {
    const closed = new Set($$("details[data-replace]:not([open])", plans).map((el) => el.dataset.replace));
    plans.replaceChildren(...held.filter((x) => IMP.strategies[x.month] === "replace").map((x) => replaceDetails(x.month)).filter(Boolean), ...p.merge_plan.filter((x) => IMP.strategies[x.month] === "merge").map((x) => {
      const n = (st) => x.rows.filter((r) => r.status === st).length;
      return h("details", null, h("summary", null, `Sammanfoga ${monthName(x.month)}: ${n("new")} nya, ${n("same")} finns redan, ${n("conflict")} att välja`),
        h("div", { class: "tablewrap" }, h("table", { class: "small" }, h("tbody", null, x.rows.map((r) => h("tr", null, h("td", { class: "muted" }, r.ref), h("td", null, r.label), h("td", { class: "r" }, amtSpan(r.amount)),
          h("td", null, r.status === "new" ? "läggs till" : r.reason)))))));
    }));
    for (const el of $$("details[data-replace]", plans)) if (closed.has(el.dataset.replace)) el.open = false;
  };
  IMP.drawPlans = drawPlans;
  const update = () => { drawPlans(); drawImportQuestions(); drawImportOverview(); };
  const choices = [["skip", "Hoppa över"], ["merge", "Sammanfoga"], ["replace", "Ersätt"]];
  const fields = held.map((em) => {
    const sel = select(choices, IMP.strategies[em.month]);
    sel.addEventListener("change", () => { IMP.strategies[em.month] = sel.value; update(); });
    return [em, sel];
  });
  const all = held.length > 1 ? select([["", "Välj för alla…"], ...choices], "", { "aria-label": "Samma val för alla befintliga månader" }) : null;
  if (all) all.addEventListener("change", () => {
    if (!all.value) return;
    for (const [em, sel] of fields) IMP.strategies[em.month] = sel.value = all.value;
    all.value = ""; update();
  });
  return h("section", { class: "card", id: "imp-existing" }, h("h2", null, `Månader som redan finns för ${p.year}`),
    held.length ? [h("ul", { class: "muted small" },
      h("li", null, h("strong", null, "Hoppa över"), " lämnar månaden som den är."),
      h("li", null, h("strong", null, "Sammanfoga"), " lägger bara till rader som saknas. Skiljer sig bruttolön eller levnadsbudget får du välja vilken som gäller."),
      h("li", null, h("strong", null, "Ersätt"), " tar bort månadens poster och läser in filens. Ändringarna visas här innan du importerar. En säkerhetskopia sparas och kontrolleras först. Ångra import återställer posterna om inget har ändrats efteråt.")),
      all ? h("div", { class: "row" }, all) : null,
      h("div", { class: "grid2" }, fields.map(([em, sel]) => field(`${cap(monthName(em.month))} (${em.items} poster${em.done ? ", Klar" : ""})`, sel))), plans] : null,
    blank.length ? h("p", { class: "muted small" }, `Tomma i KronSynq och fylls från filen: ${blank.map((m) => monthName(m.month)).join(", ")}.`) : null);
}

function renderImportPreview(box) {
  const p = IMP.preview;
  const months = p.months.filter((m) => !m.empty), empty = p.months.filter((m) => m.empty);
  IMP.drawPlans = null;
  box.replaceChildren(
    h("section", { class: "card", id: "imp-overview" }, h("h2", null, `Förhandsgranskning: ${p.filename}`),
      p.duplicate_file ? h("div", { class: "warn" }, h("strong", null, "Dubblett: "), `Samma fil importerades redan (#${p.duplicate_of.id}, ${p.duplicate_of.created}). Ångra den tidigare importen eller fortsätt med Importera ändå.`) : null,
      p.file_year ? h("p", { class: "muted small", id: "imp-year" }, `Filens år ${p.file_year}. Läses in i ${p.year}.`) : null,
      p.warnings.map((w) => h("div", { class: "warn" }, w)),
      h("div", { id: "imp-overview-body" }),
      empty.map((m) => h("p", { class: "muted small" }, `Blad ${m.sheet}: inga angivna belopp.`))),
    ...[importExisting(p)].filter(Boolean),
    h("div", { id: "imp-questions" }),
    h("details", { class: "card", open: true }, h("summary", null, h("h2", null, "Äldre kalkyl och förslag sida vid sida")), h("div", { id: "imp-compare" })),
    ...[importNotes(p)].filter(Boolean),
    h("details", { class: "card", id: "imp-months" }, h("summary", null, h("h2", null, `Poster per månad (${months.length} månader)`)), months.map((m) => h("details", null,
      h("summary", null, `Blad ${m.sheet}: ${m.items.length} rader` + [["brutto", "gross"], ["levnad", "living"], ["transport", "transport"], ["skattereserv", "tax"]].map(([t, k]) => `, ${t} ${m.unknown[k] ? "okänt" : fmt(m.fields[k])}`).join("")),
      h("div", { class: "tablewrap" }, h("table", { class: "small" }, h("tbody", null, m.items.map((i) => h("tr", null, h("td", { class: "muted" }, i.ref), h("td", null, i.label), h("td", null, KINDS[i.kind] || i.kind), h("td", null, i.marker), h("td", { class: "r" }, amtSpan(i.amount)))),
        Object.entries(m.field_links).map(([key, x]) => h("tr", null, h("td", { class: "muted" }, x.ref), h("td", null, key === "transport" ? "Transport" : "Fordonsskatt & linser"), h("td", null, KINDS.reserve_alloc), h("td"), h("td", { class: "r" }, amtSpan(x.amount)))),
        m.debts.map((x) => h("tr", null, h("td", { class: "muted" }, x.ref), h("td", null, x.label), h("td", null, "Skuldsaldo"), h("td"), h("td", { class: "r" }, amtSpan(x.balance)))))))))),
    // Många celler utan plats tyder på fel kolumnval och visas direkt.
    h("details", { class: "card", id: "imp-unmapped", open: p.unmapped.length > 100 }, h("summary", null, h("h2", null, `Celler som inte importeras (${p.unmapped.length})`)),
      excelUnmapped(p.unmapped),
      h("p", { class: "muted small" }, `Blad som sparas som underlag utan att bli poster: ${p.supplementary.map((x) => x.name).join(", ") || "inga"}.`),
      h("p", { class: "muted small file-name" }, `Filens kontrollsumma (SHA-256): ${p.sha256}`)),
    h("div", { class: "toolbar imp-actions" },
      h("span", { id: "imp-foot", class: "muted", role: "status" }),
      h("button", { class: "btn", onclick: () => { IMP.preview = null; box.replaceChildren(); } }, "Avbryt"),
      h("button", { class: "btn primary", onclick: commitImport }, p.duplicate_file ? "Importera ändå (dubblett)" : "Importera")));
  drawImportQuestions();
  drawImportOverview();
  refreshCompare();
}

async function refreshCompare() {
  const p = IMP.preview;
  if (!p || !$("#imp-compare")) return;
  const mine = ++IMP.serial;
  const submit = $("#imp-result .imp-actions .primary");
  if (submit) submit.disabled = true;
  let r;
  try { r = await api("POST", "/api/import/compare", { token: p.token, decisions: IMP.decisions }); }
  catch { return; } // api visar felet
  const box = $("#imp-compare");
  if (mine !== IMP.serial || IMP.preview !== p || !box) return;
  let redraw = false;
  for (const m of r.months) {
    const next = m.proposal.planned, prev = IMP.planned[m.month];
    if (JSON.stringify(prev?.replace) !== JSON.stringify(next.replace)) {
      // Ett tidigare godkännande gäller bara den granskade listan.
      for (const f of p.flags) {
        if (["replace_links", "replace_loss"].includes(f.type) && f.data.month === m.month) {
          IMP.decisions[f.id] = f.default;
          redraw = true;
        }
      }
    }
    IMP.planned[m.month] = next;
  }
  if (redraw) drawImportQuestions();
  if (submit) submit.disabled = false;
  IMP.drawPlans?.();
  drawImportOverview();
  const empty = new Set(p.months.filter((m) => m.empty).map((m) => m.month));
  box.replaceChildren(h("div", { class: "tablewrap" }, h("table", { class: "side-by-side small" },
    h("thead", null, h("tr", null, h("th", null, "Blad"), h("th", null, "Cell"), h("th", null, "Kontrollvärde"), h("th", { class: "r" }, "Äldre kalkyl"), h("th", { class: "r" }, "Förslag"), h("th", { class: "r" }, "Skillnad"), h("th", null, "Kommentar"))),
    h("tbody", null, r.months.filter((m) => !empty.has(m.month)).flatMap((m) => m.comparison.filter((c) => c.diff || c.metric === "disposable" || c.error || (c.metric && c.proposal === null)).map((c) => h("tr", null,
      h("td", null, m.month), h("td", null, c.ref, c.computed ? h("span", { class: "badge", title: "Formel utan sparat resultat – säkert beräknad" }, "beräknad") : null), h("td", null, c.label),
      h("td", { class: "r" }, c.legacy === null ? "—" : amtSpan(c.legacy)), h("td", { class: "r" }, c.proposal === null ? "—" : amtSpan(c.proposal)),
      h("td", { class: "r diff" }, c.diff ? amtSpan(c.diff, { plus: true }) : "0"), h("td", { class: "small muted" }, c.error || c.note))))))),
  h("p", { class: "muted small" }, "Visar disponibelt för varje månad och alla avvikelser. C26 och C27 är delsummor och läses aldrig som utgifter."));
}

async function commitImport(event) {
  const p = IMP.preview, box = $("#imp-result");
  if (!p || !box || box.inert) return;
  const form = $("#imp-form");
  const button = event.currentTarget, label = button.textContent;
  let failed = false;
  button.textContent = "Importerar…";
  form.inert = box.inert = true;
  try {
    const r = await api("POST", "/api/import/commit", { token: p.token, decisions: IMP.decisions, strategies: IMP.strategies, allow_duplicate: p.duplicate_file }, { quiet: true });
    if (!box.isConnected) return;
    IMP.preview = null;
    ST.year = p.year;
    await route();
    toast(`Import klar med ${importPosts(r.summary.items)}`);
    if ((r.summary.skipped_items || []).length) skippedDialog(r.summary);
  } catch (e) { failed = true; toast(e.message, true); }
  finally {
    button.textContent = label;
    form.inert = box.inert = false;
  }
  if (!failed || IMP.preview !== p || !box.isConnected) return;
  const open = importPlan().open, first = importQuestions().find(([, fl]) => fl.some((f) => open.has(f.id)));
  if (first) showImportGroup(first[0]);
}

function skippedDialog(summary) {
  dialog("Rader som inte lades till", h("div", null, h("p", { class: "muted small" }, "Appens version behölls för dessa rader."),
    h("div", { class: "tablewrap" }, h("table", { class: "small" }, h("tbody", null, summary.skipped_items.map((x) => h("tr", null,
      h("td", null, cap(monthName(x.month))), h("td", { class: "muted" }, x.ref), h("td", null, x.label), h("td", { class: "r" }, amtSpan(x.amount)), h("td", null, x.reason))))))),
  [{ label: "Stäng", cls: "primary" }], { noFocus: true });
}

/* Vad en ångrad import lämnade kvar och återställde. Äldre ångringar saknar uppgiften. */
function undoReport(b) {
  const u = b.undone && b.summary.undo;
  return u && (u.kept.length || u.cleared.length || u.status.length || u.debts?.length) ? u : null;
}

function undoDialog(b) {
  const u = undoReport(b), labels = { new: "Ej påbörjad", started: "Påbörjad", done: "Klar" };
  dialog("Efter ångrad import", h("div", null,
    u.debts?.length ? [h("h3", null, "Lån som behölls"),
      u.debts.map(d=>h("p", null, h("strong", null, d.name), " · ", d.reason))] : null,
    u.kept.length ? [h("p", null, "Dessa poster finns kvar:"), h("div", { class: "tablewrap" }, h("table", { class: "small" }, h("tbody", null, u.kept.map((x) => h("tr", null,
      h("td", null, cap(monthName(x.month))), h("td", null, x.label), h("td", { class: "r" }, amtSpan(x.amount)), h("td", null, x.own ? "Egen post" : "Ändrad efter importen"))))))] : null,
    u.cleared.map((x) => h("p", null, `${cap(monthName(x.month))}: bruttolön ${fmt(x.gross)} och levnadsbudget ${fmt(x.living)} kom från filen och togs bort.`)),
    u.status.map((x) => h("p", null, `${cap(monthName(x.month))}: din status ${labels[x.status] || x.status} behölls. Kontrollera att den fortfarande stämmer.`))),
  [{ label: "Stäng", cls: "primary" }], { noFocus: true });
}

async function sheetDialog(batch, name, year) {
  const d = await api("GET", `/api/imports/${batch}/sheets/${encodeURIComponent(name)}`);
  excelSheet(d, name, year);
}

/* Servern räknar om cellen till ören. Äldre importer saknar uppgiften och tolkas som inskriven text, aldrig med flyttal. */
function cellOre(cell) {
  if (Number.isSafeInteger(cell.ore)) return cell.ore;
  try { return parseKr(String(cell.v).replace(".", ",")); } catch { return null; }
}

async function manualMap(cell, sheet, year) {
  const y = h("input", { type: "number", min: 1900, max: 2200, value: year || ST.year }), m = select(MONTHS.map((n, i) => [i + 1, cap(n)]), ST.month);
  const kind = select(Object.entries(KINDS), "bill"), label = h("input", { value: `${sheet}!${cell.ref}` }), amt = amountInput(cellOre(cell));
  const links = h("div", { class: "map-links" });
  let data = null, account = null, debt = null, cls = null, amort = null, interest = null, serial = 0;

  async function load() {
    const mine = ++serial, wanted = Number(y.value);
    data = null;
    if (!Number.isInteger(wanted) || wanted < 1900 || wanted > 2200) return draw();
    try {
      const got = await api("GET", `/api/accounts?year=${wanted}`, undefined, { quiet: true });
      if (mine === serial) data = got;
    } catch { /* draw visar att uppgiften saknas */ }
    if (mine === serial) draw();
  }

  /* Visar bara de val som posttypen behöver. Inget konto eller lån väljs åt användaren. */
  function draw() {
    const before = { account: account?.value, debt: debt?.value };
    account = debt = cls = amort = interest = null;
    const k = kind.value, reserve = ["reserve_alloc", "reserve_payment"].includes(k), saving = k === "savings_transfer";
    if (!reserve && !saving && k !== "debt_payment") return links.replaceChildren();
    if (!data) return links.replaceChildren(h("p", { class: "muted small", role: "status" }, "Konton och lån kunde inte läsas ännu. Kontrollera året."));
    const keep = (el, value) => { if (Array.from(el.options).some((o) => o.value === value)) el.value = value; return el; };
    if (k === "debt_payment") {
      const debts = data.debts.filter((d) => !d.archived);
      debt = keep(select([["", "Välj lån…"], ...debts.map((d) => [d.id, d.name])], ""), before.debt);
      amort = amountInput(null); interest = amountInput(null);
      return links.replaceChildren(debts.length ? "" : h("p", { class: "warn" }, "Det finns inget aktivt lån. Lägg först till lånet under Skulder & sparande."),
        h("div", { class: "grid2" }, field("Lån", debt), field("Amortering (valfritt)", amort), field("Ränta (valfritt)", interest)));
    }
    const list = data.accounts.filter((a) => !a.archived && (reserve ? a.kind === "reserve" : a.kind !== "reserve"));
    const name = (a) => a.name + (list.filter((x) => x.name === a.name).length > 1 ? ` (nr ${a.id})` : "") + (saving ? ` · ${ACC_KIND[a.purpose === "isk" ? "isk" : a.kind]}` : "");
    account = keep(select([["", reserve ? "Välj reserv…" : "Välj konto…"], ...list.map((a) => [a.id, name(a)]), ...(saving ? [["none", "Utan konto"]] : [])], ""), before.account);
    const extra = h("div");
    const drawClass = () => {
      const tax = k === "reserve_payment" && list.find((a) => String(a.id) === account.value)?.purpose === "tax";
      cls = tax ? select([["", "Välj…"], ["tax", "Fordonsskatt"], ["lenses", "Linser"]], "") : null;
      extra.replaceChildren(cls ? field("Betalningen gäller", cls) : "");
    };
    account.addEventListener("change", drawClass);
    links.replaceChildren(list.length ? "" : h("p", { class: "warn" }, reserve ? "Det finns ingen aktiv reserv. Skapa den först under Skulder & sparande." : "Det finns inget aktivt sparkonto."),
      h("div", { class: "grid2" }, field(reserve ? "Reserv" : "Konto", account), extra));
    drawClass();
  }

  function need(el, text) {
    if (el && !el.value) { el.focus(); throw new Error(text); }
  }

  kind.addEventListener("change", draw);
  y.addEventListener("change", load);
  dialog("Mappa cell manuellt", h("div", null, h("div", { class: "grid2" }, field("År", y), field("Månad", m), field("Typ", kind), field("Benämning", label), field("Belopp", amt)), links), [
    { label: "Avbryt" },
    { label: "Skapa post", cls: "primary", onClick: async () => {
      const k = kind.value, body = { year: Number(y.value), month: Number(m.value), kind: k, label: label.value, budget: readAmount(amt, { allowEmpty: false }), recurring: false, note: `Manuellt mappad från ${sheet}!${cell.ref}` };
      if (["reserve_alloc", "reserve_payment", "savings_transfer", "debt_payment"].includes(k) && !account && !debt) throw new Error("Konton och lån har inte lästs in. Kontrollera året och försök igen.");
      need(account, k === "savings_transfer" ? "Välj konto eller Utan konto." : "Välj vilken reserv beloppet gäller.");
      need(debt, "Välj vilket lån betalningen gäller.");
      need(cls, "Välj om betalningen gäller fordonsskatt eller linser.");
      if (account && account.value !== "none") body.account_id = Number(account.value);
      if (cls) body.payment_class = cls.value;
      if (debt) {
        body.debt_id = Number(debt.value);
        const parts = [readAmount(amort), readAmount(interest)];
        if (parts.some((v) => v !== null)) {
          if ((parts[0] || 0) + (parts[1] || 0) !== body.budget) { amort.focus(); throw new Error("Amortering och ränta ska tillsammans bli beloppet. Lämna båda tomma om fördelningen är okänd."); }
          body.amort = parts[0] || 0; body.interest = parts[1] || 0;
        }
      }
      await api("POST", "/api/items", body, { quiet: true });
      toast("Post skapad");
    } }]);
  load();
}

/* ---------- inställningar ---------- */
function deleteBackupDialog(copy,count) {
  const pw=h("input",{type:"password",autocomplete:"current-password",required:true});
  dialog("Ta bort säkerhetskopia?",h("div",null,
    h("strong",{class:"backup-name"},copy.path," · ",copy.name),
    h("p",null,"Kopian tas bort permanent från servern. Dina aktuella uppgifter finns kvar."),
    count===1 ? h("p",{class:"warn"},"Det här är den sista kopian på servern. Ladda gärna ned den först.") : null,
    field("Bekräfta med lösenord",pw)),[
    {label:"Avbryt"},
    {label:"Ta bort permanent",cls:"danger",onClick:async()=>{
      if(!pw.value){pw.reportValidity();return false;}
      await api("DELETE","/api/backups/"+copy.name+"?source="+copy.source,{password:pw.value,revision:copy.revision},{quiet:true});
      toast("Säkerhetskopian togs bort.");
      if(location.hash.startsWith("#/installningar")) route();
    }}]);
}

// Knappen i sidhuvudet byter tema när som helst. Håll listan under Inställningar i takt.
window.addEventListener("themechange", () => {
  const theme = $("#set-theme"), effects = $("#set-effects");
  if (theme) theme.value = currentTheme();
  if (effects) effects.disabled = !THEMES[currentTheme()].effects;
});
function themeSelect() {
  const all = Object.entries(THEMES), groups = [...new Set(all.map(([, t]) => t.group))];
  const el = h("select", { id: "set-theme" }, groups.map((label) =>
    h("optgroup", { label }, all.filter(([, t]) => t.group === label).map(([key, t]) => h("option", { value: key }, t.label)))));
  el.value = currentTheme();
  return el;
}

VIEWS.installningar = async (args, tok) => {
  const [st, np] = await Promise.all([api("GET", "/api/settings"), api("GET", "/api/notify/preview")]);
  if (stale(tok)) return;
  const s0 = st.settings;
  const chk = (k) => h("input", { type: "checkbox", checked: s0[k] === "1" });

  /* Vardagliga val sparas direkt med samma kvittens. write ger false om webbläsaren bara minns valet tillfälligt. */
  const saved = h("p", { id: "set-status", class: "small set-status", role: "status" }, "Ändringar här sparas direkt.");
  let queue = Promise.resolve();
  const direct = (el, label, write) => {
    const read = () => el.type === "checkbox" ? el.checked : el.value;
    const put = (v) => { if (el.type === "checkbox") el.checked = v; else el.value = v; };
    let last = read();
    const status = (text, bad = false) => { saved.textContent = text; saved.classList.toggle("neg", bad); saved.classList.toggle("pos", !bad); };
    el.addEventListener("change", () => {
      if (!el.checkValidity()) { status(`${label} sparades inte. ${el.dataset.hint || ""}`, true); put(last); return; }
      const value = read();
      queue = queue.then(async () => {
        try {
          const kept = await write(value);
          last = value;
          status(kept === false ? `${label} gäller tills sidan laddas om.` : `${label}: sparat.`);
        } catch (e) { put(last); status(`${label} sparades inte. ${e.message}`, true); }
      });
    });
    return el;
  };
  const patch = (key) => (value) => saveSettings(s0, { [key]: value });
  const theme = direct(themeSelect(), "Tema", chooseTheme);
  const effects = direct(h("input", { type: "checkbox", id: "set-effects", checked: effectsWanted(),
    disabled: !THEMES[currentTheme()].effects, "aria-describedby": "set-effects-help" }), "Effekter", chooseEffects);
  const layout = direct(select([["compact", "Kompakt"], ["detail", "Detaljerad"]], compactMode() ? "compact" : "detail"), "Månadsvy",
    (v) => { chooseLayout(v === "compact"); return !temporaryPreferences.has("kronsynq-compact"); });
  const weeks = direct(h("input", { type: "number", min: 1, max: 6, step: 1, required: true, inputmode: "numeric", value: s0.weeks_per_month, "data-hint": "Ange 1–6 veckor." }), "Veckor per månad",
    (v) => patch("weeks_per_month")(Number(v)));
  const fxInput = direct(chk("fx_input_enabled"), "Valutakurs", patch("fx_input_enabled"));

  const cur = h("input", { type: "password", autocomplete: "current-password" }), nw = h("input", { type: "password", autocomplete: "new-password" });
  $("#main").replaceChildren(h("div", { class: "toolbar" }, h("h1", null, "Inställningar"),
    h("span", { class: "version-label" }, "KronSynq · Version " + $("#version").textContent)),
    h("div", { class: "cards2" },
      h("section", { id: "set-daily", class: "card" }, h("h2", null, "Utseende och beräkning"), saved,
        h("div", { class: "grid2" }, field("Tema", theme), field("Månadsvy på dator", layout), field("Veckor per månad (för belopp per vecka)", weeks)),
        h("label", { class: "check" }, effects, "⚡ Effekter"),
        h("p", { class: "muted small", id: "set-effects-help" }, "Färgtoningar, sken och svaga linjer i rörelse. Går att slå på i Y2K Cyber, Synthwave och Aurora. Linjerna står stilla om enheten är inställd på minskad rörelse."),
        h("label", { class: "check" }, fxInput, "Hämta valutakurs när jag skriver till exempel 15 EUR"),
        h("p", { class: "muted small" }, "Kursen hämtas från Frankfurter för EUR, USD och GBP. Belopp och namn skickas aldrig. Utan markering används kurserna som redan finns i KronSynq.")),
      h("section", { class: "card" }, h("h2", null, "Konto"), h("p", { class: "muted small" }, `Inloggad som ${S.user}.`),
        h("div", { class: "grid2" }, field("Nuvarande lösenord", cur), field("Nytt lösenord (minst 10 tecken)", nw)),
        h("button", { class: "btn", onclick: async () => { await api("POST", "/api/password", { current: cur.value, new: nw.value }); cur.value = nw.value = ""; toast("Lösenordet är bytt. Andra inloggningar avslutades."); } }, "Byt lösenord"))),
    backupPanel(), advancedSettings(s0, np));
  if (args[0] === "kopior") {
    const panel = $("#kopior");
    window.scrollBy(0, panel.getBoundingClientRect().top - $("#top").offsetHeight - 12);
  }
};

function backupPanel() {
  const restoreFile = h("input", { type: "file", accept: ".sqlite,.db" });
  const review = (title, info, apply) => {
    const pw = h("input", { type: "password", autocomplete: "current-password", required: true });
    const years = d => !d.months ? "–" : d.first === d.last ? d.first : `${d.first}–${d.last}`;
    const comparison = h("table", {"aria-label":"Nuvarande ekonomi och vald kopia"},
      h("thead", null, h("tr", null, h("th", null, "Innehåll"), h("th", {class:"r"}, "Nu"),
        h("th", {class:"r"}, "Vald kopia"))),
      h("tbody", null, [["År", years], ["Månader", d=>d.months], ["Poster", d=>d.items],
        ["Interna överföringar", d=>d.transfers], ["Konton", d=>d.accounts], ["Lån", d=>d.debts]].map(([label, value]) =>
        h("tr", null, h("th", {scope:"row"}, label), h("td", {class:"r"}, String(value(info.current))),
          h("td", {class:"r"}, String(value(info.copy)))))));
    dialog("Återställ säkerhetskopia", h("div", {class:"restore-review"},
      h("p", {class:"small muted"}, title),
      comparison,
      h("p", {class:"warn"}, "Alla år, användarkontot och sparade inställningar ersätts. Logga sedan in med uppgifterna från kopian."),
      h("p", {class:"small"}, "En skyddskopia kontrolleras först. Kopiemapp och schema behålls."),
      field("Bekräfta med lösenord för nuvarande konto", pw)), [
      { label: "Avbryt" }, { label: "Återställ", cls: "primary danger", onClick: async () => {
        if (!pw.reportValidity()) return false;
        afterRestore(await apply(pw.value, info.token));
      }}], {noFocus:true});
  };
  const afterRestore = (r) => { toast(`Återställd. Kopia före återställning: ${r.pre_restore_backup}`); S.csrf = null; setTimeout(() => showAuth(false), 800); };

  const panel = h("section", { class:"card", id:"kopior" });
  const result = h("p", {role:"status", class:"small"});
  const list = h("div", {class:"backup-list"});
  const status = h("div", {class:"backup-name"});
  const say = (text, error=false) => {
    result.textContent = text;
    result.className = "small " + (error ? "warn" : "pos");
  };
  const upload = async () => {
    const file = restoreFile.files[0];
    if (!file) { toast("Välj en fil", true); return; }
    if (file.size > 200 * 1024 * 1024) { toast("Filen är för stor. Högst 200 MiB.", true); return; }
    if (!file.size) { say("Filen är tom. Välj en säkerhetskopia.", true); return; }
    await inspect(file.name, () => api("POST", "/api/restore-preview", undefined, {raw:file, quiet:true}),
      (pw, token) => api("POST", "/api/restore-upload", undefined, {
        raw:new Blob([JSON.stringify(pw), "\n", file]), quiet:true,
        headers:{"X-KronSynq-Upload":"1","X-KronSynq-Preview":token}}));
  };
  let reviewing = false;
  async function inspect(title, preview, apply) {
    if (reviewing) return;
    reviewing = true;
    say("Kontrollerar kopian …");
    try {
      const info = await preview();
      if (!panel.isConnected) return;
      say("");
      review(title, info, apply);
    } catch (e) { say(e.message, true); toast(e.message, true); }
    finally { reviewing = false; }
  }
  function row(b, count) {
    const url = "/api/backups/" + b.name;
    const source = "?source=" + b.source;
    const restore = () => inspect(b.path + " · " + b.name,
      () => api("POST",url+"/preview"+source,{revision:b.revision},{quiet:true}),
      (password,token) => api("POST",url+"/restore"+source,{password,token,revision:b.revision},{quiet:true}));
    return h("div",{class:"backup-item"},
      h("div",null,h("strong",null,b.created.replace("T"," · ")," · ",Math.round(b.size/1024)," kB"),
        h("div",{class:"muted small"},b.automatic ? "Automatisk · " : "",b.path," · ",b.name)),
      h("div",{class:"row"},
        h("button",{class:"btn",onclick:async()=>download(await api("GET",url+source+"&revision="+b.revision),b.name)},"Ladda ned"),
        h("button",{class:"btn ghost",onclick:restore},"Återställ"),
        h("button",{class:"btn ghost danger",onclick:()=>deleteBackupDialog(b,count)},"Ta bort")));
  }
  let request = 0;
  async function load(data) {
    const current = ++request;
    const retry = h("button",{class:"btn",onclick:()=>load()},"Försök igen");
    try {
      const bk = data || await api("GET","/api/backups",undefined,{quiet:true});
      if (request !== current) return;
      const problem = bk.locations.some(loc=>loc.error);
      status.replaceChildren(...bk.locations.map(loc=>h("div",null,
        h("strong",null,loc.active ? (loc.error ? "Vald kopiemapp " : "Nya kopior sparas i ") : "Tidigare mapp ", loc.path),
        loc.error || loc.warning ? h("p",{class:"warn"},loc.error || loc.warning) : null,
        loc.verified ? h("div",{class:"small"},"Senaste verifierade kopia " + loc.verified.replace("T"," · ")) : null)));
      if (problem) status.append(retry);
      list.replaceChildren(...bk.backups.map(b=>row({...b,path:bk.locations.find(loc=>loc.source===b.source).path},bk.backups.length)));
      if (!bk.backups.length) list.append(h("p",{class:"muted"},problem ? "Inga kopior kunde visas." : "Inga säkerhetskopior ännu."));
    } catch (e) {
      if (request !== current) return;
      status.replaceChildren(h("p",{class:"warn"},"Kunde inte hämta kopior. " + e.message),retry);
    }
  }
  async function check() {
    try {
      const r = await api("POST","/api/backups/check",{},{quiet:true});
      say("Skriv- och läsprovet lyckades i " + r.path + ".");
    } catch(e) { say(e.message,true); }
    await load();
  }
  async function create() {
    try {
      const r = await api("POST","/api/backups",{},{quiet:true});
      await load(r);
      say("Säkerhetskopian sparades.");
    } catch(e) { say(e.message,true); }
  }
  panel.append(h("h2",null,"Säkerhetskopior"),status,
    h("p",{class:"small muted"},"Välj en separat mapp i Unraid genom att koppla den till /backup. Behåll även en kopia utanför servern."),
    h("div",{class:"row"},h("button",{class:"btn primary",onclick:create},"Skapa säkerhetskopia nu"),
      h("button",{class:"btn",onclick:check},"Kontrollera mapp")),result,
    backupSchedule(), h("h3",null,"Återställ från server"),list,
    h("details",null,h("summary",null,"Ladda upp från dator"),
      h("p",{class:"small"},"Välj en egen SQLite-kopia på högst 200 MiB. Du får granska den före återställning."),
      h("div",{class:"row"},fileField("Välj SQLite-säkerhetskopia",restoreFile),
        h("button",{class:"btn",onclick:upload},"Återställ från fil"))));
  load();
  return panel;
}

/* Sådant som sällan ändras. Allt i formuläret sparas tillsammans med Spara. */
function advancedSettings(s0, np) {
  const chk = (k) => h("input", { type: "checkbox", checked: s0[k] === "1" });
  const n = { ha_en: chk("notify_ha_enabled"), ha_url: h("input", { value: s0.notify_ha_url, placeholder: "https://automation.example" }), ha_ent: h("input", { value: s0.notify_ha_entity }),
    tg_en: chk("notify_tg_enabled"), tg_chat: h("input", { value: s0.notify_tg_chat, placeholder: "chat-id" }), days: h("input", { type: "number", min: 0, max: 60, step: 1, required: true, value: s0.notify_days_before }),
    fx_en: chk("fx_auto_enabled"), fx_url: h("input", { value: s0.fx_auto_url, placeholder: "https://…" }) };
  const status = h("span", { id: "adv-status", class: "small muted", role: "status" }, "Ändringar här sparas med Spara.");
  const say = (text, cls) => { status.textContent = text; status.className = "small " + cls; };
  const shown = h("div");
  const drawPreview = (d) => shown.replaceChildren(
    d.messages.length ? h("ul", null, d.messages.map((m) => h("li", null, m.text))) : h("p", { class: "muted" }, "Inga förfallodagar inom perioden."),
    h("details", null, h("summary", null, "Meddelande till Home Assistant"), h("pre", { class: "code" }, JSON.stringify(d.home_assistant, null, 2))),
    h("details", null, h("summary", null, "Meddelande till Telegram"), h("pre", { class: "code" }, JSON.stringify(d.telegram, null, 2))));
  drawPreview(np);
  let edits = 0;
  const edited = () => { edits++; say("Osparade ändringar.", "neg"); };
  const form = h("form", { novalidate: true, oninput: edited, onsubmit: async (e) => {
    e.preventDefault();
    if (save.disabled) return;
    if (!n.days.checkValidity()) { say("Inte sparat. Ange 0–60 dagar före förfallodagen.", "neg"); n.days.focus(); return; }
    const mine = edits;
    save.disabled = true;
    try {
      await saveSettings(s0, { notify_ha_enabled: n.ha_en.checked, notify_ha_url: n.ha_url.value, notify_ha_entity: n.ha_ent.value,
        notify_tg_enabled: n.tg_en.checked, notify_tg_chat: n.tg_chat.value, notify_days_before: Number(n.days.value),
        fx_auto_enabled: n.fx_en.checked, fx_auto_url: n.fx_url.value });
      if (mine === edits) say("Sparat.", "pos");
      drawPreview(await api("GET", "/api/notify/preview"));
    } catch (err) { say("Inte sparat. " + err.message, "neg"); }
    finally { save.disabled = false; }
  } });
  const save = h("button", { class: "btn primary", type: "submit" }, "Spara");
  form.append(
    h("h3", null, "Aviseringar"),
    h("p", { class: "muted small" }, "Förberett för Home Assistant och Telegram. KronSynq skickar inga meddelanden ännu. Här ser du bara hur de skulle se ut. Skriv inga lösenord eller nycklar här."),
    h("div", { class: "grid2" }, h("label", { class: "check" }, n.ha_en, "Home Assistant"), field("Adress till Home Assistant", n.ha_url), field("Notify-tjänst", n.ha_ent),
      h("label", { class: "check" }, n.tg_en, "Telegram"), field("Chat-id", n.tg_chat), field("Dagar före förfallodag", n.days)),
    h("h3", null, "Egen kurstjänst"),
    h("p", { class: "muted small" }, "Används av hämtningen av valutakurser under Abonnemang."),
    h("div", { class: "grid2" }, h("label", { class: "check" }, n.fx_en, "Använd egen kurstjänst"), field("Adress till kurstjänsten (https)", n.fx_url)),
    h("div", { class: "row adv-save" }, save, status),
    h("h3", null, "Så skulle aviseringarna se ut"), shown);
  return h("details", { id: "set-advanced", class: "card" }, h("summary", null, h("h2", null, "Avancerat")), form);
}
