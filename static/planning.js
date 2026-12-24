"use strict";

const period = ([y, m]) => cap(monthName(m)) + " " + y;
function calendarBar(d) {
  const year = select(Array.from({length:301}, (_,i)=>[1900+i,1900+i]), d.year,
    {"aria-label":"Välj år", onchange:e=>gotoMonth(+e.target.value,d.month)});
  const months = MONTHS_SHORT.map((name,i)=>{
    const exists = d.available.some(([y,m])=>y===d.year && m===i+1);
    return h("button",{class:"btn"+(exists?" has-data":""), "aria-current":d.month===i+1?"date":null,
      "aria-label":cap(MONTHS[i])+(exists?", budget finns":", saknar budget"),
      onclick:()=>gotoMonth(d.year,i+1)},cap(name));
  });
  return h("div",{class:"calendar"},year,h("div",{class:"months"},months));
}

async function createMonth(y,m,src) {
  const d = ST.data, path = "/api/month/"+y+"/"+m+"/";
  const available = d.available.filter(([a,b])=>a!==y || b!==m).reverse();
  const prior = (src && available.find(([a,b])=>a===src.year && b===src.month)) || available.find(([a,b])=>a*12+b<y*12+m);
  const targetExists = d.available.some(([a,b])=>a===y && b===m);
  const modes = available.length ? [["full","Kopiera hela budgeten"],["recurring","Endast återkommande"],["select","Välj poster"]] : [];
  if (!targetExists) modes.push(["empty","Tom månad"]);
  const mode = select(modes,src && available.length?"full":"empty");
  const source = select(available.map(a=>[a.join("-"),period(a)]),(prior||available[0]||[]).join("-"));
  const once = h("input",{type:"checkbox"});
  const sourceBox = field("Källa",source), onceBox = h("label",{class:"check"},once,"Ta med engångsposter");
  const fill = h("input",{type:"checkbox"});
  const fillBox = h("label",{class:"check",hidden:true},fill,"Hämta även bruttolön och levnadsbudget till den tomma månaden");
  const choices = h("div"), summary = h("div",{"aria-live":"polite"});
  let request, sequence=0;
  const title = "Mål · "+period([y,m]);
  const {el} = dialog(title,h("div",null,field("Starta med",mode),sourceBox,onceBox,fillBox,choices,summary),
    [{label:"Avbryt"},{label:targetExists?"Komplettera":"Skapa månad",cls:"primary",onClick:async()=>{
      if (!request) return false;
      const result = await api("POST",path+"apply",request);
      ST.mode="budget"; ST.filter=0;
      if(d.year===y && d.month===m) renderMonth(result); else gotoMonth(y,m);
      toast("Månaden har sparats");
    }}]);
  const submit = $(".d-foot .primary",el);
  async function refresh(reset) {
    const n=++sequence;
    request=null; submit.disabled=true;
    sourceBox.hidden=mode.value==="empty";
    onceBox.hidden=mode.value!=="full";
    if(reset) { choices.replaceChildren(); fill.checked=false; fillBox.hidden=true; }
    const [year,month]=source.value.split("-").map(Number);
    const data={year,month,mode:mode.value,once:once.checked,fill_empty:fill.checked,selected:$$("input:checked",choices).map(i=>+i.value)};
    const plan=await api("POST",path+"preview",data);
    if(n!==sequence) return;
    fillBox.hidden=!plan.can_fill;
    if(reset && mode.value==="select") choices.replaceChildren(...plan.choices.map(i=>
      h("label",{class:"check"},h("input",{type:"checkbox",value:i.id,onchange:()=>refresh(false)}),
        i.label+" · "+fmt(i.budget)+(i.recurring?"":" · engångs"))));
    const sum=k=>plan.rows.filter(i=>k.includes(i.kind)).reduce((a,i)=>a+i.budget,0);
    summary.replaceChildren(h("div",null,h("h3",null,plan.rows.length+" nya poster"),
      h("p",null,"Inkomster "+fmt(sum(SECTIONS[0].kinds))+" · Räkningar "+fmt(sum(SECTIONS.slice(1,4).flatMap(s=>s.kinds)))+
        " · Transport och reserver "+fmt(sum(["reserve_alloc"]))),
      plan.fields.gross!==undefined?h("p",null,"Brutto "+fmt(plan.fields.gross)+" · Levnadsbudget "+fmt(plan.fields.living_budget)):null,
      h("p",{class:"small muted"},"Betaldstatus och utfall nollställs. Avtal följer sina debiteringsdatum utom vid tom månad."),
      plan.conflicts.length?h("p",{class:"info"},"Dessa poster hoppas över för att behålla befintliga belopp. "+plan.conflicts.join(", ")):null,
      plan.notes.map(note=>h("p",{class:"small muted"},note)),
      plan.rows.map(i=>h("div",{class:"planline"},h("span",null,i.label," ",i.due_date||""),amtSpan(i.budget)))));
    request={...data,revision:plan.revision};
    submit.disabled=targetExists && !plan.rows.length && !fill.checked;
  }
  fill.onchange=()=>refresh(false);
  for(const ctl of [source,mode,once]) ctl.onchange=()=>refresh(true);
  await refresh(true);
}

function payments(d) {
  const rows=d.items.filter(i=>!SECTIONS[0].kinds.includes(i.kind)&&i.kind!=="reserve_alloc"&&!i.credit_purchase);
  const paid=rows.filter(i=>i.paid).length;
  return h("div",{class:"toolbar"},
    h("button",{class:"btn primary",onclick:()=>itemDialog(d,null,"bill")},"+ Ny post"),
    h("div",{class:"seg"},["Alla","Obetalda","Betalda"].map((name,i)=>h("button",{
      "aria-pressed":String((ST.filter||0)===i),onclick:()=>{ ST.filter=i; renderMonth(ST.data); }},name))),
    h("span",{class:"small"},paid+" av "+rows.length+" betalda"),
    h("progress",{value:paid,max:rows.length||1,"aria-label":"Betalningar"}),
    d.summary.cashflow.on_credit_card ? h("span",{class:"small muted"},
      "Kreditköp "+fmt(d.summary.cashflow.on_credit_card)+" ingår i budgeten. Fakturan räknas i Kvar att betala.") : null);
}

function forecastCard(d) {
  const cols=[["actual","Utfall netto"],["remaining","Återstår netto"],["cash","Prognos netto"],["income","Inkomster"],["bills","Räkningar"],["savings","Varav sparande"],["extra","Extra utrymme"]];
  const values=rows=>cols.map(([key])=>h("td",{class:"r"},amtSpan(rows.reduce((a,r)=>a+r[key],0))));
  return h("section",{class:"card"},h("h2",null,"Årsprognos · "+d.year),
    h("p",null,"Faktiskt kassaflöde + återstående plan = prognos. Utfall ersätter budget. Betalda poster utan angivet utfall räknas till budgetbeloppet. Levnadsbudgeten ingår i planen."),
    h("p",{class:"muted small"},"* Befintlig månad följer registrerade rader. Synka abonnemang vid behov. Saknad månad bygger på senaste tidigare budgetens återkommande poster och avtal enligt kalendern. Före första budgeten ingår bara avtal. Inga poster sparas."),
    h("div",{class:"tablewrap"},h("table",{class:"forecast"},
      h("thead",null,h("tr",null,h("th",null,"Månad"),cols.map(c=>h("th",{class:"r"},c[1])))),
      h("tbody",null,d.forecast.map(r=>h("tr",null,h("th",null,cap(MONTHS_SHORT[r.month-1]),r.planned?"":"*"),values([r])))),
      h("tfoot",null,h("tr",null,h("th",null,"Året"),values(d.forecast))))));
}
