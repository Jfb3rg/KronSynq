/* Samma löneposter och bruttobelopp används i båda månadsflikarna. */
"use strict";

function monthInput(d, key, label) {
  const input = amountInput(d.data[key], {"aria-label":label, "data-fk":key});
  bindAmount(input, d.data[key], value => api("PATCH", `/api/month/${d.year}/${d.month}`, {[key]:value, before:{[key]:d.data[key]}}));
  return input;
}

function bindAmount(input, original, save) {
  input.addEventListener("keydown", e => {
    if (e.key === "Escape") input.value = fmtIn(original);
    if (e.key === "Enter" || e.key === "Escape") input.blur();
  });
  input.addEventListener("change", async () => {
    let v;
    try { v = readAmount(input) ?? 0; }
    catch (e) { toast(e.message, true); input.value = fmtIn(original); return; }
    input.value = fmtIn(v);
    if (v === original) return;
    input.readOnly = true;
    try {
      const result = await save(v);
      if (!currentPeriod(result)) return;
      ST.data = result;
      renderSummary(result);
      toast("Sparat");
    } catch {
      input.value = fmtIn(original);
      input.readOnly = false;
    }
  });
}

function incomeSummary(d) {
  const sm = d.summary;
  const salaries = d.items.filter(i => i.kind === "net_salary");
  const salary = salaries[0];
  const key = salary?.actual != null ? "actual" : "budget";
  const link = `#/inkomster/${d.year}/${d.month}`;
  let value = amtSpan(sm.income.net_salary);
  if (!incomeView() && salaries.length <= 1) {
    value = amountInput(sm.income.net_salary, {"aria-label":"Lön efter skatt", "data-fk":"salary"});
    bindAmount(value, sm.income.net_salary, amount =>
      api("POST", `/api/month/${d.year}/${d.month}/salary`,
        {amount, id:salary?.id, revision:salary?.revision, budget:salary?.budget, actual:salary?.actual}));
  } else if (!incomeView()) {
    value = h("a", {href:link, title:"Ändra lönerna under Inkomster"}, value, " ↗");
  }
  const cell = (label, content, formula) => h("div", null,
    h("div", {class:"k"}, label, formula ? fxBtn(formula,"ƒ") : null), h("div", {class:"v"}, content));
  return h("div", {class:"income-grid sumgrid"},
    cell("Bruttolön (ingår ej)", monthInput(d, "gross", "Bruttolön")),
    cell("Nettoinkomster", amtSpan(sm.income_total), sm.formulas.income),
    cell(salaries.length > 1 ? "Löner efter skatt" : "Lön efter skatt" + (key === "actual" ? " · utfall" : ""), value),
    cell(incomeView() ? "Övriga inkomster" : h("a",{href:link},"Övriga inkomster ↗"),
      amtSpan(sm.other_income_total), sm.formulas.other_income));
}

function inactiveIncome(it) {
  return ["benefit", "other_income"].includes(it.kind) && !it.budget && !it.paid && it.actual == null;
}

function canDeactivateIncome(it) {
  return ["benefit","other_income"].includes(it.kind) && it.budget && !it.paid && it.actual == null && !it.budget_fx;
}

async function deactivateIncome(it) {
  const text = `Budgeten för ${it.label} ändras från ${fmt(it.budget)} till 0 kr i ${monthName(ST.month)} ${ST.year}. Raden finns kvar bland inaktiva inkomster. Andra månader påverkas inte.`;
  if (await confirmDialog("Inaktivera inkomst", text, "Sätt till 0 kr")) {
    renderMonth(await itemRequest(it, "PATCH", {budget:0}));
  }
}

function incomeSections(d) {
  const rows = d.items.filter(i => INCOME_KINDS.includes(i.kind));
  const active = rows.filter(i => !inactiveIncome(i));
  active.sort((a,b) => Number(b.kind === "net_salary") - Number(a.kind === "net_salary"));
  const sec = {key:"income", kinds:INCOME_KINDS, add:"net_salary"};
  const add = (kind, label) => itemDialog(ST.data, null, kind, null, label);
  const card = h("section", {class:"card", "aria-label":"Inkomster"},
    h("div", {class:"card-head"}, h("h2", null, "Inkomster"),
      h("div", {class:"row"},
        !active.some(i => i.kind === "net_salary") ? h("button",{class:"btn",onclick:()=>add("net_salary","Lön")},"+ Lön") : null,
        h("button", {class:"btn primary",onclick:()=>add("other_income","")},"+ Ny inkomst"))),
    h("p", {class:"muted small"}, "Ange lön efter skatt. Bocka av mottagna inkomster. Utfall ersätter budget i summan."),
    itemList(d, sec, active));

  // Samla stavningsvarianter i listan med val. Sparade rader rörs aldrig.
  const canonical = label => label.trim().replace(/^underhållstöd$/i, "Underhållsstöd");
  const name = label => canonical(label).toLocaleLowerCase("sv");
  const choices = new Map();
  for (const label of ["Barnbidrag", "Underhållsstöd", "A-kassan", "Aktivitetsstöd", "Försörjningsstöd (soc)"]) {
    choices.set(name(label), {label});
  }
  for (const it of rows.filter(inactiveIncome)) {
    const key = name(it.label);
    if (!choices.get(key)?.it || it.label === canonical(it.label)) {
      choices.set(key, {label:canonical(it.label), it});
    }
  }
  for (const it of active) choices.delete(name(it.label));
  const inactive = h("details", {class:"card inactive-income"},
    h("summary", null, "Inaktiva inkomster"),
    h("p", {class:"muted small"}, "Välj en inkomst och ange belopp för månaden. Under ⋯ kan du inaktivera en inkomst utan utfall som du ännu inte fått."),
    h("div", {class:"row"}, [...choices.values()].map(({label,it}) =>
      h("button", {class:"btn",onclick:()=>it ? itemDialog(ST.data,it) : add("benefit",label)}, label))));
  const zeros = rows.filter(inactiveIncome);
  if (zeros.length) inactive.append(h("details",null,
    h("summary",null,`Visa alla sparade nollrader (${zeros.length})`),itemList(d,sec,zeros)));
  return [card, inactive];
}
