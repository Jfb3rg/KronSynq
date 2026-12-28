"use strict";

const periodName = ([y, m]) => monthName(m) + " " + y;
const period = (p) => cap(periodName(p));
const MONTH_STATUS = {new:"Ej påbörjad", started:"Påbörjad", done:"Klar"};

function paintCalendar(d) {
  paintUndo(d);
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

const monthCount = n => n===1 ? "1 månad" : n+" månader";

function yearCopySummary(plan) {
  const title=plan.count ? "Kvar att leva för per månad" : "Alla månader finns redan";
  const list=h("div",{class:"year-copy"});
  for (const entry of plan.months) {
    const name=cap(monthName(entry.month));
    if (entry.exists) {
      list.append(h("div",{class:"year-existing muted"},name,h("span",null,entry.blocked || "Finns redan · behålls")));
      continue;
    }
    const amount=(text,value)=>h("div",{class:"planline"},text,amtSpan(value));
    list.append(h("details",null,
      h("summary",null,name,amtSpan(entry.disposable)),
      amount("Nettoinkomster",entry.income),amount("Räkningar",entry.bills),
      amount("Transport och reserver",entry.reserves),
      h("h4",null,"Poster i "+monthName(entry.month)),
      entry.rows.map(i=>h("div",{class:"planline"},
        h("span",null,i.label,i.due_date?" · "+i.due_date:""),amtSpan(i.budget))),
      entry.notes.map(note=>h("p",{class:"small muted"},note))));
  }
  return h("div",null,
    plan.warnings.length?h("div",{class:"info small"},plan.warnings.map(w=>h("div",null,w))):null,
    h("h3",null,title),list,
    plan.count ? h("p",{class:"small muted"},"Bruttolön "+fmt(plan.gross)+" · Levnadsbudget "+fmt(plan.living_budget)) : null,
    plan.count ? h("p",{class:"small muted"},"Engångsposter, utfall, betalmarkeringar och månadens anteckning lämnas kvar i originalet.") : null);
}

function yearChoiceText(c) {
  if (!c.count) return c.months.some(m=>m.state==="off") ? "Kopieras inte" : "Kopieras inte. Lånet är slutbetalt enligt planen.";
  if (c.even) return fmt(c.budget)+" × "+c.count+" = "+fmt(c.total);
  return c.count+(c.count===1?" betalning":" betalningar")+", totalt "+fmt(c.total)+". Beloppet anpassas till lånets saldo.";
}

/* Årets återkommande rader. Raderna uppdateras på plats så att fokus och öppna månadsval ligger kvar. */
function yearChoices(onchange) {
  const excluded=new Set(), skipped=new Map(), rows=new Map(), box=h("section",{class:"year-choices"});
  let drawn="";
  function row(c) {
    const off=skipped.get(c.id) || new Set();
    skipped.set(c.id,off);
    const whole=h("input",{type:"checkbox",onchange:()=>{
      if (whole.checked) excluded.delete(c.id); else excluded.add(c.id);
      onchange();
    }});
    const text=h("span");
    const months=c.months.map(({month})=>{
      const input=h("input",{type:"checkbox","aria-label":cap(monthName(month))+", "+c.label,onchange:()=>{
        if (input.checked) off.delete(month); else off.add(month);
        onchange();
      }});
      return {month,input,note:h("span",{class:"small muted"})};
    });
    const toggle=h("button",{type:"button",class:"btn",onclick:()=>{
      if (off.size) off.clear(); else c.months.forEach(m=>off.add(m.month));
      onchange();
    }});
    const pick=h("details",null,h("summary",{"aria-label":"Välj månader för "+c.label},"Välj månader"),
      h("div",{class:"row"},months.map(m=>h("label",{class:"check"},m.input,cap(monthName(m.month)),m.note))),toggle);
    rows.set(c.id,fresh=>{
      whole.checked=!excluded.has(c.id);
      text.textContent=fresh.label+" · "+yearChoiceText(fresh);
      pick.hidden=!whole.checked;
      toggle.textContent=off.size?"Markera alla":"Avmarkera alla";
      fresh.months.forEach(({state},i)=>{
        const ended=state==="ended";
        months[i].input.checked=!ended && !off.has(months[i].month);
        months[i].input.disabled=ended;
        months[i].note.textContent=ended?"slutbetalt":"";
      });
    });
    return h("div",null,h("label",{class:"check"},whole,text),pick);
  }
  return {
    box,
    reset() { excluded.clear(); skipped.clear(); rows.clear(); drawn=""; box.replaceChildren(); },
    data() {
      return {excluded:[...excluded],
        excluded_months:Object.fromEntries([...skipped].filter(([,off])=>off.size).map(([id,off])=>[id,[...off]]))};
    },
    show(list) {
      const key=JSON.stringify(list.map(c=>[c.id,c.label,c.months.map(m=>m.month)]));
      if (key!==drawn) {
        drawn=key;
        rows.clear();
        box.replaceChildren();
        if (list.length) box.append(h("h3",null,"Återkommande poster under året"),
          h("p",{class:"small muted"},"Kontrollera årssummorna. Kryssa ur det som inte ska följa med, eller välj månader för räkningar som bara betalas ibland."),
          ...list.map(row));
      }
      for (const c of list) rows.get(c.id)(c);
    },
  };
}

async function undoCopy(d) {
  const path="/api/month/"+d.year+"/"+d.month+"/";
  const review=d.undo_copy;
  const single=h("div",null,h("p",{class:"info"},review.blocked ||
    (review.delete_month ? "Hela månaden tas bort, inklusive månadsuppgifter och anteckning." :
      "Ändrade och senare tillagda rader behålls. Autogiron som dragits sedan kopieringen behålls.")));
  if (!review.blocked) {
    if (review.fields.length) single.append(h("p",null,"Nollställs även – ",
      review.fields.map(k=>k==="gross"?"bruttolön":"levnadsbudget").join(" och ")));
    if (review.rows.length) single.append(h("strong",null,"Poster som tas bort"),
      h("ul",null,review.rows.map(r=>h("li",null,r.label+" · "+fmt(r.budget)))));
    else if (!review.delete_month && !review.fields.length)
      single.append(h("p",null,"Alla poster behålls. Endast möjligheten att ångra kopieringen tas bort."));
  }
  const plan=d.year_copy ? await api("POST",path+"copy-year/undo-preview",{}) : null;
  const all=h("input",{type:"checkbox",disabled:!plan?.months.length});
  const detail=h("p",{class:"info",hidden:true});
  const toggle=plan ? h("label",{class:"check"},all,"Ångra årskopieringen för alla orörda månader ("+plan.months.length+")") : null;
  const box=h("div",null,h("p",null,periodName([d.year,d.month])),toggle,single,detail);
  const canAct=!review.blocked || plan?.months.length;
  const buttons=[{label:canAct?"Avbryt":"Stäng"}];
  if (canAct) buttons.push({label:"Ångra",cls:"danger",onClick:async()=>{
    if (!all.checked) {
      if (review.blocked) return false;
      renderMonth(await api("POST",path+"undo",{revision:review.revision}));
    } else {
      const result=await api("POST",path+"copy-year/undo",{revision:plan.revision});
      await route();
      toast("Tog bort "+monthCount(result.months.length)+" från årskopieringen.");
    }
  }});
  const {el}=dialog("Ångra kopiering",box,buttons);
  if (canAct) {
    const submit=$(".d-foot button:last-child",el);
    submit.disabled=!!review.blocked;
    all.onchange=()=>{
      single.hidden=all.checked;
      detail.hidden=!all.checked;
      submit.disabled=!all.checked && !!review.blocked;
      detail.textContent="Följande månader tas bort i sin helhet under "+d.year+" – "+plan.months.map(monthName).join(", ")+". Övriga månader behålls.";
    };
  }
}

async function createMonth(y,m,src) {
  const d = ST.data, path = "/api/month/"+y+"/"+m+"/";
  const available = d.available.filter(([a,b])=>a!==y || b!==m).reverse();
  const prior = (src && available.find(([a,b])=>a===src.year && b===src.month)) || available.find(([a,b])=>a*12+b<y*12+m);
  let targetExists = d.available.some(([a,b])=>a===y && b===m);
  const modes = available.length ? [["full","Kopiera månadsbudget"],["select","Välj poster"]] : [];
  if (!targetExists) modes.push(["empty","Tom månad"]);
  const mode = select(modes,src && available.length?"full":"empty");
  const source = select(available.map(a=>[a.join("-"),period(a)]),(prior||available[0]||[]).join("-"));
  const yearly=h("input",{type:"checkbox"});
  const yearLabel=h("span");
  const yearBox=h("label",{class:"check"},yearly,yearLabel);
  const modeBox=field("Starta med",mode);
  const once = h("input",{type:"checkbox"});
  const sourceBox = field("Kopiera från",source), onceBox = h("label",{class:"check"},once,"Ta med engångsposter");
  const fill = h("input",{type:"checkbox"});
  const fillBox = h("label",{class:"check",hidden:true},fill,"Hämta även bruttolön och levnadsbudget till den tomma månaden");
  const direction = h("p",{class:"info","aria-live":"polite"});
  const choices = h("div"), summary = h("div",{"aria-live":"polite"});
  const postCount = n => n+(n===1?" ny post":" nya poster");
  const picker = yearChoices(()=>refresh(false));
  let request, count=0, sequence=0;
  const target = periodName([y,m]);
  const title = (targetExists || (src && available.length) ? "Kopiera till " : "Skapa ")+target;
  const {el} = dialog(title,h("div",null,yearBox,direction,h("div",{class:"cards2"},modeBox,sourceBox),onceBox,fillBox,choices,summary),
    [{label:"Avbryt"},{label:targetExists?"Komplettera":"Skapa månad",cls:"primary",onClick:async()=>{
      if (!request) return false;
      if (request.yearPath) {
        const {yearPath,...approved}=request;
        request=null;
        try {
          const result=await api("POST",yearPath+"apply",approved);
          ST.mode="budget"; ST.filter=0;
          gotoPeriod(result.year,result.months[0]);
          toast("Skapade "+monthCount(result.months.length)+" för "+result.year+".");
          return;
        } catch(err) {
          await refresh(false);
          throw err;
        }
      }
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
    const [year,month]=source.value.split("-").map(Number);
    yearBox.hidden=!src || !year || year>=2200 || !d.exists || (y===d.year && m===d.month);
    if(yearBox.hidden) yearly.checked=false;
    yearLabel.textContent="Hela nästa år ("+(year+1)+")";
    modeBox.hidden=yearly.checked;
    sourceBox.hidden=!yearly.checked && mode.value==="empty";
    onceBox.hidden=yearly.checked || mode.value!=="full";
    if(reset) { choices.replaceChildren(); picker.reset(); fill.checked=false; fillBox.hidden=true; }
    const heading=yearly.checked?"Kopiera till hela "+(year+1):title;
    $(".d-head h2",el).textContent=heading;
    el.setAttribute("aria-label",heading);
    summary.replaceChildren();
    if (yearly.checked) {
      direction.textContent="Befintliga månader behålls. Vanliga räkningar upprepas i alla nya månader om du inte väljer annat. Schemalagda abonnemang följer sina datum.";
      submit.textContent="Granskar…";
      const yearPath="/api/month/"+year+"/"+month+"/copy-year/";
      const selection=picker.data();
      let plan;
      try { plan=await api("POST",yearPath+"preview",selection); }
      catch (err) {
        if (n===sequence) {
          submit.textContent="Kan inte skapa";
          summary.replaceChildren(h("p",{class:"neg",role:"alert"},err.message));
        }
        return;
      }
      if(n!==sequence) return;
      picker.show(plan.choices);
      if (picker.box.parentNode!==choices) choices.replaceChildren(picker.box);
      summary.replaceChildren(yearCopySummary(plan));
      submit.textContent=plan.count?"Skapa "+monthCount(plan.count):"Inget att skapa";
      request=plan.count?{yearPath,revision:plan.revision,...selection}:null;
      submit.disabled=!request;
      return;
    }
    submit.textContent=targetExists?"Komplettera":"Skapa månad";
    showDirection();
    const data={year,month,mode:mode.value,once:once.checked,fill_empty:fill.checked,selected:$$("input:checked",choices).map(i=>+i.value)};
    const plan=await api("POST",path+"preview",data);
    if(n!==sequence) return;
    if(targetExists===plan.created) { // Målet har skapats eller tagits bort sedan dialogen öppnades.
      targetExists=!plan.created;
      submit.textContent=targetExists?"Komplettera":"Skapa månad";
      showDirection();
    }
    if (plan.blocked) {
      request=null;
      submit.disabled=true;
      submit.textContent="Kan inte kopiera";
      fillBox.hidden=true;
      choices.replaceChildren();
      summary.replaceChildren(h("p",{class:"info",role:"alert"},plan.blocked));
      return;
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
  for(const ctl of [source,mode,once,yearly]) ctl.onchange=()=>refresh(true);
  await refresh(true);
}

function payments(d) {
  const automatic=d.items.filter(i=>i.payment_state==="paid" && i.debit_status==="automatic").length;
  const paid=d.summary.formulas.confirmed.terms.length;
  const selectFilter=i=>{
    ST.filter=i;
    renderMonth(ST.data);
    focusPayment($(".payment-tools [aria-pressed=true]"));
  };
  const total=paid+d.summary.unpaid_count;
  const pending=d.items.filter(i=>i.payment_state==="pending").length;
  return h("div",{class:"toolbar payment-tools"},
    h("button",{class:"btn primary",onclick:()=>itemDialog(d,null,"bill")},"+ Ny post"),
    h("div",{class:"seg"},["Alla","Obetalda","Betalda"].map((name,i)=>h("button",{
      "aria-pressed":String((ST.filter||0)===i),onclick:()=>selectFilter(i)},name))),
    h("div",{class:"payment-count"},
      h("button",{class:"amount-link small",title:"Visa betalda poster",onclick:()=>showFormula(d.summary.formulas.confirmed)},
        paid+" av "+total+" betalda"),
      h("progress",{value:paid,max:total||1,"aria-label":"Betalningar"})),
    automatic || ST.filter===4 ? h("button",{class:"amount-link debit-count","aria-pressed":String(ST.filter===4),
      onclick:()=>selectFilter(ST.filter===4?0:4)},automatic+(automatic===1?" autogiro medräknat":" autogiron medräknade")):null,
    pending || ST.filter===3 ? h("button",{class:"btn","aria-pressed":String(ST.filter===3),
      onclick:()=>selectFilter(ST.filter===3?0:3)},"Kommande autogiro ("+pending+")"):null,
    ST.filter?h("strong",{class:"filter-total small",role:"status"},
      ["","Kvar att betala själv","Betalda","Kommande autogiro","Medräknade autogiron"][ST.filter]+" · "+
      fmt([0,d.summary.remaining,d.summary.formulas.confirmed.result,d.summary.auto_pending,d.summary.auto_total][ST.filter])):null,
    h("div",{class:"spacer"}),
    h("button",{class:"btn",id:"toggle-groups",onclick:toggleGroups},"Fäll ihop alla"),
    h("div",{class:"seg layout-choice",role:"group","aria-label":"Månadsvy"},
      h("button",{"aria-pressed":String(compactMode()),onclick:()=>showLayout(true)},"Kompakt"),
      h("button",{"aria-pressed":String(!compactMode()),onclick:()=>showLayout(false),
        title:"Öppna grupperna och visa alla kolumner"},"Detaljerad")),
    d.summary.cashflow.on_credit_card ? h("span",{class:"small muted credit-info"},
      "Kreditköp "+fmt(d.summary.cashflow.on_credit_card)+" ingår i budgeten. Kortfakturan behöver en egen rad.") : null);
}

function forecastCard(d) {
  const cols=[["actual","Utfall netto"],["remaining","Återstår netto"],["cash","Prognos netto"],["income","Inkomster"],["bills","Räkningar"],["savings","Planerat sparande"],["extra","Extra utrymme"]];
  const values=rows=>cols.map(([key])=>h("td",{class:"r"},amtSpan(rows.reduce((a,r)=>a+r[key],0))));
  const warnings=[...new Set(d.forecast.flatMap(r=>[...(r.schedule_warnings || []), ...(r.warnings || [])]))];
  const source=r=>r.planned ? (r.partial?"Delvis ifylld":"Sparad") :
    (r.basis ? "Från "+periodName([r.basis.year, r.basis.month]) : "Bara scheman");
  return h("section",{class:"card"},h("h2",null,"Årsprognos · "+d.year),
    h("p",null,"Faktiskt kassaflöde + återstående plan = prognos. Utfall ersätter budget. Markera manuella utgifter som betalda när pengarna har dragits. Autogiro räknas från förfallodagen eller månadens början om datum saknas. Betalda poster utan angivet utfall räknas till budgetbeloppet. Levnadsbudgeten ingår i planen."),
    h("p",{class:"muted small"},"Sparade månader visar sina egna poster. För månader som saknas används återkommande poster från tidigare budget och schemalagda abonnemang. Välj månaden i tabellen för att se underlaget. Prognosen sparar inga rader."),
    warnings.length?h("div",{class:"info small"},warnings.map(text=>h("p",null,text))):null,
    h("div",{class:"tablewrap"},h("table",{class:"forecast"},
      h("thead",null,h("tr",null,h("th",null,"Månad"),cols.map(c=>h("th",{class:"r"},c[1])))),
      h("tbody",null,d.forecast.map(r=>h("tr",null,h("th",null,
        h("button",{class:"amount-link","aria-label":"Visa prognos för "+periodName([d.year,r.month]),
          onclick:()=>forecastDetails(d.year,r)},cap(MONTHS_SHORT[r.month-1])),
        h("div",{class:"small muted"},source(r),r.partial && r.living===0 && r.next_living?
          " · 0 kr här, "+fmt(r.next_living)+" förs vidare":null)),values([r])))),
      h("tfoot",null,h("tr",null,h("th",null,"Året"),values(d.forecast))))));
}

function forwardMonth(d) {
  const keys=[["living_budget","Levnadsbudget"],["gross","Bruttolön"]];
  const choice=select(keys,incomeView()?"gross":"living_budget");
  const input=amountInput(d.data[choice.value]);
  const result=h("div",{class:"forward-preview","aria-live":"polite"});
  const path="/api/month/"+d.year+"/"+d.month+"/forward/";
  let approved=null, generation=0;
  function reset() {
    generation++;
    approved=null;
    submit.hidden=true;
    $(".dialog-error",el)?.remove();
    result.replaceChildren();
  }
  const body=h("div",null,
    h("p",null,"Ändra från "+periodName([d.year,d.month])+" och framåt i redan skapade månader med samma belopp."),
    field("Månadsuppgift",choice),field("Nytt belopp",input),result);
  const {el}=dialog("Ändra belopp framåt",body,[{label:"Avbryt"},{label:"Granska framåt",cls:"review-month",keepOpen:true,onClick:async()=>{
    if(approved) return;
    const version=generation;
    const data={field:choice.value,before:d.data[choice.value],amount:readAmount(input,{allowEmpty:false})};
    const plan=await api("POST",path+"preview",data);
    if(version!==generation) return false;
    approved={...data,revision:plan.revision};
    const count=plan.months.filter(r=>!r.reason).length;
    submit.hidden=false;
    result.replaceChildren(h("p",{class:"info"},fmt(data.before)+" → "+fmt(data.amount)+" · "+
      count+(count===1?" månad":" månader")+". Ångra allt tillsammans i "+periodName([d.year,d.month])+"."),
      ...plan.months.map(r=>h("div",{class:"planline"},period(r.period),
        h("span",{class:r.reason?"muted":"pos"},r.reason?r.reason+" · behåller "+fmt(r.amount):"Ändras"))));
  }},{label:"Spara framåt",cls:"primary",onClick:async()=>{
    if(!approved) return false;
    const payload=approved;
    reset();
    input.disabled=choice.disabled=true;
    try {
      const saved=await api("POST",path+"apply",payload);
      if (currentPeriod(saved)) renderMonth(saved);
      toast("Beloppet har sparats.");
    } finally {input.disabled=choice.disabled=false;}
  }}]);
  const submit=$(".d-foot .primary",el), review=$(".review-month",el);
  // Granska stannar vid fältet. Varken dubbelklick eller Enter i fältet kan bekräfta.
  body.insertBefore(review,result);
  submit.hidden=true;
  input.onkeydown=e=>{
    if(e.key==="Enter") {
      e.stopPropagation();
      e.preventDefault();
      if(!e.repeat) review.click();
    }
  };
  choice.onchange=()=>{input.value=fmtIn(d.data[choice.value]);reset();};
  input.oninput=reset;
}

function detailTable(table) {
  const labels=$$("thead th",table).map(th=>th.textContent);
  for(const row of $$("tbody tr,tfoot tr",table)) {
    let col=0;
    for(const cell of row.cells) {
      if(col) cell.dataset.title=labels[col];
      col+=cell.colSpan;
    }
  }
  return h("div",{class:"tablewrap"},table);
}

function forecastDetails(year,r) {
  const selected=[year,r.month];
  const zero=r.partial && r.living===0 && r.next_living!==0;
  const origin=r.living_origin;
  const note=zero?"Här gäller 0 kr. För senare tomma månader används "+fmt(r.next_living)+" från "+
    periodName(origin)+". Komplettera först alla återkommande poster. När du markerar månaden som klar ersätter hela månaden det tidigare underlaget, även levnadsbudgeten på 0 kr.":
    !r.planned && origin?"Levnadsbudgeten kommer från "+periodName(origin)+".":
    !r.planned?"Ingen tidigare budget. Bara schemalagda debiteringar ingår.":
    r.living===0?"Levnadsbudgeten är 0 kr och förs vidare som noll.":"Månadens egen levnadsbudget används.";
  const num=v=>h("td",{class:"r"},amtSpan(v));
  const entry=i=>{
    const [y,m]=i.origin||[];
    const label=i.id && i.origin?h("button",{class:"amount-link",onclick:()=>openYearItem({...i,year:y,month:m})},i.label):i.label;
    const type=i.credit?"Kreditköp · betalas via faktura":i.kind==="reserve_alloc"?"Intern avsättning":KINDS[i.kind];
    return h("tr",null,h("td",null,label,h("div",{class:"muted small"},type+" · "+(i.origin?periodName(i.origin):"Betalningsschema"),
      i.budget!==i.amount?" · budget "+fmt(i.budget):null)),
      num(i.amount),num(i.actual),num(i.cash));
  };
  dialog("Prognos för "+periodName(selected),h("div",{class:"year-detail"},
    h("p",null,"Utfall "+fmt(r.actual)+" och återstående plan "+fmt(r.remaining)+" ger "+fmt(r.cash)+" netto."),
    h("p",{class:zero?"info":"muted"},note),
    [...r.schedule_warnings,...r.warnings].map(w=>h("p",{class:"small"},w)),
    detailTable(h("table",null,
      h("thead",null,h("tr",null,["Underlag","Belopp","Utfall netto","Prognos netto"].map((t,i)=>h("th",{class:i?"r":null},t)))),
      h("tbody",null,r.entries.map(entry),h("tr",null,h("td",null,"Levnadsbudget"),num(r.living),num(0),num(-r.living))),
      h("tfoot",null,h("tr",null,h("th",{colspan:2},"Netto"),num(r.actual),num(r.cash))))),
    h("p",{class:"small muted"},"Belopp visar utfall om angivet, annars budget. Interna avsättningar och kreditköp påverkar budgeten. Kreditkortsfakturan räknas i kassaflödet."),
    h("p",null,"Möjligt extra sparande "+fmt(r.extra)+" efter inkomster "+fmt(r.income)+", räkningar "+fmt(r.bills)+
      ", avsättningar "+fmt(r.allocations)+" och levnadsbudget "+fmt(r.living)+". Planerat sparande "+fmt(r.savings)+" ingår i räkningarnas budget.")),
    [{label:"Stäng"}],{wide:true,noFocus:true});
}
