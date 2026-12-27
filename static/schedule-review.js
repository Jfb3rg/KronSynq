"use strict";

async function scheduleReviewControls(month) {
  const path = "/api/subscriptions/review/" + month.year + "/" + month.month;
  const plan = await api("GET", path);
  const controls = [];
  if (plan.changes.length || plan.skipped.length) {
    controls.push(h("button", {class:"btn", onclick:()=>reviewSchedule(path, plan)},
      "Granska månadsrader" + (plan.changes.length ? " (" + plan.changes.length + ")" : "")));
  }
  for (const {month:num, change} of plan.undo) {
    const months = change.periods.map(periodName).join(", ");
    controls.push(h("button", {class:"btn ghost", onclick:()=>{
      dialog("Ångra abonnemangsrader", h("div", null,
        h("p", null, change.label + " återställs för " + months + ". Betalningsschemat ligger kvar."),
        change.passed.length ? h("p",{class:"info"},"Kontrollera autogiro för " + change.passed.join(", ") + " före återställningen.") : null),
        [{label:"Avbryt"}, {label:"Ångra ändring", cls:"primary", onClick:async()=>{
          await api("POST", "/api/month/"+plan.year+"/"+num+"/undo-change", {token:change.token}, {quiet:true});
          toast("Månadsraderna har återställts.");
          route();
        }}]);
    }}, "Ångra månadsrader · " + period([plan.year, num])));
  }
  return controls.length ? [h("div", {class:"review-actions"}, controls)] : [];
}

function reviewSchedule(path, plan) {
  const choices = [];
  const count = h("span", {role:"status"});
  const selected = () => choices.filter(x=>x.checked).map(x=>Number(x.value));
  function refresh() {
    const n = selected().length;
    count.textContent = n + " av " + choices.length + " valda";
    all.textContent = n === choices.length ? "Avmarkera alla" : "Välj alla";
    if (choices.length) $(".d-foot .primary", el).disabled = !n;
  }
  function line(title, row) {
    if (!row) return null;
    const foreign = row.orig_currency && row.orig_currency !== "SEK";
    const source = {reserv:"Reservkurs", manual:"Manuell kurs", auto:"Hämtad kurs"}[row.rate_source] || "Kurs";
    const rate = row.rate_micro ? source + " " + (row.rate_micro / 1e6).toLocaleString("sv-SE", {maximumFractionDigits:6})
      + (row.rate_date ? " från " + row.rate_date : " från inställningarna") : "";
    return h("span", {class:"review-value"}, title + " ", h("strong", null, fmt(row.budget)),
      foreign ? " (" + fmtCur(row.orig_amount, row.orig_currency) + ")" : "",
      h("span",{class:"muted small"}, [row.due_date, KINDS[row.kind], METHOD_LABEL[row.method], rate].filter(Boolean).join(" · ")));
  }
  const rows = plan.changes.map(c=>{
    const action = c.inactive ? "Ersätt inaktiv nollrad med schemats belopp" : !c.before ? "Lägg till" : !c.after ? "Ta bort" : c.restart ? "Byt till återstartat schema" : "Ändra";
    const name = (c.after || c.before).label;
    const old = c.before && c.before.label !== name ? " (" + c.before.label + ")" : "";
    const box = h("input", {type:"checkbox", value:String(c.key), onchange:refresh});
    choices.push(box);
    return h("label",{class:"review-row"}, box, h("span", null,
      h("strong",null,period([plan.year,c.month]) + " · " + name + old),
      h("span",{class:!c.after ? "neg" : "muted"},action),
      line("Nu", c.before), line("Nytt", c.after)));
  });
  const all = h("button",{type:"button",class:"btn ghost", onclick:()=>{
    const check = !choices.every(x=>x.checked);
    choices.forEach(x=>{x.checked=check;});
    refresh();
  }}, "Välj alla");
  const body = h("div",null,
    h("p",null,"Från " + plan.start + " till och med december " + plan.year +
      ". Välj vilka rader som ska följa betalningsschemat. Bara redan skapade månader visas."),
    h("p",{class:"muted small"},"Betalda rader, utfall, avstämda och klara månader lämnas orörda. Du kan ångra valet här."),
    choices.length ? h("div",{class:"review-actions"},all,count) : null,
    rows,
    plan.skipped.map(s=>h("p",{class:"info"},period([plan.year,s.month])+" · "+s.name+" · "+s.reason+". Raden lämnas orörd.")));
  const buttons = [{label:choices.length ? "Avbryt" : "Stäng"}];
  if (choices.length) buttons.push({label:"Spara valda rader", cls:"primary", onClick:async()=>{
    const result = await api("POST", path, {revision:plan.revision, selected:selected()}, {quiet:true});
    toast(result.count === 1 ? "En månadsrad ändrades." : result.count+" månadsrader ändrades.");
    route();
  }});
  const {el} = dialog("Granska månadsrader", body, buttons);
  refresh();
}
