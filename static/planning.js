"use strict";

const periodName = ([y, m]) => monthName(m) + " " + y;
const period = (p) => cap(periodName(p));
const MONTH_STATUS = {new:"Ej påbörjad", started:"Påbörjad", done:"Klar"};

function paintCalendar(d) {
  const states = d.month_states;
  $$(".months button").forEach((button, index) => {
    const status = states[index];
    const label = cap(MONTHS[index]) + ", " + MONTH_STATUS[status].toLowerCase();
    button.dataset.state = status;
    button.title = label;
    button.setAttribute("aria-label", label);
  });
  const control = $("#month-state");
  if (control) {
    control.value = states[d.month - 1];
    control.parentElement.dataset.state = control.value;
  }
}

async function changeMonthStatus(control) {
  const d = ST.data, status = control.value;
  const previous = d.month_states[d.month - 1];
  control.value = previous;
  if (status === previous) return;
  if (status === "done" && d.summary.unpaid_count > 0) {
    const message = `Det finns obetalda poster på totalt ${fmt(d.summary.remaining)}. Markeringen ändrar inga belopp och bockar inte av betalningar.`;
    if (!await confirmDialog(`Markera ${monthName(d.month)} ${d.year} som klar?`, message, "Markera som klar")) return;
  }
  if (!control.isConnected) return;
  control.disabled = true;
  try {
    const r = await api("POST", `/api/month/${d.year}/${d.month}/status`, {status, revision:d.status_revision});
    if (control.isConnected) {
      ST.data = r;
      paintCalendar(r);
      toast(period([d.year, d.month]) + " · " + MONTH_STATUS[status]);
    }
  } catch (e) {
    if (control.isConnected && e.status === 409) route();
  } finally { control.disabled = false; }
}

function calendarBar(d) {
  const year = select(Array.from({length:301}, (_,i)=>[1900+i,1900+i]), d.year,
    {"aria-label":"Välj år", onchange:e=>gotoPeriod(+e.target.value,d.month)});
  const months = MONTHS_SHORT.map((name,i)=>h("button",{
    class:"btn", "aria-current":d.month===i+1?"date":null, onclick:()=>gotoPeriod(d.year,i+1)},cap(name)));
  const state = select(Object.entries(MONTH_STATUS), d.month_states[d.month - 1], {
    id:"month-state", "aria-label":"Månadsstatus", disabled:!d.exists, onchange:e=>changeMonthStatus(e.target)});
  const picker = h("label",{class:"month-state",title:d.exists ?
    "Välj månadsstatus. Endast du kan markera månaden som klar." : "Skapa månadens budget för att ändra status."},
    "Status", state);
  return h("div",{class:"calendar"},year,h("div",{class:"months"},months),picker);
}

async function createMonth(y,m,src) {
  const d = ST.data, path = "/api/month/"+y+"/"+m+"/";
  const available = d.available.filter(([a,b])=>a!==y || b!==m).reverse();
  const prior = (src && available.find(([a,b])=>a===src.year && b===src.month)) || available.find(([a,b])=>a*12+b<y*12+m);
  let targetExists = d.available.some(([a,b])=>a===y && b===m);
  const modes = available.length ? [["full","Kopiera hela budgeten"],["recurring","Endast återkommande"],["select","Välj poster"]] : [];
  if (!targetExists) modes.push(["empty","Tom månad"]);
  const mode = select(modes,src && available.length?"full":"empty");
  const source = select(available.map(a=>[a.join("-"),period(a)]),(prior||available[0]||[]).join("-"));
  const once = h("input",{type:"checkbox"});
  const sourceBox = field("Kopiera från",source), onceBox = h("label",{class:"check"},once,"Ta med engångsposter");
  const fill = h("input",{type:"checkbox"});
  const fillBox = h("label",{class:"check",hidden:true},fill,"Hämta även bruttolön och levnadsbudget till den tomma månaden");
  const direction = h("p",{class:"info","aria-live":"polite"});
  const choices = h("div"), summary = h("div",{"aria-live":"polite"});
  const postCount = n => n+(n===1?" ny post":" nya poster");
  let request, count=0, sequence=0;
  const target = periodName([y,m]);
  const title = (targetExists || (src && available.length) ? "Kopiera till " : "Skapa ")+target;
  const {el} = dialog(title,h("div",null,direction,h("div",{class:"cards2"},field("Starta med",mode),sourceBox),onceBox,fillBox,choices,summary),
    [{label:"Avbryt"},{label:targetExists?"Komplettera":"Skapa månad",cls:"primary",onClick:async()=>{
      if (!request) return false;
      const added = count;
      let result;
      try { result = await api("POST",path+"apply",request); }
      catch(err) {
        // Underlaget har ändrats. Visa ett nytt förslag som måste bekräftas på nytt.
        if(err.status===409) refresh(false).catch(()=>{});
        throw err;
      }
      ST.mode="budget"; ST.filter=0;
      if(d.year===y && d.month===m) renderMonth(result); else gotoPeriod(y,m);
      toast(added ? postCount(added)+" i "+target : period([y,m])+" har sparats");
    }}]);
  const submit = $(".d-foot .primary",el);
  const showDirection = () => direction.replaceChildren(
    h("strong",null,(mode.value==="empty" ? "Tom månad" : period(source.value.split("-").map(Number)))+" → "+period([y,m])),
    targetExists ? h("br") : "",
    targetExists ? period([y,m])+" finns redan. Bara det som saknas läggs till. Befintliga poster, belopp och betalningar ändras inte." : "");
  async function refresh(reset) {
    const n=++sequence;
    request=null; submit.disabled=true;
    sourceBox.hidden=mode.value==="empty";
    onceBox.hidden=mode.value!=="full";
    if(reset) { choices.replaceChildren(); fill.checked=false; fillBox.hidden=true; }
    const [year,month]=source.value.split("-").map(Number);
    showDirection();
    const data={year,month,mode:mode.value,once:once.checked,fill_empty:fill.checked,selected:$$("input:checked",choices).map(i=>+i.value)};
    const plan=await api("POST",path+"preview",data);
    if(n!==sequence) return;
    if(targetExists===plan.created) { // Målet har skapats eller tagits bort sedan dialogen öppnades.
      targetExists=!plan.created;
      submit.textContent=targetExists?"Komplettera":"Skapa månad";
      showDirection();
    }
    fillBox.hidden=!plan.can_fill;
    if(reset && mode.value==="select") choices.replaceChildren(...plan.choices.map(i=>
      h("label",{class:"check"},h("input",{type:"checkbox",value:i.id,onchange:()=>refresh(false)}),
        i.label+" · "+fmt(i.budget)+(i.recurring?"":" · engångs"))));
    const sum=k=>plan.rows.filter(i=>k.includes(i.kind)).reduce((a,i)=>a+i.budget,0);
    count=plan.rows.length;
    const nothing=targetExists && !count && !fill.checked;
    summary.replaceChildren(h("div",null,h("h3",null,postCount(count)+" till "+target),
      nothing?h("p",{class:"info"},h("strong",null,mode.value==="select" && plan.choices.length && !data.selected.length
        ? "Välj minst en post att kopiera." : "Inget att lägga till. "+period([y,m])+" ändras inte."),
        plan.can_fill?" Bruttolön och levnadsbudget kan hämtas med rutan ovan.":""):null,
      nothing?null:h("p",null,"Inkomster "+fmt(sum(INCOME_KINDS))+" · Räkningar "+fmt(sum(BILL_KINDS))+
        " · Transport och reserver "+fmt(sum(["reserve_alloc"]))),
      plan.rows.some(i=>i.kind==="card_invoice") ? h("p", null,
        "Kortfakturor i kassaflödet " + fmt(sum(["card_invoice"])) + ". Köpen ingår redan i budgeten.") : null,
      plan.fields.gross!==undefined?h("p",null,"Brutto "+fmt(plan.fields.gross)+" · Levnadsbudget "+fmt(plan.fields.living_budget)):null,
      nothing?null:h("p",{class:"small muted"},"Betaldstatus och utfall kopieras inte. Schemalagda abonnemang följer sina debiteringsdatum utom vid tom månad."),
      plan.conflicts.length?h("p",{class:"info"},"Hoppas över för att behålla befintliga belopp: "+plan.conflicts.join(", ")):null,
      plan.notes.map(note=>h("p",{class:"small muted"},note)),
      plan.rows.map(i=>h("div",{class:"planline"},h("span",null,i.label," ",i.due_date||""),amtSpan(i.budget)))));
    request=nothing?null:{...data,revision:plan.revision};
    submit.disabled=nothing;
  }
  fill.onchange=()=>refresh(false);
  for(const ctl of [source,mode,once]) ctl.onchange=()=>refresh(true);
  await refresh(true);
}

function payments(d) {
  const rows=d.items.filter(i=>!INCOME_KINDS.includes(i.kind)&&i.kind!=="reserve_alloc"&&!i.credit_purchase&&!i.idle_subscription&&(!i.debit_status||countedPayment(i)));
  const paid=rows.filter(countedPayment).length;
  const pending=d.items.filter(i=>i.debit_status==="pending").length;
  return h("div",{class:"toolbar payment-tools"},
    h("button",{class:"btn primary",onclick:()=>itemDialog(d,null,"bill")},"+ Ny post"),
    h("div",{class:"seg"},["Alla","Obetalda","Betalda"].map((name,i)=>h("button",{
      "aria-pressed":String((ST.filter||0)===i),onclick:()=>{ ST.filter=i; renderMonth(ST.data); }},name))),
    h("button",{class:"amount-link small",title:"Visa betalda poster",onclick:()=>showFormula(d.summary.formulas.paid_total)},
      paid+" av "+rows.length+" betalda"),
    h("progress",{value:paid,max:rows.length||1,"aria-label":"Betalningar"}),
    pending || ST.filter===3 ? h("button",{class:"btn","aria-pressed":String(ST.filter===3),
      onclick:()=>{ST.filter=ST.filter===3?0:3;renderMonth(ST.data);}},"Kommande autogiro ("+pending+")"):null,
    h("div",{class:"spacer"}),
    h("button",{class:"btn",id:"toggle-groups",onclick:toggleGroups},"Fäll ihop alla"),
    h("button",{class:"btn compact-button","aria-pressed":String(compactMode()),
      title:"Visa färre kolumner och fäll ihop månadens belopp",onclick:()=>{
        try {localStorage.setItem("kronsynq-compact",compactMode()?"no":"yes");}
        catch {toast("Webbläsaren kan inte spara visningsvalet.",true);return;}
        updateSummary(ST.data);
        $(".compact-button").focus({preventScroll:true});
      }}, compactMode()?"Visa alla detaljer":"Kompakt vy"),
    d.summary.cashflow.on_credit_card ? h("span",{class:"small muted credit-info"},
      "Kreditköp "+fmt(d.summary.cashflow.on_credit_card)+" ingår i budgeten. Fakturan räknas i Kvar att betala.") : null);
}

function forecastCard(d) {
  const cols=[["actual","Utfall netto"],["remaining","Återstår netto"],["cash","Prognos netto"],["income","Inkomster"],["bills","Räkningar"],["savings","Planerat sparande"],["extra","Extra utrymme"]];
  const values=rows=>cols.map(([key])=>h("td",{class:"r"},amtSpan(rows.reduce((a,r)=>a+r[key],0))));
  return h("section",{class:"card"},h("h2",null,"Årsprognos · "+d.year),
    h("p",null,"Faktiskt kassaflöde + återstående plan = prognos. Utfall ersätter budget. Autogiro räknas från förfallodagen eller månadens början om datum saknas. Betalda poster utan angivet utfall räknas till budgetbeloppet. Levnadsbudgeten ingår i planen."),
    h("p",{class:"muted small"},"* Befintlig månad följer registrerade rader. Synka abonnemang vid behov. Saknad månad bygger på senaste tidigare budgetens återkommande poster och schemalagda abonnemang. Före första budgeten ingår bara schemalagda abonnemang. Inga poster sparas."),
    h("div",{class:"tablewrap"},h("table",{class:"forecast"},
      h("thead",null,h("tr",null,h("th",null,"Månad"),cols.map(c=>h("th",{class:"r"},c[1])))),
      h("tbody",null,d.forecast.map(r=>h("tr",null,h("th",null,cap(MONTHS_SHORT[r.month-1]),r.planned?"":"*"),values([r])))),
      h("tfoot",null,h("tr",null,h("th",null,"Året"),values(d.forecast))))));
}
